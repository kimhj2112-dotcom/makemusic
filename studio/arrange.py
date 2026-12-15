"""편곡 — 문단 임시저장본(가사 · 고른 멜로디)을 악기별 트랙으로 나눠 Audacity 4 에서 듣고 다듬는다.

편곡 설정(arr)
  tempo      빠르기 % (70~140)          transpose  키 반음 (-6~6)          reverb  잔향 % (0~200)
  gain       {버스: dB}  -24~+6           mute       [버스]                  parts   {comp, lead, drums, bass} 악기 · 틀 바꾸기
  order      문단 순서 [묶음 번호] (비면 원래 순서)                        fade_in / fade_out  초
  original   원곡도 트랙으로 함께 열기 (비교용)
버스: vocal 노래 · melody 멜로디 · comp 반주 · bass 베이스 · drums 드럼
"""
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
import subprocess
import zlib
from pathlib import Path

import numpy as np

from . import catalog, melody, synth

BUS_LABEL = {"vocal": "노래", "melody": "멜로디", "comp": "반주", "bass": "베이스", "drums": "드럼"}
INSTRUMENTS = {"piano": "피아노", "ep": "일렉 피아노", "guitar": "기타", "pluck": "가야금 · 뜯는 현", "bell": "벨", "flute": "플루트",
               "strings": "현악", "brass": "브라스", "accordion": "아코디언", "pad": "신스 패드", "power": "파워 기타",
               "stab": "신스 스탭", "saw": "신스 리드"}
DRUMS = {"none": "드럼 없음", "soft": "잔잔하게", "four": "쿵쿵 4박 (댄스)", "rock": "록", "funk": "펑크", "boombap": "붐뱁 (힙합)",
         "polka": "뽕짝 · 폴카", "swing": "스윙 (재즈)", "bossa": "보사노바", "epic": "웅장하게", "janggu": "장구"}
BASSES = {"long": "길게 깔기", "sub": "묵직한 서브", "eighth": "8분음표로 달리기", "off": "엇박", "twobeat": "투비트", "walk": "워킹 베이스",
          "funk": "펑키하게"}
DEFAULT = {"tempo": 100, "transpose": 0, "reverb": 100, "gain": {b: 0 for b in BUS_LABEL}, "mute": [],
           "parts": {"comp": "", "lead": "", "drums": "", "bass": ""}, "order": [], "fade_in": 0, "fade_out": 0, "original": False}


def _num(v, lo, hi, default):
    try:
        return max(lo, min(hi, round(float(v), 1)))
    except (TypeError, ValueError):
        return default


def clean(a, groups=0):
    """화면 · Claude 에서 온 편곡 설정 검사. 모르는 값은 기본값."""
    a = a if isinstance(a, dict) else {}
    g = a.get("gain") if isinstance(a.get("gain"), dict) else {}
    p = a.get("parts") if isinstance(a.get("parts"), dict) else {}
    allowed = {"comp": INSTRUMENTS, "lead": INSTRUMENTS, "drums": DRUMS, "bass": BASSES}
    order = [int(i) for i in a.get("order") or [] if isinstance(i, (int, float)) and 0 <= int(i) < groups][:60]
    return {"tempo": _num(a.get("tempo"), 70, 140, 100), "transpose": int(_num(a.get("transpose"), -6, 6, 0)),
            "reverb": _num(a.get("reverb"), 0, 200, 100),
            "gain": {b: _num(g.get(b), -24, 6, 0) for b in BUS_LABEL},
            "mute": [b for b in BUS_LABEL if b in (a.get("mute") or [])],
            "parts": {k: (p.get(k) if p.get(k) in allowed[k] else "") for k in allowed},
            "order": order, "fade_in": _num(a.get("fade_in"), 0, 10, 0), "fade_out": _num(a.get("fade_out"), 0, 15, 0),
            "original": bool(a.get("original"))}


def merge(old, change, groups):
    """바꾼 항목만 덮어쓴다 (gain · parts 는 항목별로)."""
    new = json.loads(json.dumps(old))
    for k, v in (change or {}).items():
        if k in ("gain", "parts") and isinstance(v, dict):
            new[k].update(v)
        elif k in DEFAULT:
            new[k] = v
    return clean(new, groups)


def describe(a, names=None):
    """편곡 설정을 사람 말로."""
    out = []
    if a["tempo"] != 100:
        out.append(f"빠르기 {a['tempo']:g}%")
    if a["transpose"]:
        out.append(f"키 {'+' if a['transpose'] > 0 else ''}{a['transpose']}")
    if a["reverb"] != 100:
        out.append(f"잔향 {a['reverb']:g}%")
    out += [f"{BUS_LABEL[b]} 빼기" for b in a["mute"]]
    out += [f"{BUS_LABEL[b]} {'+' if v > 0 else ''}{v:g}dB" for b, v in a["gain"].items() if v and b not in a["mute"]]
    labels = {"comp": ("반주", INSTRUMENTS), "lead": ("멜로디 악기", INSTRUMENTS), "drums": ("드럼", DRUMS), "bass": ("베이스", BASSES)}
    out += [f"{labels[k][0]} → {labels[k][1][v]}" for k, v in a["parts"].items() if v]
    if a["order"] and names:
        out.append("순서: " + " → ".join(names[i] for i in a["order"]))
    if a["fade_in"]:
        out.append(f"페이드 인 {a['fade_in']:g}초")
    if a["fade_out"]:
        out.append(f"페이드 아웃 {a['fade_out']:g}초")
    if a["original"]:
        out.append("원곡 트랙 함께")
    return out


def _gains(a):
    return {b: 0.0 if b in a["mute"] else 10 ** (a["gain"][b] / 20) for b in BUS_LABEL}


def section(spec, name, lines, choice, a, sung=True):
    """문단 하나 → (믹스, {버스: 스테레오}). melody.section_audio 와 같은 멜로디에 편곡을 입힌다."""
    lines = [l for l in lines if melody.syllables(l)][:16]
    if not lines:
        z = np.zeros((synth.SR // 2, 2), np.float32)
        return z, {}
    _, scale = melody.scale_of(spec)
    rhythm = 0
    if choice and 0 <= int(choice.get("shape", -1)) < len(melody.SHAPES):
        shape, seed, key = melody.SHAPES[int(choice["shape"])][3], int(choice.get("seed") or 0), int(choice.get("key") or 60)
        rhythm = int(choice.get("rhythm") or 0)
    else:
        seed = zlib.crc32(name.encode("utf-8"))
        shape, key = melody.SHAPES[1][3], melody.home_key(spec, seed)
    notes, bars = melody.compose(shape, lines, scale, key, seed, rhythm)
    t = a["transpose"]
    notes, key = [(li, s, l, m + t) for li, s, l, m in notes], key + t
    bpm = catalog.bpm(spec) * a["tempo"] / 100
    part = "chorus" if re.match(r"\s*(chorus|후렴|hook)", name, re.I) else "verse"
    acc = key - 12 if key - 12 >= 45 else key
    voice = None
    if sung and spec.get("voice") != "none":
        from . import sing
        try:
            voice = sing.sing(lines, notes, 60 / bpm / 4, synth.SR)
        except Exception:
            voice = None
    return synth.render(spec["genre"], spec["mood"], bpm, melody=[(s, l, m) for _, s, l, m in notes], bars=bars, key=acc, part=part,
                        voice=voice, parts=a["parts"], gains=_gains(a), reverb=a["reverb"] / 100, stems=True)


def song(draft, a, scope=None):
    """편곡한 곡 전체 → (믹스, {버스: 스테레오}). scope = 이번에만 들을 묶음 번호들."""
    spec = draft["spec"]
    if spec.get("voice") == "none" or not draft.get("groups"):
        bpm = catalog.bpm(spec) * a["tempo"] / 100
        mix, stems = synth.render(spec["genre"], spec["mood"], bpm, spec.get("seconds") or 120, seed=int(draft.get("seed") or spec.get("seed") or 0),
                                  parts=a["parts"], gains=_gains(a), reverb=a["reverb"] / 100, stems=True, transpose=a["transpose"])
        return _fade(mix, stems, a)
    order = scope or a["order"] or draft.get("order") or list(range(len(draft["groups"])))
    lines = {i: [l.strip() for l in draft["groups"][i]["lyrics"].splitlines() if l.strip() and not re.fullmatch(r"\[.*\]", l.strip())]
             for i in set(order)}
    if spec.get("voice") != "none":  # 아직 없는 음절 소리는 한 번에 만든다 (문단마다 PowerShell 을 띄우지 않게)
        from . import sing
        try:
            sing.prepare([u for ls in lines.values() for l in ls for u in sing.units(l)])
        except Exception:
            pass
    with ThreadPoolExecutor(max_workers=min(4, os.cpu_count() or 2)) as pool:  # 문단마다 따로 만들어 한꺼번에 (numpy FFT 는 GIL 을 놓는다)
        jobs = {i: pool.submit(section, spec, draft["groups"][i]["name"], lines[i], draft["groups"][i].get("melody"), a) for i in lines}
        cache = {i: f.result() for i, f in jobs.items()}
    mixes = [cache[i][0] for i in order]
    parts = [cache[i][1] for i in order]
    gap = np.zeros((int(0.5 * synth.SR), 2), np.float32)
    mix = np.concatenate([x for m in mixes for x in (m, gap)])
    stems = {}
    for b in synth.BUSES:
        if any(b in p for p in parts):
            stems[b] = np.concatenate([x for m, p in zip(mixes, parts) for x in (p.get(b, np.zeros_like(m)), gap)])
    return _fade(mix, stems, a)


def _fade(mix, stems, a):
    n = len(mix)
    env = np.ones(n, np.float32)
    if a["fade_in"]:
        k = min(n, int(a["fade_in"] * synth.SR))
        env[:k] = np.linspace(0, 1, k)
    if a["fade_out"]:
        k = min(n, int(a["fade_out"] * synth.SR))
        env[n - k:] *= np.linspace(1, 0, k)
    stems = {b: x * env[:, None] for b, x in stems.items() if np.abs(x).max() > 1e-6}  # 뺀 악기(소리 없음)는 트랙을 만들지 않는다
    total = sum(stems.values()) if stems else None
    if total is not None:  # 트랙을 모두 켜고 들어도 깨지지 않게 (믹스는 포화로 눌렀지만 트랙은 그대로라 더 크다)
        k = min(1.0, 0.9 / (np.abs(total).max() + 1e-9))
        stems = {b: (x * k).astype(np.float32) for b, x in stems.items()}
    return mix * env[:, None], stems


ORIG_LABEL = {"comp": "원곡 반주", "vocal": "원곡 노래", "lyric": "바꾼 가사"}
ORIG_ORDER = ["vocal", "lyric", "comp"]


def original_song(mix, tracks, a):
    """원곡 트랙(반주 · 원래 노래 · 바꾼 가사)에 편곡 설정 중 원곡에 맞는 것(크기 · 빼기 · 페이드)만 입힌다.
    빠르기 · 키 · 악기 바꾸기는 원곡을 다른 노래로 만들어 버려서 쓰지 않는다 (원곡 템포 · 멜로디 그대로)."""
    g = _gains(a)
    gain = {"comp": g["comp"], "vocal": g["vocal"], "lyric": g["vocal"]}
    tracks = {k: tracks[k] * gain[k] for k in ORIG_ORDER if k in tracks}
    n = len(mix)
    env = np.ones(n, np.float32)  # 페이드만 (크기는 원곡 그대로 — 줄이지 않는다)
    if a["fade_in"]:
        k = min(n, int(a["fade_in"] * synth.SR))
        env[:k] = np.linspace(0, 1, k)
    if a["fade_out"]:
        k = min(n, int(a["fade_out"] * synth.SR))
        env[n - k:] *= np.linspace(1, 0, k)
    tracks = {k: (x * env[:, None]).astype(np.float32) for k, x in tracks.items() if np.abs(x).max() > 1e-6}
    mix = sum(tracks.values()) if tracks else mix * env[:, None]
    return mix, tracks


def write_wav(audio, path):
    """32비트 실수 WAV (Audacity 가 그대로 읽는다, 1을 넘는 소리도 잘리지 않는다)."""
    import imageio_ffmpeg
    path.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-y", "-f", "f32le", "-ar", str(synth.SR), "-ac", "2", "-i", "-",
                        "-c:a", "pcm_f32le", str(path)], input=np.ascontiguousarray(audio, np.float32).tobytes(), capture_output=True)
    if r.returncode:
        raise RuntimeError(r.stderr.decode("utf-8", "replace")[-400:])


def to_wav(src, path):
    import imageio_ffmpeg
    r = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-y", "-i", str(src), "-ar", str(synth.SR), "-ac", "2", str(path)], capture_output=True)
    if r.returncode:
        raise RuntimeError(r.stderr.decode("utf-8", "replace")[-400:])


def export_stems(folder, stems, original=None, labels=None):
    """트랙 순서대로 「노래.wav」 「멜로디.wav」 … 를 쓰고 경로 목록을 돌려준다 (파일 이름이 Audacity 트랙 이름).
    labels = {트랙: 이름} 을 주면 그 순서 · 이름으로 (원곡 편곡)."""
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    names = labels or {b: BUS_LABEL[b] for b in synth.BUSES}
    for b in names:
        if b in stems:
            p = folder / f"{names[b]}.wav"
            write_wav(stems[b], p)
            out.append(p)
    if original:
        p = folder / "원곡.wav"
        to_wav(original, p)
        out.append(p)
    return out


# ── 프롬프트로 다루기 ──
ACTIONS = {"open": "Audacity로 열기", "play": "재생", "stop": "멈춤", "rewind": "처음으로", "end": "끝으로", "listen": "브라우저에서 듣기", "reset": "편곡 처음으로"}

PROMPT_RULES = """너는 makemusic 의 편곡 도우미다. 사용자의 한국어 요청을 Audacity 4 편곡 명령 JSON 하나로 바꾼다. JSON 만 쓴다 (설명 · 코드블록 금지).
형식: {"set": {바꿀 편곡 항목만}, "actions": [순서대로 할 일], "scope": null 또는 [문단 번호], "reply": "무엇을 했는지 한국어 한두 문장"}
편곡 항목 (set):
- tempo: 빠르기 % 70~140 (지금 값 기준으로 계산. "조금 빠르게"=+8, "많이"=+20)
- transpose: 키 반음 -6~6 (지금 값 기준)
- reverb: 잔향 % 0~200
- gain: {"vocal"|"melody"|"comp"|"bass"|"drums": dB -24~6}  (노래 · 멜로디 · 반주 · 베이스 · 드럼. "크게"=+4, "작게"=-6)
- mute: 뺄 버스 목록 전체 (예: 드럼을 빼면 지금 mute 에 "drums" 를 더한 목록, 다시 넣으면 뺀 목록)
- parts: {"comp": 반주 악기, "lead": 멜로디 악기, "drums": 드럼 틀, "bass": 베이스 틀}  ""=장르 기본
  악기: INSTRUMENTS
  드럼: DRUMS
  베이스: BASSES
- order: 문단 순서 [문단 번호...] (되풀이 가능. 예: 후렴 한 번 더 → 원래 순서 끝에 후렴 번호 추가)
- fade_in, fade_out: 초 0~15
- original: true 면 원곡도 비교용 트랙으로 함께 연다
actions: "open"(편곡을 악기별 트랙으로 Audacity 에 새 창으로 열기) "play" "stop" "rewind"(처음으로) "end" "listen"(Audacity 없이 브라우저로 듣기) "reset"(편곡을 모두 처음 값으로)
- 편곡을 바꿨고 사용자가 다른 말을 하지 않았으면 actions 는 ["open", "play"].
- "재생", "멈춰", "처음부터" 같은 말만 있으면 set 은 {} 로 두고 그 동작만.
- "후렴만 들려줘" 처럼 일부만 듣고 싶으면 scope 에 그 문단 번호를 넣고 ["open", "play"].
- 할 수 없는 요청(가사 바꾸기, 노래 새로 만들기, Audacity 효과 창 누르기 등)은 set 을 비우고 reply 에 이 화면의 어느 기능을 쓰면 되는지 알려 준다.""".replace(
    "INSTRUMENTS", ", ".join(f"{k}({v})" for k, v in INSTRUMENTS.items())).replace(
    "DRUMS", ", ".join(f"{k}({v})" for k, v in DRUMS.items())).replace(
    "BASSES", ", ".join(f"{k}({v})" for k, v in BASSES.items()))

TRANSPORT = [("stop", r"(멈춰|멈춤|정지|스톱|stop|그만|일시\s*정지)"), ("rewind", r"(처음\s*(으로|부터)?|맨\s*앞)"), ("end", r"(끝으로|맨\s*끝)"),
             ("play", r"(재생|틀어|play|들려\s*줘|시작)")]
BUS_WORDS = [("drums", r"(드럼|북|비트|타악기?)"), ("bass", r"(베이스)"), ("vocal", r"(노래|보컬|목소리|가창)"), ("melody", r"(멜로디|선율|리드)"),
             ("comp", r"(반주|코드|화음)")]


def parse_simple(text, a, groups):
    """Claude 없이 알아듣는 간단한 말. → (set, actions, 알아들은 것 목록)"""
    t = text.lower()
    change, acts, got = {}, [], []
    for clause in re.split(r"[,.\n]|그리고|하고|한\s*뒤|다음에|(?<=[가-힣])고\s+|(?<=[가-힣])서\s+", t):
        c = (clause or "").strip()
        if not c:
            continue
        db = re.search(r"(-?\d+(?:\.\d+)?)\s*db", c)
        pct = re.search(r"(\d+(?:\.\d+)?)\s*(%|퍼센트|프로)", c)
        semi = re.search(r"(?:키|음정|조)\D{0,3}?(\d+)|(\d+)\s*(?:키|반음|음)", c)
        sec = re.search(r"(\d+(?:\.\d+)?)\s*초", c)
        semi = int(semi[1] or semi[2]) if semi else 1
        for bus, word in BUS_WORDS:
            if re.search(word, c):
                mute = set(change.get("mute", a["mute"]))
                gain = dict(change.get("gain", a["gain"]))
                if re.search(r"(빼|없이|끄|꺼|음소거|지워|없애)", c):
                    mute.add(bus); got.append(f"{BUS_LABEL[bus]} 빼기")
                elif re.search(r"(넣|살려|켜|다시)", c):
                    mute.discard(bus); got.append(f"{BUS_LABEL[bus]} 다시 넣기")
                elif re.search(r"(크게|키워|올려|세게|강하게)", c):
                    gain[bus] = gain[bus] + (float(db[1]) if db else 4); got.append(f"{BUS_LABEL[bus]} 크게")
                elif re.search(r"(작게|줄여|낮춰|약하게|조용)", c):
                    gain[bus] = gain[bus] - (abs(float(db[1])) if db else 6); got.append(f"{BUS_LABEL[bus]} 작게")
                else:
                    continue
                change["mute"], change["gain"] = sorted(mute), gain
        if re.search(r"(빠르게|빨리|템포\s*(올|업))", c):
            change["tempo"] = a["tempo"] + (float(pct[1]) if pct else 10); got.append("빠르게")
        elif re.search(r"(느리게|천천히|템포\s*(내|다운))", c):
            change["tempo"] = a["tempo"] - (float(pct[1]) if pct else 10); got.append("느리게")
        if re.search(r"(키|음정|조)", c) and re.search(r"(올려|높여|업)", c):
            change["transpose"] = a["transpose"] + semi; got.append("키 올리기")
        elif re.search(r"(키|음정|조)", c) and re.search(r"(내려|낮춰|다운)", c):
            change["transpose"] = a["transpose"] - semi; got.append("키 내리기")
        if re.search(r"(잔향|리버브|울림|에코)", c):
            if re.search(r"(많이|크게|올려|키워|더)", c):
                change["reverb"] = a["reverb"] + 50; got.append("잔향 많이")
            elif re.search(r"(적게|작게|줄여|빼|없이)", c):
                change["reverb"] = 0 if re.search(r"(빼|없이)", c) else a["reverb"] - 50; got.append("잔향 줄이기")
        if re.search(r"페이드\s*아웃", c):
            change["fade_out"] = float(sec[1]) if sec else 4; got.append("페이드 아웃")
        if re.search(r"페이드\s*인", c):
            change["fade_in"] = float(sec[1]) if sec else 2; got.append("페이드 인")
        if re.search(r"원곡", c) and re.search(r"(같이|함께|비교)", c):
            change["original"] = True; got.append("원곡 함께")
        if re.search(r"(초기화|원래대로|처음\s*값|편곡\s*지워)", c):
            acts.append("reset"); got.append("편곡 처음으로")
        if re.search(r"(열어|audacity|오다시티|트랙)", c):
            acts.append("open"); got.append("Audacity로 열기")
        for act, word in TRANSPORT:
            if re.search(word, c) and not (act == "rewind" and "reset" in acts):
                acts.append(act); got.append(ACTIONS[act])
                if act != "rewind":  # 「처음부터 재생」은 처음으로 + 재생
                    break
    if change and not any(x in acts for x in ("open", "listen")):
        acts = ["open"] + [x for x in acts if x != "play"] + ["play"]
    return change, acts, got


def interpret(text, a, names, claude):
    """사용자의 말 → (set, actions, scope, reply). 재생 · 멈춤 같은 말은 바로, 나머지는 Claude, Claude 가 안 되면 간단한 규칙."""
    word = r"(" + "|".join(w for _, w in TRANSPORT) + r")\s*(해\s*줘|해|요|줘|다시|하고|,)?\s*"
    only_transport = re.fullmatch(r"\s*(" + word + r")+[.!]?\s*", text.lower())
    if only_transport:
        _, acts, got = parse_simple(text, a, len(names))
        return {}, acts, None, f"{', '.join(got)} 할게요."
    state = {"지금 편곡": a, "문단": [{"번호": i, "이름": n} for i, n in enumerate(names)]}
    try:
        raw = claude(PROMPT_RULES, f"{json.dumps(state, ensure_ascii=False)}\n\n요청: {text}", "편곡 요청 알아듣기")
        m = re.search(r"\{.*\}", raw, re.S)
        r = json.loads(m[0]) if m else {}
        acts = [x for x in r.get("actions") or [] if x in ACTIONS]
        scope = [int(i) for i in r.get("scope") or [] if isinstance(i, (int, float)) and 0 <= int(i) < len(names)] or None
        return r.get("set") if isinstance(r.get("set"), dict) else {}, acts, scope, str(r.get("reply") or "")[:300]
    except Exception as e:  # Claude 가 없거나 답이 이상하면 간단한 규칙으로
        change, acts, got = parse_simple(text, a, len(names))
        if not change and not acts:
            raise ValueError(f"요청을 알아듣지 못했어요 ({e}). 「드럼 빼고 들려줘」 「빠르게」 「키 2 올려」 「재생」처럼 적어 보세요.") from None
        return change, acts, None, f"{', '.join(got)} 할게요. (간단한 규칙으로 알아들었어요)"


