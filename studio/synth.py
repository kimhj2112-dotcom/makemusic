"""장르별 연주곡 합성 (numpy). 샘플을 쓰지 않고 소리를 직접 만든다.

  python -m studio.synth <장르> <저장할.mp3> [초]     예) python -m studio.synth bossa out.mp3 60
"""
import subprocess
import sys
from functools import lru_cache

import numpy as np

from .catalog import GENRES, MOODS

SR = 44100
SCALES = {"major": [0, 2, 4, 5, 7, 9, 11], "minor": [0, 2, 3, 5, 7, 8, 10]}
PROGS = {  # 음계의 몇 번째 화음인지 (한 마디에 하나)
    "pop": [1, 5, 6, 4], "royal": [4, 5, 3, 6], "minor": [1, 6, 3, 7], "jazz": [2, 5, 1, 6],
    "trot": [1, 4, 5, 1], "modal": [1, 7, 4, 1], "simple": [1, 4, 5, 1],
}
# 16칸 = 한 마디. 숫자는 세기(0~9)
DRUMS = {
    "none": {},
    "soft": {"k": "8.........5.....", "s": "........6.......", "h": "3.2.3.2.3.2.3.2."},
    "four": {"k": "9...9...9...9...", "s": "....7.......7...", "h": "..6...6...6...6."},
    "rock": {"k": "9.......9.7.....", "s": "....8.......8...", "h": "5.4.5.4.5.4.5.4."},
    "funk": {"k": "9..5......7..4..", "s": "....8..2....8...", "h": "5343534353435343"},
    "boombap": {"k": "9......6..8.....", "s": "....8.......8...", "h": "5.3.5.3.5.3.5.32"},
    "polka": {"k": "8.......8.......", "s": "....6.......6...", "h": "..4...4...4...4."},
    "swing": {"k": "4.......4.......", "s": "......2.......2.", "h": "6...5.4.6...5.4."},
    "bossa": {"k": "6.....55......5.", "s": "4.....4...4.....", "h": "3232323232323232"},
    "epic": {"k": "9.....7.9...6.7.", "s": "............8...", "h": ""},
    "janggu": {"k": "9.....6.....7...", "s": "....6...5.6...4.", "h": ""},
}
BASS = {  # (16칸 위치, 길이, 화음 안의 음)
    "long": [(0, 14, 0)], "sub": [(0, 6, 0), (7, 3, 0), (10, 5, 0)],
    "eighth": [(i, 2, 0) for i in range(0, 16, 2)], "off": [(i, 2, 0) for i in range(2, 16, 4)],
    "twobeat": [(0, 5, 0), (8, 5, 2)], "walk": [(0, 4, 0), (4, 4, 1), (8, 4, 2), (12, 4, 1)],
    "funk": [(0, 2, 0), (3, 1, 0), (6, 2, 2), (10, 2, 0), (13, 1, 1), (14, 2, 2)],
}
LONG = {"pad", "accordion", "power"}


def hz(m):
    return 440 * 2 ** ((m - 69) / 12)


@lru_cache(maxsize=1024)
def note(kind, midi, dur):
    """악기 소리 한 음."""
    tail = {"piano": 0.5, "ep": 0.4, "guitar": 0.6, "pluck": 0.6, "bell": 0.8}.get(kind, 0.12)
    n = int((dur + tail) * SR)
    t = np.arange(n) / SR
    f = hz(midi)
    rel = np.clip((dur + tail - t) / tail, 0, 1)

    def add(weights, vib=0.0):
        ph = 2 * np.pi * f * t + vib * np.sin(2 * np.pi * 5.2 * t) * np.clip(t * 3, 0, 1)
        return sum(w * np.sin(ph * k) for k, w in enumerate(weights, 1) if f * k < 15000)

    if kind in ("guitar", "pluck"):  # 줄을 튕기는 소리 (Karplus-Strong, 한 주기씩)
        p = max(2, int(SR / f))
        rng = np.random.default_rng(midi)
        block = rng.uniform(-1, 1, p)
        if kind == "guitar":
            block = (block + np.roll(block, 1) + np.roll(block, 2)) / 2
        out = []
        for _ in range(n // p + 1):
            out.append(block)
            block = 0.996 * 0.5 * (block + np.roll(block, 1))
        x = np.interp(np.arange(n) * f * (p + 0.5) / SR, np.arange(len(out) * p), np.concatenate(out))  # 음정 보정
        x = x * 0.75
    elif kind == "piano":
        x = sum(w * np.exp(-t * (1.3 + 0.9 * k)) * np.sin(2 * np.pi * f * k * (1 + 0.0004 * k * k) * t)
                for k, w in enumerate([1, .55, .32, .18, .1, .06], 1) if f * k < 15000) * 0.7
    elif kind == "ep":
        x = np.sin(2 * np.pi * f * t + 1.3 * np.exp(-t * 5) * np.sin(2 * np.pi * f * t)) * np.exp(-t * 1.6)
        x = x + 0.12 * np.sin(2 * np.pi * f * 7 * t) * np.exp(-t * 14)
        x = x * 0.75
    elif kind == "bell":
        x = (np.sin(2 * np.pi * f * t) + .35 * np.sin(2 * np.pi * f * 3.01 * t) * np.exp(-t * 6)) * np.exp(-t * 3.2) * 0.7
    elif kind == "flute":
        x = add([1, .22, .08], 0.35) * np.clip(t / 0.06, 0, 1) * 0.6
    elif kind == "strings":
        x = add([1 / k ** 1.25 for k in range(1, 9)], 0.3) * np.clip(t / 0.14, 0, 1) * 0.42
    elif kind == "brass":
        a = np.clip(t / 0.05, 0, 1)
        x = np.tanh(add([1, .7, .5, .35, .22, .12], 0.15) * a * 0.9) * 0.5
    elif kind == "accordion":
        x = (add([1, .5, .6, .3, .25]) + np.sin(2 * np.pi * f * 1.006 * t)) * np.clip(t / 0.03, 0, 1) * 0.28
    elif kind == "pad":
        x = sum(np.sin(2 * np.pi * f * d * k * t) / k ** 1.6 for d in (.997, 1.003) for k in range(1, 6)) * np.clip(t / 0.5, 0, 1) * 0.3
    elif kind == "power":
        x = np.tanh(3.5 * (add([1 / k for k in range(1, 8)]) + np.sin(2 * np.pi * f * 1.498 * t))) * np.exp(-t * 0.8) * 0.3
    elif kind == "stab":
        x = add([1 / k for k in range(1, 12)]) * np.exp(-t * 7) * 0.45
    elif kind == "bass":
        x = np.tanh(1.6 * add([1, .45, .18])) * np.exp(-t * 1.4) * 0.8
    else:  # saw
        x = sum(np.sin(2 * np.pi * f * d * k * t) / k for d in (.996, 1.004) for k in range(1, 9) if f * k < 12000) * 0.28
    x = x * np.clip(t / 0.004, 0, 1) * rel
    return x.astype(np.float32)


@lru_cache(maxsize=8)
def hit(kind):
    rng = np.random.default_rng(3)
    if kind == "k":
        t = np.arange(int(.3 * SR)) / SR
        return (np.sin(2 * np.pi * (48 * t + 5.2 * (1 - np.exp(-t * 28)))) * np.exp(-t * 12)).astype(np.float32)
    if kind == "s":
        t = np.arange(int(.22 * SR)) / SR
        return ((.55 * rng.standard_normal(len(t)) * np.exp(-t * 22) + .5 * np.sin(2 * np.pi * 185 * t) * np.exp(-t * 26)) * .6).astype(np.float32)
    t = np.arange(int(.07 * SR)) / SR
    return (np.diff(rng.standard_normal(len(t)), prepend=0) * np.exp(-t * 65) * .3).astype(np.float32)


def phrase(rng, dense):
    """네 마디 멜로디 틀: (마디, 칸, 길이, 화음 음에서의 움직임)."""
    out, bars = [], []
    for _ in range(2):
        steps = sorted(rng.choice([0, 2, 4, 6, 8, 10, 12, 14], size=5 if dense else 3, replace=False).tolist())
        bars.append([(s, int(rng.choice([0, 0, 1, 2, 2, 3, 4]))) for s in steps])
    for b, src in enumerate([bars[0], bars[1], bars[0], bars[1][:2]]):  # A B A B' 로 되풀이해 귀에 남게
        for i, (s, d) in enumerate(src):
            end = src[i + 1][0] if i + 1 < len(src) else 16
            out.append((b, s, min(end - s, 8), d))
    return out


def arrange(bars):
    """마디마다 구간 이름."""
    plan = ["intro"] * min(4, max(1, bars // 8))
    while len(plan) < bars:
        plan += ["verse"] * 8 + ["chorus"] * 8
    plan = plan[:bars]
    outro = min(4, max(1, bars // 8))
    return plan[:-outro] + ["outro"] * outro


BUSES = ["vocal", "melody", "comp", "bass", "drums"]  # Audacity 트랙 순서 (노래 · 멜로디 · 반주 · 베이스 · 드럼)
KINDS_LEAD = ["piano", "ep", "guitar", "pluck", "bell", "flute", "strings", "brass", "accordion", "pad", "power", "stab", "saw"]


def render(genre, mood="warm", bpm=None, seconds=120, seed=0, melody=None, bars=None, key=None, part=None, voice=None,
           parts=None, gains=None, reverb=1.0, stems=False, transpose=0):
    """스테레오 float32 (n, 2).

    편집 미리듣기: melody=[(16칸 위치, 길이, midi)], bars, key(반주 으뜸음), part("verse"/"chorus")를 주면
    장르의 드럼 · 베이스 · 반주 악기는 그대로 연주하고 멜로디만 그 음으로 바꾼다.
    voice=[(16칸 위치, 소리)] 를 주면 그 목소리가 노래하고, 멜로디 악기는 작게 받쳐 준다 (studio/sing.py).
    편곡: parts={"comp","lead","drums","bass"} 로 악기 · 드럼 · 베이스 틀을 바꾸고, gains={버스: 배율(0=빼기)}, reverb=잔향 배율.
    stems=True 면 (믹스, {버스: 스테레오}) — Audacity 에 트랙마다 따로 연다. 버스들을 더하면 믹스(포화 전)와 같다.
    """
    g = GENRES[genre]
    P = {**g["synth"], **{k: v for k, v in (parts or {}).items() if v}}
    bpm = bpm or g["bpm"]
    rng = np.random.default_rng(seed)
    scale = SCALES[MOODS[mood]["mode"] or P.get("mode", "major")]
    key = (48 + int(rng.integers(-3, 4)) if key is None else key) + transpose  # transpose: 편곡에서 키 바꾸기 (선율은 그대로)
    step = 60 / bpm / 4
    bars = bars or max(8, round(seconds / (step * 16) / 4) * 4)
    n = int((bars * 16 * step + 2.5) * SR)
    dry = {b: np.zeros((n, 2), np.float32) for b in BUSES}
    wet = {b: np.zeros((n, 2), np.float32) for b in BUSES}
    swing = P.get("swing", 0) * step * 2

    def at(bar, s):
        return int((bar * 16 * step + s * step + (swing if s % 4 == 2 else 0)) * SR)

    def put(sig, pos, gain, pan=0.0, send=0.2, bus="comp"):
        end = min(n, pos + len(sig))
        seg = sig[: end - pos] * gain
        for ch, w in ((0, 1 - pan), (1, 1 + pan)):
            dry[bus][pos:end, ch] += seg * w
            if send:
                wet[bus][pos:end, ch] += seg * w * send

    def deg(d):
        return key + 12 * (d // 7) + scale[d % 7]

    verse, chorus = phrase(rng, False), phrase(rng, True)
    prog, drums, comp = PROGS[P["prog"]], DRUMS[P["drums"]], P["comp"]
    section = part
    for b, part in enumerate([section] * bars if section else arrange(bars)):
        last = b == bars - 1 and not section  # 문단 미리듣기는 끝까지 박자를 이어 간다
        root = 0 if last else prog[b % 4] - 1
        tones = [root, root + 2, root + 4] + ([root + 6] if P.get("seventh") else [])
        chord = [deg(d) for d in tones]
        chord = [m - 12 if m > key + 14 else m for m in chord]
        full = part == "chorus"
        # 반주
        if comp in LONG or last:
            for i, m in enumerate(chord):
                put(note(comp, m, step * 15), at(b, 0), .22 if comp != "power" else .16, (i - 1) * .3, .35)
        elif comp == "stab":
            for s in (2, 6, 10, 14) if full else (0, 6):
                for i, m in enumerate(chord):
                    put(note(comp, m + 12, step * 2), at(b, s), .2, (i - 1) * .35, .3)
        elif comp == "ep" or P["drums"] == "swing":
            for s, l in ((0, 6), (6, 8)):
                for i, m in enumerate(chord):
                    put(note(comp, m + 12, step * l), at(b, s) + i * 250, .2, (i - 1) * .25, .3)
        else:  # 분산화음
            order = [0, 1, 2, 1, len(chord) - 1, 1, 2, 1]
            for k, o in enumerate(order):
                put(note(comp, chord[o] + 12, step * 4), at(b, k * 2), .27 if k % 4 == 0 else .2, .25 if k % 2 else -.25, .3)
            put(note(comp, chord[0], step * 12), at(b, 0), .22, 0, .2)
        if full:  # 후렴은 뒤를 채운다
            for i, m in enumerate(chord):
                put(note("pad", m + 12, step * 15), at(b, 0), .1, (i - 1) * .5, .5)
        if part != "intro":
            for s, l, i in [(0, 14, 0)] if last else BASS[P["bass"]]:
                m = deg(tones[i])
                put(note("bass", m - 12 if m - 12 < 46 else m - 24, step * l), at(b, s), .25, 0, 0, "bass")
        # 드럼
        if not last and part != "intro":
            for d, gain, pan in (("k", .46, 0), ("s", .42, .05), ("h", .36, .3)):
                if part == "outro" and d == "s":
                    continue
                for s, v in enumerate(drums.get(d, "")):
                    if v != ".":
                        put(hit(d), at(b, s), gain * int(v) / 9 * (1 if full else .8), pan, .12 if d == "s" else .03, "drums")
            if drums and b % 8 == 7:  # 다음 구간으로 넘어가는 필인
                for s in (12, 13, 14, 15):
                    put(hit("s"), at(b, s), .12 + .05 * (s - 12), 0, .15, "drums")
        # 멜로디
        if part in ("verse", "chorus") and melody is None:
            for pb, s, l, d in chorus if full else verse:
                if pb == b % 4:
                    m = deg(root + d) + 12
                    while m > key + 29:
                        m -= 12
                    put(note(P["lead"], m, step * l * .92), at(b, s), .3 if full else .23, -.08, .4, "melody")
    for pos, l, m in melody or []:  # 고른 멜로디: 장르의 멜로디 악기로 (노래가 있으면 작게)
        put(note(P["lead"], m, step * l * .92), at(pos // 16, pos % 16), .12 if voice else .34, -.08, .4, "melody")
    for pos, sig in voice or []:
        put(sig, at(pos // 16, pos % 16), .9, 0, .22, "vocal")
    # 잔향 + EQ 는 버스마다 (선형이라 더하면 예전 한 덩어리 처리와 같다)
    m = int(1.8 * SR)
    size = 1 << (n + m - 1).bit_length()
    fr = np.fft.rfftfreq(size, 1 / SR)
    eq = fr ** 2 / (fr ** 2 + 35 ** 2) * (1 + 1.6 * fr ** 2 / (fr ** 2 + 2500 ** 2))  # 아주 낮은 소리는 덜고 높은 소리는 살린다
    irs = []
    for ch in (0, 1):
        ir = np.random.default_rng(40 + ch).standard_normal(m) * np.exp(-np.arange(m) / SR * 4)
        ir = np.convolve(ir, np.ones(6) / 6, "same")
        irs.append(np.fft.rfft(ir / np.sqrt((ir ** 2).sum()), size))
    out = {}
    for bus in BUSES:
        if not dry[bus].any() and not wet[bus].any():
            continue
        x = np.zeros((n, 2), np.float32)
        for ch in (0, 1):
            mix = np.fft.rfft(dry[bus][:, ch], size) + .6 * reverb * np.fft.rfft(wet[bus][:, ch], size) * irs[ch]
            x[:, ch] = np.fft.irfft(mix * eq, size)[:n]
        out[bus] = x * float((gains or {}).get(bus, 1.0))
    total = sum(out.values()) if out else np.zeros((n, 2), np.float32)
    level = .2 / (np.sqrt((total ** 2).mean()) + 1e-9) * 1.1
    mixed = np.tanh(total * level)
    peak = .93 / (np.abs(mixed).max() + 1e-9)
    fade = np.ones(n, np.float32)
    f = int((0.8 if section else 2.4) * SR)
    fade[-f:] = np.linspace(1, 0, f) ** 1.5
    mixed = (mixed * peak * fade[:, None]).astype(np.float32)
    if not stems:
        return mixed
    return mixed, {bus: (x * level * peak * fade[:, None]).astype(np.float32) for bus, x in out.items()}


def save_mp3(audio, path, title=""):
    import imageio_ffmpeg
    r = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-",
                        "-metadata", f"title={title}", "-b:a", "192k", str(path)], input=audio.tobytes(), capture_output=True)
    if r.returncode:
        raise RuntimeError(r.stderr.decode("utf-8", "replace")[-400:])


if __name__ == "__main__":
    save_mp3(render(sys.argv[1], seconds=int(sys.argv[3]) if len(sys.argv) > 3 else 60), sys.argv[2])
