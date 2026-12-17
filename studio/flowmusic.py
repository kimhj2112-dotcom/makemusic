"""Google Flow Music (https://www.flowmusic.app, Lyria 4) — 공개 API 가 없어서 로그인한 ego 브라우저로 조작한다.

flow.google.com(구글 플로우)은 동영상 · 그림용이고, 음악은 Flow Music(옛 ProducerAI)에 있다. 화면은 「Producer」와 대화하는 꼴이다.
확인한 순서 (2026-12-17, ego lite 0.6.4.33):
- /session 을 열면 마지막 대화가 열린다. 입력칸 textarea[placeholder="Message Producer"], 보내기는 Enter
  (fill + 「Send message」 누르기는 보내지지 않았다 → insertText + Enter).
- 곡이 생기면 대화와 오른쪽 라이브러리에 a[href*="/song/<id>"] 줄이 생긴다. 줄마다 「Remix <제목>」 · 「More options for <제목>」.
- More options → Download(마우스를 올리면) → M4A · MP3 · WAV · As stems. 그 밖에 Remix · Open in editor · Split stems · Trim.
- 「Remix」 를 누르면 그 곡이 입력칸에 붙는다 → 고칠 말을 보내면 새 곡이 생긴다 (원곡은 그대로).
- Flow Music 에 없는 곡은 + → Audio 로 올린다. 처음 올릴 때 권리 안내(Notice)에 「I agree」가 필요하다 — 사람이 누른다.
- 이 컴퓨터에는 ego 가 둘 떠 있다: 작업표시줄의 ego 와 writebase 가 띄운 ego(--user-data-dir=writebase/.ego-profile).
  ego-browser 는 실행마다 둘 중 하나에 붙고, Flow Music 은 한쪽(프로필 「Profile 1 / 현진」)에만 로그인되어 있었다.
  다른 쪽에서는 로그인 안 된 「Create song」 화면(/session?t=true)에 멈춘다 → 열기에 성공한 프로필을 data/flowmusic.json 에
  기억하고, 다른 프로필에 붙으면 아무것도 열지 않고 끝내 파이썬이 다시 실행한다.
- waitForSelector · evaluate 는 페이지 안 주소 바뀜을 끝나지 않은 이동으로 보고 멈추게 해서, 처음엔 waitForURL 로 기다린다.
  page.evaluate(fn, undefined) 처럼 두 번째 값에 undefined 를 넘기면 실패한다 → ev() 가 가려서 부른다.
- ego-browser 는 파이프로 받을 때 출력을 끝날 때 한꺼번에 내보내서, 작업 줄의 진행 글은 끝날 때 바뀐다.
- 시험 (12-17): 「makemusic test」(30초 피아노)를 Remix → "피아노를 첼로로" → 새 곡 「makemusic test v2」 30초 mp3 받음, 한 번에 10분쯤.
  새 곡 만들기는 같은 입력칸 · Enter 로 30초 피아노 곡이 몇 초 만에 생겼다. 원곡 올리기(Audio)는 「I agree」를 사람이 눌러야 해서 아직 시험하지 않았다.
"""
import json
import tempfile
from pathlib import Path

from . import catalog, engines
from .engines import Stop, dest, into_drive

HOME = "https://www.flowmusic.app/session"
PREF = Path(__file__).resolve().parent.parent / "data" / "flowmusic.json"  # Flow Music 에 로그인한 ego 프로필 (열기에 성공하면 기억)


def load_pref():
    try:
        return json.loads(PREF.read_text(encoding="utf-8")).get("profile", "")
    except (OSError, ValueError):
        return ""


def save_pref(profile):
    PREF.parent.mkdir(parents=True, exist_ok=True)
    PREF.write_text(json.dumps({"profile": profile}, ensure_ascii=False), encoding="utf-8")

SCRIPT = r"""
const d = __DATA__;
const say = (k, v) => console.log(`__${k}__` + JSON.stringify(v));
// 이 컴퓨터에는 ego 가 둘 떠 있다 (작업표시줄의 ego · writebase 가 띄운 ego). ego-browser 는 실행마다 둘 중 하나에 붙는다.
// Flow Music 에 로그인한 프로필이 아니면 아무것도 열지 않고 바로 알린다 → 파이썬이 다시 실행한다
const prof = ((await profiles())[0] || {}).id || "";
say("PROFILE", prof);
if (d.profile && prof !== d.profile) { say("WRONG", prof); process.exit(0); }
const task = await taskSpace("makemusic Flow Music " + Date.now());
const page = task.page("p1");
const TA = 'textarea[placeholder="Message Producer"]';
const wait = (ms) => page.waitForTimeout(ms);
const ev = (fn, arg) => (arg === undefined ? page.evaluate(fn) : page.evaluate(fn, arg)).catch(() => null);  // arg 에 undefined 를 넘기면 실패한다
const songIds = () => ev(() => [...new Set([...document.querySelectorAll('a[href*="/song/"]')].map((a) => a.href.split("/song/")[1].slice(0, 36)))]);
async function open() {
  // 로그인하지 않은 쪽 ego 에서는 「Create song」 화면(/session?t=true)에 멈춘다 → OPENFAIL.
  // 기다리는 동안 evaluate 를 부르면 페이지 안 주소 바뀜(/session → /session/<id>)이 멈춰서, 주소만 지켜본다.
  await page.goto(d.home, { timeout: 90000 }).catch(() => {});
  try { await page.waitForURL(/\/session\/[0-9a-f-]{36}/, { timeout: 25000 }); } catch { return false; }
  for (let i = 0; i < 20; i++) {
    if (await ev(() => !!document.querySelector('textarea[placeholder="Message Producer"]'))) return true;
    await wait(2000);
  }
  return false;
}
async function mark(id, prefix) {
  // id 곡 줄에서 prefix("Remix " · "More options for ") 로 시작하는 버튼에 표시를 단다
  return ev(({ id, prefix }) => {
    document.querySelectorAll("[data-mm]").forEach((x) => x.removeAttribute("data-mm"));
    for (const a of document.querySelectorAll(`a[href*="/song/${id}"]`)) {
      let box = a;
      for (let up = 0; up < 8 && box; up++, box = box.parentElement) {
        const b = [...box.querySelectorAll("button[aria-label]")].find((x) => x.getAttribute("aria-label").startsWith(prefix));
        if (b) { b.setAttribute("data-mm", "1"); return true; }
      }
    }
    return false;
  }, { id, prefix });
}
try {
  if (!(await open())) { say("OPENFAIL", true); throw "__quiet__"; }
  say("STEP", "Flow Music에 시키는 중");
  // 대화 · 라이브러리가 다 그려질 때까지 (전에 있던 곡을 새 곡으로 잘못 받지 않게)
  let old = [], same = 0;
  for (let i = 0; i < 12 && same < 2; i++) {
    await wait(2000);
    const ids = (await songIds()) || [];
    same = ids.length && ids.join() === old.join() ? same + 1 : 0;
    old = ids;
  }
  if (d.remix) {
    if (!(await mark(d.remix, "Remix "))) throw new Error("Flow Music 라이브러리에서 원곡을 찾지 못했어요");
    await page.click("[data-mm]", { label: "attach song to chat" });
    await wait(2500);
  } else if (d.upload) {
    // + → Audio. 처음이면 권리 안내(Notice)가 뜬다 — 「I agree」는 사람이 누른다. 3분까지 기다린다
    const notice = () => ev(() => [...document.querySelectorAll('[role=dialog]')].some((x) => /Notice/.test(x.innerText)));
    let ch = null, told = false;
    for (let i = 0; i < 20 && !ch; i++) {
      if (await notice()) {
        if (!told) { say("STEP", "ego 브라우저의 Flow Music 창에서 업로드 안내를 읽고 「I agree」를 눌러 주세요 (3분 기다려요)"); told = true; }
        const fc = page.waitForFileChooser({ timeout: 9000 });
        ch = await fc.catch(() => null);
        continue;
      }
      const fc = page.waitForFileChooser({ timeout: 9000 });
      if (!(await ev(() => !!document.querySelector('[role=menuitem]')))) {
        await page.click('button[aria-label="Add audio or image"]', { label: "open add menu" });
        await page.waitForSelector("loc=role:menuitem[name='Audio']", { state: "visible", timeout: 10000 });
      }
      await page.click("loc=role:menuitem[name='Audio']", { label: "upload audio" });
      ch = await fc.catch(() => null);
    }
    if (!ch) throw new Error(told ? "업로드 안내에 동의하지 않아 원곡을 올리지 못했어요" : "Flow Music 업로드 창이 열리지 않았어요");
    await ch.setFiles(d.upload);
    say("STEP", "원곡을 Flow Music에 올리는 중");
    for (let i = 0; i < 60; i++) {  // 올리기가 끝나 보내기 버튼이 살아날 때까지
      await wait(3000);
      if (await ev(() => { const b = document.querySelector('button[aria-label="Send message"]'); return !!b && !b.disabled && !/Uploading|업로드 중/i.test(document.body.innerText); })) break;
    }
  }
  await page.click(TA, { label: "focus message box" });
  await page.keyboard.insertText(d.prompt);
  await wait(800);
  await page.keyboard.press("Enter");
  say("STEP", "Flow Music(Lyria 4)이 곡을 만드는 중");
  let fresh = [], stable = 0;
  for (let i = 0; i < 180; i++) {  // 최대 15분
    await wait(5000);
    const ids = await songIds();
    if (!ids) continue;
    const now = ids.filter((x) => !old.includes(x));
    // 새 곡 줄에 길이("0:30 •")가 보이면 다 만든 것
    const ready = await ev((now) => now.filter((id) => { const a = document.querySelector(`a[href*="/song/${id}"]`); const t = a?.parentElement?.innerText || ""; return /\d:\d\d\s*•/.test(t); }), now);
    if (now.length && ready && ready.length === now.length) { stable = now.join() === fresh.join() ? stable + 1 : 0; fresh = now; if (stable >= 2) break; }
    else fresh = now;
    if (i === 30 && !now.length) {
      const said = await ev(() => document.body.innerText.slice(-600));
      if (said && /\?\s*$|어떤|골라|알려/.test(said.split("Producer is AI")[0].slice(-200))) say("ASKED", said.split("Producer is AI")[0].slice(-300));
    }
  }
  if (!fresh.length) {
    const said = await ev(() => document.body.innerText.split("Producer is AI")[0].slice(-300));
    throw new Error("Flow Music에 새 곡이 생기지 않았어요" + (said ? `. Producer: ${said.trim().slice(-200)}` : ""));
  }
  say("URLS", fresh.map((id) => "https://www.flowmusic.app/song/" + id));
  say("STEP", "Flow Music에서 받는 중");
  for (const id of fresh.slice(0, d.most || 2)) {
    if (!(await mark(id, "More options for "))) continue;
    await page.click("[data-mm]", { label: "open song options" });
    await page.waitForSelector("loc=role:menuitem[name='Download']", { state: "visible", timeout: 10000 });
    await page.hover("loc=role:menuitem[name='Download']", { label: "open download menu" });
    await page.waitForSelector(`loc=role:menuitem[name='${d.fmt}']`, { state: "visible", timeout: 10000 });
    const dl = page.waitForEvent("download", { timeout: 90000 });
    await page.click(`loc=role:menuitem[name='${d.fmt}']`, { label: "download song" });
    const got = await dl;
    const file = `${d.tmp}/${id}.${d.fmt.toLowerCase()}`;
    await got.saveAs(file);
    say("FILE", { file, id, name: got.suggestedFilename() });
    await page.keyboard.press("Escape").catch(() => {});
    await wait(1000);
  }
} catch (e) { if (e !== "__quiet__") say("ERR", String(e.message || e).slice(0, 400)); }
await page.goto("about:blank", { timeout: 20000 }).catch(() => {});
await page.waitForTimeout(1500);
await task.finish({ keep: [] });
"""


def create_prompt(s):
    """새 노래 — Producer 가 되묻지 않게 바로 만들라고 한다."""
    lines = ["질문하지 말고 바로 노래 한 곡을 만들어 줘.", f"제목: {s['title']}", f"스타일: {catalog.style(s)}"]
    if s.get("melody"):
        lines.append(f"멜로디: {s['melody']}")
    if s["voice"] == "none":
        lines.append("목소리 없는 연주곡으로.")
    else:
        lines.append("아래 가사를 그대로 불러 줘.\n\n" + s["lyrics"])
    return "\n".join(lines)


def edit_prompt(a, s):
    from . import lyria4
    ask = lyria4.edit_prompt(a)
    head = "질문하지 말고 바로 이 곡의 새 버전을 만들어 줘. 말한 곳 말고는 원곡 그대로 둬."
    tail = f"\n새 곡 제목: {s['title']}"
    if a["op"] == "cover":
        head = "질문하지 말고 바로 이 곡을 커버해 줘."
    return f"{head}\n{ask}{tail}"


def make(job, report):
    """engines.RUN["flowmusic"]: 새 노래, 또는 job["aiedit"] 가 있으면 편집."""
    s, a = job["spec"], job.get("aiedit")
    files, got = list(job.get("files") or []), {}

    def on(k, v):
        got[k] = v
        if k == "STEP":
            report(step=v)
        elif k == "URLS":
            report(urls=v, flow={"url": v[0]})
        elif k == "ASKED":
            report(note="Flow Music이 되물었어요: " + v[-150:])
        elif k == "FILE":
            files.append(into_drive(v["file"], s["title"], dest(job)))
            report(files=files)

    data = {"home": HOME, "fmt": "MP3", "most": 2}
    if a:
        data["prompt"] = edit_prompt(a, s)
        remix = (a.get("flow") or "").split("/song/")[-1][:36] if a.get("flow") else ""
        if remix:
            data["remix"] = remix
        else:
            data["upload"] = Path(a["path"]).as_posix()
    else:
        data["prompt"] = create_prompt(s)
    pref = load_pref()
    with tempfile.TemporaryDirectory() as tmp:
        data["tmp"] = Path(tmp).as_posix()
        fails = 0
        for n in range(8):  # ego 가 둘이라 엉뚱한 쪽에 붙으면 다시 실행한다
            got.clear()
            data["profile"] = pref
            tail = engines.ego(SCRIPT, data, on, timeout=2100)
            if got.get("WRONG") is not None:
                continue
            if got.get("OPENFAIL"):
                fails += 1
                if fails >= 3:
                    break
                report(step=f"Flow Music 다시 여는 중 ({n + 2}번째)")
                continue
            if got.get("PROFILE") and got.get("PROFILE") != pref:
                save_pref(got["PROFILE"])
            break
        else:
            raise Stop("Flow Music에 로그인한 ego 창에 연결하지 못했어요. 잠시 뒤 다시 해 주세요")
        if got.get("OPENFAIL"):
            save_pref("")
            raise Stop("Flow Music 화면이 열리지 않았어요. ego 브라우저(작업표시줄의 ego)에서 flowmusic.app 에 로그인되어 있는지 확인하세요")
    if "ERR" in got and not files:
        raise Stop(got["ERR"])
    if not files:
        raise Stop(got.get("ERR") or tail or "ego 브라우저가 응답하지 않았어요")
    return files
