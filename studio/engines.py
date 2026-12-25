"""노래를 만드는 곳 — Lyria 4 (studio/lyria4.py) · Gemini (구글 공식 API, Lyria 3.5) · Flow Music (studio/flowmusic.py, ego 브라우저) · Suno (ego 브라우저, 로그인된 계정) · 이 컴퓨터(synth).

각 함수는 make(job, report) 꼴이고, 구글 드라이브 music 폴더에 저장한 파일 이름 목록을 돌려준다.
report(step=..., **값) 은 진행 상황과 곡 주소를 바로 저장한다 → 저장 단계에서 막혀도 다시 만들지 않고 이어서 받는다.
Suno 조작 순서는 makelong 의 tools/suno.py 에서 확인된 것을 따른다.
"""
import base64
import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

from . import catalog, synth, usage

MUSIC = Path(os.environ.get("MAKEMUSIC_DIR", "G:/내 드라이브/music" if os.name == "nt" else Path.home() / "GoogleDrive" / "music"))
PENDING = Path(__file__).resolve().parent.parent / "data" / "pending"
KEYS_FILE = Path.home() / ".config" / "makemusic" / "keys.env"  # 리눅스: save-key.sh 가 저장하는 키 (NAME=값 줄, 나만 읽기)
STAGE = Path(__file__).resolve().parent.parent / "data" / "edits"  # 편집본은 「저장」을 누르기 전까지 여기에 둔다
LYRIA = "lyria-3.5"  # 곡당 0.08달러 (2026-12-05) https://aistudio.google.com/docs/pricing


class Stop(Exception):
    """사람이 읽을 이유와 함께 멈춤."""


def check_drive():
    if not MUSIC.is_dir():
        raise Stop(f"구글 드라이브 music 폴더가 안 보여요 ({MUSIC}). 구글 드라이브 앱이 켜져 있는지 확인하세요.")


def free_path(title, ext=".mp3", folder=None):
    """먼저 만든 곡을 덮어쓰지 않는 이름."""
    folder = folder or MUSIC
    name = f"{date.today()} {re.sub(r'[^\w -]', '', title).strip()[:60] or '제목 없음'}"
    out, n = folder / f"{name}{ext}", 1
    while out.exists():
        n += 1
        out = folder / f"{name} {n}{ext}"
    return out


def dest(job):
    """편집본은 임시 보관함, 나머지는 드라이브 music 폴더."""
    return STAGE if job.get("stage") else MUSIC


def into_drive(src, title, folder=None):
    folder = folder or MUSIC
    if folder == MUSIC:
        check_drive()
    folder.mkdir(parents=True, exist_ok=True)
    out = free_path(title, Path(src).suffix or ".mp3", folder)
    shutil.move(str(src), out)
    return out.name


def ego(script, data, on_line, timeout=720):
    """ego 브라우저에서 스크립트 실행. '__이름__{json}' 줄이 나올 때마다 on_line(이름, 값)."""
    exe = shutil.which("ego-browser")
    if not exe:
        raise Stop("ego 브라우저를 찾지 못했어요. 설치한 뒤 다시 시도하세요.")
    p = subprocess.Popen([exe, "nodejs"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         encoding="utf-8", errors="replace")
    timer = threading.Timer(timeout, p.kill)
    timer.start()
    tail = []
    try:
        p.stdin.write(script.replace("__DATA__", json.dumps(data, ensure_ascii=False)))
        p.stdin.close()
        for line in p.stdout:
            m = re.match(r"__([A-Z]+)__(.*)", line.strip())
            if m:
                on_line(m[1], json.loads(m[2]))
            elif line.strip():
                tail.append(line.strip())
        p.wait()
    finally:
        timer.cancel()
    return " ".join(tail)[-300:]


SUNO = """
const d = __DATA__;
const say = (k, v) => console.log(`__${k}__` + JSON.stringify(v));
const task = await taskSpace("makemusic Suno " + Date.now());
const page = task.page("p1");
const rows = () => page.evaluate(() => [...document.querySelectorAll('[data-testid="clip-row"]')].map((r) => ({
  url: r.querySelector('a[href*="/song/"]')?.href, done: r.dataset.clipStatus === "complete", preview: /preview/i.test(r.innerText) })).filter((r) => r.url));
let urls = d.urls || [];
try {
  await page.cdp("Emulation.setDeviceMetricsOverride", { width: 1400, height: 1300, deviceScaleFactor: 1, mobile: false });
  await page.goto("https://suno.com/create", { timeout: 45000 });
  await page.waitForSelector("loc=role:tab[name='Advanced']", { state: "visible", timeout: 20000 });
  await page.waitForTimeout(4000);
  if (!urls.length) {
    const old = (await rows()).map((r) => r.url);
    if (d.cond) {
      // 편집: 원곡을 오디오 조건으로 붙인다 (Edit → Edit lyrics = 같은 멜로디에 새 가사, Remix → Cover = 다른 장르·느낌으로)
      const row = `[data-testid="clip-row"]:has(a[href*="${d.cond.id}"])`;
      if (!(await page.evaluate((s) => !!document.querySelector(s), row))) throw new Error("Suno 내 노래 목록에서 원곡을 찾지 못했어요. Suno에서 지운 곡인지 확인하세요");
      await page.click(`${row} button[aria-label="More options"]`, { label: "open song options" });
      await page.waitForSelector(`loc=role:menuitem[name='${d.cond.menu}']`, { state: "visible", timeout: 8000 });
      await page.hover(`loc=role:menuitem[name='${d.cond.menu}']`, { label: "open edit submenu" });
      await page.waitForSelector(`loc=role:menuitem[name*='${d.cond.kind}']`, { state: "visible", timeout: 8000 });
      await page.click(`loc=role:menuitem[name*='${d.cond.kind}']`, { label: "use song as condition" });
      await page.waitForSelector(`[aria-label="Change condition type from ${d.cond.kind}"]`, { state: "visible", timeout: 15000 });
      await page.waitForTimeout(1500);
    }
    await page.click("loc=role:tab[name='Advanced']");
    await page.waitForTimeout(800);
    // 편집기는 빈 글을 받지 않는다 → 연주곡은 남아 있던 가사만 지운다
    if (d.lyrics) await page.fill('[aria-label="Lyrics editor"]', d.lyrics);
    else if (await page.evaluate(() => { const b = document.querySelector('[aria-label="Clear lyrics"]'); return !!b && !b.disabled; })) await page.click('[aria-label="Clear lyrics"]');
    await page.fill('textarea[aria-label="Styles"]', d.style);
    await page.fill('input[placeholder="Song Title (Optional)"] >> nth=0', d.title);
    await page.waitForTimeout(800);
    // 만들기 버튼: 보통은 Create song, Edit lyrics 조건에서는 이름이 Edit lyrics 로 바뀐다 (2026-12-11 확인)
    const go = d.cond && await page.evaluate((k) => !!document.querySelector(`button[aria-label="${k}"]`), d.cond.kind) ? `button[aria-label="${d.cond.kind}"]` : '[aria-label="Create song"]';
    if (d.dry) {
      say("DRY", await page.evaluate((go) => ({ lyrics: document.querySelector('[aria-label="Lyrics editor"]').innerText, style: document.querySelector('textarea[aria-label="Styles"]').value,
        title: document.querySelector('input[placeholder="Song Title (Optional)"]').value, ready: !document.querySelector(go).disabled, button: go,
        cond: document.querySelector('[aria-label^="Change condition type"]')?.getAttribute("aria-label") || "" }), go));
      // 만들기 화면을 처음처럼 비운다
      for (const b of ['[aria-label="Clear audio condition"]', '[aria-label="Clear lyrics"]', '[aria-label="Clear styles"]'])
        if (await page.evaluate((s) => { const x = document.querySelector(s); return !!x && !x.disabled; }, b)) await page.click(b);
      throw new Error("확인만 하고 멈춤");
    }
    await page.click(go);
    say("STEP", "Suno가 곡을 만드는 중");
    let fresh = [];
    for (let i = 0; i < 72; i++) {
      await page.waitForTimeout(5000);
      fresh = (await rows()).filter((r) => !old.includes(r.url));
      urls = fresh.filter((r) => !r.preview).map((r) => r.url);
      if (urls.length) say("URLS", urls);
      if (fresh.length && fresh.every((r) => r.done)) break;
    }
    if (!urls.length) throw new Error("Suno에 새 곡이 생기지 않았어요. 크레딧이 남았는지 확인하세요");
  }
  say("STEP", "Suno에서 받는 중");
  for (const url of urls.slice((d.got || []).length)) {
    const id = url.split("/song/")[1].slice(0, 36);
    const wait = page.waitForEvent("download", { timeout: 40000 });
    wait.catch(() => {});
    await page.click(`[data-testid="clip-row"]:has(a[href*="${id}"]) button[aria-label="More options"]`);
    await page.waitForSelector("loc=role:menuitem[name='Download']", { state: "visible", timeout: 8000 });
    await page.click("loc=role:menuitem[name='Download']");
    await page.waitForTimeout(2500);
    if (await page.evaluate(() => /out of downloads/i.test(document.body.innerText))) { say("NODOWNLOAD", true); break; }
    const dl = await wait;
    const file = `${d.tmp}/${id}.${(dl.suggestedFilename().match(/\\.(\\w+)$/) || [, "mp3"])[1]}`;
    await dl.saveAs(file);
    say("FILE", file);
  }
} catch (e) { say("ERR", String(e.message || e).slice(0, 400)); }
await task.finish({ keep: [] });
"""


def paid_api_key(what, cost, detail="", project="makemusic"):
    """돈이 드는 호출(Lyria 노래 · 편집)용 결제 키. 대시보드에서 승인한 것만 돌려준다 (gemini_gate.py)."""
    from . import gemini_gate as gate
    try:
        return gate.paid_key(project, what, cost, detail=detail)
    except (gate.NeedApproval, gate.NoKey) as e:
        raise Stop(str(e)) from None


def text_api_key(what):
    """글 · 분석 · 읽기 음성처럼 무료 등급으로 되는 호출용 무료 키 (결제 키는 쓰지 않는다)."""
    from . import gemini_gate as gate
    try:
        key = gate.text_key("makemusic", what)
        usage.record("free", what)
        return key
    except (gate.NeedApproval, gate.NoKey) as e:
        raise Stop(str(e)) from None


def net_fail(e, again="다시 하세요"):
    """연결 문제 → 알맞은 Stop.
    urllib 는 요청을 다 보내기 전의 실패(주소 찾기 · 연결 · 보안 연결 · 보내는 중 끊김)를 URLError 로 감싼다 → 구글은 요청을 받지 못했다(요금 없음).
    그 밖(답을 기다리다 시간 초과 · 답 받는 중 끊김)은 구글이 이미 처리했을 수 있다."""
    if isinstance(e, urllib.error.URLError):
        why = e.reason
        kind = "인터넷 주소를 찾지 못했어요" if isinstance(why, socket.gaierror) else "구글에 연결하지 못했어요"
        return Stop(f"{kind} ({why}). 요청이 나가지 않아 요금은 없어요. 인터넷 연결을 확인한 뒤 {again}.")
    return Stop(f"요청은 보냈는데 구글의 답을 끝까지 받지 못했어요 ({e!r}). "
                f"요금이 나갔을 수 있으니 AI Studio 사용량을 확인한 뒤 {again}.")


def lyria(prompt, project="makemusic"):
    """구글 공식 API 로 노래 만들기 → mp3 바이트. 곡마다 요금이 들어서 실패해도 자동으로 다시 부르지 않는다.
    요금이 드니 대시보드 승인을 먼저 받는다 (없으면 Stop)."""
    key = paid_api_key("Lyria 노래 1곡", "곡당 약 0.08달러", detail=prompt[:120], project=project)
    req = urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/interactions",
                                 json.dumps({"model": LYRIA, "input": prompt}).encode("utf-8"),
                                 {"Content-Type": "application/json", "Api-Revision": "2026-05-20", "x-goog-api-key": key})
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        try:
            msg = json.loads(body)["error"]["message"]
        except (ValueError, KeyError, TypeError):
            msg = body
        hint = {403: "키 권한이나 결제 연결을 확인하세요. ", 429: "결제가 연결되지 않았거나 한도를 넘었어요. "}.get(e.code, "")
        raise Stop(f"구글이 거절했어요 ({e.code}). {hint}{msg[:200]}") from None
    except OSError as e:
        if not isinstance(e, urllib.error.URLError):  # 구글이 처리했을 수 있다
            usage.record("maybe", "Lyria 3.5 노래", 0.08, project)
        raise net_fail(e, "다시 만드세요") from None
    parts = [c for st in data.get("steps", []) if st.get("type") == "model_output" for c in st.get("content", [])]
    audio = next((c["data"] for c in parts if c.get("type") == "audio" and c.get("data")), None)
    if not audio:
        said = " ".join(c.get("text", "") for c in parts if c.get("type") == "text")
        raise Stop("곡이 나오지 않았어요. " + (said or str(data.get("status") or ""))[:250])
    usage.record("paid", "Lyria 3.5 노래", 0.08, project)
    return base64.b64decode(audio)


def gemini(job, report):
    s = job["spec"]
    kept = PENDING / f"{job['id']}.mp3"  # 드라이브 저장이 막혀도 돈 낸 곡을 잃지 않게 먼저 여기에 둔다
    if not kept.is_file():
        head = f"Title: {s['title']}\nMusical direction: {catalog.style(s)}\nLength: about 3 minutes, a complete song with a clear ending."
        if s.get("parent"):  # 편집본: 원곡 소리를 보낼 수 없어 말로만 맞춘다
            head += "\nThis is a revised take of an earlier song: keep its tempo and phrasing; every lyric line keeps the syllable count of the original line."
        if s.get("melody"):  # 문단별로 고른 멜로디. 적지 않은 문단은 원래 흐름대로
            head += f"\nMelody to follow, section by section: {s['melody']}"
        if s["voice"] == "none":
            prompt = head + "\nInstrumental only, no vocals."
        else:
            prompt = head + f"\nSing in the language of the lyrics. Sing exactly these lyrics.\n\nLyrics:\n{s['lyrics']}"
        report(step="Gemini가 곡을 만드는 중")
        audio = lyria(prompt)
        PENDING.mkdir(parents=True, exist_ok=True)
        kept.write_bytes(audio)
        report(pending=True)
    report(step="드라이브에 저장하는 중")
    return [into_drive(kept, s["title"], dest(job))]


def suno(job, report):
    s, files, got = job["spec"], list(job.get("files") or []), {}
    lyrics = s["lyrics"] if s["voice"] != "none" else ""

    def on(k, v):
        got[k] = v
        if k == "STEP":
            report(step=v)
        elif k == "URLS":
            report(urls=v)
        elif k == "FILE":
            files.append(into_drive(v, s["title"], dest(job)))
            report(files=files)

    style = catalog.style(s)
    if s.get("melody"):
        style = f"{style}. {s['melody']}"[:1000]
    with tempfile.TemporaryDirectory() as tmp:
        tail = ego(SUNO, {"urls": job.get("urls"), "got": files, "lyrics": lyrics, "style": style, "title": s["title"],
                          "cond": job.get("cond"), "tmp": Path(tmp).as_posix()}, on)
    if got.get("NODOWNLOAD"):  # 우회하지 않고 링크와 가사를 남긴다
        out = free_path(s["title"], ".md", dest(job))
        links = "\n".join(f"- {u}" for u in job["urls"])
        out.write_text(f"# {s['title']}\n\n{links}\n\n스타일: {catalog.style(s)}\n\n{lyrics}\n", encoding="utf-8")
        report(note="Suno 요금제에 다운로드가 없어 곡 링크와 가사를 저장했어요")
        return [*files, out.name]
    if "ERR" in got or not files:
        raise Stop(got.get("ERR") or tail or "Suno가 응답하지 않았어요")
    return files


def local(job, report):
    s = job["spec"]
    report(step="이 컴퓨터에서 연주하는 중")
    audio = synth.render(s["genre"], s["mood"], catalog.bpm(s), s["seconds"], seed=s.get("seed") or int(time.time()))
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "song.mp3"
        synth.save_mp3(audio, f, s["title"])
        return [into_drive(f, s["title"], dest(job))]


def lyria4(job, report):
    from . import lyria4 as l4
    return l4.make(job, report)


def flowmusic(job, report):
    from . import flowmusic as fm
    return fm.make(job, report)


RUN = {"lyria4": lyria4, "gemini": gemini, "flowmusic": flowmusic, "suno": suno, "local": local}

# 가사 쓰는 규칙. 화면의 「메타AI로 쓰기」도 같은 파일을 쓴다
LYRICS_RULES = Path(__file__).resolve().parent.parent / "assets" / "lyrics_rules.txt"


def claude(system, prompt, what):
    """Claude Code 에 글만 받는다 (도구는 쓰지 못하게)."""
    exe = shutil.which("claude")
    if not exe:
        raise Stop(f"Claude를 찾지 못해 {what}를 할 수 없어요. 가사를 직접 고쳐 주세요.")
    env = {k: v for k, v in os.environ.items() if k != "CLAUDECODE"}
    try:
        r = subprocess.run([exe, "-p", "--model", "sonnet", "--tools", "", "--strict-mcp-config", "--no-session-persistence",
                            "--system-prompt", system], input=prompt,
                           capture_output=True, encoding="utf-8", errors="replace", timeout=180, env=env, cwd=tempfile.gettempdir())
    except subprocess.TimeoutExpired:
        raise Stop(f"{what}가 3분을 넘겨 멈췄어요. 다시 시도하세요.") from None
    text = r.stdout.strip()
    if r.returncode or not text:
        raise Stop(f"{what}를 하지 못했어요: " + (r.stderr.strip() or text)[-200:])
    return text


def write_lyrics(topic, spec):
    """Claude Code 로 가사 쓰기 → (제목, 가사)."""
    text = claude(LYRICS_RULES.read_text(encoding="utf-8"), f"주제: {topic}\n스타일: {catalog.style(spec)}", "가사 쓰기")
    m = re.match(r"\**제목\s*:\s*(.+?)\**\s*\n+(.*)", text, re.S)
    return (m[1].strip(), m[2].strip()) if m else ("", text)


FIT_RULES = """너는 한국어 작사가다. 이미 녹음된 노래의 멜로디는 그대로 두고 가사만 바꾼다.
- [원래 가사]의 줄마다 [음절 수]가 적혀 있다. 멜로디는 이 음절 수에 맞춰져 있다.
- [고친 가사]의 뜻과 단어를 최대한 살리면서, 원래 가사와 같은 부분 표시([Verse 1] 등)와 같은 줄 수로 다시 쓴다.
- 각 줄의 음절 수(한글 글자 수, 영어는 단어 수)는 원래 같은 자리 줄과 정확히 같게 한다. 띄어쓰기와 문장부호는 세지 않는다.
- 고친 가사에서 바뀌지 않은 줄은 원래 줄을 그대로 둔다. 되풀이되는 후렴은 같은 말로 되풀이한다.
- 가사만 쓴다. 제목, 설명, 음절 수 표시, 인사말은 쓰지 않는다."""


def fit_lyrics(original, draft):
    """고친 가사를 원곡 줄마다의 음절 수에 맞춘다 → 가사."""
    from .melody import syllables
    marked = "\n".join(f"{l}   ({syllables(l)})" if l.strip() and not l.strip().startswith("[") else l for l in original.splitlines())
    text = claude(FIT_RULES, f"[원래 가사]\n{marked}\n\n[고친 가사]\n{draft}", "멜로디에 맞추기")
    return re.sub(r"```\w*", "", text).strip()
