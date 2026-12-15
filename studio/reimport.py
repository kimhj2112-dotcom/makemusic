"""고친 파일 다시 넣기 — 「파일로 나누기」로 받은 악보(MIDI · MusicXML)를 고쳐서 다시 넣으면 음표 · 가사를 읽는다.

결과는 original.split 과 같은 꼴: [(시작초, 길이초, midi, 가사)...]. 가사 "+" = 앞 음절을 이어 부르는 음(멜리스마),
None = 가사가 없는 파일(음만 고친 것).
- MIDI: 박자표(set tempo)를 따라 초로 바꾼다. 우리가 낸 MIDI 는 120bpm 에 시각 그대로라 원곡 시각과 같다.
- MusicXML(.musicxml · .xml · MuseScore 의 압축 .mxl): 칸 위치를 우리가 악보를 낼 때 쓴 빠르기 · 첫 박 시각(bpm, start)으로 초로 바꾼다.
  MuseScore 에서 빠르기 표시를 바꿔도 원곡 박자는 그대로라 낼 때의 값을 쓴다.
"""
import io
import struct
import zipfile
import xml.etree.ElementTree as ET


class Bad(Exception):
    pass


# ── MIDI ──
def read_midi(data):
    if data[:4] != b"MThd":
        raise Bad("MIDI 파일이 아니에요")
    _, _, ntrk, div = struct.unpack(">IHHH", data[4:14])
    if div & 0x8000:
        raise Bad("이 MIDI 시간 형식(SMPTE)은 읽지 못해요")
    pos, tracks = 8 + struct.unpack(">I", data[4:8])[0], []
    for _ in range(ntrk):
        if data[pos:pos + 4] != b"MTrk":
            break
        n = struct.unpack(">I", data[pos + 4:pos + 8])[0]
        tracks.append(data[pos + 8:pos + 8 + n])
        pos += 8 + n
    tempos, notes, lyrics, texts = [(0, 500000)], [], [], []
    for tr in tracks:
        i, tick, status, on = 0, 0, 0, {}
        while i < len(tr):
            d = 0
            while True:
                b = tr[i]; i += 1
                d = (d << 7) | (b & 0x7F)
                if not b & 0x80:
                    break
            tick += d
            b = tr[i]
            if b & 0x80:
                status = b; i += 1
            if status == 0xFF:
                kind = tr[i]; i += 1
                ln = 0
                while True:
                    b = tr[i]; i += 1
                    ln = (ln << 7) | (b & 0x7F)
                    if not b & 0x80:
                        break
                body = tr[i:i + ln]; i += ln
                if kind == 0x51 and ln == 3:
                    tempos.append((tick, int.from_bytes(body, "big")))
                elif kind == 0x05:
                    lyrics.append((tick, body.decode("utf-8", "replace").strip()))
                elif kind == 0x01:
                    texts.append((tick, body.decode("utf-8", "replace").strip()))
                elif kind == 0x2F:
                    break
            elif status in (0xF0, 0xF7):
                ln = 0
                while True:
                    b = tr[i]; i += 1
                    ln = (ln << 7) | (b & 0x7F)
                    if not b & 0x80:
                        break
                i += ln
            else:
                hi = status & 0xF0
                a = tr[i]; i += 1
                c = 0
                if hi not in (0xC0, 0xD0):
                    c = tr[i]; i += 1
                if hi == 0x90 and c > 0:
                    if a in on:  # 끄지 않고 다시 켜면 앞 음을 끝낸다
                        notes.append((on.pop(a), tick, a))
                    on[a] = tick
                elif hi == 0x80 or (hi == 0x90 and c == 0):
                    if a in on:
                        notes.append((on.pop(a), tick, a))
    if not notes:
        raise Bad("MIDI 파일에 음표가 없어요")
    tempos.sort()

    def sec(t):
        s, last, us = 0.0, 0, 500000
        for at, v in tempos:
            if at >= t:
                break
            s += (at - last) * us / div / 1e6
            last, us = at, v
        return s + (t - last) * us / div / 1e6

    words = lyrics or texts  # 가사 이벤트가 없으면 텍스트 이벤트
    notes = mono(sorted(notes))
    tol = div // 8
    out, wi = [], 0
    for a, b, m in notes:
        lyr = None
        if words:
            while wi < len(words) and words[wi][0] < a - tol:
                wi += 1
            lyr = words[wi][1] if wi < len(words) and abs(words[wi][0] - a) <= tol else "+"
            if lyr == "+" or lyr == "":
                lyr = "+"
            else:
                wi += 1
        out.append((sec(a), sec(b) - sec(a), float(m), lyr))
    return out


def mono(notes):
    """한 줄 멜로디로: 같은 시각에 여러 음이면 가장 높은 음, 겹치면 앞 음을 다음 음 시작에서 끊는다."""
    by = {}
    for a, b, m in notes:
        if b > a and (a not in by or m > by[a][2]):
            by[a] = (a, b, m)
    out = sorted(by.values())
    return [(a, min(b, out[k + 1][0]) if k + 1 < len(out) else b, m) for k, (a, b, m) in enumerate(out) if (out[k + 1][0] if k + 1 < len(out) else b) > a]


# ── MusicXML ──
STEP = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def xml_text(data, name=""):
    if data[:2] == b"PK" or name.lower().endswith(".mxl"):  # MuseScore 의 압축 MusicXML
        try:
            z = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile:
            raise Bad("압축 악보(.mxl)를 열지 못했어요") from None
        root = None
        if "META-INF/container.xml" in z.namelist():
            c = ET.fromstring(z.read("META-INF/container.xml"))
            f = next((e.get("full-path") for e in c.iter() if e.tag.endswith("rootfile")), None)
            root = f if f in z.namelist() else None
        root = root or next((n for n in z.namelist() if n.lower().endswith((".xml", ".musicxml")) and not n.startswith("META-INF")), None)
        if not root:
            raise Bad("압축 악보 안에 MusicXML 이 없어요")
        data = z.read(root)
    return data


def read_musicxml(data, bpm, start, name=""):
    """칸(4분음표 단위) → 초: start + 박 × 60 / bpm. bpm 이 없으면 파일의 빠르기."""
    try:
        root = ET.fromstring(xml_text(data, name))
    except ET.ParseError:
        raise Bad("MusicXML 파일을 읽지 못했어요") from None
    if root.tag == "score-timewise":
        raise Bad("시간 단위(timewise) MusicXML 은 읽지 못해요. MuseScore 에서 MusicXML 로 다시 내보내 주세요")
    part = root.find("part")
    if part is None:
        raise Bad("악보에 성부가 없어요")
    if not bpm:
        s = root.find(".//sound[@tempo]")
        bpm = float(s.get("tempo")) if s is not None else 120.0
    divs, pos, items, lyric_seen = 1, 0.0, [], False  # pos = 4분음표 단위
    for meas in part.findall("measure"):
        for el in meas:
            if el.tag == "attributes" and el.find("divisions") is not None:
                divs = float(el.find("divisions").text)
            elif el.tag == "backup":
                pos -= float(el.findtext("duration") or 0) / divs
            elif el.tag == "forward":
                pos += float(el.findtext("duration") or 0) / divs
            elif el.tag == "note":
                if el.find("grace") is not None or el.find("cue") is not None:
                    continue
                dur = float(el.findtext("duration") or 0) / divs
                if (el.findtext("voice") or "1") != "1" or el.find("chord") is not None:
                    if el.find("chord") is None and (el.findtext("voice") or "1") != "1":
                        pos += dur
                    continue
                p = el.find("pitch")
                if p is not None and el.find("rest") is None:
                    m = 12 * (int(p.findtext("octave")) + 1) + STEP[p.findtext("step")] + round(float(p.findtext("alter") or 0))
                    ties = {t.get("type") for t in el.findall("tie")}
                    txt = "".join(t.text or "" for ly in el.findall("lyric")[:1] for t in ly.findall("text")).strip()
                    lyric_seen |= bool(txt)
                    if "stop" in ties and items and items[-1][2] == m and abs(items[-1][0] + items[-1][1] - pos) < 1e-6:
                        items[-1][1] += dur  # 붙임줄: 앞 음을 늘인다
                    else:
                        items.append([pos, dur, m, txt])
                pos += dur
    if not items:
        raise Bad("악보에 음표가 없어요")
    q = 60.0 / bpm
    return [(start + a * q, d * q, float(m), (t or "+") if lyric_seen else None) for a, d, m, t in items]


def read_score(data, name, bpm=None, start=0.0):
    low = name.lower()
    if data[:4] == b"MThd" or low.endswith((".mid", ".midi")):
        return read_midi(data), "midi"
    return read_musicxml(data, bpm, start, name), "xml"
