"""원곡 위에서 가사만 바꿔 듣기 — 임시저장 미리듣기.

원곡(Gemini · Suno 가 만든 mp3)을 그대로 틀고, 고친 줄만 원곡 멜로디(음절마다의 시각 · 음높이)를 따라
새 가사로 불러 바꿔 넣는다. 템포 · 반주 · 고치지 않은 줄은 원곡 그대로다.

곡마다 한 번 분석해 data/analysis/<열쇠>/ 에 둔다 (20초쯤):
  1. 노래 목소리 분리 — 처음엔 왼쪽 · 오른쪽에 똑같이 실린 가운데 소리를 STFT 로 바로 골라낸다 (numpy, 몇 초).
     동시에 뒤에서 demucs(htdemucs, CPU 로 3분 곡에 8분쯤)가 목소리만 깨끗이 떼어 내고, 끝나면 그 뒤
     미리듣기부터 그것을 쓴다 (vocal-demucs.npy). 반주 = 원곡 − 목소리.
  2. 음높이 — 목소리에서 10ms 마다 YIN 으로 기본 주파수를 찾고, 가수 음역 밖은 옥타브를 접어 넣는다.
  3. 가사 줄 시각 — Gemini(gemini-3.8-flash)에 원곡과 가사 줄을 보내 줄마다 시작 · 끝 시각을 받는다 (곡당 1원 안팎).
고친 줄: 원래 줄의 시간 안에서 음절 수만큼 음을 나누고(음높이가 바뀌거나 소리가 새로 시작되는 곳), 새 음절을
그 음 높이 · 길이로 부른다 (studio/sing.py 의 Heami 음성 + PSOLA). 멜로디를 새로 고른 문단은 고른 멜로디를
그 줄의 시간에 맞춰 늘이고, 원곡 음역으로 옮긴다.
"""
import base64
import hashlib
import json
import re
import subprocess
import threading
import urllib.error
import urllib.request
import warnings
from pathlib import Path

import numpy as np

from . import melody

SR = 44100
ROOT = Path(__file__).resolve().parent.parent / "data" / "analysis"
MODELS = ["gemini-3.8-flash", "gemini-flash-latest", "gemini-2.5-flash"]
PAREN = re.compile(r"\s*[\(（].*[\)）]\s*")  # (piano) 같은 연주 표시는 부르는 줄이 아니다
lock = threading.Lock()


class Unavailable(Exception):
    """원곡으로 들려줄 수 없을 때 (원곡 소리가 없음, Gemini 키 없음 등). 이유를 사람 말로."""


def sung(text):
    """부르는 줄만 (문단 표시 · 연주 표시 · 빈 줄 빼고)."""
    return [l.strip() for l in text.splitlines()
            if l.strip() and not re.fullmatch(r"\[.*\]", l.strip()) and not PAREN.fullmatch(l) and melody.syllables(l)]


# ── 소리 읽기 · 분리 · 음높이 ──
def read(path):
    import imageio_ffmpeg
    r = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"],
                       capture_output=True)
    if r.returncode or not r.stdout:
        raise Unavailable("원곡 소리를 읽지 못했어요")
    return np.frombuffer(r.stdout, np.float32).reshape(-1, 2).copy()


def separate(x):
    """가운데 소리(목소리) 추정 — 모노 float32."""
    N, H = 4096, 1024
    win = np.hanning(N).astype(np.float32)
    n = 1 + (len(x) - N) // H
    out = np.zeros(len(x), np.float32)
    norm = np.zeros(len(x), np.float32)
    f = np.fft.rfftfreq(N, 1 / SR)
    band = ((f > 120) & (f < 9000)).astype(np.float32)
    step = 256  # 메모리를 아끼려고 프레임을 나눠서
    for a in range(0, n, step):
        idx = np.arange(N)[None, :] + H * np.arange(a, min(n, a + step))[:, None]
        L, R = np.fft.rfft(x[idx, 0] * win, axis=1), np.fft.rfft(x[idx, 1] * win, axis=1)
        aL, aR = np.abs(L), np.abs(R)
        psi = 2 * np.abs(L * np.conj(R)) / (aL ** 2 + aR ** 2 + 1e-12)  # 두 쪽이 닮을수록 1
        bal = 1 - np.abs(aL - aR) / (aL + aR + 1e-12)  # 두 쪽 크기가 같을수록 1
        V = (psi * bal) ** 4 * band * (L + R) / 2
        fr = np.fft.irfft(V, axis=1).astype(np.float32) * win
        for k, i in enumerate(range(a, min(n, a + step))):
            out[i * H: i * H + N] += fr[k]
            norm[i * H: i * H + N] += win ** 2
    return out / np.maximum(norm, 1e-3)


def separate_demucs(x):
    """demucs 로 뗀 목소리 — 스테레오 float32 (n, 2). 느리다 (CPU 로 곡 길이의 2~3배)."""
    import torch
    from demucs.apply import apply_model
    from demucs.pretrained import get_model
    m = get_model("htdemucs")
    m.eval()
    wav = torch.from_numpy(np.ascontiguousarray(x.T))
    ref = wav.mean(0)
    mu, sd = ref.mean(), ref.std() + 1e-8
    with torch.no_grad():
        out = apply_model(m, ((wav - mu) / sd)[None], device="cpu", shifts=0, split=True, overlap=0.25, progress=False)[0]
    v = out[m.sources.index("vocals")] * sd + mu
    return v.numpy().T.astype(np.float32)


_upgrading = set()
_up_lock = threading.Lock()


def upgrading(key):
    return key in _upgrading


def upgrade(key, path, stamp):
    """뒤에서 demucs 로 목소리를 다시 뗀다. 끝나면 다음 미리듣기부터 그걸 쓴다."""
    with _up_lock:
        if key in _upgrading:
            return
        _upgrading.add(key)

    def run():
        try:
            import importlib.util
            if not importlib.util.find_spec("demucs"):
                return
            d = ROOT / key
            v = separate_demucs(read(path))
            hz, rms = pitch(v.mean(1))
            np.save(d / "vocal-demucs.npy", v.astype(np.float16))
            np.save(d / "f0-demucs.npy", np.stack([hz, rms]))
            (d / "demucs.json").write_text(json.dumps({"stamp": stamp}), encoding="utf-8")
            with lock:
                _songs.pop(key, None)
            print(f"[original] demucs 목소리 분리 끝: {key}", flush=True)
        except Exception as e:  # 실패해도 numpy 분리로 계속 들을 수 있다
            print(f"[original] demucs 실패 ({key}): {e}", flush=True)
        finally:
            _upgrading.discard(key)

    threading.Thread(target=run, daemon=True, name=f"demucs-{key}").start()


def pitch(v):
    """10ms 마다 (Hz, 세기). YIN. 목소리가 아니면 0 Hz."""
    n16 = int(len(v) * 16000 / SR)
    y = np.interp(np.arange(n16) * SR / 16000, np.arange(len(v)), v).astype(np.float32)
    hop, W, tmax, tmin = 160, 800, 16000 // 80, 16000 // 1100
    nf = max(0, (len(y) - W - tmax) // hop)
    hz, rms = np.zeros(nf, np.float32), np.zeros(nf, np.float32)
    for a in range(0, nf, 2000):
        b = min(nf, a + 2000)
        fr = y[np.arange(W + tmax)[None, :] + hop * np.arange(a, b)[:, None]]
        acf = np.fft.irfft(np.fft.rfft(fr, 2048, axis=1) * np.conj(np.fft.rfft(fr[:, :W], 2048, axis=1)), axis=1)[:, :tmax]
        e = np.cumsum(fr ** 2, axis=1)
        e0 = e[:, W - 1]
        lag = np.arange(tmax)
        etau = e[:, W - 1 + lag] - np.concatenate([np.zeros((b - a, 1)), e[:, :tmax - 1]], 1)
        d = e0[:, None] + etau - 2 * acf
        d[:, 0] = 0
        cm = np.ones_like(d)
        cm[:, 1:] = d[:, 1:] * lag[1:] / (np.cumsum(d[:, 1:], axis=1) + 1e-9)
        c = cm[:, tmin:]
        below = c < 0.15
        k = np.where(below.any(1), below.argmax(1), c.argmin(1))
        for _ in range(4):  # 그 자리에서 조금 더 내려가는 골짜기 바닥까지
            nxt = np.minimum(k + 1, c.shape[1] - 1)
            k = np.where(c[np.arange(len(k)), nxt] < c[np.arange(len(k)), k], nxt, k)
        conf = c[np.arange(len(k)), k]
        r = np.sqrt(e0 / W)
        hz[a:b] = np.where((conf < 0.3) & (r > 0.008), 16000 / (k + tmin), 0)
        rms[a:b] = r
    return hz, rms


def midi(h):
    return 69 + 12 * np.log2(np.maximum(h, 1e-6) / 440)


# ── 가사 줄 시각 (Gemini) ──
def ask_gemini(path, lines):
    from .engines import Stop, text_api_key
    try:
        key = text_api_key("원곡 가사 위치 찾기")  # 무료 키로만 (결제 키는 쓰지 않는다)
    except Stop as e:
        raise Unavailable(str(e)) from None
    data = Path(path).read_bytes()
    if len(data) > 18 << 20:
        raise Unavailable("원곡 파일이 너무 커서 가사 위치를 찾지 못했어요")
    mime = {".mp3": "audio/mp3", ".wav": "audio/wav", ".m4a": "audio/mp4"}.get(Path(path).suffix.lower(), "audio/mp3")
    prompt = ("이 노래의 가사 줄마다 노래하기 시작하는 시각과 끝나는 시각(초, 소수 둘째 자리)을 찾아라. "
              "줄은 아래 순서대로 한 번씩 불린다. 되풀이되는 줄도 나올 때마다 따로 적는다.\n"
              'JSON 배열만 답한다: [{"i":줄번호,"start":초,"end":초}]\n\n' + "\n".join(f"{i}. {l}" for i, l in enumerate(lines)))
    body = json.dumps({"contents": [{"parts": [{"inline_data": {"mime_type": mime, "data": base64.b64encode(data).decode()}}, {"text": prompt}]}],
                       "generationConfig": {"responseMimeType": "application/json", "temperature": 0}}).encode()
    last = ""
    for model in MODELS:
        req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent", body,
                                     {"Content-Type": "application/json", "x-goog-api-key": key})
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                out = json.load(r)
            text = "".join(p.get("text", "") for p in out["candidates"][0]["content"]["parts"])
            got = {int(x["i"]): (float(x["start"]), float(x["end"])) for x in json.loads(re.search(r"\[.*\]", text, re.S)[0])}
            return [got.get(i) for i in range(len(lines))]
        except urllib.error.HTTPError as e:
            last = f"{e.code} {e.read().decode('utf-8', 'replace')[:150]}"
            if e.code in (400, 401, 403):
                break
        except (OSError, ValueError, KeyError, IndexError, TypeError) as e:
            last = str(e)[:150]
    raise Unavailable(f"Gemini 로 가사 위치를 찾지 못했어요 ({last})")


def align(path, lines, tries=3):
    """Gemini 를 세 번 함께 불러 줄마다 시작 · 끝의 중앙값 (한 번만 물으면 1초쯤 틀리기도 한다)."""
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(tries) as pool:
        futs = [pool.submit(ask_gemini, path, lines) for _ in range(tries)]
    got, err = [], None
    for f in futs:
        try:
            got.append(f.result())
        except Unavailable as e:
            err = e
    if not got:
        raise err
    out = []
    for i in range(len(lines)):
        xs = [r[i] for r in got if r[i]]
        out.append((float(np.median([a for a, _ in xs])), float(np.median([b for _, b in xs]))) if xs else None)
    return out


def tidy(times, dur, rms):
    """빠진 줄 채우기 · 순서 바로잡기 · 목소리 세기로 앞뒤 다듬기."""
    n = len(times)
    t = [list(x) if x and 0 <= x[0] < x[1] <= dur + 1 else None for x in times]
    for i in range(n):  # 빠진 줄은 앞뒤 사이를 나눠 갖는다
        if t[i] is None:
            a = next((t[j][1] for j in range(i - 1, -1, -1) if t[j]), 0.0)
            b = next((t[j][0] for j in range(i + 1, n) if t[j]), dur)
            k = next((j for j in range(i + 1, n) if t[j]), n) - i
            span = (b - a) / (k + 1)
            t[i] = [a + span * 0.5, a + span * 0.5 + span]
    for i in range(1, n):
        if t[i][0] < t[i - 1][1] - 0.05:
            t[i][0] = t[i - 1][1]
        t[i][1] = max(t[i][1], t[i][0] + 0.3)
    # 줄 시작: Gemini 시각 ±0.7초 안에서 목소리가 가장 크게 살아나는 곳 (가까울수록 조금 더 쳐 준다)
    act = np.convolve(rms, np.ones(8) / 8, "same")
    act = act / (np.percentile(act, 95) + 1e-9)
    rise = np.zeros_like(act)
    rise[15:-15] = act[30:] - act[:-30]
    for x in t:
        g = int(x[0] * 100)
        lo, hi = max(15, g - 70), min(len(act) - 15, g + 70)
        if hi > lo:
            cand = np.arange(lo, hi)
            before = np.array([act[max(0, c - 30): c - 5].mean() if c > 5 else 1.0 for c in cand])
            score = rise[cand] * (1.2 - np.clip(before, 0, 1)) - np.abs(cand - g) / 100 * 0.15  # 숨 쉬는 틈 뒤에 살아나는 곳
            x[0] = cand[int(np.argmax(score))] / 100 - 0.05
    for i in range(n):  # 줄 끝: 다음 줄 시작 전, 목소리가 잦아드는 곳
        b = t[i + 1][0] if i + 1 < n else min(dur, t[i][1] + 1.0)
        a0, b0 = int(t[i][0] * 100), int(b * 100)
        seg = act[a0:b0]
        if len(seg) > 10:
            on = np.where(seg > max(0.25, seg.max() * 0.3))[0]
            t[i][1] = (a0 + (on[-1] if len(on) else len(seg) - 1)) / 100 + 0.08
        t[i][1] = min(max(t[i][1], t[i][0] + 0.3), b - 0.02 if i + 1 < n else dur)
    return [(round(float(a), 2), round(float(b), 2)) for a, b in t]


# ── 곡 분석 (한 번만) ──
class Song:
    def __init__(self, key, path, lines):
        self.dir = ROOT / key
        self.path, self.lines = Path(path), lines
        st = self.path.stat()
        stamp = f"{st.st_size}-{int(st.st_mtime)}"
        meta = self.dir / "meta.json"
        old = json.loads(meta.read_text(encoding="utf-8")) if meta.is_file() else {}
        self.mix = read(self.path)
        self.dur = len(self.mix) / SR
        if old.get("stamp") == stamp and (self.dir / "vocal.npy").is_file() and (self.dir / "f0.npy").is_file():
            self.vocal = np.load(self.dir / "vocal.npy").astype(np.float32)
            self.hz, self.rms = np.load(self.dir / "f0.npy")
        else:
            self.dir.mkdir(parents=True, exist_ok=True)
            self.vocal = separate(self.mix)
            self.hz, self.rms = pitch(self.vocal)
            np.save(self.dir / "vocal.npy", self.vocal.astype(np.float16))
            np.save(self.dir / "f0.npy", np.stack([self.hz, self.rms]))
            meta.write_text(json.dumps({"stamp": stamp}), encoding="utf-8")
        dm = self.dir / "demucs.json"
        self.clean = (dm.is_file() and json.loads(dm.read_text(encoding="utf-8")).get("stamp") == stamp
                      and (self.dir / "vocal-demucs.npy").is_file() and (self.dir / "f0-demucs.npy").is_file())
        if self.clean:  # demucs 로 깨끗이 뗀 목소리 (스테레오)
            self.vocal = np.load(self.dir / "vocal-demucs.npy").astype(np.float32)
            self.hz, self.rms = np.load(self.dir / "f0-demucs.npy")
        else:
            upgrade(key, self.path, stamp)
        h = hashlib.sha1((stamp + "\n" + "\n".join(lines)).encode("utf-8")).hexdigest()[:12]
        cache = self.dir / f"align-{h}.json"
        if cache.is_file():
            self.times = [tuple(x) for x in json.loads(cache.read_text(encoding="utf-8"))]
        else:
            self.times = tidy(align(self.path, lines), self.dur, self.rms)
            cache.write_text(json.dumps(self.times), encoding="utf-8")
        # 가수 음역: 줄 안에서 목소리로 잡힌 음의 가운데 값. 그보다 크게 벗어난 음은 옥타브를 접는다
        inside = np.zeros(len(self.hz), bool)
        for a, b in self.times:
            inside[int(a * 100): int(b * 100)] = True
        ok = inside & (self.hz > 0)
        m, w = midi(self.hz[ok]), self.rms[ok]
        if len(m):  # 섞여 든 피아노 · 베이스(낮고 약함)를 피해, 소리 세기를 쳐서 음이 가장 많이 몰린 20반음 폭의 가운데
            cs, w2 = np.arange(45, 85), w ** 2  # 큰 소리(노래)를 더 쳐 준다
            self.center = float(cs[int(np.argmax([w2[(m >= c - 10) & (m <= c + 10)].sum() for c in cs]))])
        else:
            self.center = 64.0

    def contour(self, a, b):
        """[a, b) 초 구간의 (midi 또는 nan, 세기) — 10ms 마다, 음역 접기 · 짧은 튐 다듬기."""
        hz, rms = self.hz[int(a * 100): int(b * 100)], self.rms[int(a * 100): int(b * 100)]
        m = np.where(hz > 0, midi(hz), np.nan)
        # 가수 음역 (두 옥타브 남짓). 아래를 좁게 잡으면 원곡의 낮은 음(예: 솔 55)을 반주로 보고 한 옥타브 올려 멜로디가 바뀐다
        lo, hi = (self.center - 15, self.center + 13) if self.clean else (self.center - 10, self.center + 13)
        up, down = m + 12, m - 12  # 한 옥타브 틀린 음은 접고, 그래도 음역 밖이면 반주가 섞인 것이라 버린다
        m = np.where(m < lo, np.where((up >= lo) & (up <= hi), up, np.nan), np.where(m > hi, np.where((down >= lo) & (down <= hi), down, np.nan), m))
        if len(m) < 5:
            return m, rms
        win = np.lib.stride_tricks.sliding_window_view(np.pad(m, 2, mode="edge"), 5)
        with warnings.catch_warnings():  # 5칸 중앙값으로 튀는 값 다듬기
            warnings.simplefilter("ignore")
            sm = np.nanmedian(win, axis=1)
        sm[np.isnan(m)] = np.nan
        return sm, rms

    def notes(self, line, n):
        """원래 줄 시간 안에서 음절 n 개의 (시작초, 길이초, midi).
        같은 음높이가 이어지는 덩어리를 음 하나로 보고(소리 세기로 무게), 음절 수에 맞춰 짧은 음은 합치고 긴 음은 나눈다."""
        a, b = self.times[line]
        m, rms = self.contour(a, b)
        T = len(m)
        if n <= 0 or T < 4:
            return []
        q = np.round(m)
        runs = []  # [시작칸, 끝칸, 음높이, 무게]
        for i in range(T):
            if np.isnan(q[i]):
                continue
            if runs and runs[-1][2] == q[i] and i - runs[-1][1] <= 6:
                runs[-1][1] = i + 1
                runs[-1][3] += rms[i]
            else:
                runs.append([i, i + 1, q[i], rms[i]])
        runs = [r for r in runs if r[1] - r[0] >= 4] or runs  # 40ms 보다 짧은 튐은 버린다
        # 같은 음이 길게 이어지면 소리가 새로 커지는 곳(같은 음 되풀이)에서 나눌 수 있게 표시해 둔다
        le = np.log(rms + 1e-4)
        rise = np.zeros(T)
        rise[4:-4] = le[8:] - le[:-8]
        if not runs:
            runs = [[0, T, self.center, 1.0]]
        runs[0][0] = 0
        notes = []
        REST = 25  # 목소리가 0.25초 넘게 끊기면 쉼표 — 그 음은 소리가 끝나는 곳(+0.08초)까지만 (쉼표까지 끌면 박자가 어긋난다)
        voiced_rms = rms[~np.isnan(m)]
        fade = 0.25 * float(np.median(voiced_rms)) if len(voiced_rms) else 1.0  # 음높이는 놓쳐도 이만큼 소리가 나면 아직 끄는 중
        for k, r in enumerate(runs):  # 다음 음 시작 전까지를 이 음의 길이로
            nxt = runs[k + 1][0] if k + 1 < len(runs) else T
            if nxt - r[1] <= REST and k + 1 < len(runs):
                end = nxt
            else:
                end = r[1]
                while end < nxt and rms[end] > fade:  # 작아지며 끄는 끝음
                    end += 1
                end = min(nxt, end + 8)
            notes.append([r[0], max(end, r[0] + 1), r[2], r[3]])
        while len(notes) > n:  # 가장 짧은 음을 이웃(가능하면 같은 음높이)에 붙인다
            j = min(range(len(notes)), key=lambda k: (notes[k][1] - notes[k][0]) * (0.5 + notes[k][3]))
            if j == 0:
                nb = 1
            elif j == len(notes) - 1:
                nb = j - 1
            else:  # 쉼표 너머로는 잇지 않는다, 그다음은 음높이가 가까운 쪽
                gl, gr = notes[j][0] - notes[j - 1][1] > REST // 2, notes[j + 1][0] - notes[j][1] > REST // 2
                nb = j - 1 if (gl, abs(notes[j - 1][2] - notes[j][2])) <= (gr, abs(notes[j + 1][2] - notes[j][2])) else j + 1
            lo, hi = min(j, nb), max(j, nb)
            keep = notes[lo] if notes[lo][3] >= notes[hi][3] else notes[hi]
            notes[lo: hi + 1] = [[notes[lo][0], notes[hi][1], keep[2], notes[lo][3] + notes[hi][3]]]
        while len(notes) < n:  # 가장 긴 음을, 그 안에서 소리가 가장 크게 살아나는 곳(없으면 가운데)에서 나눈다
            j = max(range(len(notes)), key=lambda k: notes[k][1] - notes[k][0])
            s0, e0, p_, w_ = notes[j]
            inner = np.arange(s0 + 6, e0 - 6)
            cut = int(inner[np.argmax(rise[inner])]) if len(inner) and rise[inner].max() > 0.4 else (s0 + e0) // 2
            if cut <= s0 or cut >= e0:
                cut = (s0 + e0) // 2
            notes[j: j + 1] = [[s0, cut, p_, w_ / 2], [cut, e0, p_, w_ / 2]]
        return [(a + s0 / 100, (e0 - s0) / 100, float(p_)) for s0, e0, p_, _ in notes]

    def tune(self, line, n):
        """음절 n 개의 (시작초, 길이초, midi). 박자는 이 줄에서, 음높이는 같은 가사가 나오는 모든 곳을 모아 고른다.
        섞여 든 반주는 거의 늘 노래보다 낮게 잡혀서, 엇갈리면 여럿이 같다고 하는 음, 그래도 갈리면 높은 음."""
        own = self.notes(line, n)
        same = [r for r, l in enumerate(self.lines) if l == self.lines[line]]
        if len(same) > 1 and own:
            seqs = [[x[2] for x in self.notes(r, n)] for r in same]
            seqs = [q for q in seqs if len(q) == len(own)]
            pitches = []
            for j in range(len(own)):
                vals = [q[j] for q in seqs]
                pitches.append(max(vals, key=lambda v: (sum(abs(v - u) <= 1 for u in vals), v)))
            own = [(t, d, p_) for (t, d, _), p_ in zip(own, pitches)]
        ps = [x[2] for x in own]
        if len(ps) >= 3:  # 앞뒤 음보다 5반음 넘게 혼자 떨어진 가운데 음은 반주가 섞인 것 → 앞 음으로 (줄 첫 음 · 끝 음은 그대로)
            med = float(np.median(ps))
            for j in range(1, len(ps) - 1):
                if ps[j] < med - 5 and ps[j - 1] - ps[j] >= 5 and ps[j + 1] - ps[j] >= 5:
                    ps[j] = ps[j - 1]
            own = [(t, d, p_) for (t, d, _), p_ in zip(own, ps)]
        return own

    def level(self, a, b):
        seg = self.vocal[int(a * SR): int(b * SR)]
        return float(np.sqrt((seg ** 2).mean())) if len(seg) else 0.05


_songs = {}


def song(key, path, lines):
    """분석한 곡 (메모리에도 하나씩 둔다)."""
    with lock:
        s = _songs.get(key)
        if s and s.lines == lines and s.path == Path(path) and s.path.stat().st_mtime <= s.loaded:
            return s
        import time
        s = Song(key, path, lines)
        s.loaded = time.time()
        _songs.clear()
        _songs[key] = s
        return s


# ── 바꿔 부르기 ──
def voice(texts, notes):
    """음절들을 음표마다 부른다 → (시작초, 모노 44.1k) 목록."""
    from . import sing
    units = [u for t in texts for u in sing.units(t)]
    sing.prepare_lines(texts)
    clips = []  # 줄을 통째로 읽혀 음절로 나눈 소리 (못 나누면 음절 하나씩 읽힌 소리)
    for t in texts:
        c = sing.line_clips(t)
        if c is None:
            sing.prepare(sing.units(t))
            c = [sing.clip(u) for u in sing.units(t)]
        clips += c
    out, k = [], 0
    for text in texts:  # 줄마다 끊지 않고 한 번에 부른다 (음절을 따로 잘라 붙이면 가사가 뭉개진다)
        n = len(sing.units(text))
        ns = notes[k: k + n]
        k += n
        src = sing.line_source(text) if len(ns) == n and n else None
        if src is None:
            continue
        x, cuts = src
        t0 = ns[0][0]
        rel = [Note(t - t0, d, m, [(pt - t0, pm) for pt, pm in note_path(nn)]) for nn, (t, d, m) in zip(ns, ns)]
        y = sing.sing_line_world(x, cuts, rel)  # WORLD 보코더 (긴 음도 매끄럽게) → Praat → 직접 만든 PSOLA
        if y is None:
            y = sing.sing_line_praat(x, cuts, rel)
        if y is None:
            y = sing.sing_line(x, cuts, rel)
        if y is None:
            continue
        y = np.interp(np.arange(int(len(y) * SR / sing.SR)) * sing.SR / SR, np.arange(len(y)), y).astype(np.float32)
        out.append((t0, y))
        clips[k - n: k] = [None] * n  # 이 줄은 다 불렀다
    for x, (t, d, m) in zip(clips, notes):
        if x is None:
            continue
        hz = 440 * 2 ** ((m - 69) / 12)
        y = sing.psola(x, hz, max(0.08, d * 0.96), vibrato=d > 0.45)
        y = np.interp(np.arange(int(len(y) * SR / sing.SR)) * sing.SR / SR, np.arange(len(y)), y).astype(np.float32)
        out.append((t, y))
    return out


class Note(tuple):
    """(시작초, 길이초, midi) + path = [(시각, midi)...]: 음절 하나가 원곡 음 여러 개를 이어 부를 때 (멜리스마)."""

    def __new__(cls, t, d, m, path=None):
        o = tuple.__new__(cls, (t, d, m))
        o.path = list(path) if path else [(t, m)]
        return o


def note_path(n):
    return getattr(n, "path", None) or [(n[0], n[2])]


def fit_notes(notes, n):
    """음 개수를 음절 수 n 에 맞춘다. 모자라면 긴 음을 나누고, 남으면 붙여서 가장 짧게 되는 이웃 두 음을 한 음절로 합친다.
    합친 음은 원곡 음들을 그대로 이어 부른다 (path) — 첫 음 높이만 남기면 멜로디가 바뀌고 한 음절이 너무 길어진다."""
    notes = [Note(*x[:3], note_path(x)) for x in notes]
    while len(notes) < n and notes:
        j = max(range(len(notes)), key=lambda k: notes[k][1])
        t, d, m = notes[j]
        path = note_path(notes[j])
        a = [p for p in path if p[0] < t + d / 2] or [(t, m)]
        b = [p for p in path if p[0] >= t + d / 2]
        b = b if b and b[0][0] <= t + d / 2 + 1e-6 else [(t + d / 2, a[-1][1])] + b
        notes[j: j + 1] = [Note(t, d / 2, a[0][1], a), Note(t + d / 2, d / 2, b[0][1], b)]
    while len(notes) > n > 0:
        j = min(range(1, len(notes)), key=lambda k: notes[k][0] + notes[k][1] - notes[k - 1][0])
        t, d, m = notes[j - 1]
        notes[j - 1: j + 1] = [Note(t, notes[j][0] + notes[j][1] - t, m, note_path(notes[j - 1]) + note_path(notes[j]))]
    return notes


def chosen_notes(s, spec, lines_new, choice, slots, seed_name):
    """새로 고른 멜로디를 원래 줄 시간(slots)에 맞춰 늘이고 원곡 음역으로 옮긴다."""
    _, scale = melody.scale_of(spec)
    shape = melody.SHAPES[int(choice.get("shape") or 0) % len(melody.SHAPES)][3]
    notes, _ = melody.compose(shape, lines_new, scale, int(choice.get("key") or 60), int(choice.get("seed") or 0), int(choice.get("rhythm") or 0))
    shift = round(s.center - float(np.mean([m for *_, m in notes])))
    out = []
    for li, (a, b) in enumerate(slots):
        mine = [(p, l, m) for k, p, l, m in notes if k == li]
        if not mine:
            continue
        p0, p1 = mine[0][0], mine[-1][0] + mine[-1][1]
        k = (b - a) / max(p1 - p0, 1)
        out.append([(a + (p - p0) * k, l * k, m + shift) for p, l, m in mine])
    return out


def score_notes(line, a, b):
    """악보 파일에서 온 한 줄 [[시작, 길이, midi, [[시각, midi]...]]...] (줄 길이에 대한 비율) → 이 자리(a~b초)의 Note."""
    k = b - a
    return [Note(a + t * k, d * k, m, [(a + pt * k, pm) for pt, pm in path] or None) for t, d, m, path in line]


def plan(draft):
    """곡 전체의 부르는 줄 목록 (곡 순서대로) — [(묶음 번호, 그 묶음 안 줄 번호, 원래 줄)]."""
    out = []
    for gi in draft["order"]:
        for k, line in enumerate(sung(draft["groups"][gi]["orig"])):
            out.append((gi, k, line))
    return out


def natural_voice(s, parts, mode, pending):
    """바꾼 줄을 원곡 가수 목소리로 (studio/svc.py, Seed-VC). mode: "use" = 바꿔 둔 것이 있으면 쓰고 없으면 뒤에서 바꾼다,
    "wait" = 다 바꿀 때까지 기다린다 (편집본), None = 합성 목소리 그대로."""
    from . import svc
    if not mode or not parts or not svc.available():
        return parts
    got = [svc.done(s, y) for _, y in parts]
    if mode == "wait" and any(g is None for g in got):
        svc.convert(s, [y for (_, y), g in zip(parts, got) if g is None], wait=True)
        got = [svc.done(s, y) for _, y in parts]
    pending += [y for (_, y), g in zip(parts, got) if g is None]
    return [(t, g if g is not None else y) for (t, y), g in zip(parts, got)]


def render(key, path, draft, apply, span=None, tracks=None, natural=None):
    """원곡에 고친 문단(apply = 묶음 번호들)을 바꿔 넣은 스테레오. span = (시작초, 끝초) 만 잘라서.
    tracks = {} 를 주면 뺀 원래 목소리("removed")와 새로 부른 소리("added")도 담아 준다 (편곡 트랙 나누기)."""
    rows = plan(draft)
    if not rows:
        raise Unavailable("원곡 가사가 없어 원곡 위에 바꿔 부를 수 없어요")
    s = song(key, path, [r[2] for r in rows])
    out = s.mix.copy()
    n = len(out)
    duck = np.ones(n, np.float32)  # 바꿔 부른 줄 아래에서만 반주를 살짝 줄인다 (새 가사가 잘 들리게)
    if tracks is not None:
        tracks["song"] = s
        tracks["removed"] = np.zeros_like(out)
        tracks["added"] = np.zeros_like(out)
    pending = []  # 아직 원곡 가수 목소리로 바꾸지 못한 줄 (뒤에서 바꾼다)
    places = {}  # 묶음 → 나올 때마다의 [줄 행 번호...]
    for r, (gi, k, _) in enumerate(rows):
        if k == 0:
            places.setdefault(gi, []).append([])
        places[gi][-1].append(r)
    for gi in apply:
        g = draft["groups"][gi]
        old, new = sung(g["orig"]), sung(g["lyrics"])
        choice = g.get("melody")
        if new == old and not choice:
            continue
        for occ in places.get(gi, []):
            slots = [s.times[r] for r in occ]
            jobs = []  # (원래 줄 구간, 부를 줄들, 음표들)
            if choice and choice.get("lines"):  # 고친 악보 파일에서 온 멜로디: 고친 줄은 그 음표로, 나머지 줄은 원래 음으로
                for i in range(min(len(slots), len(new))):
                    ln = choice["lines"][i] if i < len(choice["lines"]) else None
                    if ln:
                        jobs.append((slots[i], [new[i]], fit_notes(score_notes(ln, *slots[i]), melody.syllables(new[i]))))
                    elif i < len(old) and new[i] != old[i]:
                        jobs.append((slots[i], [new[i]], fit_notes(s.tune(occ[i], melody.syllables(old[i])), melody.syllables(new[i]))))
            elif choice:  # 새로 고른 멜로디: 줄마다 그 줄 시간에 맞춰 늘인다
                for i, ns in enumerate(chosen_notes(s, draft["spec"], new[: len(slots)], choice, slots[: len(new)], g["name"])):
                    jobs.append((slots[i], [new[i]], ns))
            elif len(new) == len(old):  # 줄 수가 같으면 바뀐 줄만, 원래 음을 그대로 따라
                for i in range(len(old)):
                    if new[i] != old[i]:
                        jobs.append((slots[i], [new[i]], fit_notes(s.tune(occ[i], melody.syllables(old[i])), melody.syllables(new[i]))))
            else:  # 줄 수가 다르면 문단 전체를 원래 음들에 고루 얹는다
                allnotes = [x for i, r in enumerate(occ) for x in s.tune(r, melody.syllables(old[i]))]
                jobs.append(((slots[0][0], slots[-1][1]), new, fit_notes(allnotes, sum(melody.syllables(l) for l in new))))
            for (sa, sb), texts, ns in jobs:
                if ns and tracks is not None:  # 악보(MIDI)용: 이 자리에서 무엇을 어떤 음으로 불렀나
                    tracks.setdefault("sung", []).append(((sa, sb), texts, ns))
                if ns:  # 원래 목소리는 앞 줄 끝 ~ 다음 줄 시작까지 넓게 뺀다 (줄 시각이 조금 틀려도 옛 가사가 겹치지 않게)
                    k = next((r for r in occ if abs(s.times[r][0] - sa) < 1e-6), None)
                    k = k if k is not None else occ[0]
                    k2 = next((r for r in occ if abs(s.times[r][1] - sb) < 1e-6), occ[-1])
                    wa = s.times[k - 1][1] if k > 0 else max(0.0, sa - 1.0)
                    wb = s.times[k2 + 1][0] if k2 + 1 < len(s.times) else min(s.dur, sb + 1.0)
                    voiced = natural_voice(s, voice(texts, ns), natural, pending)
                    put(s, out, max(wa, sa - 0.8), min(wb, sb + 0.8), voiced, (sa, sb), tracks, duck)
    if pending:
        from . import svc
        svc.convert(s, pending)
    if tracks is not None:
        tracks["natural"] = not pending
    if (duck < 1).any():
        V = s.vocal if s.vocal.ndim == 2 else s.vocal[:, None]
        out -= (s.mix - V) * (1 - duck)[:, None]
    if tracks is not None:
        tracks["duck"] = duck
    # 전체 크기는 건드리지 않는다 (고치지 않은 곳은 원곡과 똑같게)
    if span:
        a, b = max(0, int(span[0] * SR)), min(n, int(span[1] * SR))
        out = out[a:b].copy()
        f = min(int(0.4 * SR), len(out) // 4)
        if f:
            out[:f] *= np.linspace(0, 1, f)[:, None]
            out[-f:] *= np.linspace(1, 0, f)[:, None]
    return out


DUCK_DB = -4


def polish(y):
    """새로 부른 목소리를 반주 위에서 또렷하게: 150Hz 아래 줄이고, 3kHz 근처(자음 · 또렷함)를 올리고, 큰 곳을 눌러 고르게."""
    if len(y) < 2048:
        return y
    X = np.fft.rfft(y)
    f = np.fft.rfftfreq(len(y), 1 / SR)
    g = np.where(f < 150, (f / 150) ** 2, 1) * (1 + 0.8 * np.exp(-(np.log2(np.maximum(f, 1) / 3000) ** 2) / 0.6))
    y = np.fft.irfft(X * g, len(y)).astype(np.float32)
    env = np.sqrt(np.convolve(y ** 2, np.ones(441) / 441, "same"))
    loud = env > 1e-3
    if not loud.any():
        return y
    ref = np.sqrt((y[loud] ** 2).mean())
    gain = np.minimum(1, (env / ref + 1e-9) ** -0.5)
    return (y * np.convolve(gain, np.ones(220) / 220, "same")).astype(np.float32)


CEIL = 0.97


def limit(new, rest, duck, s, p0, p1):
    """새 목소리 + 나머지 소리가 CEIL 을 넘지 않게 새 목소리만 부드럽게 줄인다 (넘으면 소리가 깨진다).
    반주를 줄이기 전 값으로 재서 넉넉하게 잡는다."""
    room = np.maximum(CEIL - np.abs(rest).max(1), 0.02)
    peak = np.abs(new)
    g = np.minimum(1.0, room / np.maximum(peak, 1e-9))
    if g.min() >= 1:
        return new
    w = int(0.005 * SR)  # 5ms 안의 가장 작은 값 → 5ms 로 부드럽게 (앞서 줄이기 시작)
    from numpy.lib.stride_tricks import sliding_window_view
    gp = np.pad(g, (w, w), constant_values=1)
    g = sliding_window_view(gp, 2 * w + 1).min(1)
    g = np.convolve(np.pad(g, (w, w), mode="edge"), np.ones(2 * w + 1) / (2 * w + 1), "valid")
    g = np.minimum(g, 1.0)
    return (new * g).astype(np.float32)


def put(s, out, sa, sb, parts, line=None, tracks=None, duck=None):
    """원곡 [sa, sb] 구간의 목소리를 빼고(반주만 남김) 새로 부른 소리(parts)를 얹는다. 앞뒤는 부드럽게 잇는다.
    line = 원래 줄 시간 (소리 크기를 맞출 때)."""
    if not parts:
        return
    n = len(out)
    a = min(sa, parts[0][0])
    b = max(sb, max(t + len(y) / SR for t, y in parts))
    lvl = s.level(*(line or (sa, sb))) * 1.0 + 0.01  # 원래 목소리만큼 (반주를 살짝 줄이고 목소리를 다듬어 또렷하게 들린다)
    p0, p1 = max(0, int((a - 0.05) * SR)), min(n, int((b + 0.1) * SR))
    w = np.ones(p1 - p0, np.float32)
    f = min(int(0.04 * SR), len(w) // 2)
    if f:
        w[:f] = np.linspace(0, 1, f)
        w[-f:] = np.linspace(1, 0, f)
    v = s.vocal[p0:p1]
    cut = v * w[:, None] if v.ndim == 2 else (v * w)[:, None]
    out[p0:p1] -= cut
    new = np.zeros(p1 - p0, np.float32)
    for t, y in parts:
        q = int(t * SR) - p0
        if 0 <= q < len(new):
            new[q: q + len(y)] += y[: len(new) - q]
    new = polish(new)
    on = np.abs(new) > 1e-4
    rm = np.sqrt((new[on] ** 2).mean()) if on.any() else 0
    if rm:
        new *= lvl / rm
    new = limit(new, out[p0:p1], duck[p0:p1] if duck is not None else None, s, p0, p1)
    out[p0:p1] += new[:, None]
    if duck is not None:  # 새 목소리가 나는 동안(앞뒤 0.1초 더) 반주를 DUCK_DB 만큼
        act = np.convolve((np.abs(new) > 1e-3).astype(np.float32), np.ones(int(0.2 * SR)), "same") > 0
        k = np.convolve(np.where(act, 10 ** (DUCK_DB / 20), 1).astype(np.float32), np.ones(int(0.05 * SR)) / int(0.05 * SR), "same")
        duck[p0:p1] = np.minimum(duck[p0:p1], k)
    if tracks is not None:
        tracks["removed"][p0:p1] += cut
        tracks["added"][p0:p1] += new[:, None]


def span_of(key, path, draft, gi, pad=(1.5, 1.0)):
    """묶음 gi 가 처음 나오는 곳의 (시작초, 끝초) — 문단 미리듣기를 자를 때."""
    rows = plan(draft)
    s = song(key, path, [r[2] for r in rows])
    rs = [r for r, (g, k, _) in enumerate(rows) if g == gi]
    if not rs:
        return None
    first = [rs[0]]
    for r in rs[1:]:
        if r == first[-1] + 1 and rows[r][1] > rows[first[-1]][1]:
            first.append(r)
        else:
            break
    return max(0, s.times[first[0]][0] - pad[0]), min(s.dur, s.times[first[-1]][1] + pad[1])


def stems(key, path, draft, apply, span=None):
    """편곡용 트랙: 원곡을 그대로 두고 (믹스, {"comp": 원곡 반주, "vocal": 원래 목소리(바꾼 줄은 빠짐), "lyric": 바꿔 부른 줄}).
    세 트랙을 더하면 render() 와 같은 소리 — 원곡 템포 · 멜로디 · 반주 그대로."""
    t = {}
    out = render(key, path, draft, apply, tracks=t)
    s = t["song"]
    v = s.vocal if s.vocal.ndim == 2 else np.repeat(s.vocal[:, None], 2, 1)
    tr = {"comp": (s.mix - v) * t["duck"][:, None], "vocal": v - t["removed"], "lyric": t["added"]}
    if span:
        a, b = max(0, int(span[0] * SR)), min(len(out), int(span[1] * SR))
        out, tr = out[a:b], {k: x[a:b] for k, x in tr.items()}
    return out, {k: x.astype(np.float32) for k, x in tr.items()}


def span_groups(key, path, draft, groups, pad=(1.0, 1.0)):
    """묶음들(groups)이 처음 나오는 곳을 모두 덮는 (시작초, 끝초) — 「후렴만 들려줘」처럼 일부만 열 때."""
    spans = [span_of(key, path, draft, gi, pad) for gi in groups]
    spans = [x for x in spans if x]
    return (min(a for a, _ in spans), max(b for _, b in spans)) if spans else None


# ── 파일로 나누기 (가사 · 악보 · 목소리 · 연주) ──
def split(key, path, draft):
    """임시저장한 대로 바꿔 부른 곡을 나눈다 → {"vocal": 목소리 (n, 2), "inst": 연주 (n, 2), "notes": [(시작초, 길이초, midi, 음절)...], "clean": demucs 분리인가}.
    목소리 = 원래 목소리에서 바꾼 줄을 빼고 새로 부른 소리를 넣은 것, 연주 = 원곡 - 원래 목소리 (줄이지 않은 원래 크기).
    임시저장한 문단이 없으면 원곡 그대로 나눈다."""
    from . import sing
    t = {}
    render(key, path, draft, [j for j, g in enumerate(draft["groups"]) if g.get("saved")], tracks=t)
    s = t["song"]
    v = s.vocal if s.vocal.ndim == 2 else np.repeat(s.vocal[:, None], 2, 1)
    vocal = (v - t["removed"] + t["added"]).astype(np.float32)
    inst = (s.mix - v).astype(np.float32)
    sung_ = t.get("sung", [])
    notes = []
    rows = plan(draft)
    for r, (_, _, line) in enumerate(rows):  # 바꾸지 않은 줄: 원곡 음 + 원래 가사
        a, b = s.times[r]
        if any(sa - 0.05 <= (a + b) / 2 <= sb + 0.05 for (sa, sb), _, _ in sung_):
            continue
        us = sing.units(line)
        notes += list(zip(fit_notes(s.tune(r, len(us)), len(us)), us))
    for _, texts, ns in sung_:  # 바꾼 줄: 새로 부른 음 + 새 가사
        flat = ns if ns and not isinstance(ns[0], list) else [x for q in ns for x in q]
        us = [u for l in texts for u in sing.units(l)]
        notes += list(zip(flat, us))
    out = []
    for n, u in sorted(notes, key=lambda x: x[0][0]):  # 한 음절이 원곡 음 여러 개를 이어 부르면(멜리스마) 둘째 음부터 가사 "+"
        t0, d, m = n[0], n[1], n[2]
        pts = [p for p in note_path(n) if t0 - 1e-6 <= p[0] < t0 + d] or [(t0, m)]
        for k, (pt, pm) in enumerate(pts):
            end = pts[k + 1][0] if k + 1 < len(pts) else t0 + d
            if end - pt > 0.02:
                out.append((pt, end - pt, float(pm), u if k == 0 else "+"))
    return {"vocal": vocal, "inst": inst, "notes": out, "clean": bool(s.clean)}


def write_midi(notes, path, title="", bpm=120):
    """음표 [(시작초, 길이초, midi, 가사)...] → 표준 MIDI (가사 포함). OpenUtau · MuseScore 에서 열린다.
    박자를 따로 잡지 않고 120bpm 으로 시각 그대로 적는다 (원곡 박자와 마디선은 맞지 않을 수 있다)."""
    import struct
    ppq = 480
    tick = lambda sec: int(round(sec * bpm / 60 * ppq))

    def vlq(n):
        b = [n & 0x7F]
        n >>= 7
        while n:
            b.insert(0, (n & 0x7F) | 0x80)
            n >>= 7
        return bytes(b)

    def meta(kind, data):
        return b"\xff" + bytes([kind]) + vlq(len(data)) + data

    ev = [(0, 0, meta(0x03, (title or "노래").encode("utf-8"))),
          (0, 0, meta(0x51, struct.pack(">I", int(60_000_000 / bpm))[1:])),
          (0, 0, meta(0x58, bytes([4, 2, 24, 8])))]
    notes = sorted(notes, key=lambda x: x[0])
    for i, (t0, d, m, lyric) in enumerate(notes):
        a = tick(t0)
        b = max(a + 1, tick(t0 + d))
        if i + 1 < len(notes):  # 한 줄 멜로디: 다음 음과 겹치지 않게
            b = max(a + 1, min(b, tick(notes[i + 1][0])))
        p = int(min(127, max(0, round(m))))
        ev.append((a, 1, meta(0x05, str(lyric).encode("utf-8"))))
        ev.append((a, 2, bytes([0x90, p, 96])))
        ev.append((b, 0, bytes([0x80, p, 0])))  # 같은 시각이면 끄기를 먼저
    ev.sort(key=lambda e: (e[0], e[1]))
    body, now = b"", 0
    for at, _, data in ev:
        body += vlq(at - now) + data
        now = at
    body += vlq(0) + b"\xff\x2f\x00"
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(b"MThd" + struct.pack(">IHHH", 6, 0, 1, ppq) + b"MTrk" + struct.pack(">I", len(body)) + body)
