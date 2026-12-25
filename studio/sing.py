"""임시저장 미리듣기에서 고친 가사를 멜로디로 불러 주기.

1. 줄을 통째로 읽힌다 (Gemini TTS 「Kore」, 안 되면 Windows 한국어 음성 Microsoft Heami) → 소리가 움푹 줄어드는 곳에서
   음절로 나눈다. 음절을 하나씩 따로 읽히면 이어 읽기 · 받침 넘김(겨울이→겨우리)이 없어져 가사가 뭉개진다.
   줄 소리는 data/voice/gemini/lines · data/voice/heami/lines 에 모아 두고 다시 쓴다. MAKEMUSIC_TTS=heami 면 Gemini 를 안 쓴다.
2. 그 소리를 멜로디 음 높이로 바꾸고(TD-PSOLA: 목소리 결은 두고 음정만 바꾼다) 음표 길이에 맞춰 늘인다.
3. 긴 음에는 살짝 비브라토를 넣는다.
기계 목소리처럼 들리지만, 고친 가사가 고른 멜로디에 어떻게 얹히는지 들을 수 있다. 진짜 노래는 편집본을 만들 때 입혀진다.
"""
import json
import re
import subprocess
import tempfile
import threading
import wave
from functools import lru_cache
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent / "data" / "voice" / "heami"
VOICE = "Microsoft Heami Desktop"
SR = 22050
UNIT = re.compile(r"[가-힣]|[A-Za-z]+")
lock = threading.Lock()

PS = r"""
param([string]$list)
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$s.SelectVoice('%s')
$s.Rate = -2
$fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(%d, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
foreach ($row in [IO.File]::ReadAllLines($list, [Text.Encoding]::UTF8)) {
  $t, $f = $row -split "`t"
  $s.SetOutputToWaveFile($f, $fmt)
  $s.Speak($t)
}
$s.SetOutputToNull()
""" % (VOICE, SR)


def units(line):
    """노래할 음절: 한글은 글자마다, 영어는 단어마다 (melody.syllables 와 같은 셈)."""
    return UNIT.findall(line)


def path_of(u):
    return ROOT / ("_".join(f"{ord(c):x}" for c in u) + ".wav")


def available():
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command",
                            "Add-Type -AssemblyName System.Speech; (New-Object System.Speech.Synthesis.SpeechSynthesizer).GetInstalledVoices().VoiceInfo.Name"],
                           capture_output=True, text=True, timeout=30)
        return VOICE in r.stdout
    except (OSError, subprocess.TimeoutExpired):
        return False


def prepare(all_units):
    """아직 없는 음절 소리만 한 번에 만든다."""
    need = sorted({u for u in all_units if not path_of(u).is_file()})
    if not need:
        return
    with lock:
        need = [u for u in need if not path_of(u).is_file()]
        if not need:
            return
        ROOT.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory() as tmp:
            script, lst = Path(tmp) / "say.ps1", Path(tmp) / "list.txt"
            script.write_text(PS, encoding="utf-8-sig")
            lst.write_text("\n".join(f"{u}\t{path_of(u)}" for u in need), encoding="utf-8")
            subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), str(lst)],
                           capture_output=True, timeout=60 + 2 * len(need))


@lru_cache(maxsize=4000)
def clip(u):
    """음절 소리 (앞뒤 조용한 부분은 잘라 낸다)."""
    p = path_of(u)
    if not p.is_file():
        return None
    with wave.open(str(p)) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    if not len(x):
        return None
    env = np.convolve(np.abs(x), np.ones(220) / 220, "same")
    on = np.where(env > env.max() * 0.06)[0]
    if not len(on):
        return None
    x = x[max(0, on[0] - 110): on[-1] + 220]
    return x / (np.abs(x).max() + 1e-9)


def pitch_track(x):
    """10ms 마다 (주기[샘플], 유성음인지). 자기상관으로 80~600Hz 를 찾는다."""
    hop, win = SR // 100, int(SR * 0.04)
    lo, hi = SR // 600, SR // 80
    out = []
    for c in range(0, len(x), hop):
        f = x[max(0, c - win // 2): c + win // 2]
        if len(f) < hi * 2 or np.sqrt((f ** 2).mean()) < 0.03:
            out.append((0, False))
            continue
        f = f - f.mean()
        ac = np.correlate(f, f, "full")[len(f) - 1:]
        ac /= ac[0] + 1e-9
        k = lo + int(np.argmax(ac[lo:hi]))
        out.append((k, ac[k] > 0.45))
    return out, hop


def marks(x):
    """분석 지점: 유성음은 한 주기마다(파형 꼭짓점), 무성음은 5ms 마다."""
    track, hop = pitch_track(x)
    ms, t = [], 0
    while t < len(x):
        P, voiced = track[min(len(track) - 1, t // hop)]
        if voiced:
            seg = x[t: t + P]
            t = t + int(np.argmax(seg)) if len(seg) else t
            ms.append((t, P, True))
            t += max(P, 1)
        else:
            ms.append((t, SR // 200, False))
            t += SR // 200
    return ms


def psola(x, hz, dur, vibrato=True):
    """x 를 hz 높이로, dur 초 길이로. 자음(앞 25%)은 덜 늘이고 모음을 늘인다."""
    n = int(dur * SR)
    out = np.zeros(n + SR // 10, np.float32)
    ms = marks(x)
    if not ms or n <= 0:
        return out[:n]
    head = min(int(len(x) * 0.25), n // 2)

    def src_time(t):  # 출력 시각 → 원래 소리 시각
        if t < head:
            return t
        return head + (t - head) * (len(x) - head) / max(n - head, 1)

    pos = np.array([m[0] for m in ms])
    t = 0.0
    while t < n:
        a = src_time(t)
        i = int(np.argmin(np.abs(pos - a)))
        c, P, voiced = ms[i]
        g0, g1 = max(0, c - P), min(len(x), c + P)
        grain = x[g0:g1] * np.hanning(g1 - g0)
        s = int(t) - (c - g0)
        if s >= 0:
            out[s: s + len(grain)] += grain[: len(out) - s]
        if voiced:
            f = hz
            if vibrato and t / SR > 0.25:  # 긴 음은 살짝 떨게
                f *= 2 ** (0.35 / 12 * np.sin(2 * np.pi * 5.5 * t / SR) * min(1, (t / SR - 0.25) * 3))
            t += SR / f
        else:
            t += P
    out = out[:n]
    fade = min(len(out), int(0.03 * SR))
    if fade:
        out[-fade:] *= np.linspace(1, 0, fade)
        out[: int(0.005 * SR)] *= np.linspace(0, 1, int(0.005 * SR))
    return out


def sing(lines, notes, step, sr_out):
    """notes = melody.compose 결과 [(줄, 16칸 위치, 길이, midi)] → [(16칸 위치, 소리)] (sr_out 으로)."""
    words = [units(l)[:15] for l in lines]
    prepare_lines(lines)
    whole = [line_clips(l) if len(units(l)) <= 15 else None for l in lines]  # 줄을 통째로 읽혀 나눈 음절 (이어 읽기가 살아 있다)
    prepare([u for w, c in zip(words, whole) if c is None for u in w])
    out, k = [], {}
    for li, pos, length, m in notes:
        i = k.get(li, 0)
        k[li] = i + 1
        if i >= len(words[li]):
            continue
        x = whole[li][i] if whole[li] else clip(words[li][i])
        if x is None:
            continue
        hz = 440 * 2 ** ((m - 69) / 12)
        v = psola(x, hz, step * length * 0.97)
        v = np.interp(np.arange(int(len(v) * sr_out / SR)) * SR / sr_out, np.arange(len(v)), v).astype(np.float32)
        out.append((pos, v))
    return out


# ── 줄 단위로 읽혀 음절로 나누기 (이어 읽기 · 받침 넘김이 살아 있어 훨씬 잘 알아듣는다) ──
LINES = ROOT / "lines"


GLINES = ROOT.parent / "gemini" / "lines"  # Gemini TTS 로 읽힌 줄 (사람 같은 목소리 — 반주 위에서도 잘 들린다)
GEMINI_TTS = ["gemini-3.8-flash-tts", "gemini-2.5-flash-preview-tts"]
GEMINI_VOICE = "Kore"


def gemini_on():
    """MAKEMUSIC_TTS=heami 이면 Gemini 를 쓰지 않는다 (무료 · 오프라인)."""
    import os
    return os.environ.get("MAKEMUSIC_TTS", "gemini").lower() != "heami"


def line_path(text, engine="heami"):
    import hashlib
    h = hashlib.sha1(text.encode("utf-8")).hexdigest()[:16] + ".wav"
    return (GLINES if engine == "gemini" else LINES) / h


def gemini_say(text, path):
    """Gemini TTS 로 줄 하나를 읽혀 24kHz WAV 로. 실패하면 False (Heami 로 읽는다)."""
    import base64
    import json
    import urllib.error
    import urllib.request
    try:
        from .engines import text_api_key
        key = text_api_key("가사 읽기 음성(TTS)")  # 무료 키로만. 결제 키 · 승인 없으면 Heami 로 읽는다
    except Exception:
        return False
    body = json.dumps({"contents": [{"parts": [{"text": "Read the following Korean text slowly and clearly, in a calm warm female voice. "
                                                         "Pronounce every syllable distinctly. Say only the text:\n\n" + text}]}],
                       "generationConfig": {"responseModalities": ["AUDIO"],
                                            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": GEMINI_VOICE}}}}}).encode()
    for model in GEMINI_TTS:
        req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent", body,
                                     {"Content-Type": "application/json", "x-goog-api-key": key})
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                d = json.load(r)
            pcm = base64.b64decode(d["candidates"][0]["content"]["parts"][0]["inlineData"]["data"])
            n = len(units(text))
            if not pcm or len(pcm) / 48000 > 1.2 + n * 0.9:  # 지시문까지 읽어 버린 것 같으면 버린다
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            with wave.open(str(path), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(24000)
                w.writeframes(pcm)
            globals()["TTS_WARN"] = ""
            return True
        except urllib.error.HTTPError as e:
            if e.code in (401, 402, 403, 429):  # 크레딧 · 키 · 한도 문제 → 다른 모델도 안 된다
                global TTS_WARN
                TTS_WARN = ("Gemini 크레딧이 떨어져 바꾼 가사를 이 컴퓨터 음성(Heami)으로 불러요 — 덜 또렷해요. "
                            "AI Studio(ai.studio/projects)에서 결제를 채우면 다시 Gemini 음성으로 불러요") if e.code == 402 else \
                           f"Gemini 음성을 쓸 수 없어 이 컴퓨터 음성(Heami)으로 불러요 (오류 {e.code})"
                return False
            continue
        except Exception:
            continue
    return False


TTS_WARN = ""  # Gemini 음성을 못 쓸 때 화면에 알릴 말


def prepare_lines(texts):
    """아직 없는 줄 소리만 만든다: Gemini TTS(사람 같은 목소리, 몇 원) → 안 되면 Heami(이 컴퓨터, 무료)."""
    import os
    from concurrent.futures import ThreadPoolExecutor
    todo = sorted({t for t in texts if t and not line_path(t, "gemini").is_file()}) if gemini_on() else []
    if todo:
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda t: gemini_say(t, line_path(t, "gemini")), todo))
    need = sorted({t for t in texts if t and not line_path(t, "gemini").is_file() and not line_path(t).is_file()})
    if not need:
        return
    with lock:
        need = [t for t in need if not line_path(t).is_file()]
        if not need:
            return
        LINES.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory() as tmp:
            script, lst = Path(tmp) / "say.ps1", Path(tmp) / "list.txt"
            script.write_text(PS, encoding="utf-8-sig")
            lst.write_text("\n".join(f"{t}\t{line_path(t)}" for t in need), encoding="utf-8")
            subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), str(lst)],
                           capture_output=True, timeout=60 + 4 * len(need))


def split_syllables(x, n, bounds=False):
    """줄 소리 x 를 음절 n 개로 나눈다: 소리가 움푹 줄어드는 곳(음절 사이)을 경계로, 길이가 너무 들쭉날쭉하지 않게 (동적 계획법)."""
    hop = SR // 100
    T = len(x) // hop
    if n <= 0 or T < n * 3:
        return None
    env = np.sqrt(np.convolve(x[: T * hop].reshape(T, hop).__pow__(2).mean(1), np.ones(3) / 3, "same"))
    env = env / (env.max() + 1e-9)
    on = np.where(env > 0.05)[0]
    a, b = int(on[0]), int(on[-1]) + 1
    if b - a < n * 3:
        return None
    e = env[a:b]
    L = b - a
    mean = L / n
    INF = 1e9
    # cost[k][t] = 음절 k 개를 t 프레임까지 썼을 때 가장 작은 값
    cost = np.full((n + 1, L + 1), INF)
    back = np.zeros((n + 1, L + 1), int)
    cost[0][0] = 0
    lo, hi = max(3, int(mean * 0.35)), int(mean * 2.6) + 1
    for k in range(1, n + 1):
        for t in range(k * lo, L + 1):
            s0, s1 = max(0, t - hi), t - lo
            if s1 < s0:
                continue
            prev = cost[k - 1][s0: s1 + 1]
            d = t - np.arange(s0, s1 + 1)
            c = prev + 0.6 * ((d - mean) / mean) ** 2 + (e[t] * 4 if t < L else 0)
            j = int(np.argmin(c))
            cost[k][t], back[k][t] = c[j], s0 + j
    if cost[n][L] >= INF:
        return None
    cuts, t = [L], L
    for k in range(n, 0, -1):
        t = back[k][t]
        cuts.append(t)
    cuts = cuts[::-1]
    if bounds:
        return [(a + c) * hop for c in cuts]
    pad = hop // 2
    return [x[max(0, (a + cuts[i]) * hop - pad): (a + cuts[i + 1]) * hop + pad] for i in range(n)]


@lru_cache(maxsize=400)
def line_clips(text):
    """줄 → 음절 소리 목록 (units(text) 와 같은 개수). 못 나누면 None."""
    n = len(units(text))
    p = next((q for q in ((line_path(text, "gemini"),) if gemini_on() else ()) + (line_path(text),) if q.is_file()), None)
    if not p or not n:
        return None
    with wave.open(str(p)) as w:
        sr = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    if not len(x):
        return None
    if sr != SR:
        x = np.interp(np.arange(int(len(x) * SR / sr)) * sr / SR, np.arange(len(x)), x).astype(np.float32)
    x = clean_line(x / (np.abs(x).max() + 1e-9))
    cuts = cuts_for(text, x)
    if not cuts:
        return None
    pad = SR // 200
    parts = [x[max(0, a - pad): b + pad] for a, b in zip(cuts[:-1], cuts[1:])]
    return [y / (np.abs(y).max() + 1e-9) for y in parts]


def line_source(text):
    """줄 소리 (SR, 최대 1) 와 음절 경계 [b0..bn] (샘플). 못 나누면 None."""
    n = len(units(text))
    p = next((q for q in ((line_path(text, "gemini"),) if gemini_on() else ()) + (line_path(text),) if q.is_file()), None)
    if not p or not n:
        return None
    with wave.open(str(p)) as w:
        sr = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    if not len(x):
        return None
    if sr != SR:
        x = np.interp(np.arange(int(len(x) * SR / sr)) * sr / SR, np.arange(len(x)), x).astype(np.float32)
    x = clean_line(x / (np.abs(x).max() + 1e-9))
    cuts = cuts_for(text, x)
    return (x, cuts) if cuts else None


def syllable_cuts(x, n):
    """음절 경계 [b0..bn] (샘플)."""
    return split_syllables(x, n, bounds=True)


def sing_line(x, cuts, notes):
    """줄 소리 x 를 끊지 않고 한 번에 노래로 (연속 TD-PSOLA).
    notes = [(시작초, 길이초, midi)] — 줄 시작 기준, 음절마다 하나. 음절 i 의 시작이 음표 i 의 시작에 오고,
    자음(음절 앞부분)은 그대로 두고 모음만 늘인다. 음높이는 음표를 따라 부드럽게 옮겨 간다."""
    n = len(notes)
    ms = marks(x)
    if not ms or n == 0:
        return None
    pos = np.array([m[0] for m in ms])
    hop = SR // 100
    env = np.sqrt(np.convolve(x ** 2, np.ones(hop) / hop, "same"))
    env /= env.max() + 1e-9
    ends = []  # 음절 끝의 쉬는 소리(단어 사이 숨)는 빼고 늘인다
    for i in range(n):
        s0, s1 = cuts[i], cuts[i + 1]
        loud = np.where(env[s0:s1] > 0.06)[0]
        ends.append(s0 + int(loud[-1]) + hop if len(loud) else s1)
    # 출력 시간표: 음절 i → [T0, T1). 다음 음과 0.25초 안이면 이어 부른다 (레가토)
    segs = []
    for i, (t, d, m) in enumerate(notes):
        end = t + d
        if i + 1 < n and notes[i + 1][0] - end < 0.25:
            end = notes[i + 1][0]
        segs.append((int(t * SR), int(end * SR), cuts[i], max(cuts[i] + hop, min(ends[i], cuts[i + 1])), 440 * 2 ** ((m - 69) / 12)))
    total = segs[-1][1] + SR // 10
    out = np.zeros(total + SR // 5, np.float32)
    cons = int(0.07 * SR)  # 음절 앞 70ms(자음 · 첫소리)는 늘이지 않는다

    def where(t):
        """출력 시각 → (원래 소리 시각, 목표 Hz). 쉼표면 None."""
        for k, (T0, T1, s0, s1, hz) in enumerate(segs):
            if T0 <= t < T1:
                L, S = T1 - T0, s1 - s0
                c = min(cons, S // 2, L // 2)
                u = t - T0
                src = s0 + u if u < c else s0 + c + (u - c) * (S - c) / max(L - c, 1)
                prev = segs[k - 1][4] if k else hz
                g = min(1.0, u / (0.06 * SR))  # 60ms 동안 앞 음에서 미끄러져 온다
                f = prev * (hz / prev) ** g
                if u > 0.3 * SR:  # 긴 음은 살짝 떤다
                    f *= 2 ** (0.3 / 12 * np.sin(2 * np.pi * 5.5 * u / SR) * min(1, (u / SR - 0.3) * 3))
                return min(src, s1 - 1), f
        return None

    t = float(segs[0][0])
    while t < segs[-1][1]:
        w = where(int(t))
        if w is None:  # 쉼표: 다음 음절 시작으로 건너뛴다
            nxt = [T0 for T0, *_ in segs if T0 > t]
            if not nxt:
                break
            t = float(nxt[0])
            continue
        a, f = w
        i = int(np.argmin(np.abs(pos - a)))
        c, P, voiced = ms[i]
        g0, g1 = max(0, c - P), min(len(x), c + P)
        if g1 <= g0:
            t += SR / f
            continue
        grain = x[g0:g1] * np.hanning(g1 - g0)
        s = int(t) - (c - g0)
        if s >= 0:
            out[s: s + len(grain)] += grain[: max(0, len(out) - s)]
        t += SR / f if voiced else P
    # 음절이 끝나는 곳(쉼표 앞)은 살짝 줄여 끝낸다
    for k, (T0, T1, *_rest) in enumerate(segs):
        if k + 1 == n or segs[k + 1][0] > T1:
            f = min(int(0.04 * SR), T1 - T0)
            out[T1 - f: T1] *= np.linspace(1, 0, f)
            out[T1: segs[k + 1][0] if k + 1 < n else len(out)] = 0
    return out[: segs[-1][1]]


def sing_line_praat(x, cuts, notes):
    """sing_line 과 같은 일을 Praat(parselmouth) 로: 성대 떨림 지점을 정확히 찾아 음높이 · 길이를 바꾼다 (덜 거칠다).
    parselmouth 가 없으면 None (sing_line 을 쓴다)."""
    try:
        import parselmouth
        from parselmouth.praat import call
    except ImportError:
        return None
    n = len(notes)
    if n == 0 or len(cuts) != n + 1:
        return None
    hop = SR // 100
    env = np.sqrt(np.convolve(x ** 2, np.ones(hop) / hop, "same"))
    env /= env.max() + 1e-9
    dur = len(x) / SR
    snd = parselmouth.Sound(x.astype(np.float64), SR)
    manip = call(snd, "To Manipulation", 0.01, 75, 600)
    pt = call("Create PitchTier", "p", 0, dur)
    dt = call("Create DurationTier", "d", 0, dur)
    eps = 0.0005
    tiny = 0.001

    def piece(a, b, target):
        """원래 소리 [a, b] 초를 target 초로."""
        if b - a < 2 * eps * 4:
            return
        f = max(target, 0.0) / (b - a)
        f = max(f, tiny)
        call(dt, "Add point", a + eps, f)
        call(dt, "Add point", b - eps, f)

    piece(0, cuts[0] / SR, 0)  # 앞의 조용한 부분은 없앤다
    gates = []  # (끝초, 다음 시작초): 쉼표에서 소리를 끈다
    t_out = 0.0
    for i, (t, d, m) in enumerate(notes):
        s0, s1 = cuts[i] / SR, cuts[i + 1] / SR
        loud = np.where(env[cuts[i]: cuts[i + 1]] > 0.06)[0]
        e = s0 + (loud[-1] + hop) / SR if len(loud) else s1
        e = min(max(e, s0 + 0.03), s1)
        window = (notes[i + 1][0] - t) if i + 1 < n else d
        window = max(window, 0.06)
        c = min(0.07, (e - s0) / 2, window / 2)  # 자음 · 첫소리는 그대로
        piece(s0, s0 + c, c)
        piece(s0 + c, e, window - c)
        piece(e, s1, 0)
        path = getattr(notes[i], "path", None) or [(t, m)]
        L = window - c  # 늘이는 부분: 출력 [t+c, t+window) ↔ 원래 [s0+c, e)

        def src(tt):
            u = tt - t
            if u <= c:
                return s0 + max(u, 0)
            return s0 + c + (u - c) * (e - s0 - c) / max(L, 1e-6)

        for k, (pt_, pm) in enumerate(path):  # 원곡 음마다: 40ms 동안 미끄러져 와서 다음 음 직전까지 머문다
            hz = 440 * 2 ** ((pm - 69) / 12)
            nxt = path[k + 1][0] if k + 1 < len(path) else t + window
            a_ = src(max(pt_, t) + (0.04 if k else min(0.04, (e - s0) / 3)))
            b_ = src(max(nxt - 0.02, pt_ + 0.05))
            call(pt, "Add point", min(a_, e - 0.002), hz)
            call(pt, "Add point", min(max(b_, a_ + 0.001), e - 0.001), hz)
        if i + 1 < n and window - d >= 0.25:
            gates.append((t + d, notes[i + 1][0]))
        t_out += window
    piece(cuts[-1] / SR, dur, 0)
    call([manip, pt], "Replace pitch tier")
    call([manip, dt], "Replace duration tier")
    y = call(manip, "Get resynthesis (overlap-add)").values[0].astype(np.float32)
    total = int(notes[-1][0] * SR + notes[-1][1] * SR)
    if len(y) < total:
        y = np.pad(y, (0, total - len(y)))
    y = y[:total]
    f = int(0.04 * SR)
    for a, b in gates:  # 쉼표: 끝을 살짝 줄여 끄고 다음 음까지 조용히
        A, B = int(a * SR), int(b * SR)
        if A - f > 0:
            y[A - f: A] *= np.linspace(1, 0, f)
        y[A: B] = 0
    end = len(y)
    y[end - min(f, end):] *= np.linspace(1, 0, min(f, end))
    return y


# ── 음절 위치 정확히 찾기 (torchaudio MMS 강제 정렬) ──
# 소리 세기만 보고 자르면 모음이 없는 칸 · 두 음절이 든 칸이 생겨 음절이 엉뚱한 음표로 밀린다 (가사가 뭉개지는 주원인).
# 한글을 소리 나는 대로 로마자로 바꿔 MMS 정렬 모델에 주면 글자마다 시작 · 끝을 알려 준다.
CHO = ["g", "kk", "n", "d", "tt", "r", "m", "b", "pp", "s", "ss", "", "j", "jj", "ch", "k", "t", "p", "h"]
JUNG = ["a", "ae", "ya", "yae", "eo", "e", "yeo", "ye", "o", "wa", "wae", "oe", "yo", "u", "wo", "we", "wi", "yu", "eu", "ui", "i"]
JONG = ["", "k", "k", "k", "n", "n", "n", "t", "l", "k", "m", "l", "l", "l", "p", "l", "m", "p", "p", "t", "t", "ng", "t", "t", "k", "t", "p", "t"]


def roman(u):
    """음절 하나 → 로마자 (MMS 사전에 있는 글자만)."""
    if len(u) == 1 and "가" <= u <= "힣":
        k = ord(u) - 0xAC00
        return CHO[k // 588] + JUNG[(k % 588) // 28] + JONG[k % 28]
    return "".join(c for c in u.lower() if "a" <= c <= "z") or "a"


_mms = None
_mms_lock = threading.Lock()


def _aligner():
    global _mms
    with _mms_lock:
        if _mms is None:
            from torchaudio.pipelines import MMS_FA
            _mms = (MMS_FA, MMS_FA.get_model(with_star=False).eval(), MMS_FA.get_tokenizer(), MMS_FA.get_aligner())
        return _mms


def align_syllables(x, text):
    """줄 소리 x(SR) 에서 음절마다 시작 → 경계 [b0..bn] (샘플). b0 = 첫 음절 시작, bn = 끝 음절 끝. 못 하면 None."""
    us = units(text)
    if not us:
        return None
    try:
        import torch
        import torchaudio
        bundle, model, tok, align = _aligner()
        pad = 0.3  # 앞뒤에 조용한 틈을 붙여 정렬한다 — 소리가 바로 시작하면 첫 음절을 늦게(자음 뒤 막힘 속에) 잡는다
        xp = np.concatenate([np.zeros(int(pad * SR), np.float32), x.astype(np.float32), np.zeros(int(pad * SR), np.float32)])
        w = torch.from_numpy(np.ascontiguousarray(xp))[None]
        w = torchaudio.functional.resample(w, SR, bundle.sample_rate)
        with torch.inference_mode():
            em, _ = model(w)
        words = [roman(u) for u in us]
        spans = align(em[0], tok(words))
        ratio = w.shape[1] / em.shape[1] / bundle.sample_rate  # 한 칸 = 몇 초
        starts = [max(0.0, sp[0].start * ratio - pad) for sp in spans]
        sends = [max(0.0, sp[-1].end * ratio - pad) for sp in spans]  # 음절마다 정렬이 찾은 끝
        end = spans[-1][-1].end * ratio - pad + 0.06
    except Exception as e:  # 모델이 없거나 정렬 실패 → 예전 방식
        print("[sing] 음절 정렬 실패:", e, flush=True)
        return None
    cuts = [max(0, int(s * SR) - int(0.015 * SR)) for s in starts] + [min(len(x), int(end * SR))]
    hop = SR // 100
    env = np.sqrt(np.convolve(x ** 2, np.ones(hop) / hop, "same"))
    env /= env.max() + 1e-9
    loud = env > 0.05
    for i in range(len(cuts) - 1):  # 음절 바로 앞의 쉼(단어 사이)은 앞 음절 꼬리로 보낸다 → 쉼이 자음처럼 늘어나지 않게
        a0 = cuts[i]
        limit = max(a0, int((sends[i] + 0.03) * SR))  # 정렬이 찾은 이 음절 끝을 넘어 옮기지 않는다 (넘기면 음절이 밀린다)
        q = ~loud[a0: limit]
        k0 = int(np.argmax(q)) if q.any() else -1
        if k0 < 0 or k0 > 0.35 * SR:  # 쉼은 칸 앞쪽에 (앞 음절 꼬리 다음)
            continue
        if k0 > 0.1 * SR and env[a0: a0 + k0].max() > env[a0] * 1.3 + 0.02:  # 쉼 앞에 새 소리가 솟으면 이 음절 소리다 — 건드리지 않는다
            continue
        k1 = k0
        while k1 < len(q) and q[k1]:
            k1 += 1
        if k1 - k0 >= 0.06 * SR and (k1 < len(q) or k0 <= 0.1 * SR):
            cuts[i] = a0 + min(k1, len(q)) - int(0.01 * SR) - (int(0.03 * SR) if k1 >= len(q) else 0)
    on = np.where(loud)[0]
    if len(on):  # 끝 음절은 소리가 끝나는 곳까지 (잘리지 않게)
        cuts[-1] = max(cuts[-1], min(len(x), int(on[-1]) + int(0.03 * SR)))
        # 첫 음절은 줄 소리가 시작하는 곳부터 (앞 소리는 clean_line 이 남긴 말소리다 — 버리면 첫 음절이 빠진다)
        cuts[0] = min(cuts[0], max(0, int(on[0]) - int(0.01 * SR)))
    for i in range(1, len(cuts)):  # 순서 · 최소 길이 지키기
        cuts[i] = max(cuts[i], cuts[i - 1] + SR // 50)
    cuts[-1] = min(cuts[-1], len(x))
    return cuts if cuts[-1] > cuts[-2] else None


def cuts_for(text, x):
    """줄의 음절 경계 (캐시, v2). 정렬 → 안 되면 세기로 짐작."""
    p = line_path(text, "gemini" if gemini_on() and line_path(text, "gemini").is_file() else "heami").with_suffix(".cuts7.json")
    if p.is_file():
        try:
            c = json.loads(p.read_text(encoding="utf-8"))
            if c.get("n") == len(x) and len(c["cuts"]) == len(units(text)) + 1:
                return c["cuts"]
        except (ValueError, KeyError):
            pass
    cuts = align_syllables(x, text) or split_syllables(x, len(units(text)), bounds=True)
    if cuts:
        p.write_text(json.dumps({"n": len(x), "cuts": [int(c) for c in cuts]}), encoding="utf-8")
    return cuts


def clean_line(x):
    """TTS 줄 소리 앞뒤의 말이 아닌 소리(쉼 뒤에 붙은 '치익' 잡음 등)를 잘라 내고, 목소리 부분 크기로 맞춘다.
    Gemini TTS 가 끝에 잡음을 붙이는 일이 있다 — 그대로 두면 끝 음절이 잡음을 길게 늘여 깨진 소리가 난다."""
    hop = SR // 100
    try:
        import parselmouth
        p = parselmouth.Sound(x.astype(np.float64), SR).to_pitch(0.01, 75, 600)
        f0 = np.array([p.get_value_at_time(i / 100) for i in range(len(x) // hop)])
        voiced = np.nan_to_num(f0) > 0
    except Exception:
        track, _ = pitch_track(x)
        voiced = np.array([v for _, v in track])[: len(x) // hop]
    if not voiced.any():
        return x
    env = np.sqrt(np.convolve(x ** 2, np.ones(hop) / hop, "same"))[::hop][: len(voiced)]
    quiet = env < max(env[voiced].max() * 0.03, 1e-4)
    v0, v1 = int(np.argmax(voiced)), len(voiced) - 1 - int(np.argmax(voiced[::-1]))
    a = v0  # 앞: 첫 목소리에서 거슬러 올라가 조용한 곳까지 (자음은 남기고, 쉼 너머 잡음은 버린다) — 최대 0.25초
    while a > 0 and not quiet[a - 1] and v0 - a < 25:
        a -= 1
    b = v1  # 뒤: 마지막 목소리 뒤로 조용해질 때까지 — 최대 0.2초 (받침 · 숨)
    while b + 1 < len(voiced) and not quiet[b + 1] and b - v1 < 20:
        b += 1
    y = x[max(0, a * hop - hop): min(len(x), (b + 1) * hop + hop)].copy()
    f = min(len(y) // 4, int(0.01 * SR))
    if f:
        y[:f] *= np.linspace(0, 1, f)
        y[-f:] *= np.linspace(1, 0, f)
    peak = np.abs(x[v0 * hop: (v1 + 1) * hop]).max()
    return (y / (peak + 1e-9)).astype(np.float32)


def sing_line_world(x, cuts, notes):
    """줄 소리를 WORLD 보코더로 노래로: 목소리를 음높이 · 음색(스펙트럼) · 숨소리로 나눠, 음색은 시간을 늘여 부드럽게 잇고
    음높이는 음표대로 새로 그린다. PSOLA 처럼 같은 떨림 조각을 되풀이하지 않아 긴 음에서 '드르르' 깨지는 소리가 없다.
    pyworld 가 없으면 None."""
    try:
        import pyworld as pw
    except ImportError:
        return None
    n = len(notes)
    if n == 0 or len(cuts) != n + 1:
        return None
    fp = 5.0  # 프레임 간격 ms
    xd = x.astype(np.float64)
    f0, t = pw.harvest(xd, SR, f0_floor=70, f0_ceil=700, frame_period=fp)
    sp = pw.cheaptrick(xd, f0, t, SR)
    ap = pw.d4c(xd, f0, t, SR)
    F = len(f0)
    hop = SR // 100
    env = np.sqrt(np.convolve(x ** 2, np.ones(hop) / hop, "same"))
    env /= env.max() + 1e-9
    total = notes[-1][0] + notes[-1][1]
    T = int(total * 1000 / fp) + 1
    src = np.full(T, -1.0)  # 출력 프레임 → 원래 소리 시각(초), -1 = 조용
    tgt = np.zeros(T)  # 목표 음높이 Hz

    def loud_v(k):  # 이 프레임이 모음(음높이 있고 소리 큼)인가
        return f0[k] > 0 and env[min(int(k * fp / 1000 * SR), len(env) - 1)] > 0.08
    cuts = list(cuts)
    for i in range(1, n):  # 모음이 앞 음절 칸에 붙어 잡힌 음절 (예: 하얀|입 → '얀' 칸 끝에 '이', '입' 칸은 ㅂ 막힘뿐) — 경계를 그 모음 앞으로
        a, b = int(cuts[i] / SR * 1000 / fp), min(F, int(cuts[i + 1] / SR * 1000 / fp))
        if sum(loud_v(k) for k in range(a, b)) * fp / 1000 >= 0.04:
            continue
        k_min = int(cuts[i - 1] / SR * 1000 / fp) + 8
        k = min(a, F) - 1
        while k >= max(k_min, a - 17) and not loud_v(k):  # 조용한 틈 (최대 0.08초) 을 건너
            k -= 1
        top = k
        while k >= max(k_min, top - 24) and loud_v(k):  # 모음 (최대 0.12초)
            k -= 1
        if top - k >= 6:
            cuts[i] = int((k + 1) * fp / 1000 * SR)
    for i, nt in enumerate(notes):
        t0, d, m = nt[0], nt[1], nt[2]
        s0, s1 = cuts[i] / SR, cuts[i + 1] / SR
        loud = np.where(env[cuts[i]: cuts[i + 1]] > 0.06)[0]
        e = s0 + (loud[-1] + hop) / SR if len(loud) else s1
        e = min(max(e, s0 + 0.03), s1)
        win = (notes[i + 1][0] - t0) if i + 1 < n else d
        win = max(win, 0.06)
        sing_len = win if (i + 1 == n or win - d < 0.15) else d  # 다음 음까지 0.15초 넘게 비면 쉼표
        # 모음 = 이 음절 안에서 음높이가 있고 소리가 큰 곳. 이곳만 늘인다.
        # (받침 ㄱ ㄷ ㅂ 의 막힘은 조용해서, 가운데를 늘이면 조용한 곳이 길게 늘어 음이 통째로 빠진다)
        fr = np.arange(int(s0 * 1000 / fp), min(F, int(e * 1000 / fp)))
        ev = env[np.minimum((fr * fp / 1000 * SR).astype(int), len(env) - 1)] if len(fr) else np.zeros(0)
        vow = fr[(f0[fr] > 0) & (ev > max(0.08, ev.max() * 0.3))] if len(fr) else fr
        if len(vow):
            v0, v1 = vow[0] * fp / 1000, min(e, (vow[-1] + 1) * fp / 1000)
        else:
            v0, v1 = s0 + (e - s0) * 0.3, e - (e - s0) * 0.2
        nuc = max(v1 - v0, 1e-3)
        h_src = (v0 - s0) + min(0.04, nuc * 0.3)  # 자음 + 모음 첫머리는 원래 빠르기로
        t_beg = max(s0 + h_src, v1 - min(0.04, nuc * 0.2))  # 모음 끝 + 받침(최대 0.06초)도 원래 빠르기로
        t_end = max(t_beg, min(e, v1 + 0.06))
        z_src = t_end - t_beg
        q = min(1.0, sing_len * 0.8 / max(h_src + z_src, 1e-3))  # 음이 짧으면 자음 · 받침도 줄인다
        h_out, z_out = h_src * q, z_src * q
        mid_src, mid_out = max(t_beg - s0 - h_src, 1e-3), max(sing_len - h_out - z_out, 1e-3)
        path = getattr(nt, "path", None) or [(t0, m)]
        a, b = int(t0 * 1000 / fp), min(T, int((t0 + sing_len) * 1000 / fp))
        for k in range(a, b):
            u = k * fp / 1000 - t0
            if u < h_out:
                src[k] = s0 + u / q
            elif u < h_out + mid_out:
                src[k] = s0 + h_src + (u - h_out) * mid_src / mid_out
            else:
                src[k] = min(t_end, t_beg + (u - h_out - mid_out) / q)
            tt = k * fp / 1000
            j = max(0, sum(1 for pt, _ in path if pt <= tt) - 1)
            hz = 440 * 2 ** ((path[j][1] - 69) / 12)
            prev = 440 * 2 ** (((path[j - 1][1] if j else (notes[i - 1][2] if i else m)) - 69) / 12)
            g = min(1.0, (tt - max(path[j][0], t0)) / 0.05)  # 50ms 동안 앞 음에서 미끄러져 온다
            f = prev * (hz / prev) ** max(g, 0)
            if u > 0.35:  # 긴 음은 살짝 떤다
                f *= 2 ** (0.25 / 12 * np.sin(2 * np.pi * 5.3 * u) * min(1, (u - 0.35) * 3))
            tgt[k] = f
    on = src >= 0
    pos = np.clip(src * 1000 / fp, 0, F - 1)
    i0 = np.floor(pos).astype(int)
    i1 = np.minimum(i0 + 1, F - 1)
    w = (pos - i0)[:, None]
    sp2 = sp[i0] * (1 - w) + sp[i1] * w  # 프레임 사이를 섞어 잇는다 (되풀이 없음)
    ap2 = ap[i0] * (1 - w) + ap[i1] * w
    voiced = (f0[i0] > 0) | (f0[i1] > 0)
    f02 = np.where(on & voiced, tgt, 0.0)
    sp2[~on] = sp.min() * 1e-3  # 쉼표는 조용히
    ap2[~on] = 1.0
    y = pw.synthesize(np.ascontiguousarray(f02), np.ascontiguousarray(sp2), np.ascontiguousarray(ap2), SR, fp).astype(np.float32)
    # 쉼표 경계를 부드럽게
    gate = np.repeat(on.astype(np.float32), int(SR * fp / 1000))[: len(y)]
    if len(gate) < len(y):
        gate = np.pad(gate, (0, len(y) - len(gate)))
    k = int(0.015 * SR)
    gate = np.convolve(gate, np.ones(k) / k, "same")
    y = y * gate
    # 음절 첫머리의 무성 자음(ㅅ ㅈ ㅊ ㅎ ㅌ 등)은 원래 소리를 그대로 쓴다 — 보코더로 다시 만들면 뭉개져 가사가 흐려진다
    hop5 = int(SR * fp / 1000)
    for i, nt in enumerate(notes):
        t0 = nt[0]
        s0 = cuts[i]
        A = int(t0 * SR)
        L = 0
        while True:  # 원래 소리에서 무성(음높이 없음)인 첫머리 길이
            fi = int((s0 + L) / hop5)
            if fi >= F or f0[fi] > 0 or L > 0.12 * SR or s0 + L >= cuts[i + 1]:
                break
            L += hop5
        if L < 0.015 * SR or A + L > len(y):
            continue
        L += int(0.01 * SR)  # 모음 쪽으로 10ms 겹쳐 섞는다
        seg = x[s0: s0 + L].astype(np.float32)
        L = min(len(seg), len(y) - A)
        w = np.ones(L, np.float32)
        fo = min(int(0.012 * SR), L // 2)
        w[L - fo:] = np.linspace(1, 0, fo)
        lvl = np.sqrt((y[A + L: A + L + int(0.05 * SR)] ** 2).mean() + 1e-12) / (np.sqrt((x[s0 + L: s0 + L + int(0.05 * SR)] ** 2).mean()) + 1e-9)
        y[A: A + L] = y[A: A + L] * (1 - w) + seg[:L] * w * min(max(lvl, 0.3), 3.0)
    return y[: int(total * SR)]
