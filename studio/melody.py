"""가사에 맞춘 멜로디 후보 만들기 — 편집 화면의 「멜로디 고르기」.

후렴(없으면 첫 부분) 가사의 음절마다 음 하나를 붙여 5가지 흐름의 멜로디를 짓고,
이 컴퓨터의 신스로 20초 안팎의 미리듣기 mp3 를 만든다 (요금 없음).
고른 후보의 `prompt` 는 Gemini · Suno 에 보내는 멜로디 설명이 된다.
목소리 없는 곡은 신스 연주곡을 씨앗(seed)만 바꿔 5개 들려주고, 고른 씨앗으로 전체 곡을 다시 만든다.
"""
import re
import shutil
import time
import zlib
from pathlib import Path

import numpy as np

from . import catalog, synth

ROOT = Path(__file__).resolve().parent.parent / "data" / "melodies"
NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
HANGUL = re.compile(r"[가-힣]")
LATIN = re.compile(r"[A-Za-z]+")

# (이름, 설명, 영어 설명, 줄 안에서 음계 위치를 정하는 함수)  i = 몇 번째 음절, n = 줄의 음절 수, line = 몇 번째 줄
SHAPES = [
    ("계단처럼 오르기", "줄마다 조금씩 올라가 마지막 줄에서 가장 높아져요",
     "stepwise rising phrases, each line starts a little higher, climax on the last line",
     lambda i, n, line, r: line + round(i * 4 / max(n - 1, 1))),
    ("둥근 아치", "줄 가운데에서 올라갔다가 편안하게 내려와요",
     "arched phrases that rise to the middle of each line and settle back down",
     lambda i, n, line, r: 2 + round(4 * np.sin(np.pi * i / max(n - 1, 1)))),
    ("높게 시작해 내려오기", "높은 음에서 시작해 속삭이듯 내려와요",
     "starts high and descends gently, like a sigh, ending low on each line",
     lambda i, n, line, r: 7 - round(i * 6 / max(n - 1, 1)) + (line % 2)),
    ("같은 음 반복 훅", "같은 음을 리듬감 있게 되풀이하다 끝에서 뛰어올라요",
     "rhythmic hook on repeated notes with a leap up at the end of each line",
     lambda i, n, line, r: 4 + (3 if i >= n - 2 else 0) + (1 if i % 4 == 3 else 0)),
    ("크게 뛰는 후렴", "줄 첫 음에서 크게 뛰어오르고 넓게 오가요",
     "wide leaps, an octave jump at the start of each line, big anthemic range",
     lambda i, n, line, r: (7 if i == 1 else 0) + int(r.choice([0, 2, 4, 5, 4, 2])) + (2 if line == 3 else 0)),
    ("물결처럼 오르내리기", "파도처럼 올라갔다 내려가기를 되풀이해요",
     "wave-like contour that rises and falls every few syllables",
     lambda i, n, line, r: 3 + round(2 * np.sin(2 * np.pi * i / 4))),
    ("낮게 읊조리기", "좁은 음역에서 말하듯 낮게 이어 가요",
     "low, narrow, speech-like phrases that stay within a few notes",
     lambda i, n, line, r: 1 + (1 if i % 3 == 2 else 0) + (1 if i == n - 1 else 0)),
    ("묻고 답하기", "한 줄은 올라가며 묻고, 다음 줄은 내려오며 답해요",
     "call and response: odd lines rise at the end like a question, even lines fall to resolve",
     lambda i, n, line, r: 3 + (round(i * 3 / max(n - 1, 1)) if line % 2 == 0 else -round(i * 3 / max(n - 1, 1)) + 1)),
    ("한 칸씩 내려앉기", "줄마다 시작 음이 한 칸씩 내려가 차분해져요",
     "each line starts one step lower than the last, settling down calmly",
     lambda i, n, line, r: 6 - line - round(i * 2 / max(n - 1, 1))),
    ("꼭대기에서 시작하기", "가장 높은 음으로 시작해 가운데서 숨을 고르고 다시 올라가요",
     "opens on the peak note, dips in the middle of each line and climbs back up",
     lambda i, n, line, r: 6 - round(3 * np.sin(np.pi * i / max(n - 1, 1)))),
]

# 리듬: 음절마다 몇 칸(16분음표)을 쓰는지. 줄 끝 음은 남은 칸만큼 길게
RHYTHMS = [
    ("고른 박자", "even eighth-note rhythm", lambda i: 2, 0),
    ("통통 튀는 리듬", "bouncy dotted rhythm", lambda i: 3 if i % 2 == 0 else 1, 0),
    ("엇박으로 들어가기", "syncopated, entering just after the beat", lambda i: 1 if i % 3 == 1 else 2, 2),
    ("느긋하게 늘이기", "relaxed, long notes at the start of each phrase", lambda i: 3 if i < 2 else 2, 0),
]


def syllables(text):
    """한글은 글자마다, 영어는 단어마다 한 음절로 센다."""
    return len(HANGUL.findall(text)) + len(LATIN.findall(text))


def sections(lyrics):
    """[(부분 이름, [줄,...]), ...]"""
    out, name = [], ""
    for raw in lyrics.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = re.fullmatch(r"\[(.+?)\]", line)
        if m:
            name = m[1]
            out.append((name, []))
        else:
            if not out:
                out.append(("", []))
            out[-1][1].append(line)
    return [s for s in out if s[1]]


def hook(lyrics, most=4):
    """멜로디를 붙여 볼 줄: 후렴이 있으면 후렴, 없으면 첫 부분. 문단 하나만 보내면 그 문단."""
    parts = sections(lyrics)
    pick = next((p for p in parts if re.match(r"\s*(chorus|후렴|hook)", p[0], re.I)), parts[0] if parts else ("", []))
    return pick[0] or "Verse", [l for l in pick[1] if syllables(l)][:most]


def name(m):
    return f"{NAMES[m % 12]}{m // 12 - 1}"


def compose(shape, lines, scale, key, seed, rhythm=0):
    """[(줄, 음절칸 시작, 길이, midi)] — 한 줄은 두 마디(32칸, 길면 48칸), 줄 끝 음은 길게."""
    r = np.random.default_rng(seed)
    _, _, step, lead = RHYTHMS[rhythm if 0 <= rhythm < len(RHYTHMS) else 0]
    notes, bar = [], 0
    for li, text in enumerate(lines):
        n = min(syllables(text), 15)
        lens = [step(i) for i in range(n)]
        start = lead
        span = 32 if start + sum(lens[:-1]) + 2 <= 30 else 48
        if start + sum(lens[:-1]) + 2 > span - 2:  # 너무 길면 고른 박자로
            lens, start = [2] * n, 0
        pos = start
        for i in range(n):
            d = int(np.clip(shape(i, n, li, r) + int(r.choice([0, 0, 0, 1, -1])), 0, 9))
            m = key + 12 * (d // 7) + scale[d % 7]
            last = i == n - 1
            notes.append((li, bar * 16 + pos, (span - 2 - pos) if last else lens[i], m))
            pos += lens[i]
        bar += span // 16
    return notes, bar


def render(notes, bars, spec, bpm, key, name="", lines=None):
    """고른 멜로디 + 장르 그대로의 반주 (드럼 · 베이스 · 반주 악기 · 패드). 후렴이면 후렴답게 꽉 채운다."""
    part = "chorus" if re.match(r"\s*(chorus|후렴|hook)", name, re.I) else "verse"
    acc = key - 12 if key - 12 >= 45 else key  # 반주는 멜로디보다 한 옥타브 아래
    voice = None
    if lines and spec.get("voice") != "none":  # 고친 가사를 고른 멜로디로 불러 준다
        from . import sing
        try:
            voice = sing.sing(lines, notes, 60 / bpm / 4, synth.SR)
        except Exception:  # 목소리를 못 만들면 악기만이라도 들려준다
            voice = None
    return synth.render(spec["genre"], spec["mood"], bpm, melody=[(s, l, m) for _, s, l, m in notes],
                        bars=bars, key=acc, part=part, voice=voice)


def clean():
    """미리듣기는 최근 40묶음만 남긴다 (「이전 추천」으로 돌아가 들을 수 있게)."""
    if ROOT.is_dir():
        for d in sorted(ROOT.iterdir(), key=lambda p: p.stat().st_mtime)[:-40]:
            shutil.rmtree(d, ignore_errors=True)


def home_key(spec, seed):
    """목소리에 맞는 으뜸음 (남성은 조금 낮게)."""
    voice = catalog.VOICES[spec["voice"]]["part"]
    return (57 if voice == "male" else 60) + int(np.random.default_rng(seed).integers(-2, 3))


def scale_of(spec):
    g = catalog.GENRES[spec["genre"]]["synth"]
    mode = catalog.MOODS[spec["mood"]]["mode"] or g.get("mode", "major")
    return mode, synth.SCALES[mode]


def section_audio(spec, name, lines, choice=None, sung=True):
    """문단 하나의 미리듣기 (스테레오). choice = 고른 후보 {shape, seed, key}, 없으면 원곡 흐름 대신 둥근 아치로 음절만 들려준다."""
    lines = [l for l in lines if syllables(l)][:16]
    if not lines:
        return np.zeros((synth.SR // 2, 2), np.float32)
    _, scale = scale_of(spec)
    rhythm = 0
    if choice and 0 <= int(choice.get("shape", -1)) < len(SHAPES):
        shape, seed, key = SHAPES[int(choice["shape"])][3], int(choice.get("seed") or 0), int(choice.get("key") or 60)
        rhythm = int(choice.get("rhythm") or 0)
    else:
        seed = zlib.crc32(name.encode("utf-8"))
        shape, key = SHAPES[1][3], home_key(spec, seed)
    notes, bars = compose(shape, lines, scale, key, seed, rhythm)
    return render(notes, bars, spec, catalog.bpm(spec), key, name, lines if sung else None)


def save_audio(audio, path, title=""):
    path.parent.mkdir(parents=True, exist_ok=True)
    synth.save_mp3(audio, path, title)


def join(parts, gap=0.5):
    """문단 미리듣기를 이어 붙인다."""
    space = np.zeros((int(gap * synth.SR), 2), np.float32)
    out = []
    for a in parts:
        out += [a, space]
    return np.concatenate(out) if out else np.zeros((synth.SR, 2), np.float32)


def pick_combos(count, exclude, seed):
    """아직 들려주지 않은 (모양, 리듬) 짝 count 개. 모양은 되도록 겹치지 않게. 다 썼으면 처음부터."""
    r = np.random.default_rng(seed)
    pool = [(a, b) for a in range(len(SHAPES)) for b in range(len(RHYTHMS)) if f"{a}-{b}" not in exclude]
    if len(pool) < count:
        pool = [(a, b) for a in range(len(SHAPES)) for b in range(len(RHYTHMS))]
    pool = [pool[i] for i in r.permutation(len(pool))]
    out = []
    for c in pool:  # 먼저 서로 다른 모양으로
        if len(out) < count and all(c[0] != o[0] for o in out):
            out.append(c)
    out += [c for c in pool if c not in out][: count - len(out)]
    return out


def candidates(spec, lyrics, count=5, most=4, exclude=()):
    """멜로디 후보 count 개 → (묶음 id, [{n, name, desc, prompt, seed, shape, rhythm, combo, notes, file}]).
    exclude = 이미 들려준 "모양-리듬" 짝. 「다른 5개 추천」을 누를 때마다 새 짝으로 만든다."""
    clean()
    batch = time.strftime("%Y%m%d%H%M%S") + f"{int(time.time() * 1000) % 1000:03d}"
    folder = ROOT / batch
    folder.mkdir(parents=True, exist_ok=True)
    bpm = catalog.bpm(spec)
    seed0 = int(time.time()) % 100000
    items = []
    if spec["voice"] == "none" or not lyrics.strip():
        # 연주곡: 신스 편곡의 씨앗을 바꿔 들려준다. 고른 씨앗으로 전체 곡을 만든다
        for k in range(count):
            seed = seed0 + k * 7919
            audio = synth.render(spec["genre"], spec["mood"], bpm, 24, seed=seed)
            f = folder / f"{k}.mp3"
            synth.save_mp3(audio, f, f"멜로디 {k + 1}")
            items.append({"n": k, "name": f"멜로디 {k + 1}", "desc": "같은 장르와 분위기로 다르게 지은 선율", "seed": seed,
                          "prompt": "", "notes": "", "file": f"{batch}/{k}.mp3"})
        return batch, items
    part, lines = hook(lyrics, most)
    if not lines:
        raise ValueError("멜로디를 붙일 가사 줄이 없어요")
    mode, scale = scale_of(spec)
    for k, (a, b) in enumerate(pick_combos(count, set(exclude), seed0)):
        label, desc, en, shape = SHAPES[a]
        rlabel, ren, _, _ = RHYTHMS[b]
        key = home_key(spec, seed0 + k)
        notes, bars = compose(shape, lines, scale, key, seed0 + k, b)
        f = folder / f"{k}.mp3"
        synth.save_mp3(render(notes, bars, spec, bpm, key, part), f, label)
        first = [name(m) for li, _, _, m in notes if li == 0]
        lo, hi = min(m for *_, m in notes), max(m for *_, m in notes)
        prompt = (f"{part} melody: {en}, {ren}; key {NAMES[key % 12]} {mode}, range {name(lo)}-{name(hi)}, one note per syllable; "
                  f"first line notes: {' '.join(first)}")
        items.append({"n": k, "name": f"{label} · {rlabel}", "desc": desc, "seed": seed0 + k, "shape": a, "rhythm": b, "combo": f"{a}-{b}",
                      "key": key, "prompt": prompt, "notes": " ".join(first), "file": f"{batch}/{k}.mp3"})
    return batch, items
