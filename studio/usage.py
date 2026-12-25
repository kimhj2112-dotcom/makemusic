"""제미나이 사용료 기록 — 화면의 「사용료」 창이 읽는다.

data/gemini_usage.jsonl 에 호출 한 번마다 한 줄 (이 PC에서 부른 것만. data/ 는 PC마다 따로라 다른 PC 것은 안 보인다).
  {"t": "2026-12-25T20:40:00", "kind": "paid" | "maybe" | "free", "what": "Lyria 4 노래 1곡", "usd": 0.10, "project": "makemusic"}
  paid  = 구글이 곡을 돌려준 요청 (요금이 나감)
  maybe = 요청은 보냈는데 답을 끝까지 못 받음 (요금이 나갔을 수 있음)
  free  = 무료 키로 부른 글 · 분석 · 읽기 음성 (요금 없음)
처음 열 때 기록 파일이 없으면 data/jobs.json 의 끝난 곡으로 지난 사용을 채운다.

남은 돈: 구글은 API 키로 잔액을 알려 주지 않는다. 그래서 사용자가 AI Studio 에서 본 잔액(또는 충전한 돈)과 그 날짜를
data/gemini_budget.json 에 적어 두면, 그 뒤에 이 PC에서 쓴 돈을 빼서 「남은 돈(어림)」을 보여 준다.
"""
import json
import threading
import time
from datetime import date, datetime
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
LOG = DATA / "gemini_usage.jsonl"
BUDGET = DATA / "gemini_budget.json"
JOBS = DATA / "jobs.json"
PRICE = {"gemini": 0.08, "lyria4": 0.10}  # engines.LYRIA(lyria-3.5) 곡당 · lyria4.PRICE 요청당
NAME = {"gemini": "Lyria 3.5 노래", "lyria4": "Lyria 4 노래 · 편집"}  # engines · lyria4 가 기록하는 이름과 같게
RATE = 1450  # 원/달러 기본값 (화면에서 바꿀 수 있다)
LINKS = {"usage": "https://aistudio.google.com/usage", "billing": "https://ai.studio/projects",
         "pricing": "https://ai.google.dev/gemini-api/docs/pricing"}
_lock = threading.Lock()


def _backfill():
    """기록 파일이 처음 생길 때 — jobs.json 에서 끝난 Lyria 곡을 옮겨 적는다."""
    try:
        jobs = json.loads(JOBS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        jobs = []
    rows = []
    for j in jobs:
        eng = (j.get("spec") or {}).get("engine")
        if eng in PRICE and j.get("status") == "done":
            rows.append({"t": j.get("created", ""), "kind": "paid", "what": NAME[eng], "usd": PRICE[eng], "project": "makemusic",
                         "title": (j.get("spec") or {}).get("title", ""), "from": "jobs.json"})
    DATA.mkdir(parents=True, exist_ok=True)
    LOG.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def record(kind, what, usd=0.0, project="makemusic", title=""):
    """호출 한 번 기록. 기록이 실패해도 노래 만들기는 막지 않는다."""
    try:
        with _lock:
            if not LOG.exists():
                _backfill()
            row = {"t": datetime.now().isoformat(timespec="seconds"), "kind": kind, "what": what, "usd": round(float(usd), 4),
                   "project": project or "makemusic"}
            if title:
                row["title"] = str(title)[:80]
            with LOG.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError as e:
        print("사용료 기록 실패:", e)


def _rows():
    with _lock:
        if not LOG.exists():
            _backfill()
        out = []
        for line in LOG.read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    return out


def budget():
    try:
        b = json.loads(BUDGET.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        b = {}
    return {"credit": b.get("credit"), "since": b.get("since", ""), "rate": b.get("rate") or RATE, "limit": b.get("limit")}


def set_budget(b):
    """{"credit": 달러 또는 null, "since": "YYYY-MM-DD", "rate": 원/달러, "limit": 한 달 예산 달러 또는 null}"""
    def num(v, lo=0.0, hi=100000.0):
        if v in (None, ""):
            return None
        v = float(v)
        if not lo <= v <= hi:
            raise ValueError("숫자가 너무 크거나 작아요")
        return round(v, 2)
    since = str(b.get("since") or date.today().isoformat())[:10]
    date.fromisoformat(since)  # 날짜 모양 확인
    data = {"credit": num(b.get("credit")), "since": since, "rate": num(b.get("rate"), 100, 10000) or RATE, "limit": num(b.get("limit"))}
    DATA.mkdir(parents=True, exist_ok=True)
    BUDGET.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return data


def _gate():
    """결제 관문의 승인 기다리는 것 (읽기만 한다 — 승인은 대시보드에서 사용자가)."""
    try:
        from . import gemini_gate as gate
        s = gate.state()
        return {"pending": [p for p in s["pending"].values()], "free_key": s["free_key"]}
    except Exception:
        return {"pending": [], "free_key": None}


def summary():
    rows = _rows()
    today, month = date.today().isoformat(), date.today().isoformat()[:7]
    b = budget()

    def tot(pred, kind="paid"):
        sel = [r for r in rows if r.get("kind") == kind and pred(r)]
        return {"usd": round(sum(r.get("usd", 0) for r in sel), 2), "n": len(sel)}

    by = {}
    for r in rows:
        if r.get("kind") != "paid":
            continue
        k = r.get("what", "")
        by.setdefault(k, {"what": k, "usd": 0.0, "n": 0})
        by[k]["usd"] = round(by[k]["usd"] + r.get("usd", 0), 2)
        by[k]["n"] += 1
    months = {}
    for r in rows:
        if r.get("kind") == "paid":
            m = r.get("t", "")[:7]
            months[m] = round(months.get(m, 0) + r.get("usd", 0), 2)
    left = None
    if b["credit"] is not None:
        spent_since = sum(r.get("usd", 0) for r in rows if r.get("kind") == "paid" and r.get("t", "")[:10] >= b["since"])
        left = round(b["credit"] - spent_since, 2)
    month_used = tot(lambda r: r.get("t", "").startswith(month))["usd"]
    return {
        "total": tot(lambda r: True), "month": tot(lambda r: r.get("t", "").startswith(month)), "today": tot(lambda r: r.get("t", "").startswith(today)),
        "maybe": tot(lambda r: True, "maybe"), "free_today": tot(lambda r: r.get("t", "").startswith(today), "free")["n"],
        "free_total": tot(lambda r: True, "free")["n"],
        "by": sorted(by.values(), key=lambda x: -x["usd"]), "months": [{"month": k, "usd": v} for k, v in sorted(months.items())],
        "recent": [r for r in rows if r.get("kind") != "free"][-20:][::-1],
        "budget": b, "left": left, "limit_left": None if b["limit"] is None else round(b["limit"] - month_used, 2),
        "gate": _gate(), "links": LINKS, "price": PRICE, "since_log": rows[0].get("t", "")[:10] if rows else "",
        "checked": time.strftime("%Y-%m-%d %H:%M"),
    }
