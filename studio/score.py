"""악보 만들기 — 노래에서 뽑은 음표(초 단위)를 박자에 맞춰 MusicXML 오선 악보로.

음표는 original.split 이 주는 [(시작초, 길이초, midi, 가사)...]. 가사 "+" 는 앞 음절을 이어 부르는 음(멜리스마).
1. 빠르기 · 박 시작: 장르 빠르기(catalog.bpm) 근처에서 음 시작이 8분음표 칸에 가장 잘 맞는 값을 고른다.
2. 16분음표 칸으로 맞추고, 4/4 마디로 나눈다 (마디를 넘는 음은 붙임줄).
3. 조표: 음높이 분포로 장조를 짐작해 붙인다 (Krumhansl). 낮은 목소리면 한 옥타브 낮게 읽는 높은음자리표.
MusicXML 은 MuseScore 에서 고칠 수 있고, 화면은 Verovio(assets/verovio-toolkit-wasm.js)로 그려 PDF 로 받는다.
"""
from xml.sax.saxutils import escape

import numpy as np

DIV = 4  # 4분음표 하나 = 16분음표 4칸
BAR = 4 * DIV  # 4/4
MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
FIFTHS = {0: 0, 7: 1, 2: 2, 9: 3, 4: 4, 11: 5, 6: 6, 5: -1, 10: -2, 3: -3, 8: -4, 1: -5}  # 장조 으뜸음 → 조표
SHARP = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
FLAT = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]
# (칸 수, MusicXML 음표 이름, 점)
VALUES = [(16, "whole", 0), (12, "half", 1), (8, "half", 0), (6, "quarter", 1), (4, "quarter", 0), (3, "eighth", 1), (2, "eighth", 0), (1, "16th", 0)]


def tempo(onsets, hint):
    """(bpm, 첫 박 시각). hint = 장르 빠르기. 8분음표 칸에 음 시작이 가장 잘 맞는 값을 hint ±20% 에서 고른다."""
    on = np.asarray(onsets, float)
    if len(on) < 8:
        return float(hint), float(on[0]) if len(on) else 0.0
    best = None
    for bpm in np.arange(hint * 0.8, hint * 1.2 + 0.01, 0.5):
        q = 60 / bpm / 2  # 8분음표 길이(초)
        ph = (on / q) % 1
        ang = np.angle(np.exp(2j * np.pi * ph).mean())  # 칸에 가장 잘 맞는 위상
        err = np.abs(((ph - ang / (2 * np.pi)) + 0.5) % 1 - 0.5).mean() + abs(bpm - hint) / hint * 0.05  # hint 에서 멀수록 조금 벌점
        if best is None or err < best[0]:
            best = (err, bpm, ang / (2 * np.pi) * q)
    _, bpm, off = best
    q = 60 / bpm / 2
    first = off + np.floor((on[0] - off) / q) * q  # 첫 음 바로 앞(또는 그 자리)의 8분음표 칸
    return float(bpm), float(first)


def key_of(notes):
    """음 길이를 쳐서 가장 맞는 장조 으뜸음 (0=C ... 11=B)."""
    h = np.zeros(12)
    for _, d, m, _ in notes:
        h[int(round(m)) % 12] += d
    if not h.any():
        return 0
    return int(np.argmax([np.corrcoef(np.roll(MAJOR, k), h)[0, 1] for k in range(12)]))


def quantize(notes, bpm, start):
    """[(시작칸, 길이칸, midi, 가사)] — 16분음표 칸. 겹치면 앞 음을 줄이고, 아주 짧아진 음은 버린다."""
    step = 60 / bpm / DIV
    out = []
    for t, d, m, lyr in sorted(notes, key=lambda x: x[0]):
        a = int(round((t - start) / step))
        b = int(round((t + d - start) / step))
        a = max(a, 0)
        if out and a < out[-1][0] + out[-1][1]:  # 앞 음과 겹침
            pa, pl, pm, py = out[-1]
            if a <= pa:  # 같은 칸에 두 음 — 뒤 음을 한 칸 밀어 본다
                a = pa + 1
            out[-1] = (pa, a - pa, pm, py)
        if b <= a:
            b = a + 1
        out.append((a, b - a, int(round(m)), lyr))
    out = [x for x in out if x[1] > 0]
    for i in range(len(out) - 1):  # 노래 속 아주 짧은 틈(8분음표 이하)은 앞 음을 늘여 메운다 — 숨 쉬는 틈까지 쉼표로 적으면 읽기 어렵다
        a, l, m, y = out[i]
        gap = out[i + 1][0] - (a + l)
        if 0 < gap <= 2:
            out[i] = (a, l + gap, m, y)
    return out


def beams(items):
    """한 마디 안 [(칸, 길이칸, 이름, 쉼표인가)] → 음마다 (1단 빔, 2단 빔) 표시. 같은 박 안의 8분 · 16분음표를 잇는다."""
    marks = [("", "")] * len(items)
    k = 0
    while k < len(items):
        p, n, name, rest = items[k]
        if rest or name not in ("eighth", "16th"):
            k += 1
            continue
        g = [k]  # 같은 박 안에서 이어지는 짧은 음들
        while (g[-1] + 1 < len(items) and not items[g[-1] + 1][3] and items[g[-1] + 1][2] in ("eighth", "16th")
               and items[g[-1] + 1][0] // DIV == p // DIV):
            g.append(g[-1] + 1)
        if len(g) > 1:
            for j, i in enumerate(g):
                b1 = "begin" if j == 0 else "end" if j == len(g) - 1 else "continue"
                b2 = ""
                if items[i][2] == "16th":
                    prev16 = j > 0 and items[g[j - 1]][2] == "16th"
                    next16 = j + 1 < len(g) and items[g[j + 1]][2] == "16th"
                    b2 = ("continue" if prev16 and next16 else "end" if prev16 else "begin" if next16
                          else "forward hook" if j == 0 else "backward hook")
                marks[i] = (b1, b2)
        k = g[-1] + 1
    return marks


def pieces(length, pos):
    """pos(마디 안 칸)에서 시작하는 length 칸을 적을 수 있는 음표 값들로 나눈다. 박 머리를 넘는 긴 값은 피한다."""
    out = []
    while length > 0:
        for n, name, dot in VALUES:
            if n > length:
                continue
            if n >= 4 and pos % 4 and n > 4 - pos % 4:  # 박 중간에서 시작하면 그 박 끝까지 먼저
                continue
            if n == 8 and pos % 8:  # 2분음표는 마디의 반 머리에서만
                continue
            if n in (16, 12) and pos:  # 온음표 · 점2분음표는 마디 처음에서만
                continue
            out.append((n, name, dot))
            length -= n
            pos += n
            break
    return out


def pitch_xml(m, fifths):
    names = FLAT if fifths < 0 else SHARP
    nm = names[m % 12]
    octave = m // 12 - 1
    alter = {"#": 1, "b": -1}.get(nm[1:], 0)
    return f"<pitch><step>{nm[0]}</step>" + (f"<alter>{alter}</alter>" if alter else "") + f"<octave>{octave}</octave></pitch>"


def accidental(m, fifths):
    """조표에 없는 임시표만 (마디 안 반복은 Verovio 가 정리한다)."""
    names = FLAT if fifths < 0 else SHARP
    nm = names[m % 12]
    sharps = "FCGDAEB"[:max(fifths, 0)]
    flats = "BEADGCF"[:max(-fifths, 0)]
    if len(nm) == 1:
        return "natural" if nm in sharps or nm in flats else ""
    return "" if (nm[1] == "#" and nm[0] in sharps) or (nm[1] == "b" and nm[0] in flats) else ("sharp" if nm[1] == "#" else "flat")


def musicxml(notes, bpm_hint, title="노래"):
    """음표 → (MusicXML 문자열, 정보). 정보 = {"bpm", "key", "bars"}."""
    notes = [n for n in notes if n[1] > 0.02]
    if not notes:
        raise ValueError("악보로 만들 음이 없어요")
    bpm, start = tempo([n[0] for n in notes if n[3] != "+"] or [n[0] for n in notes], bpm_hint)
    q = quantize(notes, bpm, start)
    tonic = key_of(notes)
    fifths = FIFTHS[tonic]
    low = float(np.median([m for _, _, m, _ in q])) < 60  # 낮은 목소리
    end = q[-1][0] + q[-1][1]
    bars = -(-end // BAR)
    # 칸 → 사건: 쉼표로 빈 곳을 채운다
    events = []
    pos = 0
    for a, l, m, lyr in q:
        if a > pos:
            events.append((pos, a - pos, None, ""))
        events.append((a, l, m, lyr))
        pos = a + l
    if pos < bars * BAR:
        events.append((pos, bars * BAR - pos, None, ""))
    measures = [[] for _ in range(bars)]
    for a, l, m, lyr in events:  # 마디를 넘으면 나눈다 (음은 붙임줄)
        first = True
        while l > 0:
            bi, p = divmod(a, BAR)
            n = min(l, BAR - p)
            measures[bi].append((p, n, m, lyr if first else "", first, l - n > 0))
            a += n
            l -= n
            first = False
    x = ['<?xml version="1.0" encoding="UTF-8"?>',
         '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" "http://www.musicxml.org/dtds/partwise.dtd">',
         '<score-partwise version="4.0">',
         f"<work><work-title>{escape(title)}</work-title></work>",
         '<identification><encoding><software>makemusic</software></encoding></identification>',
         '<part-list><score-part id="P1"><part-name>노래</part-name></score-part></part-list>', '<part id="P1">']
    for bi, items in enumerate(measures):
        x.append(f'<measure number="{bi + 1}">')
        if bi == 0:
            clef = "<clef><sign>G</sign><line>2</line>" + ("<clef-octave-change>-1</clef-octave-change>" if low else "") + "</clef>"
            x.append(f"<attributes><divisions>{DIV}</divisions><key><fifths>{fifths}</fifths></key>"
                     f"<time><beats>4</beats><beat-type>4</beat-type></time>{clef}</attributes>")
            x.append(f'<direction placement="above"><direction-type><metronome><beat-unit>quarter</beat-unit>'
                     f'<per-minute>{round(bpm)}</per-minute></metronome></direction-type><sound tempo="{round(bpm)}"/></direction>')
        if not any(m is not None for _, _, m, *_ in items):  # 빈 마디는 온쉼표 하나
            x.append(f'<note><rest measure="yes"/><duration>{BAR}</duration><voice>1</voice></note>')
            x.append("</measure>")
            continue
        flat = []  # (마디 안 칸, 칸 수, 이름, 점, 음, 가사, 처음인가, 뒤에 붙임줄, 조각 번호, 조각 수)
        for p, n, m, lyr, first, more in items:
            parts = pieces(n, p)
            pp = p
            for k, (dn, name, dot) in enumerate(parts):
                flat.append((pp, dn, name, dot, m, lyr, first, more, k, len(parts)))
                pp += dn
        marks = beams([(f[0], f[1], f[2], f[4] is None) for f in flat])
        for (pp, dn, name, dot, m, lyr, first, more, k, np_), (b1, b2) in zip(flat, marks):
            if m is None:
                x.append(f"<note><rest/><duration>{dn}</duration><voice>1</voice><type>{name}</type>" + ("<dot/>" if dot else "") + "</note>")
                continue
            tie_start = more or k < np_ - 1
            tie_stop = (not first) or k > 0
            ties = ('<tie type="stop"/>' if tie_stop else "") + ('<tie type="start"/>' if tie_start else "")
            tied = ('<tied type="stop"/>' if tie_stop else "") + ('<tied type="start"/>' if tie_start else "")
            acc = accidental(m, fifths) if (first and k == 0) else ""
            lyric = ""
            if first and k == 0 and lyr and lyr != "+":
                lyric = f'<lyric number="1"><syllabic>single</syllabic><text>{escape(lyr)}</text></lyric>'
            x.append(f"<note>{pitch_xml(m, fifths)}<duration>{dn}</duration>{ties}<voice>1</voice><type>{name}</type>"
                     + ("<dot/>" if dot else "") + (f"<accidental>{acc}</accidental>" if acc else "")
                     + (f'<beam number="1">{b1}</beam>' if b1 else "") + (f'<beam number="2">{b2}</beam>' if b2 else "")
                     + (f"<notations>{tied}</notations>" if tied else "") + lyric + "</note>")
        x.append("</measure>")
    x += ["</part>", "</score-partwise>"]
    return "\n".join(x), {"bpm": round(bpm), "tempo": float(bpm), "start": float(start), "key": (FLAT if fifths < 0 else SHARP)[tonic], "bars": bars}
