"""Lyria 4 — 구글 공식 API (Interactions) 로 노래 만들기와 편집.

곡을 만들면 Lyria 가 돌려주는 interaction id 와 곡 계획(구간 · 시각 · 가사)을 곡 정보(songs.json 의 "lyria")에 남긴다.
그 곡을 편집할 때는 previous_interaction_id 로 이어서 "0:40~0:55 만 바꿔 줘" 처럼 말로 시킨다 → 나머지는 그대로 둔다.
Lyria 4 가 만들지 않은 곡(Lyria 3.5 · Suno · 이 컴퓨터)은 이어 쓸 수 없어서, 원곡에서 목소리를 뗀 반주를 참고 소리로 보내고
새로 부르게 한다 (API 는 목소리가 든 소리를 받지 않는다). 이때는 원곡과 다른 녹음이 된다.

요금: 요청마다 0.10달러 (편집 한 번도 한 요청). 실패해도 자동으로 다시 부르지 않는다.
문서: https://aistudio.google.com/docs/music-generation (2026-12-17 확인)
"""
import base64
import io
import json
import time
import urllib.error
import urllib.request
import wave
from datetime import date, datetime
from pathlib import Path

import numpy as np

from . import catalog, usage
from .engines import PENDING, Stop, dest, into_drive, net_fail, paid_api_key

MODEL = "lyria-4"
PRICE = "0.10달러"
KEEP_DAYS = 55  # 저장된 interaction 을 이어 쓸 수 있는 기간 (유료 등급)
MAX_REF = 300  # 참고 소리 최대 길이(초). 문서상 약 307초
URL = "https://generativelanguage.googleapis.com/v1beta/interactions"

STEMS = {"drums": "drums", "bass": "bass", "guitar": "guitar", "piano": "piano / keys", "synth": "synths", "strings": "strings",
         "brass": "brass", "vocals": "lead vocals", "backing": "backing vocals"}


def call(inp, prev=None):
    """한 번 요청 → {"id", "audio"(bytes), "mime", "text"}."""
    body = {"model": MODEL, "input": inp}
    if prev:
        body["previous_interaction_id"] = prev
    key = paid_api_key("Lyria 4 노래 만들기 · 편집 1번", f"요청당 약 {PRICE}")  # 승인 없으면 Stop (요금 없음)
    req = urllib.request.Request(URL, json.dumps(body).encode("utf-8"),
                                 {"Content-Type": "application/json", "Api-Revision": "2026-05-20", "x-goog-api-key": key})
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            err = json.loads(raw)["error"]
            msg, code = err.get("message", ""), str(err.get("code") or err.get("status") or "")
        except (ValueError, KeyError, TypeError):
            msg, code = raw, ""
        if "prohibited_content" in raw and isinstance(inp, list):
            raise Stop("Lyria 4 가 참고 소리에 목소리가 남아 있다고 거절했어요 (요금 없음). 목소리 분리가 끝난 뒤(demucs) 다시 해 보세요") from None
        if prev and e.code in (400, 404) and "interaction" in raw.lower():
            raise Stop(f"이어서 편집할 원래 기록을 찾지 못했어요 ({e.code}). 만든 지 {KEEP_DAYS}일이 지났을 수 있어요. {msg[:150]}") from None
        hint = {403: "키 권한이나 결제 연결을 확인하세요. ", 429: "결제가 연결되지 않았거나 한도를 넘었어요. "}.get(e.code, "")
        raise Stop(f"구글이 거절했어요 ({e.code}{' ' + code if code else ''}). {hint}{msg[:220]}") from None
    except OSError as e:
        if not isinstance(e, urllib.error.URLError):  # 구글이 처리했을 수 있다
            usage.record("maybe", "Lyria 4 노래 · 편집", 0.10)
        raise net_fail(e) from None
    parts = [c for st in data.get("steps", []) if st.get("type") == "model_output" for c in st.get("content", [])]
    au = next((c for c in reversed(parts) if c.get("type") == "audio" and c.get("data")), None)
    text = "\n".join(c.get("text", "") for c in parts if c.get("type") == "text").strip()
    if not au:
        errs = "; ".join(str(x.get("code") or x.get("message") or x) for x in data.get("errors") or [])
        raise Stop("Lyria 4 가 곡을 내놓지 않았어요 (막힌 요청은 요금 없음). " + (errs or text or str(data.get("status") or ""))[:250])
    usage.record("paid", "Lyria 4 노래 · 편집", 0.10)
    return {"id": data.get("id", ""), "audio": base64.b64decode(au["data"]), "mime": au.get("mime_type", "audio/mpeg"), "text": text[:6000]}


# ── 말로 시키는 글 ──
def mmss(s):
    s = max(0, int(round(float(s))))
    return f"{s // 60}:{s % 60:02d}"


def new_song_prompt(s):
    head = f"Title: {s['title']}\nMusical direction: {catalog.style(s)}\nLength: about 3 minutes, a complete song with a clear ending."
    if s.get("melody"):
        head += f"\nMelody to follow, section by section: {s['melody']}"
    if s["voice"] == "none":
        return head + "\nInstrumental only, no vocals."
    return head + f"\nSing in the language of the lyrics. Sing exactly these lyrics.\n\nLyrics:\n{s['lyrics']}"


def lyric_pairs(a):
    return "\n".join(f'- "{o}" -> "{n}"' for o, n in a.get("lines") or [])


def edit_prompt(a, with_lines=True):
    """편집 한 가지 → 영어 지시문. a = job["aiedit"].
    「가사 바꾸기」가 아니어도 문단별 편집에서 고친 줄(a["lines"])이 있으면 그 줄도 바꿔 부르게 덧붙인다
    (with_lines=False: 전체 가사를 따로 보내는 경우)."""
    ask = _edit_prompt(a)
    if with_lines and a["op"] != "lyrics" and a.get("lines"):
        ask = (ask + "\n" if ask else "") + ("Also change these lyric lines wherever they are sung, keeping their melody and rhythm; "
                                             f"every other lyric line stays exactly the same.\n{lyric_pairs(a)}")
    return ask


def _edit_prompt(a):
    op, what = a["op"], (a.get("text") or "").strip()
    if op == "section":
        x, y = mmss(a["start"]), mmss(a["end"])
        return (f"Between {x} and {y}, {what or 'rework this passage with a fresh arrangement'}, "
                f"while keeping {'the music' if a.get('lines') else 'everything'} before {x} and after {y} identical.")
    if op == "lyrics":
        pairs = lyric_pairs(a)
        return ("Change only these lyric lines. Keep the melody, rhythm, vocal tone and backing track identical; "
                f"every other line stays exactly the same.\n{pairs}" + (f"\nAlso: {what}" if what else ""))
    if op == "extend":
        return f"Extend the end of this song by {int(a['seconds'])} seconds with {what or 'a natural continuation and a satisfying ending'}."
    if op == "prepend":
        return f"Prepend a {int(a['seconds'])}-second intro before 0:00: {what or 'an atmospheric intro that leads into the song'}. Keep the rest identical."
    if op == "stem":
        stem = STEMS.get(a.get("stem"), a.get("stem") or "drums")
        act = {"remove": f"Remove the {stem} completely.", "swap": f"Replace the {stem} with {what or 'a different instrument'}.",
               "add": f"Add {what or stem} to the arrangement."}.get(a.get("act"), f"Rework only the {stem}: {what}.")
        return act + " Keep every other instrument, the vocals and the timing identical."
    if op == "cover":
        return f"Restyle the full track as {what}. Keep the {'other ' if a.get('lines') else ''}lyrics, melody and song structure."
    return what


def ref_prompt(a, s):
    """원래 기록이 없는 곡: 반주를 참고 소리로 보내 새로 부르게 한다."""
    lines = [
        "This uploaded audio is the instrumental of my song. Keep this progression, structure and timing intact and build the finished song around it.",
        f"Musical direction: {catalog.style(s)}",
    ]
    if a["op"] == "cover":
        lines[0] = "Use this uploaded instrumental as the musical reference for a cover version: keep its chord progression and structure."
        lines.append(f"Restyle it as {a.get('text')}.")
    elif a["op"] not in ("lyrics",):
        ins = edit_prompt(a, with_lines=False)  # 고친 가사는 아래 전체 가사에 이미 들어 있다
        if ins:
            lines.append(f"Change requested: {ins}")
    if s["voice"] != "none" and s.get("lyrics"):
        lines.append(f"Sing in the language of the lyrics. Sing exactly these lyrics.\n\nLyrics:\n{s['lyrics']}")
    else:
        lines.append("Instrumental only, no vocals.")
    return "\n".join(lines)


# ── 참고 소리 (원곡 − 목소리) ──
def instrumental(src, key, report):
    """원곡에서 목소리를 뺀 반주 WAV 바이트 (300초까지). demucs 로 뗀 목소리가 있으면 그것을 쓴다."""
    from . import original
    d = original.ROOT / key
    cache = d / "inst-lyria4.wav"
    if cache.is_file() and cache.stat().st_mtime >= Path(src).stat().st_mtime:
        return cache.read_bytes()
    x = original.read(src)
    v = None
    vf = d / "vocal-demucs.npy"
    if vf.is_file():
        v = np.load(vf).astype(np.float32)
    else:
        import importlib.util
        if importlib.util.find_spec("demucs"):
            report(step="원곡에서 목소리를 떼는 중 (demucs, 몇 분 걸려요)")
            v = original.separate_demucs(x)
            d.mkdir(parents=True, exist_ok=True)
            np.save(vf, v.astype(np.float16))
    if v is None:
        report(step="원곡에서 목소리를 떼는 중 (간단 분리)")
        v = original.separate(x)[:, None]
    n = min(len(x), len(v))
    inst = x[:n] - v[:n]
    inst = inst[: MAX_REF * original.SR]
    peak = float(np.abs(inst).max() or 1)
    pcm = (np.clip(inst / max(peak, 1.0), -1, 1) * 32767).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(original.SR)
        w.writeframes(pcm.tobytes())
    d.mkdir(parents=True, exist_ok=True)
    cache.write_bytes(buf.getvalue())
    return buf.getvalue()


def chain_of(meta):
    """이어 쓸 수 있는 interaction id (없거나 기간이 지났으면 None)."""
    ly = (meta or {}).get("lyria") or {}
    if not ly.get("id"):
        return None
    try:
        if (date.today() - date.fromisoformat(ly.get("at", "")[:10])).days >= KEEP_DAYS:
            return None
    except ValueError:
        return None
    return ly["id"]


def make(job, report):
    """engines.RUN["lyria4"]: 새 노래, 또는 job["aiedit"] 가 있으면 편집."""
    s, a = job["spec"], job.get("aiedit")
    kept = PENDING / f"{job['id']}.lyria4"
    if not kept.with_suffix(".json").is_file():
        if not a:
            report(step="Lyria 4가 곡을 계획하고 만드는 중")
            r = call(new_song_prompt(s))
        elif a.get("prev"):
            report(step="Lyria 4가 원곡을 이어서 고치는 중")
            r = call(edit_prompt(a), prev=a["prev"])
        else:
            ref = instrumental(a["path"], a["key"], report)
            report(step="Lyria 4가 원곡 반주를 바탕으로 새로 부르는 중")
            r = call([{"type": "audio", "mime_type": "audio/wav", "data": base64.b64encode(ref).decode("ascii")},
                      {"type": "text", "text": ref_prompt(a, s)}])
        PENDING.mkdir(parents=True, exist_ok=True)
        ext = ".wav" if "wav" in r["mime"] else ".mp3"
        kept.with_suffix(ext).write_bytes(r["audio"])
        info = {"id": r["id"], "plan": r["text"], "at": datetime.now().isoformat(timespec="seconds"), "ext": ext}
        kept.with_suffix(".json").write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
        report(pending=True)
    info = json.loads(kept.with_suffix(".json").read_text(encoding="utf-8"))
    report(lyria={k: info[k] for k in ("id", "plan", "at")})
    report(step="저장하는 중")
    out = into_drive(kept.with_suffix(info["ext"]), s["title"], dest(job))
    kept.with_suffix(".json").unlink(missing_ok=True)
    return [out]
