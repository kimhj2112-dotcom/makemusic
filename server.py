"""makemusic 로컬 서버 — 나만의 뮤직 스튜디오.

  python server.py   → http://localhost:8774
  환경변수: MAKEMUSIC_PORT(8774) · MAKEMUSIC_HOST(127.0.0.1) · MAKEMUSIC_DIR(G:/내 드라이브/music)

API
  GET  /api/state           고를 항목 · 노래 목록 · 작업 목록
  GET  /api/usage           제미나이 사용료(이 PC) · 남은 돈 어림 · 승인 기다리는 것 (studio/usage.py)
  POST /api/usage/budget    {"credit", "since", "rate", "limit"}  AI Studio 에서 본 잔액 · 그 날짜 · 환율 · 한 달 예산 적어 두기
  GET  /music/<파일>         구글 드라이브 music 폴더의 노래 재생
  POST /api/lyrics          {"topic", "spec"}  → {"title", "lyrics"}
  POST /api/make            {"topic", "spec"}  → 작업 줄에 추가 (한 번에 하나씩 만든다)
  POST /api/retry           {"id"}  이미 만든 곡이 있으면 저장부터 이어서
  POST /api/dismiss         {"id"}  실패·대기 작업 지우기

편집 (내 노래 → 편집)
  POST /api/edit/fit        {"original", "lyrics"}  → {"lyrics"}  고친 가사를 원곡 줄마다의 음절 수에 맞춘다 (Claude)
  POST /api/edit/melodies   {"spec", "lyrics"}      → {"batch", "items"}  멜로디 후보 5개와 미리듣기 (이 컴퓨터, 요금 없음)
  GET  /melody/<묶음>/<n>.mp3                         후보 미리듣기
  POST /api/edit/save       {"file", "spec", "cond"} → 편집본을 만들어 임시 보관함(data/edits)에 둔다 (원곡은 그대로)
  POST /api/aiedit          {"file", "via": lyria4|flowmusic, "op", "text", "start", "end", "seconds", "stem", "act", "lines", "lyrics", "title"}
                            → Lyria 4(API) 나 Flow Music(ego 브라우저)으로 구간 · 가사 · 늘리기 · 악기 하나 · 커버 · 말로 편집 (임시 보관함에 새 버전)
  GET  /api/draft?file=     문단별 편집 임시저장 읽기
  POST /api/draft/save      {"file", "draft", "group"}  임시저장 + 그 문단 미리듣기 mp3
  POST /api/draft/listen    {"file"}  모든 문단을 이어 붙인 미리듣기
  POST /api/draft/keep      {"file", "title"}  임시저장한 대로 원곡에 바꿔 부른 곡을 임시 보관함에 새 버전으로 (무료, 임시저장은 남는다)
  POST /api/draft/delete    {"file"}
  GET  /draft/<열쇠>/<이름>.mp3 · /stage/<파일>   미리듣기 · 임시 보관함 곡 재생

편곡 · Audacity 4 (studio/arrange.py · studio/audacity.py)
  GET  /api/audacity?file=   Audacity 설치 · 창 · 이 곡의 편곡 설정
  POST /api/audacity/open    {"file", "draft", "arr", "scope"}  악기별 트랙(노래 · 멜로디 · 반주 · 베이스 · 드럼 WAV)을 새 Audacity 창으로
  POST /api/audacity/key     {"file", "action"}  play · stop · rewind · end 를 그 창에 보낸다
  POST /api/audacity/prompt  {"file", "draft", "arr", "text"}  말로 시키기 → 편곡을 바꾸고 열기 · 재생 등을 한다
  POST /api/audacity/listen  {"file", "draft", "arr"}  편곡 믹스를 브라우저로 듣기
  POST /api/audacity/arr     {"file", "arr"}  편곡 설정 저장
  POST /api/audacity/folder  {"file"}  내보내기 폴더 열기
  POST /api/audacity/import  {"file", "title"}  Audacity 에서 내보낸 곡 → 임시 보관함 (원곡은 그대로)

파일로 나누기 (내 노래 → 편집 → 문단별 편집)
  POST /api/split           {"file", "draft"}  → 임시저장한 대로 가사(.txt) · 악보(.mid, 가사 포함) · 목소리(.wav) · 연주(.wav) 를 data/split 에 만들고 받을 주소
  GET  /split/<열쇠>/<묶음>/<이름>   그 파일 받기 (내려받기)
  POST /api/split/score     {"file", "draft", "name", "data"(base64)}  고친 악보(.mid · .musicxml · .mxl) → 문단마다 바뀐 가사 · 멜로디 (화면이 문단 카드에 넣음)
  POST /api/split/stem?file=&kind=vocal|inst&sig=&name=  본문 = 고친 목소리(또는 연주) 소리 → 나눈 다른 쪽과 합쳐 임시 보관함에 새 버전
  POST /api/split/audacity  {"file", "draft"}  → 목소리 · 연주 · 악보 멜로디(악보를 소리로) 3트랙을 새 Audacity 창으로 (합치면 바꿔 부른 곡)

곡 하나씩
  POST /api/song/save       {"file"}  임시 보관함 곡 → 구글 드라이브 music 폴더
  POST /api/song/rename     {"file", "title"}  목록에 보이는 제목만 바꾼다 (파일 이름 · 임시저장 · 편곡은 그대로 이어진다)
  POST /api/song/delete     {"file"}  임시 보관함 곡은 지우고, 드라이브 곡은 data/trash 로 옮긴다 (되살릴 수 있게)
"""
import hashlib
import json
import os
import shutil
import subprocess
import queue
import re
import sys
import threading
import traceback
import uuid
from datetime import datetime
from functools import lru_cache
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

import time

from studio import arrange, audacity, catalog, engines, lyria4, melody, openutau, original, score, synth, usage
from studio.engines import MUSIC, STAGE, Stop

ROOT = Path(__file__).resolve().parent
HOST = os.environ.get("MAKEMUSIC_HOST", "127.0.0.1")
PORT = int(os.environ.get("MAKEMUSIC_PORT", "8774"))
JOBS_FILE, SONGS_FILE = ROOT / "data" / "jobs.json", ROOT / "data" / "songs.json"
DRAFTS, TRASH = ROOT / "data" / "drafts", ROOT / "data" / "trash"
SPLIT = ROOT / "data" / "split"  # 파일로 나누기 결과 (곡마다 draft_key 폴더, 최근 3묶음)
ARR = ROOT / "data" / "audacity"  # 편곡 트랙 · 내보내기 폴더 · 편곡 설정 (곡마다 draft_key 폴더)
AUDIO = {".mp3": "audio/mpeg", ".wav": "audio/wav", ".m4a": "audio/mp4"}
lock = threading.RLock()
todo = queue.Queue()


def load(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


jobs = load(JOBS_FILE, [])
songs = load(SONGS_FILE, {})


def find(job_id):
    return next((j for j in jobs if j["id"] == job_id), None)


def update(job, **kw):
    with lock:
        job.update(kw)
        save(JOBS_FILE, jobs)


def auto_title(topic, n=20):
    """제목이 비었을 때 설명에서 제목 뽑기. 'Style:' 같은 머리표 · 마크다운 · 쉼표 뒤 설명은 버리고 낱말 단위로 자른다."""
    t = re.sub(r"[*#`>]+", " ", topic or "")
    t = re.sub(r"^\s*(style|스타일)\s*[:：]?\s*", "", t, flags=re.I)
    line = next((l.strip() for l in t.splitlines() if l.strip()), "")
    line = re.split(r"[,.;!?·，]", line)[0].strip()
    if len(line) <= n:
        return line
    cut = line[:n + 1].rsplit(" ", 1)[0].strip()
    return cut if cut else line[:n].strip()


def worker():
    while True:
        job = find(todo.get())
        if not job or job["status"] != "queued":
            continue
        spec = job["spec"]
        try:
            update(job, status="running", step="준비하는 중", error="")
            if not job.get("stage"):
                engines.check_drive()
            if not spec["lyrics"] and spec["voice"] != "none" and not job.get("aiedit"):
                update(job, step="가사 쓰는 중")
                title, lyrics = engines.write_lyrics(job["topic"], spec)
                update(job, spec={**spec, "lyrics": lyrics, "title": spec["title"] or title})
            if not job["spec"]["title"]:
                update(job, spec={**job["spec"], "title": auto_title(job["topic"]) or catalog.GENRES[spec["genre"]]["label"] + " 연주곡"})
            update(job, step="브라우저 여는 중" if spec["engine"] in ("suno", "flowmusic") else "시작하는 중")
            files = engines.RUN[spec["engine"]](job, lambda **kw: update(job, **kw))
            urls = job.get("urls") or []
            with lock:
                for i, f in enumerate(files):  # Suno 는 받은 순서가 곡 주소 순서와 같다. 링크만 남긴 .md 는 첫 곡
                    songs[("stage/" if job.get("stage") else "") + f] = {"spec": job["spec"], "labels": catalog.labels(job["spec"]) + ([job["aiedit"]["label"]] if job.get("aiedit") else []),
                                                                         "url": urls[min(i, len(urls) - 1)] if urls else "",
                                                                         **{k: job[k] for k in ("lyria", "flow") if job.get(k)}}
                save(SONGS_FILE, songs)
            update(job, status="done", step="", files=files)
        except Stop as e:
            update(job, status="failed", error=str(e))
        except Exception as e:
            traceback.print_exc()
            update(job, status="failed", error=f"예상하지 못한 문제: {e}")


@lru_cache(maxsize=2000)
def duration(path, size, mtime):
    import subprocess

    import imageio_ffmpeg
    r = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-i", path], capture_output=True)
    m = re.search(rb"Duration: (\d+):(\d+):([\d.]+)", r.stderr)
    return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) if m else 0


@lru_cache(maxsize=2000)
def note_file(path, mtime):
    """Suno 링크·가사를 적어 둔 .md 읽기."""
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    i = text.find("\n[")
    return {"links": re.findall(r"https://suno\.com/song/[\w-]+", text), "lyrics": text[i:].strip() if i >= 0 else ""}


def draft_key(fid):
    return hashlib.sha1(fid.encode("utf-8")).hexdigest()[:16]


def library():
    """드라이브 music 폴더 + 임시 보관함. 임시 보관함 곡의 이름 앞에는 stage/ 를 붙여 구분한다."""
    if not MUSIC.is_dir():
        return None
    out = shelf(MUSIC, "")
    if STAGE.is_dir():
        out += shelf(STAGE, "stage/")
    return sorted(out, key=lambda s: (s["saved"], -s["t"]))


def shelf(folder, prefix):
    files = {p.name: p for p in folder.iterdir() if p.suffix.lower() in {*AUDIO, ".md"}}
    out = []
    for name, p in files.items():
        st = p.stat()
        is_note = p.suffix.lower() == ".md"
        if is_note and any(p.stem + ext in files for ext in AUDIO):
            continue
        fid = prefix + name
        meta = songs.get(fid, {})
        md = files.get(p.stem + ".md")
        note = note_file(str(md), md.stat().st_mtime) if md else {"links": [], "lyrics": ""}
        if is_note and not note["links"]:
            continue
        m = re.match(r"(\d{4}-\d\d-\d\d) (.+)", p.stem)
        out.append({"file": fid, "src": ("stage/" if prefix else "music/") + name, "saved": not prefix,
                    "draft": (DRAFTS / f"{draft_key(fid)}.json").is_file(),
                    "title": meta.get("title") or (meta.get("spec") or {}).get("title") or (m[2] if m else p.stem),
                    "date": m[1] if m else datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d"), "t": st.st_mtime,
                    "audio": not is_note, "seconds": 0 if is_note else duration(str(p), st.st_size, st.st_mtime),
                    "labels": meta.get("labels", []), "spec": meta.get("spec"), "url": meta.get("url") or (note["links"] or [""])[0],
                    "lyrics": meta.get("spec", {}).get("lyrics") or note["lyrics"], "links": note["links"],
                    "plan": (meta.get("lyria") or {}).get("plan", ""), "chain": bool(lyria4.chain_of(meta)), "flow": (meta.get("flow") or {}).get("url", "")})
    return out


def read_spec(b):
    """화면에서 온 값 검사 → 빠진 항목은 첫 번째 값."""
    s = b.get("spec") if isinstance(b.get("spec"), dict) else {}
    spec = {k: s.get(k) if s.get(k) in t else next(iter(t)) for k, t in catalog.KINDS.items()}
    for k, n in (("title", 60), ("lyrics", 5000), ("extra", 300), ("melody", 1500), ("parent", 200)):
        spec[k] = str(s.get(k) or "").strip()[:n]
    spec["seconds"] = s.get("seconds") if s.get("seconds") in (60, 120, 180) else 120
    spec["seed"] = s.get("seed") if isinstance(s.get("seed"), int) and 0 < s["seed"] < 2 ** 31 else 0
    if spec["engine"] == "local":
        spec["voice"] = "none"
    if spec["voice"] == "none":
        spec["lyrics"] = ""
    return spec


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(ROOT), **kw)

    def log_message(self, fmt, *args):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def send_json(self, code, data):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_download(self, fp, name):
        """파일을 「다운로드」로 보낸다 (브라우저가 재생하지 않고 저장)."""
        if not fp.is_file():
            return self.send_error(404)
        name = re.sub(r'[\\/:*?"<>|\r\n]', "", name)[:120] or fp.name
        kind = {".txt": "text/plain; charset=utf-8", ".mid": "audio/midi", ".wav": "audio/wav", ".musicxml": "application/vnd.recordare.musicxml+xml"}.get(fp.suffix, "application/octet-stream")
        size = fp.stat().st_size
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(size))
        plain = fp.name if fp.name.isascii() else "download" + fp.suffix  # 헤더는 latin-1 만 (한글 이름은 filename* 로)
        self.send_header("Content-Disposition", f"attachment; filename=\"{plain}\"; filename*=UTF-8''{quote(name)}")
        self.end_headers()
        try:
            with open(fp, "rb") as f:
                shutil.copyfileobj(f, self.wfile, 1 << 16)
        except ConnectionError:
            pass

    def send_audio(self, name, base=MUSIC):
        """앞뒤 이동이 되도록 Range 로 보낸다."""
        fp = base / name
        if "/" in name or "\\" in name or ":" in name or fp.suffix.lower() not in AUDIO or not fp.is_file():
            return self.send_error(404)
        size = fp.stat().st_size
        m = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
        start, end = (int(m[1]), min(int(m[2] or size - 1), size - 1)) if m else (0, size - 1)
        if start > end:
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{size}")
            self.send_header("Content-Length", "0")
            return self.end_headers()
        self.send_response(206 if m else 200)
        self.send_header("Content-Type", AUDIO[fp.suffix.lower()])
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if m:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        with open(fp, "rb") as f:
            f.seek(start)
            left = end - start + 1
            try:
                while left > 0 and (chunk := f.read(min(1 << 16, left))):
                    self.wfile.write(chunk)
                    left -= len(chunk)
            except ConnectionError:
                pass

    def do_GET(self):
        path = unquote(urlparse(self.path).path)
        if path == "/api/state":
            with lock:
                active = [j for j in jobs if j["status"] != "done"]
                done = [j["id"] for j in jobs if j["status"] == "done"]
                staged = [j["id"] for j in jobs if j["status"] == "done" and j.get("stage")]
            return self.send_json(200, {"catalog": catalog.public(), "songs": library(), "jobs": active, "done": done, "staged": staged, "folder": str(MUSIC),
                                         "features": ["aiedit", "rename", "usage"]})  # 화면이 옛 서버를 알아보게
        if path == "/api/usage":  # 제미나이 사용료 · 남은 돈(어림)
            return self.send_json(200, usage.summary())
        if path == "/api/draft":
            fid = parse_qs(urlparse(self.path).query).get("file", [""])[0]
            d = load(DRAFTS / f"{draft_key(fid)}.json", None)
            return self.send_json(200, {"draft": d and with_previews(d, draft_key(fid))})
        if path == "/api/audacity":
            fid = parse_qs(urlparse(self.path).query).get("file", [""])[0]
            return self.send_json(200, audacity_state(fid))
        if path == "/api/openutau":
            try:
                return self.send_json(200, openutau.singers())
            except openutau.Missing as e:
                return self.send_json(200, {"singers": [], "phonemizers": [], "folder": str(openutau.SINGERS), "error": str(e)})
        m = re.fullmatch(r"/ou/([0-9a-f]{16})/(\d{8}-\d{6})/(vocal|inst|mix|ustx)", path)
        if m:
            return self.send_download(ARR / m[1] / m[2] / OU_FILES[m[3]], parse_qs(urlparse(self.path).query).get("name", [OU_FILES[m[3]]])[0])
        m = re.fullmatch(r"/arr/([0-9a-f]{16})/(mix\.mp3)", path)
        if m:
            return self.send_audio(m[2], ARR / m[1])
        if path.startswith("/music/"):
            return self.send_audio(path[7:])
        if path.startswith("/stage/"):
            return self.send_audio(path[7:], STAGE)
        m = re.fullmatch(r"/draft/([0-9a-f]{16})/(\w+\.mp3)", path)
        if m:
            g = re.fullmatch(r"g(\d+)\.mp3", m[2])
            if g and not fresh(m[1], int(g[1])):  # 목소리 넣기 전에 만든 미리듣기면 지금 다시 만든다
                d = load(DRAFTS / f"{m[1]}.json", None)
                if d and int(g[1]) < len(d["groups"]):
                    try:
                        with LOCK_PREVIEW:
                            fresh(m[1], int(g[1])) or make_preview(d, m[1], int(g[1]))
                    except Exception as e:
                        print("미리듣기 다시 만들기 실패:", e)
            return self.send_audio(m[2], DRAFTS / m[1])
        m = re.fullmatch(r"/split/([0-9a-f]{16})/([0-9a-f]{12})/(lyrics\.txt|score\.mid|score\.musicxml|vocal\.wav|inst\.wav|melody\.wav)", path)
        if m:
            return self.send_download(SPLIT / m[1] / m[2] / m[3], parse_qs(urlparse(self.path).query).get("name", [m[3]])[0])
        m = re.fullmatch(r"/melody/(\d{17})/(\d\.mp3)", path)
        if m:
            return self.send_audio(m[2], melody.ROOT / m[1])
        if path == "/" or re.fullmatch(r"/assets/[\w.-]+", path):
            return super().do_GET()
        return self.send_error(404)

    def do_HEAD(self):
        self.send_error(405)

    def do_POST(self):
        # 다른 웹사이트가 몰래 노래 만들기를 누르지 못하게
        origin = self.headers.get("Origin")
        if origin and urlparse(origin).netloc != self.headers.get("Host"):
            return self.send_json(403, {"error": "이 화면에서만 쓸 수 있어요"})
        if self.path.startswith("/api/split/stem?"):  # 고친 목소리 · 연주 소리 파일 (본문 = 파일 그대로)
            q = parse_qs(urlparse(self.path).query)
            n = int(self.headers.get("Content-Length") or 0)
            if not 0 < n <= 400_000_000:
                return self.send_json(400, {"error": "소리 파일이 없거나 너무 커요 (400MB 까지)"})
            data = self.rfile.read(n)
            arg = lambda k: q.get(k, [""])[0]
            try:
                return self.send_json(201, import_stem(arg("file"), arg("kind"), arg("name"), data, arg("sig")))
            except Stop as e:
                return self.send_json(400, {"error": str(e)})
        if self.path.startswith("/api/openutau/install?"):  # 음원 .zip (본문 = 파일 그대로)
            name = parse_qs(urlparse(self.path).query).get("name", ["voice.zip"])[0]
            n = int(self.headers.get("Content-Length") or 0)
            if not 0 < n <= 2_000_000_000:
                return self.send_json(400, {"error": "음원 파일이 없거나 너무 커요 (2GB 까지)"})
            try:
                made = openutau.install(name, self.rfile.read(n))
                return self.send_json(201, {"installed": made, **openutau.singers()})
            except openutau.Missing as e:
                return self.send_json(400, {"error": str(e)})
        try:
            b = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            assert isinstance(b, dict)
        except (ValueError, AssertionError):
            return self.send_json(400, {"error": "잘못된 요청이에요"})
        topic = str(b.get("topic") or "").strip()[:500]
        try:
            if self.path == "/api/lyrics":
                if not topic:
                    raise Stop("어떤 노래인지 먼저 적어 주세요")
                title, lyrics = engines.write_lyrics(topic, read_spec(b))
                return self.send_json(200, {"title": title, "lyrics": lyrics})
            if self.path == "/api/make":
                spec = read_spec(b)
                if spec["voice"] != "none" and not spec["lyrics"] and not topic:
                    raise Stop("가사를 쓰거나, 어떤 노래인지 한 줄 적어 주세요")
                engines.check_drive()
                job = {"id": uuid.uuid4().hex[:10], "status": "queued", "step": "", "error": "", "topic": topic, "spec": spec,
                       "labels": catalog.labels(spec), "created": datetime.now().isoformat(timespec="seconds")}
                with lock:
                    jobs.append(job)
                    del jobs[:-200]
                    save(JOBS_FILE, jobs)
                todo.put(job["id"])
                return self.send_json(201, job)
            if self.path == "/api/edit/fit":
                original, draft = str(b.get("original") or "")[:5000], str(b.get("lyrics") or "").strip()[:5000]
                if not original.strip() or not draft:
                    raise Stop("원래 가사와 고친 가사가 모두 있어야 맞출 수 있어요")
                return self.send_json(200, {"lyrics": engines.fit_lyrics(original, draft)[:5000]})
            if self.path == "/api/edit/melodies":
                spec = read_spec(b)
                lyrics = str((b.get("spec") or {}).get("lyrics") or "")[:5000] if isinstance(b.get("spec"), dict) else ""
                exclude = [str(x)[:8] for x in b.get("exclude") or [] if isinstance(x, str)][:200]
                try:
                    batch, items = melody.candidates(spec, lyrics, most=8 if b.get("part") else 4, exclude=exclude)
                except ValueError as e:
                    raise Stop(str(e)) from None
                return self.send_json(200, {"batch": batch, "items": items})
            if self.path == "/api/edit/save":
                return self.send_json(201, make_edit(b))
            if self.path == "/api/aiedit":
                return self.send_json(201, ai_edit(b))
            if self.path == "/api/usage/budget":
                try:
                    usage.set_budget(b)
                except ValueError as e:
                    raise Stop(f"잔액 · 날짜를 알아보지 못했어요 ({e})") from None
                return self.send_json(200, usage.summary())
            if self.path == "/api/draft/save":
                return self.send_json(200, save_draft(b))
            if self.path == "/api/draft/listen":
                return self.send_json(200, listen_draft(str(b.get("file") or "")))
            if self.path == "/api/draft/keep":
                return self.send_json(201, {"file": keep_draft(str(b.get("file") or ""), str(b.get("title") or "").strip())})
            if self.path == "/api/split/audacity":
                try:
                    return self.send_json(200, split_to_audacity(str(b.get("file") or ""), b.get("draft")))
                except audacity.Missing as e:
                    raise Stop(str(e)) from None
            if self.path == "/api/openutau/voice":
                try:
                    return self.send_json(200, openutau_voice(str(b.get("file") or ""), b.get("draft"), str(b.get("singer") or ""),
                                                              str(b.get("phonemizer") or ""), bool(b.get("send", True))))
                except audacity.Missing as e:
                    raise Stop(str(e)) from None
            if self.path == "/api/split/score":
                return self.send_json(200, import_score(b))
            if self.path == "/api/split":
                return self.send_json(200, split_song(str(b.get("file") or ""), b.get("draft")))
            if self.path == "/api/draft/delete":
                drop_draft(str(b.get("file") or ""))
                return self.send_json(200, {"ok": True})
            if self.path.startswith("/api/audacity/"):
                try:
                    return self.send_json(200, audacity_post(self.path[14:], b))
                except (Stop, audacity.Missing) as e:
                    raise Stop(str(e)) from None
                except Exception as e:
                    traceback.print_exc()
                    return self.send_json(500, {"error": f"편곡 · Audacity 작업 중 예상하지 못한 문제: {e}"})
            if self.path == "/api/song/save":
                return self.send_json(200, {"file": keep_song(str(b.get("file") or ""))})
            if self.path == "/api/song/rename":
                return self.send_json(200, {"title": rename_song(str(b.get("file") or ""), b.get("title"))})
            if self.path == "/api/song/delete":
                drop_song(str(b.get("file") or ""))
                return self.send_json(200, {"ok": True})
            if self.path in ("/api/retry", "/api/dismiss"):
                with lock:
                    job = find(b.get("id"))
                    if not job or job["status"] not in ("failed", "queued"):
                        raise Stop("이미 끝났거나 만드는 중인 노래예요")
                    if self.path == "/api/dismiss":
                        jobs.remove(job)
                        save(JOBS_FILE, jobs)
                    elif job["status"] == "failed":
                        update(job, status="queued", error="")
                        todo.put(job["id"])
                return self.send_json(200, {"ok": True})
        except Stop as e:
            return self.send_json(400, {"error": str(e)})
        return self.send_error(404)


def resolve(fid):
    """곡 이름 → 실제 파일. 드라이브 music 폴더나 임시 보관함 안의 파일만."""
    stage = fid.startswith("stage/")
    name = fid[6:] if stage else fid
    if not name or "/" in name or "\\" in name or ":" in name or name.startswith("."):
        raise Stop("곡을 찾지 못했어요. 목록을 새로 고친 뒤 다시 눌러 주세요")
    path = (STAGE if stage else MUSIC) / name
    if not path.is_file():
        raise Stop("곡을 찾지 못했어요. 목록을 새로 고친 뒤 다시 눌러 주세요")
    return path, stage


def song_info(fid):
    """편집할 원곡."""
    resolve(fid)
    return next((s for s in library() or [] if s["file"] == fid), {"file": fid, "title": Path(fid).stem, "url": ""})


def keep_song(fid):
    """임시 보관함 곡 → 드라이브 music 폴더. 같은 이름이 있으면 번호를 붙인다."""
    path, stage = resolve(fid)
    if not stage:
        raise Stop("이미 구글 드라이브 music 폴더에 있는 곡이에요")
    engines.check_drive()
    out, n = MUSIC / path.name, 1
    while out.exists():
        n += 1
        out = MUSIC / f"{path.stem} {n}{path.suffix}"
    shutil.move(str(path), out)
    with lock:
        if fid in songs:
            songs[out.name] = songs.pop(fid)
            save(SONGS_FILE, songs)
    return out.name


def rename_song(fid, title):
    """목록 제목 바꾸기. 파일 이름은 그대로 두어 임시저장 · 편곡 · 편집본 기록이 끊기지 않게 한다."""
    resolve(fid)
    title = re.sub(r"\s+", " ", str(title or "")).strip()[:60]
    if not title:
        raise Stop("제목을 적어 주세요")
    with lock:
        meta = songs.setdefault(fid, {})
        meta["title"] = title
        if isinstance(meta.get("spec"), dict):
            meta["spec"] = {**meta["spec"], "title": title}
        save(SONGS_FILE, songs)
    return title


def drop_song(fid):
    """임시 보관함 곡은 지우고, 드라이브 곡(과 같은 이름의 링크 .md)은 data/trash 로 옮긴다."""
    path, stage = resolve(fid)
    if stage:
        path.unlink()
    else:
        TRASH.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S ")
        for p in [path] + [path.with_suffix(".md")] * (path.suffix.lower() in AUDIO and path.with_suffix(".md").is_file()):
            shutil.move(str(p), TRASH / (stamp + p.name))
    with lock:
        if songs.pop(fid, None) is not None:
            save(SONGS_FILE, songs)
    drop_draft(fid)


# ── 문단별 편집 임시저장 ──
def clean_draft(d):
    """화면에서 온 임시저장 검사: 문단 묶음(groups)과 곡 순서(order)."""
    if not isinstance(d, dict) or not isinstance(d.get("groups"), list) or not 0 < len(d["groups"]) <= 60:
        raise Stop("임시저장할 내용이 잘못됐어요")
    groups = []
    for g in d["groups"]:
        g = g if isinstance(g, dict) else {}
        m = g.get("melody") if isinstance(g.get("melody"), dict) else None
        if m:
            m = {"name": str(m.get("name") or "")[:40], "prompt": str(m.get("prompt") or "")[:400], "notes": str(m.get("notes") or "")[:200],
                 "shape": int(m.get("shape") or 0) if str(m.get("shape") or 0).isdigit() else 0,
                 "seed": int(m.get("seed") or 0) if str(m.get("seed") or 0).isdigit() else 0,
                 "key": int(m.get("key") or 60) if str(m.get("key") or 60).isdigit() else 60,
                 "rhythm": int(m.get("rhythm") or 0) if str(m.get("rhythm") or 0).isdigit() else 0}
            if isinstance(g.get("melody", {}).get("lines"), list):  # 고친 악보 파일에서 온 멜로디 (줄마다 음표, 안 고친 줄은 None)
                m["lines"] = [score_line(x) for x in g["melody"]["lines"][:60]]
                m["tag"] = str(g["melody"].get("tag") or "")[:20]
        groups.append({"name": str(g.get("name") or "")[:40], "orig": str(g.get("orig") or "")[:3000], "lyrics": str(g.get("lyrics") or "")[:3000],
                       "count": int(g.get("count") or 1) if str(g.get("count") or 1).isdigit() else 1,
                       "melody": m, "saved": bool(g.get("saved")), "t": int(g.get("t") or 0) if str(g.get("t") or 0).isdigit() else 0})
    order = [i for i in d.get("order") or [] if isinstance(i, int) and 0 <= i < len(groups)][:200]
    return {"groups": groups, "order": order or list(range(len(groups))), "spec": read_spec({"spec": d.get("spec")}),
            "title": str(d.get("title") or "")[:60], "updated": datetime.now().isoformat(timespec="seconds")}


def score_line(x):
    """[[시작, 길이, midi, [[시각, midi]...]]...] 검사 (줄 길이에 대한 비율). 없거나 잘못되면 None."""
    try:
        out = [[float(t), float(d), float(m), [[float(a), float(b)] for a, b in (p or [])[:50]]] for t, d, m, p in x[:300]]
    except (TypeError, ValueError):
        return None
    ok = [n for n in out if -1 < n[0] < 3 and 0 < n[1] < 3 and 20 <= n[2] <= 110]
    return ok or None


def lines_of(text):
    return [l.strip() for l in text.splitlines() if l.strip() and not re.fullmatch(r"\[.*\]", l.strip())]


LOCK_PREVIEW = threading.Lock()
SUNG = 11  # 미리듣기 형식 번호. 3 = 원곡 위에 고친 줄만 바꿔 부름, 5 = 줄을 끊지 않고 한 번에 노래로 바꿈 + 목소리 다듬기 · 반주 살짝 줄임 (또렷하게). 이보다 오래된 미리듣기는 다시 만든다.


def original_path(draft):
    """원곡 소리 파일 (없으면 None — 링크만 있는 Suno 곡)."""
    try:
        path, _ = resolve(draft.get("file") or "")
    except Stop:
        return None
    return path if path.suffix.lower() in AUDIO else None


def applied(draft, also=None):
    """미리듣기에 넣을 문단: 임시저장한 문단 (+ 지금 저장하는 문단)."""
    return [j for j, g in enumerate(draft["groups"]) if g.get("saved") or j == also]


def make_preview(draft, key, i):
    """문단 미리듣기. 원곡을 그 문단 자리만큼 틀고, 고친 줄만 원곡 멜로디로 바꿔 부른다.
    원곡을 쓸 수 없으면(링크만 있는 곡 · Gemini 키 없음 등) 예전처럼 이 컴퓨터 연주로."""
    grp = draft["groups"][i]
    path, why = original_path(draft), "원곡 소리 파일이 없어요"
    if path and draft["spec"].get("voice") != "none":
        try:
            span = original.span_of(key, path, draft, i)
            audio = original.render(key, path, draft, applied(draft, i), span)
            melody.save_audio(audio, DRAFTS / key / f"g{i}.mp3", grp["name"])
            (DRAFTS / key / f"g{i}.v").write_text(str(SUNG), encoding="utf-8")
            return "original", ""
        except original.Unavailable as e:
            why = str(e)
    audio = melody.section_audio(draft["spec"], grp["name"], lines_of(grp["lyrics"]), grp["melody"])
    melody.save_audio(audio, DRAFTS / key / f"g{i}.mp3", grp["name"])
    (DRAFTS / key / f"g{i}.v").write_text(str(SUNG), encoding="utf-8")
    return "synth", why


def fresh(key, i):
    v = DRAFTS / key / f"g{i}.v"
    return (DRAFTS / key / f"g{i}.mp3").is_file() and v.is_file() and v.read_text(encoding="utf-8").strip() == str(SUNG)


def with_previews(draft, key):
    for i, g in enumerate(draft["groups"]):
        f = DRAFTS / key / f"g{i}.mp3"
        if g.get("saved") and not fresh(key, i):
            try:
                make_preview(draft, key, i)
            except Exception as e:
                print("미리듣기 다시 만들기 실패:", e)
        g["preview"] = f"draft/{key}/g{i}.mp3?t={int(f.stat().st_mtime)}" if g.get("saved") and f.is_file() else ""
    return draft


def save_draft(b):
    fid = str(b.get("file") or "")
    resolve(fid)
    draft = clean_draft(b.get("draft"))
    draft["file"] = fid
    key = draft_key(fid)
    out = {"draft": draft, "preview": ""}
    g = b.get("group")
    if isinstance(g, int) and 0 <= g < len(draft["groups"]):
        with LOCK_PREVIEW:
            out["mode"], out["why"] = make_preview(draft, key, g)
        out["preview"] = f"draft/{key}/g{g}.mp3?t={int(datetime.now().timestamp())}"
    save(DRAFTS / f"{key}.json", draft)
    out["draft"] = with_previews(draft, key)
    from studio import sing
    out["warn"] = sing.TTS_WARN
    return out


def listen_draft(fid):
    """모든 문단을 곡 순서대로 이어 붙인 미리듣기."""
    key = draft_key(fid)
    draft = load(DRAFTS / f"{key}.json", None)
    if not draft:
        raise Stop("임시저장한 문단이 없어요")
    audio, mode, why = whole(draft, key)
    melody.save_audio(audio, DRAFTS / key / "all.mp3", draft.get("title") or "미리듣기")
    from studio import sing
    return {"url": f"draft/{key}/all.mp3?t={int(datetime.now().timestamp())}", "mode": mode, "why": why, "warn": sing.TTS_WARN}


def whole(draft, key):
    """곡 전체: 원곡에 임시저장한 문단을 모두 바꿔 넣은 소리 (원곡 템포 · 반주 그대로)."""
    path, why = original_path(draft), "원곡 소리 파일이 없어요"
    if path and draft["spec"].get("voice") != "none":
        try:
            with LOCK_PREVIEW:
                return original.render(key, path, draft, applied(draft)), "original", ""
        except original.Unavailable as e:
            why = str(e)
    parts = [melody.section_audio(draft["spec"], draft["groups"][i]["name"], lines_of(draft["groups"][i]["lyrics"]), draft["groups"][i]["melody"])
             for i in draft["order"]]
    return melody.join(parts), "synth", why


# ── 파일로 나누기 ──
SPLIT_FILES = (("lyrics", "lyrics.txt", "가사", ".txt"), ("score", "score.mid", "악보", ".mid"), ("xml", "score.musicxml", "악보", ".musicxml"),
               ("vocal", "vocal.wav", "목소리", ".wav"), ("inst", "inst.wav", "연주", ".wav"), ("melody", "melody.wav", "악보 멜로디", ".wav"))


def write_pcm16(audio, path):
    """16비트 WAV (어디서나 열리고, 32비트보다 절반 크기)."""
    import wave
    import numpy as np
    x = np.clip(np.nan_to_num(audio), -1, 1)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(original.SR)
        w.writeframes((x * 32767).astype("<i2").tobytes())


def guide_melody(notes, n, kind="flute", db=-14):
    """악보 음표를 소리로 (Audacity 는 악보 파일을 소리로 읽지 못해서). 목소리와 같은 시각 · 길이, 작게."""
    import numpy as np
    y = np.zeros(n, np.float32)
    for t, d, m, _ in notes:
        a = int(t * synth.SR)
        if a >= n:
            continue
        x = synth.note(kind, int(round(m)), round(d, 2))
        y[a: a + len(x)] += x[: n - a]
    peak = float(np.abs(y).max()) or 1.0
    y *= 10 ** (db / 20) / peak
    return np.repeat(y[:, None], 2, 1)


def split_to_audacity(fid, d):
    """나눈 목소리 · 연주 · 악보 멜로디를 트랙 셋으로 새 Audacity 창에 연다. 목소리 + 연주 = 바꿔 부른 곡 그대로.
    편곡 탭의 재생 · 멈춤 · 가져오기가 이 창을 그대로 쓴다."""
    r = split_song(fid, d)
    key = draft_key(fid)
    src = SPLIT / key / r["files"]["vocal"]["url"].split("/")[2]
    folder = ARR / key / (datetime.now().strftime("%Y%m%d-%H%M%S"))
    folder.mkdir(parents=True, exist_ok=True)
    files = []
    for fname, label in (("vocal.wav", "목소리"), ("inst.wav", "연주"), ("melody.wav", "악보 멜로디")):
        dst = folder / f"{label}.wav"  # 파일 이름이 Audacity 트랙 이름
        shutil.copyfile(src / fname, dst)
        files.append(dst)
    export_dir(key).mkdir(parents=True, exist_ok=True)
    old = sorted(p for p in (ARR / key).iterdir() if p.is_dir() and re.fullmatch(r"\d{8}-\d{6}", p.name))[:-6]
    for p in old:  # 트랙 묶음은 최근 6개만 (편곡 탭과 같은 규칙)
        shutil.rmtree(p, ignore_errors=True)
    hwnd, title = audacity.open_tracks(files)
    import wave
    with wave.open(str(files[0])) as w:
        seconds = w.getnframes() / w.getframerate()
    sessions[key] = {"hwnd": hwnd, "title": title, "folder": str(folder), "seconds": seconds, "until": 0}
    save(SESSIONS, sessions)
    if not hwnd:
        raise Stop("Audacity 에 트랙을 보냈지만 새 창을 찾지 못했어요. Audacity 화면을 확인해 주세요.")
    return {"tracks": ["목소리", "연주", "악보 멜로디"], "export": str(export_dir(key)), "clean": r["clean"]}


# ── OpenUtau 목소리 ── 바꾼 가사가 붙은 MIDI 를 고른 음원(보이스뱅크)이 부르게 하고, 연주와 함께 Audacity 로
OU_FILES = {"vocal": "OpenUtau 목소리.wav", "inst": "연주.wav", "mix": "합친 곡.wav", "ustx": "OpenUtau 프로젝트.ustx"}


def openutau_voice(fid, d, singer, phonemizer="", send=True):
    """임시저장한 대로 나눈 악보(score.mid, 음표마다 가사) → OpenUtau 렌더 → 원곡 길이 · 크기에 맞춘 목소리.
    연주(원곡 − 원래 목소리)와 합친 곡도 만들고, send 면 「OpenUtau 목소리 · 연주」 두 트랙을 새 Audacity 창에 연다."""
    import numpy as np
    if not singer:
        raise Stop("목소리(음원)를 먼저 골라 주세요")
    r = split_song(fid, d)
    key = draft_key(fid)
    src = SPLIT / key / r["sig"]
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    folder = ARR / key / stamp
    folder.mkdir(parents=True, exist_ok=True)
    raw = folder / "openutau-raw.wav"
    old_vocal = original.read(src / "vocal.wav")
    from studio import reimport
    notes = reimport.read_score((src / "score.mid").read_bytes(), "score.mid")[0]
    midi = folder / "openutau-input.mid"  # 원래 가수가 이어 부른 빈틈은 메운 악보 (score.mid 는 그대로)
    original.write_midi(openutau.legato(notes, old_vocal, original.SR), midi, song_info(fid)["title"])
    try:
        info = openutau.render(midi, singer, phonemizer, raw, folder / OU_FILES["ustx"])
    except openutau.Missing as e:
        shutil.rmtree(folder, ignore_errors=True)
        raise Stop(str(e)) from None
    finally:
        midi.unlink(missing_ok=True)
    inst = original.read(src / "inst.wav")
    vocal = openutau.fit(raw, len(inst), original.SR, like=old_vocal)
    raw.unlink(missing_ok=True)
    write_pcm16(vocal, folder / OU_FILES["vocal"])  # 파일 이름이 Audacity 트랙 이름
    shutil.copyfile(src / "inst.wav", folder / OU_FILES["inst"])
    peak = np.abs(vocal).max(1)  # 합쳐서 0.97 을 넘을 곳은 새 목소리만 부드럽게 줄인다 (limit 은 모노 값으로 줄일 양을 잰다)
    gain = original.limit(peak, inst, None, None, 0, 0) / np.maximum(peak, 1e-9)
    write_pcm16(inst + vocal * np.minimum(gain, 1.0)[:, None], folder / OU_FILES["mix"])
    export_dir(key).mkdir(parents=True, exist_ok=True)
    old = sorted(p for p in (ARR / key).iterdir() if p.is_dir() and re.fullmatch(r"\d{8}-\d{6}", p.name))[:-6]
    for p in old:  # 트랙 묶음은 최근 6개만 (편곡 탭과 같은 규칙)
        shutil.rmtree(p, ignore_errors=True)
    title = title_of(song_info(fid)["title"])
    files = {k: {"url": f"ou/{key}/{stamp}/{k}?name={quote(f'{title} - {v}')}", "name": f"{title} - {v}"} for k, v in OU_FILES.items()}
    out = {"files": files, "singer": info.get("singer") or singer, "phonemizer": info.get("phonemizer") or "",
           "seconds": round(len(inst) / original.SR, 1), "export": str(export_dir(key)), "sent": False}
    if send:
        tracks = [folder / OU_FILES["vocal"], folder / OU_FILES["inst"]]
        hwnd, wtitle = audacity.open_tracks(tracks)
        sessions[key] = {"hwnd": hwnd, "title": wtitle, "folder": str(folder), "seconds": out["seconds"], "until": 0}
        save(SESSIONS, sessions)
        if not hwnd:
            raise Stop("Audacity 에 트랙을 보냈지만 새 창을 찾지 못했어요. Audacity 화면을 확인해 주세요.")
        out.update(sent=True, tracks=[p.stem for p in tracks])
    return out


def title_of(t):
    """파일 이름 · 악보 제목에 쓸 수 있게 (줄바꿈 · 쓸 수 없는 글자 빼기)."""
    return re.sub(r"\s+", " ", re.sub(r'[\\/:*?"<>|]', "", t or "")).strip() or "노래"


def split_song(fid, d):
    """임시저장한 대로(없으면 원곡 그대로) 가사 · 악보 · 목소리 · 연주 파일을 만든다. 같은 내용이면 만들어 둔 것을 다시 준다."""
    info = song_info(fid)
    draft = clean_draft(d)
    path = original_path({"file": fid})
    if not path:
        raise Stop("원곡 소리 파일이 없어(링크만 있는 곡) 목소리 · 연주로 나눌 수 없어요")
    if draft["spec"].get("voice") == "none":
        raise Stop("목소리 없는 연주곡이라 나눌 목소리가 없어요")
    key = draft_key(fid)
    dm = original.ROOT / key / "demucs.json"
    st = path.stat()
    body = [(g["name"], g["orig"], g["lyrics"] if g["saved"] else g["orig"], g["melody"] if g["saved"] else None, g["saved"]) for g in draft["groups"]]
    sig = hashlib.sha1(json.dumps([body, draft["order"], st.st_size, int(st.st_mtime), dm.stat().st_mtime if dm.is_file() else 0, SUNG, "score4"],
                                  ensure_ascii=False).encode("utf-8")).hexdigest()[:12]
    out = SPLIT / key / sig
    meta = out / "meta.json"
    if not meta.is_file():
        try:
            with LOCK_PREVIEW:
                r = original.split(key, path, draft)
        except original.Unavailable as e:
            raise Stop(str(e)) from None
        tmp = out.with_name(sig + ".part")
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True)
        text = "\n\n".join(f"[{draft['groups'][i]['name']}]\n{body[i][2].strip()}".strip() for i in draft["order"])
        (tmp / "lyrics.txt").write_text(text + "\n", encoding="utf-8-sig")  # 메모장에서도 한글이 깨지지 않게
        original.write_midi(r["notes"], tmp / "score.mid", info["title"])
        try:  # 오선 악보 (박자 · 조표를 짐작해 MusicXML 로) — 화면이 Verovio 로 그려 PDF 로 받는다
            xml, sheet = score.musicxml(r["notes"], catalog.bpm(draft["spec"]), title_of(info["title"]))
        except ValueError:
            xml, sheet = "", {}
        (tmp / "score.musicxml").write_text(xml, encoding="utf-8")
        write_pcm16(r["vocal"], tmp / "vocal.wav")
        write_pcm16(r["inst"], tmp / "inst.wav")
        write_pcm16(guide_melody(r["notes"], len(r["vocal"])), tmp / "melody.wav")
        (tmp / "meta.json").write_text(json.dumps({"clean": r["clean"], "notes": len(r["notes"]), "sheet": sheet}, ensure_ascii=False), encoding="utf-8")
        shutil.rmtree(out, ignore_errors=True)
        tmp.rename(out)
        old = sorted((p for p in (SPLIT / key).iterdir() if p.is_dir() and p != out), key=lambda p: p.stat().st_mtime)[:-2]
        for p in old:  # 최근 3묶음만 남긴다
            shutil.rmtree(p, ignore_errors=True)
    m = json.loads(meta.read_text(encoding="utf-8"))
    title = title_of(info["title"])
    files = {}
    for kind, fname, label, ext in SPLIT_FILES:
        name = f"{title} - {label}{ext}"
        files[kind] = {"url": f"split/{key}/{sig}/{fname}?name={quote(name)}", "name": name, "size": (out / fname).stat().st_size}
    return {"files": files, "sig": sig, "clean": m["clean"], "notes": m["notes"], "sheet": m.get("sheet") or {}, "title": title,
            "edited": sum(1 for g in draft["groups"] if g["saved"]), "upgrading": original.upgrading(key)}


# ── 고친 파일 다시 넣기 ── 가사(.txt)는 화면이 바로 문단에 넣고, 악보 · 목소리 · 연주는 여기서
def sheets_of(key):
    """이 곡에서 낸 악보들의 빠르기 · 첫 박 시각 (MusicXML 칸 → 초), 최근 것부터. 어느 것에서 받은 파일인지 모르니 모두 맞춰 본다."""
    metas = sorted((SPLIT / key).glob("*/meta.json"), key=lambda p: p.stat().st_mtime, reverse=True) if (SPLIT / key).is_dir() else []
    out = []
    for p in metas:
        sh = json.loads(p.read_text(encoding="utf-8")).get("sheet") or {}
        if "start" in sh and all((sh["tempo"], sh["start"]) != (o["tempo"], o["start"]) for o in out):
            out.append(sh)
    return out


def respace(text, syls):
    """새 음절들을 원래 줄의 띄어쓰기 · 문장부호 자리에 넣는다 (음절 수가 같을 때). 다르면 붙여 쓴다 (영어 단어 사이만 띄움)."""
    from studio import sing
    if len(sing.units(text)) == len(syls):
        it = iter(syls)
        return sing.UNIT.sub(lambda _: next(it), text)
    out = ""
    for u in syls:
        out += (" " if out and re.match(r"[A-Za-z]", u) and re.search(r"[A-Za-z]$", out) else "") + u
    return out


def import_score(b):
    """여러 번 낸 악보 가운데 이 파일과 가장 잘 맞는(바뀐 곳이 가장 적은) 박자 기록으로 읽는다."""
    key = draft_key(str(b.get("file") or ""))
    data = str(b.get("data") or "")
    if data.startswith("TVRo") or str(b.get("name") or "").lower().endswith((".mid", ".midi")):  # MIDI 는 시각이 그대로 적혀 있다
        return score_changes(b, {})
    sheets = sheets_of(key)
    if not sheets:
        raise Stop("이 곡의 악보를 낸 기록이 없어요. 「악보 편집용」을 다시 받아서 고친 뒤 넣어 주세요")
    return min((score_changes(b, sh) for sh in sheets), key=lambda r: (r["lost"], r["lines"], r["melody"]))


def score_changes(b, sheet):
    """고친 악보(.mid · .musicxml · .mxl) → 문단마다 바뀐 가사와 멜로디. 저장하지 않고 화면에 돌려주면, 화면이 문단 카드에 넣는다
    (들어 보고 「이 문단 임시저장」). 비교 기준은 b["draft"] = 받을 때와 같은 임시저장본. 곡에 처음 나오는 자리의 문단만 본다."""
    import base64
    from studio import reimport, sing
    fid, name = str(b.get("file") or ""), str(b.get("name") or "")[:200]
    try:
        data = base64.b64decode(str(b.get("data") or ""))
    except ValueError:
        data = b""
    if not data or len(data) > 20_000_000:
        raise Stop("악보 파일을 읽지 못했어요")
    draft = clean_draft(b.get("draft"))
    path = original_path({"file": fid})
    if not path:
        raise Stop("원곡 소리 파일이 없어(링크만 있는 곡) 악보를 다시 넣을 수 없어요")
    key = draft_key(fid)
    try:
        notes, kind = reimport.read_score(data, name, sheet.get("tempo") or sheet.get("bpm"), sheet.get("start", 0.0))
    except reimport.Bad as e:
        raise Stop(str(e)) from None
    rows = original.plan(draft)
    try:
        with LOCK_PREVIEW:
            s = original.song(key, path, [r[2] for r in rows])
    except original.Unavailable as e:
        raise Stop(str(e)) from None
    syl = []  # [Note, 가사 또는 None] — "+" 는 앞 음절에 이어 붙인다
    for t, d, m, lyr in notes:
        if lyr == "+" and syl:
            p = syl[-1][0]
            syl[-1][0] = original.Note(p[0], t + d - p[0], p[2], original.note_path(p) + [(t, m)])
        else:
            syl.append([original.Note(t, d, m), None if lyr in (None, "+") else lyr])
    # 줄 나누기: 받을 때 악보에 적힌 음절(기준)과 맞춘다. 음 개수가 같으면 차례대로, 다르면 시작이 가장 가까운 기준 음절의 줄로.
    # (MusicXML 은 박자 칸에 맞춰 시각이 조금 움직여서 줄 경계 근처 음을 줄 시간만 보고 나누면 옆 줄로 간다)
    base_of = lambda r: (lambda b: b[rows[r][1]] if rows[r][1] < len(b) else rows[r][2])(original.sung(draft["groups"][rows[r][0]]["lyrics"]))
    ref = {r: original.fit_notes(s.tune(r, melody.syllables(rows[r][2])), melody.syllables(base_of(r))) for r in range(len(rows))}
    if kind == "xml":  # 기준도 악보를 낼 때처럼 16분음표 칸에 맞춘다 — 그래야 고치지 않은 음이 똑같이 나온다
        bpm, st = float(sheet.get("tempo") or sheet.get("bpm")), float(sheet["start"])
        step, items = 60 / bpm / score.DIV, []
        for r, ns in ref.items():
            for n in ns:
                pts = [p for p in original.note_path(n) if n[0] - 1e-6 <= p[0] < n[0] + n[1]] or [(n[0], n[2])]
                for k, (pt, pm) in enumerate(pts):
                    end = pts[k + 1][0] if k + 1 < len(pts) else n[0] + n[1]
                    if end - pt > 0.02:
                        items.append((pt, end - pt, pm, (r, k == 0)))
        ref = {r: [] for r in ref}
        for a, ln, m, (r, head) in score.quantize(items, bpm, st):
            t, d = st + a * step, ln * step
            if not head and ref[r]:
                p = ref[r][-1]
                ref[r][-1] = original.Note(p[0], t + d - p[0], p[2], original.note_path(p) + [(t, m)])
            else:
                ref[r].append(original.Note(t, d, m))
    flat = sorted(((n[0], r) for r, ns in ref.items() for n in ns))
    by_row, lost = {r: [] for r in range(len(rows))}, 0
    for j, (n, lyr) in enumerate(syl):
        if len(syl) == len(flat):
            r = flat[j][1]
        else:
            t, r = min(flat, key=lambda x: abs(x[0] - n[0])) if flat else (0, None)
            if r is None or abs(t - n[0]) > 1.0:
                lost += 1
                continue
        by_row[r].append((n, lyr))
    tol = 0.06 if kind == "midi" else 0.02
    first, ended = {}, set()  # 묶음 → 처음 나오는 자리의 줄 행 번호들
    for r, (gi, k, _) in enumerate(rows):
        if k == 0 and gi in first:
            ended.add(gi)
        if gi not in ended:
            first.setdefault(gi, []).append(r)
    out, nlines, nmel = [], 0, 0
    tag = datetime.now().strftime("%H%M%S")
    for gi, occ in first.items():
        g = draft["groups"][gi]
        orig, base = original.sung(g["orig"]), original.sung(g["lyrics"])
        new, mel, hit = list(base), [None] * len(base), False
        for i, r in enumerate(occ[:len(base)]):
            imp = by_row[r]
            if not imp:
                continue
            a, b2 = s.times[r]
            lyr_changed = False
            if all(l for _, l in imp):
                got = [l for _, l in imp]
                if "".join(got) != "".join(sing.units(base[i])):
                    new[i], lyr_changed = respace(base[i], got), True
            mel_changed = len(imp) != len(ref[r]) or any(
                round(x[2]) != round(y[2]) or abs(x[0] - y[0]) > tol for (x, _), y in zip(imp, ref[r]))
            if mel_changed:
                k = max(b2 - a, 0.1)
                mel[i] = [[(n[0] - a) / k, n[1] / k, n[2], [[(pt - a) / k, pm] for pt, pm in original.note_path(n)]] for n, _ in imp]
                nmel += 1
            if lyr_changed or mel_changed:
                hit = True
                nlines += 1
        if hit:
            item = {"i": gi, "lyrics": "\n".join(new)}
            if any(mel):
                item["melody"] = {"name": "고친 악보 파일", "prompt": "melody: as edited in the score file, one note per syllable", "notes": "",
                                  "shape": 0, "seed": 0, "key": 60, "rhythm": 0, "tag": tag, "lines": mel}
            out.append(item)
    return {"groups": out, "lines": nlines, "melody": nmel, "notes": len(syl), "lost": lost, "kind": kind}


def import_stem(fid, kind, name, data, sig):
    """고친 목소리(또는 연주) 소리 + 나눌 때의 다른 쪽 → 새 버전을 임시 보관함에 (원곡은 그대로). 편집에서 이어서 고칠 수 있다."""
    import numpy as np
    if kind not in ("vocal", "inst") or not re.fullmatch(r"[0-9a-f]{12}", sig or ""):
        raise Stop("잘못된 요청이에요")
    ext = Path(name).suffix.lower()
    if ext not in {".wav", ".mp3", ".flac", ".ogg", ".m4a", ".aiff", ".aif", ".opus"} or not data:
        raise Stop("소리 파일(.wav · .mp3 · .flac 등)을 넣어 주세요")
    info = song_info(fid)
    key = draft_key(fid)
    other = SPLIT / key / sig / ("inst.wav" if kind == "vocal" else "vocal.wav")
    if not other.is_file():
        raise Stop("나눈 파일이 없어졌어요. 아이콘을 눌러 다시 나눈 뒤 넣어 주세요")
    up = SPLIT / key / "upload"
    shutil.rmtree(up, ignore_errors=True)
    up.mkdir(parents=True)
    src = up / f"in{ext}"
    src.write_bytes(data)
    try:
        x, y = original.read(src), original.read(other)
    except original.Unavailable:
        raise Stop("넣은 소리 파일을 읽지 못했어요") from None
    finally:
        shutil.rmtree(up, ignore_errors=True)
    diff = (len(x) - len(y)) / original.SR
    x = x[: len(y)] if len(x) >= len(y) else np.concatenate([x, np.zeros((len(y) - len(x), 2), np.float32)])
    mix = x + y
    peak = float(np.abs(mix).max())
    if peak > 0.99:
        mix *= 0.99 / peak
    label = "목소리" if kind == "vocal" else "연주"
    spec = {**(info.get("spec") or read_spec({})), "parent": fid}
    spec["title"] = nextver(title_of(info["title"]))[:60]
    spec["extra"] = (spec.get("extra", "") + f" · 고친 {label} 넣음").strip(" ·")[:300]
    STAGE.mkdir(parents=True, exist_ok=True)
    out = engines.free_path(spec["title"], ".mp3", STAGE)
    melody.save_audio(mix, out, spec["title"])
    with lock:
        songs["stage/" + out.name] = {"spec": spec, "labels": catalog.labels(spec) + [f"{label} 다시 넣음"], "url": info.get("url", "")}
        save(SONGS_FILE, songs)
    return {"file": "stage/" + out.name, "title": spec["title"], "diff": round(diff, 2)}


def keep_draft(fid, title):
    """지금까지 임시저장한 대로 곡 전체를 만들어 임시 보관함에 새 버전으로 (무료, 원곡은 그대로).
    임시저장은 남겨 두니 계속 고치고 다시 저장할 수 있다."""
    key = draft_key(fid)
    draft = load(DRAFTS / f"{key}.json", None)
    if not draft or not any(g.get("saved") for g in draft["groups"]):
        raise Stop("임시저장한 문단이 없어요. 문단을 고치고 「이 문단 임시저장」을 먼저 눌러 주세요")
    audio, mode, why = whole(draft, key)
    if mode != "original":
        raise Stop(f"원곡 위에 바꿔 부를 수 없어 새 버전을 만들지 않았어요 ({why}). 「편집본 만들기」를 써 주세요")
    return stage_version(fid, draft, audio, title, lambda g: g.get("saved"))


def stage_version(fid, draft, audio, title, use):
    """원곡에 바꾼 가사를 넣은 소리를 임시 보관함에 새 버전으로 (원곡 정보를 이어받는다)."""
    info = song_info(fid)
    spec = {**(info.get("spec") or read_spec({})), "parent": fid}
    spec["title"] = (title or nextver(info["title"]))[:60]
    spec["lyrics"] = "\n\n".join((f"[{draft['groups'][i]['name']}]\n" if draft["groups"][i]["name"] else "")
                                  + (draft["groups"][i]["lyrics"] if use(draft["groups"][i]) else draft["groups"][i]["orig"]) for i in draft["order"])
    STAGE.mkdir(parents=True, exist_ok=True)
    out = engines.free_path(spec["title"], ".mp3", STAGE)
    melody.save_audio(audio, out, spec["title"])
    with lock:
        songs["stage/" + out.name] = {"spec": spec, "labels": catalog.labels(spec) + ["가사 바꿔 부름"], "url": info.get("url", "")}
        save(SONGS_FILE, songs)
    return "stage/" + out.name


def nextver(title):
    m = re.match(r"(.*?)\s+v(\d+)$", title)
    return f"{m[1]} v{int(m[2]) + 1}" if m else f"{title} v2"


def drop_draft(fid):
    key = draft_key(fid)
    (DRAFTS / f"{key}.json").unlink(missing_ok=True)
    shutil.rmtree(DRAFTS / key, ignore_errors=True)


# ── 편곡 · Audacity 4 ──
SESSIONS = ARR / "sessions.json"
sessions = load(SESSIONS, {})  # draft_key → {"hwnd", "title", "folder", "seconds", "until"(재생이 끝날 시각, 멈춰 있으면 0)} — 서버를 다시 켜도 창을 이어서 다룬다
LOCK_ARR = threading.Lock()


def arr_file(key):
    return ARR / key / "arr.json"


def export_dir(key):
    return ARR / key / "내보내기"


def arr_draft(b):
    """화면에서 온 지금 편집 상태 (임시저장 전 가사도 그대로 편곡해 들려준다). 연주곡은 문단이 없다."""
    d = b.get("draft") if isinstance(b.get("draft"), dict) else {}
    if d.get("groups"):
        out = clean_draft(d)
    else:
        out = {"groups": [], "order": [], "spec": read_spec({"spec": d.get("spec")}), "title": str(d.get("title") or "")[:60]}
    out["seed"] = int(d.get("seed") or 0) if str(d.get("seed") or 0).isdigit() else 0
    return out


def audacity_state(fid):
    key = draft_key(fid)
    a = arrange.clean(load(arr_file(key), {}), 60)
    ses = sessions.get(key) or {}
    on = audacity.alive(ses.get("hwnd", 0))
    return {**audacity.status(), "arr": a, "default": arrange.DEFAULT, "desc": arrange.describe(a),
            "session": {"open": on, "title": ses.get("title", "") if on else "", "playing": on and ses.get("until", 0) > time.time()},
            "orig": bool(original_path({"file": fid})),  # 원곡 소리가 있으면 원곡을 그대로 쓰는 편곡 (템포 · 멜로디 원곡 그대로)
            "export": str(export_dir(key)), "options": {"bus": arrange.BUS_LABEL, "instruments": arrange.INSTRUMENTS,
                                                        "drums": arrange.DRUMS, "bass": arrange.BASSES}}


def render_arr(fid, draft, a, scope=None):
    """편곡 소리 → (믹스, 트랙들, 트랙 이름표). 원곡 소리가 있으면 원곡을 그대로 쓰고 고친 줄만 바꿔 부른다
    (원곡 반주 · 원곡 노래 · 바꾼 가사 3트랙 — 템포 · 멜로디가 원곡 그대로). 없으면 장르 synth 로 새로 연주한다."""
    path = original_path({"file": fid})
    if path and draft.get("groups") and draft["spec"].get("voice") != "none":
        key = draft_key(fid)
        try:
            with LOCK_PREVIEW:
                span = original.span_groups(key, path, draft, scope) if scope else None
                mix, tracks = original.stems(key, path, draft, list(range(len(draft["groups"]))), span)
            mix, tracks = arrange.original_song(mix, tracks, a)
            return mix, tracks, arrange.ORIG_LABEL
        except original.Unavailable as e:
            print(f"[편곡] 원곡으로 못 함 → synth: {e}", flush=True)
    with LOCK_ARR:
        mix, stems = arrange.song(draft, a, scope)
    return mix, stems, None


def open_in_audacity(fid, draft, a, scope=None):
    key = draft_key(fid)
    mix, stems, labels = render_arr(fid, draft, a, scope)
    folder = ARR / key / datetime.now().strftime("%Y%m%d-%H%M%S")
    original = None
    if a["original"]:
        path, _ = resolve(fid)
        original = path if path.suffix.lower() in AUDIO else None
    files = arrange.export_stems(folder, stems, original, labels)
    export_dir(key).mkdir(parents=True, exist_ok=True)
    old = sorted(p for p in (ARR / key).iterdir() if p.is_dir() and re.fullmatch(r"\d{8}-\d{6}", p.name))[:-6]
    for p in old:  # 트랙 묶음은 최근 6개만
        shutil.rmtree(p, ignore_errors=True)
    hwnd, title = audacity.open_tracks(files)
    sessions[key] = {"hwnd": hwnd, "title": title, "folder": str(folder), "seconds": len(mix) / synth.SR, "until": 0}
    save(SESSIONS, sessions)
    if not hwnd:
        raise Stop("Audacity 에 트랙을 보냈지만 새 창을 찾지 못했어요. Audacity 화면을 확인해 주세요.")
    names = labels or {b: arrange.BUS_LABEL[b] for b in synth.BUSES}
    return [names[b] for b in names if b in stems] + (["원곡"] if original else [])


def press(fid, action):
    """재생 · 멈춤은 같은 Space 라서, 이미 그 상태면 누르지 않는다."""
    key = draft_key(fid)
    ses = sessions.get(key)
    if not ses or not audacity.alive(ses.get("hwnd", 0)):
        raise Stop("아직 Audacity 로 연 편곡이 없어요. 「Audacity로 열기」를 먼저 눌러 주세요.")
    now = time.time()
    playing = ses["until"] > now
    if action == "play" and playing or action == "stop" and not playing:
        return "이미 " + ("재생 중" if playing else "멈춰 있어요")
    try:
        audacity.send(ses["hwnd"], action)
    except audacity.Missing as e:
        raise Stop(str(e)) from None
    if action in ("play", "stop"):
        ses["until"] = now + ses["seconds"] + 1 if action == "play" else 0
    elif action in ("rewind", "end") and playing:
        ses["until"] = now + (ses["seconds"] + 1 if action == "rewind" else 0)
    save(SESSIONS, sessions)
    return arrange.ACTIONS[action]


def audacity_post(what, b):
    fid = str(b.get("file") or "")
    resolve(fid)
    key = draft_key(fid)
    if what == "key":
        action = str(b.get("action") or "")
        if action not in audacity.KEYS:
            raise Stop("모르는 동작이에요")
        return {"did": [press(fid, action)], **audacity_state(fid)}
    if what == "folder":
        export_dir(key).mkdir(parents=True, exist_ok=True)
        if os.name == "nt":
            os.startfile(export_dir(key))
        elif shutil.which("xdg-open"):
            subprocess.Popen(["xdg-open", str(export_dir(key))])
        else:
            raise Stop(f"이 컴퓨터에서는 폴더 창을 열 수 없어요: {export_dir(key)}")
        return {"ok": True}
    if what == "import":
        return {"file": import_export(fid, str(b.get("title") or "").strip()[:60])}
    draft = arr_draft(b)
    names = [g["name"] or f"문단 {i + 1}" for i, g in enumerate(draft["groups"])]
    a = arrange.clean(b.get("arr") if isinstance(b.get("arr"), dict) else load(arr_file(key), {}), len(draft["groups"]))
    if what == "arr":
        save(arr_file(key), a)
        return audacity_state(fid)
    scope = [i for i in b.get("scope") or [] if isinstance(i, int) and 0 <= i < len(draft["groups"])] or None
    if what == "listen":
        return {"url": listen_arr(fid, draft, a, scope)}
    if what == "open":
        save(arr_file(key), a)
        tracks = open_in_audacity(fid, draft, a, scope)
        return {"did": [f"Audacity 에 트랙 {len(tracks)}개를 열었어요: {', '.join(tracks)}"], **audacity_state(fid)}
    if what != "prompt":
        raise Stop("모르는 요청이에요")
    text = str(b.get("text") or "").strip()[:500]
    if not text:
        raise Stop("Audacity 에 시킬 일을 적어 주세요")
    try:
        change, acts, scope2, reply = arrange.interpret(text, a, names, engines.claude)
    except ValueError as e:
        raise Stop(str(e)) from None
    if "reset" in acts:
        a = arrange.clean({}, len(draft["groups"]))
    a = arrange.merge(a, change, len(draft["groups"]))
    save(arr_file(key), a)
    did, url = [], ""
    for act in acts:
        try:
            if act == "open":
                tracks = open_in_audacity(fid, draft, a, scope2)
                did.append(f"Audacity 에 트랙 {len(tracks)}개를 열었어요 ({', '.join(tracks)})")
            elif act == "listen":
                url = listen_arr(fid, draft, a, scope2)
                did.append("브라우저로 들려줄게요")
            elif act in audacity.KEYS:
                if act == "play" and not audacity.alive((sessions.get(key) or {}).get("hwnd", 0)):
                    tracks = open_in_audacity(fid, draft, a, scope2)
                    did.append(f"Audacity 에 트랙 {len(tracks)}개를 열었어요")
                did.append(press(fid, act))
        except (Stop, audacity.Missing) as e:
            did.append(f"⚠ {e}")
            break
    return {"reply": reply, "did": did, "url": url, **audacity_state(fid)}


def listen_arr(fid, draft, a, scope=None):
    key = draft_key(fid)
    mix, _, _ = render_arr(fid, draft, a, scope)
    melody.save_audio(mix, ARR / key / "mix.mp3", (draft.get("title") or "편곡") + " 편곡")
    return f"arr/{key}/mix.mp3?t={int(time.time())}"


def import_export(fid, title):
    """내보내기 폴더에서 가장 최근 소리 파일 → mp3 로 임시 보관함에. 원곡 정보(장르 등)를 이어받는다."""
    key = draft_key(fid)
    folder = export_dir(key)
    found = sorted((p for p in folder.glob("*") if p.suffix.lower() in {".wav", ".mp3", ".flac", ".ogg", ".m4a", ".aiff", ".aif", ".opus"}),
                   key=lambda p: p.stat().st_mtime) if folder.is_dir() else []
    if not found:
        raise Stop(f"내보낸 파일이 없어요. Audacity 에서 「파일 → 내보내기 → 오디오 내보내기」로 이 폴더에 저장해 주세요: {folder}")
    src = found[-1]
    info = song_info(fid)
    spec = {**(info.get("spec") or read_spec({})), "parent": fid}
    spec["title"] = title or f"{info['title']} 편곡"
    spec["extra"] = (spec.get("extra", "") + " · Audacity 편곡").strip(" ·")[:300]
    STAGE.mkdir(parents=True, exist_ok=True)
    out = engines.free_path(spec["title"], ".mp3", STAGE)
    import subprocess

    import imageio_ffmpeg
    r = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-y", "-i", str(src), "-metadata", f"title={spec['title']}", "-b:a", "192k", str(out)],
                       capture_output=True)
    if r.returncode:
        raise Stop("내보낸 파일을 mp3 로 바꾸지 못했어요: " + r.stderr.decode("utf-8", "replace")[-200:])
    with lock:
        songs["stage/" + out.name] = {"spec": spec, "labels": catalog.labels(spec) + ["Audacity 편곡"], "url": ""}
        save(SONGS_FILE, songs)
    return "stage/" + out.name



AI_OPS = {"section": "구간 다시 만들기", "lyrics": "가사 바꾸기", "extend": "뒤로 늘리기", "prepend": "앞에 도입 붙이기",
          "stem": "악기 하나 바꾸기", "cover": "커버", "free": "말로 편집"}


def ai_edit(b):
    """Lyria 4 · Flow Music 편집 → 작업 줄에. 결과는 임시 보관함에 「제목 v2」로 (원곡은 그대로)."""
    fid = str(b.get("file") or "")
    src = song_info(fid)
    path, _ = resolve(fid)
    via = b.get("via") if b.get("via") in ("lyria4", "flowmusic") else "lyria4"
    op = b.get("op") if b.get("op") in AI_OPS else "free"
    num = lambda k, lo, hi: max(lo, min(hi, float(b.get(k) or 0)))
    a = {"op": op, "label": AI_OPS[op], "text": str(b.get("text") or "").strip()[:600], "src": fid}
    if op == "section":
        a["start"], a["end"] = num("start", 0, 600), num("end", 0, 600)
        if a["end"] - a["start"] < 1:
            raise Stop("끝 시각이 시작보다 1초 이상 뒤여야 해요")
    if op in ("extend", "prepend"):
        a["seconds"] = num("seconds", 5, 120)
    if op == "stem":
        a["stem"] = b.get("stem") if b.get("stem") in lyria4.STEMS else "drums"
        a["act"] = b.get("act") if b.get("act") in ("remove", "swap", "add", "rework") else "rework"
        if a["act"] in ("swap", "rework") and not a["text"]:
            raise Stop("어떻게 바꿀지 적어 주세요 (예: 어쿠스틱 기타로)")
    # 「문단별 편집」에서 고친 가사 줄은 어떤 편집이든 함께 반영한다 (말로 편집 · 구간 · 커버 …)
    a["lines"] = [[str(o).strip()[:200], str(n).strip()[:200]] for o, n in (b.get("lines") or [])[:40]
                  if isinstance(o, str) and isinstance(n, str) and o.strip() != n.strip()]
    if op == "lyrics" and not a["lines"]:
        raise Stop("바뀐 가사 줄이 없어요. 「문단별 편집」에서 가사를 고친 뒤 눌러 주세요")
    if op in ("cover", "free") and not a["text"]:
        raise Stop("어떻게 바꿀지 적어 주세요")
    if path.suffix.lower() not in AUDIO:
        raise Stop("원곡 소리 파일이 없는 곡(링크만 있는 곡)이라 AI 편집을 할 수 없어요")
    meta = songs.get(fid, {})
    spec = {**(src.get("spec") or read_spec({})), "engine": via, "parent": fid}
    spec["title"] = (str(b.get("title") or "").strip() or nextver(src["title"]))[:60]
    if not spec.get("lyrics"):
        spec["lyrics"] = src.get("lyrics") or ""
    if a["lines"]:  # 새 가사를 곡 정보에도 남긴다 (새로 부를 때 이 가사로 부른다)
        full = b.get("lyrics")
        if isinstance(full, str) and full.strip():
            spec["lyrics"] = full.strip()[:6000]  # 문단별 편집 화면이 이어 붙인 가사 (되풀이 후렴까지 모두 바뀐 것)
        else:
            for o, n in a["lines"]:
                spec["lyrics"] = spec["lyrics"].replace(o, n)
    else:
        a.pop("lines")
    if via == "lyria4":
        a["prev"] = lyria4.chain_of(meta)
        if not a["prev"]:
            a["path"], a["key"] = str(path), draft_key(fid)
    else:
        a["path"] = str(path)
        url = src.get("url") or ""
        a["flow"] = url if "flowmusic.app/song/" in url else ""
    job = {"id": uuid.uuid4().hex[:10], "status": "queued", "step": "", "error": "", "topic": "", "spec": spec, "stage": True,
           "aiedit": a, "labels": catalog.labels(spec) + [a["label"]], "created": datetime.now().isoformat(timespec="seconds")}
    with lock:
        jobs.append(job)
        del jobs[:-200]
        save(JOBS_FILE, jobs)
    todo.put(job["id"])
    return job


def make_original_edit(b):
    """편집본 만들기 (원곡 그대로): 원곡 소리에 바꾼 줄만 새로 불러 넣는다 — 템포 · 멜로디 · 반주 · 고치지 않은 줄은 원곡 그대로.
    Gemini · Suno 로 새로 부르게 하면 원곡과 다른 노래가 되므로, 원곡 소리가 있고 스타일을 바꾸지 않았으면 이쪽으로 만든다."""
    fid = str(b.get("file") or "")
    src = song_info(fid)
    draft = clean_draft(b.get("draft"))
    path = original_path({"file": src["file"]})
    if not path:
        raise Stop("원곡 소리 파일이 없어 원곡 위에 바꿔 부를 수 없어요")
    key = draft_key(src["file"])
    try:
        with LOCK_PREVIEW:
            # MAKEMUSIC_SEEDVC=1 이면 바꾼 줄을 Seed-VC 로 원곡 가수 목소리처럼 바꾼다 (줄마다 몇 분, 가사는 조금 덜 또렷해진다)
            natural = "wait" if os.environ.get("MAKEMUSIC_SEEDVC") == "1" else None
            audio = original.render(key, path, draft, list(range(len(draft["groups"]))), natural=natural)
    except original.Unavailable as e:
        raise Stop(f"원곡 위에 바꿔 부르지 못했어요: {e}") from None
    title = str((b.get("spec") or {}).get("title") or "").strip()[:60]
    out = stage_version(src["file"], draft, audio, title, lambda g: g["lyrics"].strip() != g["orig"].strip() or g.get("melody"))
    drop_draft(src["file"])  # 다 고쳐서 편집본을 만들었으니 임시저장은 정리한다
    from studio import sing
    return {"file": out, "mode": "original", "warn": sing.TTS_WARN}


def make_edit(b):
    """편집본 만들기. Suno 원곡은 원곡을 조건으로 붙여(가사 고치기 · 커버) 멜로디를 지킨다. 원곡 파일은 건드리지 않는다."""
    if b.get("cond") == "original":
        return make_original_edit(b)
    src = song_info(str(b.get("file") or ""))
    spec = read_spec(b)
    spec["parent"] = src["file"]
    if spec["voice"] != "none" and not spec["lyrics"]:
        raise Stop("가사가 비어 있어요. 가사를 넣거나 목소리 없이로 바꿔 주세요")
    if not spec["title"]:
        spec["title"] = f"{src['title']} 편집"[:60]
    cond = None
    m = re.search(r"suno\.com/song/([0-9a-f-]{36})", src.get("url") or "")
    kind = {"lyrics": ("Edit", "Edit lyrics"), "cover": ("Remix", "Cover")}.get(b.get("cond"))
    if spec["engine"] == "suno" and kind and not spec["melody"]:
        if not m:
            raise Stop("이 곡은 Suno 곡 주소가 없어 원곡 멜로디를 붙일 수 없어요. 멜로디를 고르거나 다른 곳에서 만들어 주세요")
        cond = {"id": m[1], "menu": kind[0], "kind": kind[1]}
    job = {"id": uuid.uuid4().hex[:10], "status": "queued", "step": "", "error": "", "topic": "", "spec": spec, "cond": cond, "stage": True,
           "labels": catalog.labels(spec), "created": datetime.now().isoformat(timespec="seconds")}
    with lock:
        jobs.append(job)
        del jobs[:-200]
        save(JOBS_FILE, jobs)
    todo.put(job["id"])
    drop_draft(src["file"])  # 다 고쳐서 편집본을 만들었으니 임시저장은 정리한다
    return job


class Server(ThreadingHTTPServer):
    # Windows 는 SO_REUSEADDR 이면 같은 포트에 두 번 켜져서 끈다. 리눅스는 두 번 켜지지 않으니, 껐다 바로 켤 때 TIME_WAIT 로 막히지 않게 켠다.
    allow_reuse_address = os.name != "nt"


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    try:
        srv = Server((HOST, PORT), Handler)
    except OSError:
        sys.exit(f"이미 켜져 있어요 → http://localhost:{PORT}")
    for j in jobs:
        if j["status"] == "running":
            j.update(status="failed", error="만드는 도중에 스튜디오가 꺼졌어요")
        elif j["status"] == "queued":
            todo.put(j["id"])
    threading.Thread(target=worker, daemon=True).start()
    print(f"makemusic → http://localhost:{PORT}\n저장 폴더: {MUSIC}")
    srv.serve_forever()
