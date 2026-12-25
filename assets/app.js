const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];
const esc = (s = "") => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const time = (s) => `${Math.floor(Math.round(s) / 60)}:${String(Math.round(s) % 60).padStart(2, "0")}`;
const any = (list) => list[Math.floor(Math.random() * list.length)];
const cover = (name, genre) => `style='--art:${art(name, genre)}'`;

const KINDS = { genre: "장르", voice: "목소리", mood: "분위기", engine: "만드는 곳" };
const ADDS = ["피아노로 시작", "후렴은 합창", "기타 솔로", "스트링", "묵직한 베이스", "속삭이듯", "박수 소리", "조용히 끝나기"];
const IDEAS = [ // 설명, 장르, 분위기
  ["퇴근길 한강 다리 위에서 본 노을", "citypop", "flutter"], ["첫눈 오는 날 걸려 온 전화", "ballad", "sad"], ["월요일 아침을 이기는 주문", "kpop", "bright"],
  ["엄마가 싸 준 김밥 이야기", "folk", "warm"], ["막차를 놓치고 걷는 새벽 골목", "lofi", "calm"], ["시골 장날에 만난 첫사랑", "trot", "bright"],
  ["비 오는 날 문 닫기 직전의 카페", "jazz", "calm"], ["다시 일어서는 마지막 라운드", "rock", "strong"], ["바닷가에서 보내는 아무 계획 없는 하루", "bossa", "warm"],
  ["달빛 아래 강을 건너는 배", "gugak", "calm"], ["양치질이 즐거워지는 노래", "kids", "bright"], ["새벽 세 시, 잠들지 않는 도시", "edm", "strong"],
  ["오래된 친구에게 보내는 사과", "indie", "warm"], ["동네 골목에서 시작한 나의 꿈", "hiphop", "strong"], ["읽고 답하지 못한 메시지", "rnb", "sad"],
  ["별을 향해 떠나는 마지막 우주선", "cinema", "strong"], ["고양이가 주인인 우리 집", "indie", "bright"], ["할머니의 낡은 라디오", "ballad", "warm"],
];
const SITES = [
  ["BandLab", "https://www.bandlab.com", "내 목소리를 녹음해 얹고 믹싱하기"],
  ["SoundCraft", "https://soundcraft.live/", "가입 없이 브라우저에서 바로 편집하기"],
  ["Veena", "https://www.veena.studio", "설명을 적어 트랙별로 편곡받기"],
  ["openDAW", "https://practicalwebtools.com/studio/audio-workstation", "가입 없이 여러 트랙으로 작곡하기"],
  ["Audiotool", "https://www.audiotool.com", "신스 소리를 직접 만들기"],
  ["Soundtrap", "https://www.soundtrap.com", "루프를 이어 붙여 함께 만들기"],
  ["Song Maker", "https://musiclab.chromeexperiments.com/Song-Maker/", "칸을 눌러 멜로디 떠올려 보기"],
  ["LMMS", "https://lmms.io", "컴퓨터에 설치해 비트 만들기"],
  ["GarageBand", "https://www.apple.com/mac/garageband/", "맥과 아이폰에서 녹음하고 편집하기"],
  ["Suno", "https://suno.com/create", "Suno에서 직접 만들기"],
];

const audio = $("#audio");
const S = { genre: "ballad", voice: "f_warm", mood: "bright", engine: "lyria4", tempo: "normal", seconds: 120, topic: "", lyrics: "", extra: "", title: "" };
let options, songs = [], seen = null, drawn = "", current = "", openWords = "", homePick = "", makerPick = "genre", lastVoice = "f_warm", writing = false, sending = false;

function toast(msg) {
  const t = $("#toast");
  t.textContent = msg; t.classList.add("show");
  clearTimeout(toast.t); toast.t = setTimeout(() => t.classList.remove("show"), 4000);
}

async function api(path, body) {
  const r = await fetch(path, body && { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
    .catch(() => { throw new Error("스튜디오가 꺼져 있어요. start.bat을 실행하세요."); });
  const data = await r.json().catch(() => ({}));
  if (r.status === 404 && body) throw new Error("스튜디오 서버가 옛 버전이라 이 기능이 없어요. start.bat 창을 닫고 다시 실행하세요");
  if (!r.ok) throw new Error(data.error || "요청을 처리하지 못했어요");
  return data;
}

function go(view) {
  if (view !== "edit") stopPreview();
  document.body.dataset.view = view;
  if (view === "usage") loadUsage();
  $$("nav button").forEach((b) => (b.dataset.go === (view === "edit" ? "songs" : view) ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current")));
}

// ── 고르기 (홈과 만들기가 같은 값을 쓴다) ──
const labelOf = (k, id) => options[k].find((o) => o.id === id)?.label;

function set(k, v) {
  if (!options[k].some((o) => o.id === v)) return;
  S[k] = v;
  // 이 컴퓨터는 목소리를 만들지 못한다 → 서로 맞춰 준다
  if (k === "engine" && v === "local") S.voice = "none";
  if (k === "voice" && v !== "none" && S.engine === "local") S.engine = "gemini";
  if (S.voice !== "none") lastVoice = S.voice;
}

const chips = (k) => `<div class="chips">${options[k].map((o) => `<button type="button" data-set="${k}" data-v="${esc(o.id)}" aria-pressed="${S[k] === o.id}">${esc(o.label)}</button>`).join("")}</div>`;

function sync() {
  const inst = S.voice === "none";
  // 누른 버튼을 다시 그려도 키보드 초점이 남게
  const f = document.activeElement?.dataset, keep = f?.set ? `[data-set="${f.set}"][data-v="${f.v}"]` : f?.pick ? `[data-pick="${f.pick}"]` : "";
  const box = keep && document.activeElement.closest("form");
  $("#pills").innerHTML = Object.keys(KINDS).map((k) => `<button type="button" data-pick="${k}" aria-expanded="${homePick === k}" aria-label="${KINDS[k]}: ${esc(labelOf(k, S[k]))}">${esc(labelOf(k, S[k]))}</button>`).join("");
  $("#drop").hidden = !homePick;
  $("#drop").innerHTML = homePick ? chips(homePick) : "";
  $("#trio").innerHTML = Object.keys(KINDS).map((k) => `<button type="button" data-pick="${k}" aria-expanded="${makerPick === k}"><small>${KINDS[k]}</small>${esc(labelOf(k, S[k]))}</button>`).join("");
  $("#picks").innerHTML = chips(makerPick);
  for (const el of $$("[data-chips]")) {
    const k = el.dataset.chips;
    el.innerHTML = options[k].map((o) => `<button type="button" data-set="${k}" data-v="${o.id}" aria-pressed="${S[k] === o.id}">${esc(o.label)}</button>`).join("");
  }
  if (keep) box?.querySelector(keep)?.focus({ preventScroll: true });
  for (const el of $$(".topic")) if (el.value !== S.topic) el.value = S.topic;
  for (const k of ["lyrics", "extra", "title"]) if ($("#" + k).value !== S[k]) $("#" + k).value = S[k];
  $("#form").classList.toggle("inst", inst);
  $("#tabSong").setAttribute("aria-pressed", !inst);
  $("#tabInst").setAttribute("aria-pressed", inst);
  $("#lenRow").hidden = S.engine !== "local";
  $("#engineDesc").textContent = $("#quickDesc").textContent = options.engine.find((e) => e.id === S.engine).desc;
  $("#write").disabled = writing;
  $("#quickMake").disabled = sending || (!inst && !S.topic.trim());
  $("#make").disabled = sending || (!inst && !S.topic.trim() && !S.lyrics.trim());
  localStorage.setItem("makemusic", JSON.stringify(S));
}

/** 서버로 보낼 설정. 홈에서는 설명 한 줄만, 만들기에서는 적은 것을 모두 쓴다. */
function spec(full) {
  const inst = S.voice === "none", lyrics = full && !inst ? S.lyrics.trim() : "";
  return { genre: S.genre, mood: S.mood, voice: S.voice, engine: S.engine, tempo: full ? S.tempo : "normal", seconds: full ? S.seconds : 120,
    title: full ? S.title.trim() : "", lyrics, extra: [full && S.extra.trim(), !lyrics && S.topic.trim()].filter(Boolean).join(", ") };
}

async function make(e, full) {
  e.preventDefault();
  sending = true; sync();
  try {
    await api("api/make", { topic: S.topic, spec: spec(full) });
    toast("만들기를 시작했어요");
    homePick = "";
    if (!full || innerWidth <= 860) go("songs");
    await refresh();
    $("#lib .list").scrollTop = 0;
  } catch (err) { toast(err.message); }
  sending = false; sync();
}
$("#quick").addEventListener("submit", (e) => make(e, false));
$("#form").addEventListener("submit", (e) => make(e, true));
// 한 줄 입력칸에서 Enter 를 눌러도 바로 만들지 않는다 (생성 횟수를 쓰기 때문)
$("#form").addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target.matches("input")) e.preventDefault(); });

document.addEventListener("input", (e) => {
  if (!options) return;
  if (e.target.matches(".topic")) S.topic = e.target.value;
  else if (["lyrics", "extra", "title"].includes(e.target.id)) S[e.target.id] = e.target.value;
  else return;
  sync();
});

function useIdea([text, genre, mood]) {
  S.topic = text; set("genre", genre); set("mood", mood);
  sync();
}

const DO = {
  idea() { useIdea(any(IDEAS.filter((i) => i[0] !== S.topic))); },
  ideas: drawIdeas,
  song() { set("voice", lastVoice); sync(); },
  noVoice() { set("voice", "none"); if (makerPick === "voice") makerPick = "genre"; sync(); },
  inst() { set("engine", "local"); go("create"); sync(); },
  mix() {
    const recent = new Set(songs.slice(0, 3).map((s) => s.spec?.genre)); // 최근에 만든 장르는 피한다
    for (const k of ["genre", "mood", "voice"]) {
      if (k === "voice" && S.voice === "none") continue;
      set(k, any(options[k].filter((o) => o.id !== "none" && o.id !== S[k] && !(k === "genre" && recent.has(o.id)))).id);
    }
    sync();
  },
};

$("#write").addEventListener("click", async () => {
  if (!S.topic.trim()) { $("#form .topic").focus(); return toast("어떤 노래인지 먼저 적어 주세요"); }
  if (S.lyrics.trim() && !confirm("지금 있는 가사를 새 가사로 바꿀까요?")) return;
  writing = true; $("#write span").textContent = "쓰는 중"; sync();
  try {
    const r = await api("api/lyrics", { topic: S.topic, spec: { ...spec(true), extra: S.extra } });
    S.lyrics = r.lyrics;
    if (r.title) S.title = r.title;
  } catch (e) { toast(e.message); }
  writing = false; $("#write span").textContent = "Claude로 쓰기"; sync();
});

// 메타 약관이 자동 조작을 금지해서, 요청문 복사와 가사 넣기만 돕고 보내기는 사람이 한다
let rules = "";
fetch("assets/lyrics_rules.txt").then((r) => r.text()).then((t) => (rules = t.trim()));

function copy(text) {
  const box = document.createElement("textarea"); // 휴대폰(http)에서는 clipboard API 가 없어 이 방식을 쓴다
  box.value = text; box.style.cssText = "position:fixed;opacity:0";
  document.body.append(box); box.select();
  const ok = document.execCommand("copy");
  box.remove();
  return ok;
}

/** "제목: …" 줄을 떼어 [제목, 가사] 로. 앞의 인사말과 굵은 글씨 표시는 버린다. */
function splitLyrics(text) {
  const t = text.replace(/\r/g, "").replace(/\*\*|```\w*/g, "").replace(/[ \t]+$/gm, "").trim();
  const m = t.match(/^[#\s]*제목\s*[:：]\s*(.+)$/m);
  return m ? [m[1].trim(), t.slice(m.index + m[0].length).trim()] : ["", t];
}

$("#meta").addEventListener("click", () => {
  if (!S.topic.trim()) { $("#form .topic").focus(); return toast("어떤 노래인지 먼저 적어 주세요"); }
  const style = [labelOf("genre", S.genre), labelOf("mood", S.mood), labelOf("voice", S.voice), S.extra.trim()].filter(Boolean).join(", ");
  const ok = copy(`${rules}\n\n주제: ${S.topic.trim()}\n스타일: ${style}`);
  $("#guide").hidden = false;
  $("#paste").hidden = !navigator.clipboard?.readText;
  if (!ok) return toast("요청문을 복사하지 못했어요. 다시 눌러 주세요.");
  window.open("https://www.meta.ai/", "_blank", "noopener");
});

$("#paste").addEventListener("click", async () => {
  let text = "";
  try { text = await navigator.clipboard.readText(); } catch { return toast("복사한 내용을 읽지 못했어요. 가사 칸에 직접 붙여넣어 주세요."); }
  if (!text.trim() || text.startsWith(rules.slice(0, 20))) return toast("먼저 메타AI의 답을 복사해 주세요");
  if (S.lyrics.trim() && !confirm("지금 있는 가사를 새 가사로 바꿀까요?")) return;
  const [title, lyrics] = splitLyrics(text);
  S.lyrics = lyrics.slice(0, 5000);
  if (title) S.title = title.slice(0, 60);
  $("#guide").hidden = true;
  sync();
});

$("#lyrics").addEventListener("paste", (e) => {
  const [title, lyrics] = splitLyrics(e.clipboardData.getData("text"));
  if (!title) return;
  e.preventDefault();
  document.execCommand("insertText", false, lyrics); // 되돌리기(Ctrl+Z)가 되는 방식
  S.title = title.slice(0, 60);
  $("#guide").hidden = true;
  sync();
});

$("#clear").addEventListener("click", () => {
  const keys = ["topic", "lyrics", "extra", "title"];
  if (keys.some((k) => S[k].trim()) && !confirm("적은 내용을 모두 지울까요?")) return;
  for (const k of keys) S[k] = "";
  sync();
});

// ── 홈 ──
function drawIdeas() {
  const list = [...IDEAS].sort(() => Math.random() - 0.5).slice(0, 3);
  $("#ideas").innerHTML = list.map((i) => `<button class="mini" data-idea="${IDEAS.indexOf(i)}"><i class="cover" ${cover(i[0], i[1])}></i><span><b>${esc(i[0])}</b><small>${esc(labelOf("genre", i[1]))}</small></span></button>`).join("");
}

const site = ([n, u, d]) => `<a class="mini" href="${u}" target="_blank" rel="noopener"><i class="cover" ${cover(n)}></i><span><b>${n}</b><small>${d}</small></span></a>`;

function drawRecent() {
  $("#recent").innerHTML = songs.map((s, i) => (s.audio ? `<button class="mini" data-play="${i}" data-file="${esc(s.file)}"><i class="cover" ${cover(s.title, s.spec?.genre)}><svg><use href="#i-play"/></svg></i>
    <span><b>${esc(s.title)}</b><small>${esc([time(s.seconds), s.labels[0]].filter(Boolean).join(", "))}</small></span></button>` : "")).filter(Boolean).slice(0, 3).join("")
    || `<p class="empty">아직 노래가 없어요. 위에 한 줄 적어 첫 곡을 만들어 보세요.</p>`;
}

function build(catalog) {
  options = { ...catalog, seconds: [60, 120, 180].map((s) => ({ id: s, label: `${s / 60}분` })) };
  let old = {};
  try { old = JSON.parse(localStorage.getItem("makemusic")) || {}; } catch {}
  for (const k of Object.keys(S)) if (options[k]) set(k, old[k]); else if (typeof old[k] === "string") S[k] = old[k];
  $("#adds").innerHTML = ADDS.map((a) => `<button type="button" data-add="${a}">${a}</button>`).join("");
  $("#sites").innerHTML = SITES.map(site).join("");
  $("#siteTop").innerHTML = SITES.slice(0, 3).map(site).join("");
  $("#rail").innerHTML = options.genre.map((g) => `<button data-genre="${esc(g.id)}"><i class="cover" ${cover(g.label, g.id)}></i>${esc(g.label)}</button>`).join("");
  [["#c1", "최근", "rnb"], ["#c2", "아이디어", "kids"], ["#c3", "사이트", "jazz"]].forEach(([id, n, g]) => $(id).style.setProperty("--art", art(n, g)));
  $$(".promo").forEach((p, i) => p.style.setProperty("--art", art("소개" + i, ["citypop", "edm"][i])));
  drawIdeas();
  sync();
}

// ── 노래 목록 ──
function day(d) {
  const ago = (n) => { const x = new Date(); x.setDate(x.getDate() - n); return x.toLocaleDateString("sv"); };
  return d === ago(0) ? "오늘" : d === ago(1) ? "어제" : d;
}

function drawSongs() {
  const q = $("#find").value.trim().toLowerCase();
  let group = "";
  $("#songs").innerHTML = songs.map((s, i) => {
    if (q && ![s.title, ...s.labels].join(" ").toLowerCase().includes(q)) return "";
    const g = s.saved ? s.date : "stage";
    const head = g !== group ? `<h3>${s.saved ? esc(day(s.date)) : "임시 보관함 · 들어 보고 「저장」을 누르면 드라이브에 저장돼요"}</h3>` : "";
    group = g;
    const c = cover(s.title, s.spec?.genre), open = openWords === s.file;
    return `${head}<div class="row" data-file="${esc(s.file)}">
      ${s.audio ? `<button class="cover" ${c} data-play="${i}" aria-label="${esc(s.title)} 재생"><svg><use href="#i-play"/></svg><em>${time(s.seconds)}</em></button>` : `<i class="cover" ${c}></i>`}
      <div class="info">${renaming === s.file ? `<input class="rename" data-renamebox="${esc(s.file)}" value="${esc(s.title)}" maxlength="60" aria-label="새 제목">`
        : `<button type="button" class="title" data-rename="${esc(s.file)}" title="눌러서 제목 바꾸기">${esc(s.title)}</button>`}<span>${esc([s.spec ? labelOf("engine", s.spec.engine) : s.audio ? "" : "Suno 링크", s.spec?.parent && "편집본"].filter(Boolean).join(" · "))}</span>
        <p>${esc([...s.labels, s.spec?.extra].filter(Boolean).join(", "))}</p>
        <div class="acts">${s.lyrics ? `<button data-words="${i}" aria-expanded="${open}">가사</button>` : ""}
          ${s.saved ? `<button disabled class="done">저장됨</button>` : `<button class="keep" data-keep="${esc(s.file)}">저장</button>`}
          <button data-rename="${esc(s.file)}">제목 수정</button>
          <button data-drop="${esc(s.file)}">삭제</button>
          ${s.audio || s.links.length ? `<button data-edit="${i}">${s.draft ? "편집 이어서" : "편집"}</button>` : ""}
          ${s.spec || s.lyrics ? `<button data-load="${i}">이 설정으로 만들기</button>` : ""}
          ${s.links.map((u, n) => `<a href="${esc(u)}" target="_blank" rel="noopener">Suno에서 듣기${s.links.length > 1 ? " " + (n + 1) : ""}</a>`).join("")}</div></div></div>
      ${open ? `<div class="words">${esc(s.lyrics)}</div>` : ""}`;
  }).join("") || `<p class="empty">${q ? "찾는 노래가 없어요" : "아직 노래가 없어요. 첫 곡을 만들어 보세요."}</p>`;
  mark();
  const box = renaming && $("#songs [data-renamebox]");
  if (box) { box.focus(); box.select(); }
}

// ── 목록에서 바로 제목 바꾸기: 제목(또는 「제목 수정」)을 누르면 입력칸 → Enter 저장 · Esc 취소 · 다른 곳을 누르면 저장 ──
let renaming = "";
function startRename(file) { renaming = file; drawSongs(); }
async function endRename(box, keep) {
  if (!renaming || box.dataset.done) return;
  box.dataset.done = "1";
  const file = renaming, s = songs.find((x) => x.file === file), title = box.value.trim();
  renaming = "";
  if (keep && s && title && title !== s.title) {
    s.title = title; // 서버 답을 기다리지 않고 바로 보이게
    try { await api("api/song/rename", { file, title }); toast("제목을 바꿨어요"); }
    catch (err) { toast(err.message); }
    drawn = ""; refresh();
  }
  drawSongs();
}
$("#songs").addEventListener("keydown", (e) => {
  if (!e.target.dataset.renamebox || e.isComposing) return;
  if (e.key === "Enter") { e.preventDefault(); endRename(e.target, true); }
  else if (e.key === "Escape") endRename(e.target, false);
});
$("#songs").addEventListener("focusout", (e) => { if (e.target.dataset.renamebox) endRename(e.target, true); });

function drawJobs(jobs) {
  $("#jobs").innerHTML = [...jobs].reverse().map((j) => {
    const text = j.status === "failed" ? j.error : j.status === "queued" ? "차례를 기다리는 중" : j.step;
    return `<div class="row ${j.status}"><i class="cover"></i><div class="info"><b>${esc(j.spec.title || j.topic || j.labels[0])}</b><span>${esc(labelOf("engine", j.spec.engine))}</span><p>${esc(text)}</p>
      <div class="acts">${j.status === "failed" ? `<button data-act="retry" data-id="${j.id}">${j.pending || j.urls ? "저장 다시 하기" : "다시 만들기"}</button>` : ""}
      ${j.status === "running" ? "" : `<button data-act="dismiss" data-id="${j.id}">지우기</button>`}</div></div></div>`;
  }).join("");
}

async function refresh() {
  clearTimeout(refresh.t);
  let wait = 20000;
  try {
    const st = await api("api/state");
    if (!options) build(st.catalog);
    const key = JSON.stringify([st.jobs, st.songs]);
    if (key !== drawn) {
      drawn = key; songs = st.songs || [];
      drawJobs(st.jobs); drawRecent(); if (!renaming) drawSongs();
      if (!st.songs) $("#songs").innerHTML = `<p class="empty">구글 드라이브 폴더가 안 보여요 (${esc(st.folder)}). 드라이브 앱을 켜 주세요.</p>`;
    }
    if ((!st.staged || !st.features?.includes("aiedit")) && !refresh.warned) { refresh.warned = true; toast("스튜디오 서버가 옛 버전이에요. start.bat 창을 닫고 다시 실행하세요"); }
    const fresh = seen ? st.done.filter((id) => !seen.has(id)) : [];
    if (fresh.length) toast(fresh.every((id) => (st.staged || []).includes(id)) ? "편집본을 만들었어요. 들어 보고 「저장」을 누르면 드라이브에 저장돼요" : "구글 드라이브 music 폴더에 저장했어요");
    seen = new Set(st.done);
    if (st.jobs.some((j) => j.status !== "failed")) wait = 2500;
  } catch (e) { toast(e.message); }
  refresh.t = setTimeout(refresh, wait);
}
$("#find").addEventListener("input", drawSongs);
$("#goFind").addEventListener("click", () => { go("songs"); $("#find").focus(); });

// ── 편집: 문단별로 가사 · 멜로디를 고쳐 임시저장 → 다 고치면 편집본 만들기 → 「저장」으로 드라이브에 ──
const STYLE_KEYS = ["genre", "mood", "voice", "tempo"];
const preview = new Audio();
let E = null; // { src, orig, spec, groups, order, tab, title, melody, items, playing, saving }

/** 한글은 글자마다, 영어는 단어마다 한 음절 (서버 studio/melody.py 와 같은 셈) */
const syl = (t) => (t.match(/[가-힣]/g) || []).length + (t.match(/[A-Za-z]+/g) || []).length;
const sung = (text) => text.split("\n").map((l) => l.trim()).filter((l) => l && !/^\[.*\]$/.test(l));
const partName = (n) => n || "도입";

/** "제목 v3" 처럼 다음 번호. 원곡과 이미 만든 편집본의 번호를 본다 */
function nextTitle(title) {
  const base = title.replace(/\s+v\d+$/, "");
  const nums = songs.map((s) => s.title.match(new RegExp(`^${base.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?:\\s+v(\\d+))?$`))).filter(Boolean).map((m) => +(m[1] || 1));
  return `${base} v${Math.max(1, ...nums) + 1}`.slice(0, 60);
}

/** 가사 → 문단 묶음. 똑같은 문단(되풀이하는 후렴)은 한 번만 고치면 모두 바뀐다 */
function splitParts(text) {
  const parts = [];
  let cur = null;
  for (const raw of text.replace(/\r/g, "").split("\n")) {
    const t = raw.trim(), m = t.match(/^\[(.+)\]$/);
    if (m) parts.push((cur = { name: m[1], lines: [] }));
    else if (t) { if (!cur) parts.push((cur = { name: "", lines: [] })); cur.lines.push(t); }
  }
  const groups = [], order = [];
  for (const p of parts) {
    const orig = p.lines.join("\n");
    let i = groups.findIndex((g) => g.name === p.name && g.orig === orig);
    if (i < 0) i = groups.push({ name: p.name, orig, lyrics: orig, count: 0, melody: null, saved: false, snap: null, preview: "", items: [] }) - 1;
    groups[i].count++;
    order.push(i);
  }
  return { groups, order };
}

const groupKey = (g) => JSON.stringify([g.lyrics.trim(), g.melody ? [g.melody.shape, g.melody.seed, g.melody.tag || ""] : null]);
const changed = (g) => g.lyrics.trim() !== g.orig.trim() || !!g.melody;
const dirty = (g) => (g.snap ? groupKey(g) !== g.snap : changed(g)); // 임시저장 뒤에 또 고쳤거나, 고쳤는데 아직 임시저장하지 않음

async function openEdit(s) {
  const old = s.spec || {};
  const spec = { genre: S.genre, mood: S.mood, voice: S.voice === "none" ? lastVoice : S.voice, engine: S.engine, tempo: "normal", seconds: 120, extra: "" };
  for (const k of [...STYLE_KEYS, "engine", "seconds", "extra"]) if (old[k] !== undefined) spec[k] = old[k];
  if (s.links.length && !old.engine) spec.engine = "suno";
  const { groups, order } = splitParts(s.lyrics || "");
  if (!groups.length && spec.voice !== "none") { groups.push({ name: "Verse", orig: "", lyrics: "", count: 1, melody: null, saved: false, snap: null, preview: "", items: [] }); order.push(0); }
  E = { src: s, orig: { ...spec }, spec, groups, order, melody: null, items: [], tab: spec.voice === "none" ? "melody" : "parts",
        title: nextTitle(s.title), playing: "" };
  // 임시저장이 있으면 이어서
  try {
    const { draft } = await api("api/draft?file=" + encodeURIComponent(s.file));
    if (draft && draft.groups.length === groups.length && draft.groups.every((g, i) => g.orig === groups[i].orig)) {
      draft.groups.forEach((d, i) => Object.assign(groups[i], { lyrics: d.lyrics, melody: d.melody, saved: d.saved, preview: d.preview || "" }));
      groups.forEach((g) => g.saved && Object.assign(g, { snap: groupKey(g), savedLyrics: g.lyrics, savedMelody: g.melody }));
      Object.assign(E.spec, draft.spec);
      if (draft.title) E.title = draft.title;
      toast("임시저장한 편집을 불러왔어요");
    }
  } catch (err) { toast(err.message); }
  E.log = [];
  E.ai = { via: "lyria4", op: s.chain ? "section" : "lyrics", text: "", start: "0:30", end: "0:45", seconds: 20, stem: "drums", act: "swap", busy: false };
  $("#aiName").value = E.title;
  loadAud();
  OU.result = null; OU.done = "";
  loadOu();
  $("#edTitle").textContent = s.title;
  $("#edLabels").textContent = [...s.labels, s.spec ? labelOf("engine", s.spec.engine) : s.links.length ? "Suno" : "", !s.saved && "저장 전"].filter(Boolean).join(", ");
  $("#edPlay").style.setProperty("--art", art(s.title, old.genre));
  $("#edPlay").hidden = !s.audio;
  $("#edAdds").innerHTML = ADDS.map((a) => `<button type="button" data-eadd="${a}">${a}</button>`).join("");
  $("#edExtra").value = E.spec.extra;
  $("#edName").value = E.title;
  go("edit");
  drawParts();
  drawEdit();
  $("#editor .scroll").scrollTop = 0;
}

function setEd(k, v) {
  if (!options[k].some((o) => o.id === v)) return;
  E.spec[k] = v;
  if (k === "engine" && v === "local") E.spec.voice = "none";
  if (k === "voice" && v !== "none" && E.spec.engine === "local") E.spec.engine = E.orig.engine !== "local" ? E.orig.engine : "gemini";
  if (STYLE_KEYS.includes(k) || k === "engine") { E.items = []; E.history = []; E.melody = null; E.groups.forEach((g) => Object.assign(g, { items: [], history: [] })); stopPreview(); }
}

const styleChanged = () => [...STYLE_KEYS, "extra"].some((k) => (E.spec[k] || "") !== (E.orig[k] || ""));
const inst = () => E.spec.voice === "none";

/** 문단별 결과를 이어 붙인 가사와 멜로디 설명 */
function assemble() {
  const lyrics = E.order.map((i) => { const g = E.groups[i]; return (g.name ? `[${g.name}]\n` : "") + g.lyrics.trim(); }).join("\n\n");
  const melody = E.groups.filter((g) => g.melody).map((g) => `${partName(g.name)}: ${g.melody.prompt.replace(/^[^:]*melody:\s*/i, "")}`).join(" | ");
  return { lyrics, melody };
}

/** 어떻게 만들지 — Suno 원곡은 원곡을 붙여(Edit lyrics · Cover) 멜로디를 지킨다 */
function plan() {
  const suno = E.spec.engine === "suno", gs = inst() ? [] : E.groups;
  const newMel = inst() ? !!E.melody : gs.some((g) => g.melody);
  // 원곡 소리가 있고 스타일 · 만드는 곳을 그대로 두면 원곡 위에 바꾼 줄만 새로 부른다 (원곡과 같은 노래)
  const keepOrig = !inst() && !!E.src.audio && !styleChanged() && E.spec.engine === E.orig.engine;
  const sunoUrl = /suno\.com\/song\//.test(E.src.url || "");
  const cond = keepOrig ? "original" : suno && sunoUrl && !newMel ? (styleChanged() ? "cover" : "lyrics") : "";
  const what = [gs.some((g) => g.lyrics.trim() !== g.orig.trim()) && "가사", newMel && "멜로디", styleChanged() && "스타일", E.spec.engine !== E.orig.engine && "만드는 곳"].filter(Boolean);
  const wait = gs.filter(dirty).map((g) => partName(g.name));
  let text;
  if (!what.length) text = "아직 바꾼 것이 없어요. 문단을 고치거나 스타일을 바꿔 보세요.";
  else if (cond === "original") text = "<b>원곡 소리를 그대로 두고 바꾼 줄만 새로 불러 넣어요.</b> 템포 · 멜로디 · 반주 · 고치지 않은 줄은 원곡 그대로예요 (임시저장 미리듣기와 같은 소리). 바뀐 줄은 합성 목소리예요. 30초쯤 걸려요.";
  else if (cond === "lyrics") text = "Suno가 원곡을 붙인 채 <span class=tag>Edit lyrics</span>로 새 가사를 불러요. 멜로디는 그대로예요. 두 곡이 생겨요.";
  else if (cond === "cover") text = "Suno가 원곡을 붙인 채 <span class=tag>Cover</span>로 새 스타일로 다시 불러요. 멜로디와 가사 흐름은 이어져요. 두 곡이 생겨요.";
  else if (E.spec.engine === "local") text = E.melody ? "이 컴퓨터가 고른 멜로디로 연주곡을 다시 만들어요. 요금이 들지 않아요." : "이 컴퓨터가 새 스타일로 연주곡을 다시 만들어요.";
  else {
    const who = labelOf("engine", E.spec.engine);
    text = newMel ? `${who}에 문단별로 고른 멜로디 설명을 함께 보내 새로 불러요. 비슷하게 따라 부르지만 똑같지는 않아요.`
      : suno ? "Suno 곡 주소가 없는 곡이라 원곡을 붙일 수 없어요. 같은 음절 수와 스타일로 새로 불러요."
        : `${who}는 원곡 소리를 받을 수 없어서 같은 음절 수와 스타일로 <b>새 노래를 만들어요 (원곡과 다른 노래가 돼요)</b>.`;
    if (E.spec.engine === "gemini") text += " 한 곡에 0.08달러가 들어요.";
    if (E.spec.engine === "lyria4") text += " 한 곡에 0.10달러가 들어요. 구간 · 악기 하나만 고치려면 「AI 편집」 탭을 쓰세요.";
  }
  const ready = what.length && !wait.length;
  const head = wait.length ? `<b>임시저장하지 않은 문단: ${esc(wait.join(", "))}</b>. 모두 임시저장하면 편집본을 만들 수 있어요. ` : "";
  return { cond, what, ready, text: what.length ? `${head}바꾸는 것: <b>${what.join(" · ")}</b>. ${text} 편집본은 「저장」을 누르기 전까지 임시 보관함에 있어요.` : text };
}

function fitHtml(g) {
  const a = sung(g.orig), b = sung(g.lyrics);
  if (!a.length) return "";
  const off = b.map((l, i) => [i, l, syl(l), a[i] === undefined ? null : syl(a[i])]).filter(([, , n, o]) => o === null || n !== o);
  const head = b.length !== a.length ? `<p><span class="badge">${b.length > a.length ? "+" : ""}${b.length - a.length}줄</span><q>원래 ${a.length}줄, 지금 ${b.length}줄이에요. 줄 수가 같아야 멜로디에 맞아요.</q></p>` : "";
  return head + (off.length
    ? off.map(([i, l, n, o]) => `<p><span class="badge">${o === null ? "새 줄" : (n > o ? "+" : "") + (n - o)}</span><q>${i + 1}. ${esc(l)}</q><span class="desc">${o === null ? n : `${o} → ${n}`}음절</span></p>`).join("")
    : g.lyrics.trim() !== g.orig.trim() ? `<p class="ok">모든 줄이 원래 음절 수와 같아요. 멜로디에 그대로 맞아요.</p>` : "");
}

function stateHtml(g) {
  if (dirty(g)) return `<span class="state wip">${g.snap ? "임시저장 뒤 고침" : "고치는 중"}</span>`;
  if (g.saved) return `<span class="state ok">임시저장됨</span>`;
  return `<span class="state">그대로</span>`;
}

/** 추천 묶음 넘기기: box 는 문단(g) 또는 연주곡 전체(E). history = 지금까지 받은 5개 묶음들 */
function recNav(box, key) {
  const h = box.history || [], at = box.page ?? h.length - 1;
  const other = box.melody && !box.items.includes(box.melody)
    ? `<p class="desc picked">고른 멜로디: <b>${esc(box.melody.name)}</b> (${h.findIndex((b) => b.includes(box.melody)) + 1}번째 추천)</p>` : "";
  return `${other}<div class="recnav">
    ${h.length > 1 ? `<button type="button" class="pill" data-turn="${key}" data-d="-1" ${at ? "" : "disabled"} aria-label="이전 추천 5개">‹ 이전</button>
      <span class="desc">추천 ${at + 1} / ${h.length}</span>
      <button type="button" class="pill" data-turn="${key}" data-d="1" ${at < h.length - 1 ? "" : "disabled"} aria-label="다음 추천 5개">다음 ›</button>` : ""}
    <button type="button" class="pill again" data-again="${key}" ${box.loading ? "disabled" : ""}><svg><use href="#i-mix"/></svg>${box.loading ? "새 멜로디 만드는 중" : "마음에 안 들어요 · 다른 5개 추천"}</button>
  </div>`;
}

const boxOf = (key) => (key === "all" ? E : E.groups[+key.slice(1)]);

/** 새 5개 추천. 이 문단에서 이미 들려준 모양 · 리듬 짝은 빼고 만든다. 고른 멜로디는 그대로 둔다 */
async function recommend(key) {
  const box = boxOf(key), g = key === "all" ? null : box;
  if (g && !sung(g.lyrics).length) return toast("가사를 먼저 적어 주세요");
  box.loading = true; stopPreview(); drawParts(); drawEdit();
  try {
    const exclude = (box.history || []).flat().map((m) => m.combo).filter(Boolean);
    const body = g ? { part: partName(g.name), spec: { ...E.spec, lyrics: `[${partName(g.name)}]\n${g.lyrics}` } } : { spec: { ...E.spec, lyrics: "" } };
    const r = await api("api/edit/melodies", { ...body, exclude });
    box.history = [...(box.history || []), r.items];
    box.page = box.history.length - 1;
    box.items = r.items;
    toast(box.history.length > 1 ? `새 멜로디 5개를 추천했어요 (${box.history.length}번째). 앞의 추천은 「‹ 이전」으로 다시 볼 수 있어요` : g ? `「${partName(g.name)}」 문단에 맞춘 멜로디 5개예요. 들어 보고 고르세요` : "멜로디 5개를 만들었어요. 들어 보고 하나를 고르세요");
  } catch (err) { toast(err.message); }
  box.loading = false; drawParts(); drawEdit();
}

function turn(key, d) {
  const box = boxOf(key);
  box.page = Math.max(0, Math.min(box.history.length - 1, (box.page ?? box.history.length - 1) + d));
  box.items = box.history[box.page];
  stopPreview(); drawParts(); drawEdit();
}

function candHtml(items, picked, key, keepText) {
  return `<div class="mel" role="radio" tabindex="0" data-mpick="${key}" data-n="-1" aria-checked="${!picked}"><span><b>원곡 멜로디 그대로</b><small>${keepText}</small></span></div>`
    + items.map((m, i) => { const id = `${key}:${i}`, on = E.playing === id; return `<div class="mel" role="radio" tabindex="0" data-mpick="${key}" data-n="${i}" aria-checked="${picked === m}">
      <button type="button" class="round${on ? " on" : ""}" data-hear="${id}" aria-label="${esc(m.name)} 듣기"><svg><use href="#i-${on ? "pause" : "play"}"/></svg></button>
      <span><b>${esc(m.name)}</b><small>${esc(m.desc)}</small>${m.notes ? `<code>${esc(m.notes)}</code>` : ""}</span><kbd>${i + 1}</kbd></div>`; }).join("");
}

/** 문단 카드 전체를 다시 그린다 (글자를 칠 때는 drawPart 로 그 카드의 표시만 바꾼다) */
function drawParts() {
  const keep = /suno\.com/.test(E.src.url || "") && E.spec.engine === "suno" ? "Suno가 원곡을 붙여 멜로디를 지켜요" : "가사 음절 수를 맞춰 원곡 흐름을 따라요";
  $("#parts").innerHTML = E.groups.map((g, i) => `<article class="part card" data-g="${i}">
    <header><b>${esc(partName(g.name))}</b>${g.count > 1 ? `<small>${g.count}번 되풀이 · 한 번에 고쳐요</small>` : ""}<span data-state="${i}">${stateHtml(g)}</span>
      <button type="button" class="round${E.playing === "p" + i ? " on" : ""}" data-hear="p${i}" ${g.preview ? "" : "hidden"} aria-label="임시저장본 듣기"><svg><use href="#i-${E.playing === "p" + i ? "pause" : "play"}"/></svg></button></header>
    <div class="pbody"><div class="pl">
    <textarea data-lyr="${i}" rows="${Math.max(2, sung(g.lyrics).length + 1)}" maxlength="3000" spellcheck="false" aria-label="${esc(partName(g.name))} 가사">${esc(g.lyrics)}</textarea>
    <div class="fitlist" data-fitg="${i}">${fitHtml(g)}</div>
    <div class="foot">
      <button type="button" class="pill" data-fitpart="${i}" ${!g.orig || g.lyrics.trim() === g.orig.trim() || g.fitting ? "disabled" : ""}><svg><use href="#i-spark"/></svg>${g.fitting ? "맞추는 중" : "멜로디에 맞추기"}</button>
      <button type="button" class="pill" data-resetpart="${i}">원래대로</button>
      ${g.items.length ? "" : `<button type="button" class="pill" data-melpart="${i}" ${g.loading ? "disabled" : ""}><svg><use href="#i-spark"/></svg>${g.loading ? "만드는 중" : "이 문단 멜로디 5개"}</button>`}
    </div>
    </div>
    ${g.items.length || g.melody ? `<div class="pr">` : ""}${g.items.length ? `<div class="mels" role="radiogroup" aria-label="${esc(partName(g.name))} 멜로디">${candHtml(g.items, g.melody, "g" + i, keep)}</div>${recNav(g, "g" + i)}`
      : g.melody ? `<p class="desc">고른 멜로디: <b>${esc(g.melody.name)}</b> <button type="button" class="pill" data-unmel="${i}">원곡 멜로디로</button></p>` : ""}${g.items.length || g.melody ? `</div>` : ""}
    </div>
    ${g.preview && !(g.savedMelody ?? g.melody) && !inst() ? `<p class="desc note">멜로디를 고르지 않은 문단은 기본 멜로디로 불러 줘요. 편집본에서는 원곡 흐름을 따라요.</p>` : ""}
    <div class="saverow">
      <button type="button" class="make savepart" data-savepart="${i}" ${dirty(g) && !g.busy ? "" : "disabled"}>${g.busy ? "임시저장 중" : dirty(g) ? "이 문단 임시저장" : g.saved ? "임시저장됨" : "고친 것이 없어요"}</button>
      <button type="button" class="playpart${E.playing === "p" + i ? " on" : ""}" data-hear="p${i}" data-label="이 문단 듣기" ${g.preview ? "" : "hidden"}><svg><use href="#i-${E.playing === "p" + i ? "pause" : "play"}"/></svg><span>${E.playing === "p" + i ? "멈추기" : "이 문단 듣기"}</span></button>
    </div>
  </article>`).join("") || `<p class="empty">고칠 가사가 없어요</p>`;
}

function drawPart(i) {
  const g = E.groups[i], card = $(`[data-g="${i}"]`);
  if (!card) return;
  card.querySelector("[data-fitg]").innerHTML = fitHtml(g);
  card.querySelector("[data-state]").innerHTML = stateHtml(g);
  card.querySelector("[data-fitpart]").disabled = !g.orig || g.lyrics.trim() === g.orig.trim() || !!g.fitting;
  const b = card.querySelector("[data-savepart]");
  b.disabled = !dirty(g) || !!g.busy;
  b.textContent = g.busy ? "임시저장 중" : dirty(g) ? "이 문단 임시저장" : g.saved ? "임시저장됨" : "고친 것이 없어요";
}

function drawEdit() {
  if (!E) return;
  if (inst() && E.tab === "parts") E.tab = "melody";
  if (!inst() && E.tab === "melody") E.tab = "parts";
  $("#tabParts").hidden = inst();
  $("#tabMel").hidden = !inst();
  $$("#editor [data-tab]").forEach((b) => b.setAttribute("aria-pressed", E.tab === b.dataset.tab));
  $$("#editor [data-pane]").forEach((p) => (p.hidden = p.dataset.pane !== E.tab));
  for (const el of $$("[data-ed]")) {
    const k = el.dataset.ed;
    el.className = k === "engine" ? "seg" : "chips";
    el.innerHTML = options[k].map((o) => `<button type="button" data-eset="${k}" data-v="${esc(o.id)}" aria-pressed="${E.spec[k] === o.id}">${esc(o.label)}</button>`).join("");
  }
  const saved = E.groups.filter((g) => g.saved).length;

  $("#listenAll").disabled = !saved;
  $("#listenAll span").textContent = E.playing === "all" ? "멈추기" : "임시저장본 전체 듣기";
  $("#dropDraft").disabled = !saved;
  $("#keepDraft").disabled = !saved || !!E.keeping || !E.src.audio;
  $("#keepDraft span").textContent = E.keeping ? "새 버전 만드는 중" : "지금까지 고친 대로 새 버전 저장";
  // 연주곡: 곡 전체 멜로디
  $("#melDesc").textContent = "같은 장르와 분위기로 선율이 다른 연주 5개를 이 컴퓨터에서 만들어 들려줘요. 요금이 들지 않아요.";
  $("#melMake span").textContent = E.loading ? "만드는 중" : "멜로디 5개 만들기";
  $("#melMake").disabled = !!E.loading;
  $("#melMake").hidden = !!E.items.length;
  $("#mels").innerHTML = candHtml(E.items, E.melody, "all", "원곡 그대로 두고 스타일만 바꿔요");
  $("#melNav").innerHTML = E.items.length ? recNav(E, "all") : "";
  if (E.tab === "arr") drawAud();
  if (E.tab === "ai") drawAi();
  $("#edWhere").hidden = E.tab === "ai";
  drawSplit();
  refreshPlan();
}

// ── AI 편집: Lyria 4 (API) · Flow Music (ego 브라우저) ──
const AI_VIA = {
  lyria4: ["Lyria 4 · API", "구글 공식 API. 한 번 고칠 때마다 0.10달러."],
  flowmusic: ["Flow Music · ego 브라우저", "구글 Flow Music 사이트(Lyria 4)를 ego 브라우저로 조작해요. 내 계정으로 무료. ego 브라우저에서 Flow Music에 로그인되어 있어야 해요."],
};
const AI_OPS = [["section", "구간 다시 만들기"], ["lyrics", "가사 바꾸기"], ["stem", "악기 하나 바꾸기"], ["extend", "뒤로 늘리기"],
  ["prepend", "앞에 도입 붙이기"], ["cover", "커버 (장르 바꾸기)"], ["free", "말로 편집"]];
const AI_STEMS = [["drums", "드럼"], ["bass", "베이스"], ["guitar", "기타"], ["piano", "피아노 · 건반"], ["synth", "신스"], ["strings", "스트링"],
  ["brass", "브라스"], ["vocals", "리드 보컬"], ["backing", "코러스"]];
const secs = (v) => { const m = String(v).trim().match(/^(?:(\d+):)?(\d+(?:\.\d+)?)$/); return m ? (+(m[1] || 0)) * 60 + +m[2] : NaN; };

/** 문단별 편집에서 바꾼 줄 → [원래 줄, 새 줄] */
function aiLines() {
  const out = [];
  for (const g of E.groups) {
    const a = sung(g.orig), b = sung(g.lyrics);
    a.forEach((l, i) => { if (b[i] !== undefined && b[i] !== l) out.push([l, b[i]]); });
  }
  return out;
}

function aiCheck() {
  const a = E.ai, s = E.src;
  if (!s.audio) return "원곡 소리 파일이 없는 곡(링크만 있는 곡)이라 AI로 고칠 수 없어요.";
  if (a.op === "section" && !(secs(a.end) - secs(a.start) >= 1)) return "시작 · 끝 시각을 0:30 처럼 적어 주세요 (끝이 1초 이상 뒤).";
  if (a.op === "lyrics" && !aiLines().length) return "「문단별 편집」에서 가사를 먼저 고쳐 주세요 (임시저장은 안 해도 돼요).";
  if ((a.op === "cover" || a.op === "free" || (a.op === "stem" && a.act !== "remove" && a.act !== "add")) && !a.text.trim()) return "어떻게 바꿀지 적어 주세요.";
  return "";
}

function drawAi() {
  const a = E.ai, s = E.src;
  $("#aiVia").innerHTML = Object.entries(AI_VIA).map(([k, [l]]) => `<button type="button" data-aivia="${k}" aria-pressed="${a.via === k}">${l}</button>`).join("");
  let how = AI_VIA[a.via][1];
  if (a.via === "lyria4") how += s.chain ? " 이 곡은 Lyria 4로 만든 곡이라 <b>고친 곳 말고는 그대로 둔 채</b> 이어서 고쳐요."
    : " 이 곡은 Lyria 4가 만든 기록이 없어서, 원곡에서 목소리를 뗀 <b>반주를 참고 소리로 보내 새로 불러요</b> (원곡과 다른 녹음이 돼요. 목소리 분리에 몇 분 걸릴 수 있어요).";
  else how += s.flow || /flowmusic\.app\/song\//.test(s.url || "") ? " 이 곡은 Flow Music에 있는 곡이라 「Remix」로 붙여서 고쳐요." : " 원곡 파일을 Flow Music에 올리고(처음 한 번은 ego 창에서 업로드 안내에 「I agree」를 눌러 주세요), 고칠 내용을 말로 시킨 뒤 결과를 받아 와요.";
  $("#aiViaDesc").innerHTML = how;
  $("#aiOps").innerHTML = AI_OPS.map(([k, l]) => `<button type="button" data-aiop="${k}" aria-pressed="${a.op === k}">${l}</button>`).join("");
  const ta = (ph) => `<textarea data-ai="text" rows="2" maxlength="600" placeholder="${ph}">${esc(a.text)}</textarea>`;
  const f = {
    section: `<div class="row2"><span>구간</span><input class="t" data-ai="start" value="${esc(a.start)}" aria-label="시작"> ~ <input class="t" data-ai="end" value="${esc(a.end)}" aria-label="끝">
      <button type="button" class="pill" data-aicur="start">지금 위치를 시작으로</button><button type="button" class="pill" data-aicur="end">지금 위치를 끝으로</button></div>${ta("예) 신스 대신 일렉 기타 솔로로 / 드럼을 빼고 조용하게")}`,
    lyrics: `<div class="pairs">${aiLines().map(([o, n]) => `<p><s>${esc(o)}</s> → <b>${esc(n)}</b></p>`).join("") || `<p class="desc">「문단별 편집」 탭에서 바꾸고 싶은 줄을 고치면 여기에 나와요.</p>`}</div>${ta("더 바랄 점 (선택) 예) 마지막 줄은 더 힘 있게")}`,
    stem: `<div class="row2"><select data-ai="stem" aria-label="악기">${AI_STEMS.map(([k, l]) => `<option value="${k}" ${a.stem === k ? "selected" : ""}>${l}</option>`).join("")}</select>
      <select data-ai="act" aria-label="어떻게">${[["swap", "다른 악기로 바꾸기"], ["rework", "다시 연주하기"], ["remove", "빼기"], ["add", "더하기"]].map(([k, l]) => `<option value="${k}" ${a.act === k ? "selected" : ""}>${l}</option>`).join("")}</select></div>
      ${ta("예) 어쿠스틱 기타로 / 더 가볍고 통통 튀게")}`,
    extend: `<div class="row2"><span>늘릴 길이</span><input class="t" type="number" min="5" max="120" data-ai="seconds" value="${a.seconds}">초</div>${ta("예) 후렴을 한 번 더 부르고 조용히 끝나기")}`,
    prepend: `<div class="row2"><span>도입 길이</span><input class="t" type="number" min="5" max="120" data-ai="seconds" value="${a.seconds}">초</div>${ta("예) 빗소리와 피아노로 시작")}`,
    cover: ta("예) 1980년대 시티팝, 펑키한 베이스와 신스"),
    free: ta("예) 두 번째 후렴 뒤에 8마디 브리지를 넣어 줘"),
  }[a.op];
  const mine = a.op === "lyrics" || inst() ? [] : aiLines();
  $("#aiForm").innerHTML = f + (mine.length ? `<p class="desc note">「문단별 편집」에서 고친 가사 ${mine.length}줄도 함께 바꿔 불러요.</p>
    <div class="pairs">${mine.map(([o, n]) => `<p><s>${esc(o)}</s> → <b>${esc(n)}</b></p>`).join("")}</div>` : "");
  $("#aiPlanBox").hidden = !s.plan;
  $("#aiPlan").textContent = s.plan || "";
  const why = aiCheck();
  $("#aiSum").innerHTML = why ? esc(why) : `「${esc(AI_OPS.find((o) => o[0] === a.op)[1])}」을 ${a.via === "lyria4" ? "Lyria 4 API" : "Flow Music"}로 해요. 결과는 임시 보관함에 새 버전으로 생기고, 원곡은 그대로예요.${a.via === "lyria4" ? " 0.10달러가 들어요." : ""}`;
  $("#aiGo").disabled = a.busy || !!why;
  $("#aiGo span").textContent = a.busy ? "보내는 중" : "AI로 고치기";
}

async function aiGo() {
  const a = E.ai;
  if (aiCheck()) return;
  if (a.via === "lyria4" && !confirm("Lyria 4 API로 고칠까요? 0.10달러가 들어요.")) return;
  a.busy = true; drawAi();
  const lines = inst() ? [] : aiLines(); // 문단별 편집에서 고친 가사는 어떤 AI 편집이든 함께 반영
  try {
    await api("api/aiedit", { file: E.src.file, via: a.via, op: a.op, text: a.text, start: secs(a.start), end: secs(a.end), seconds: +a.seconds,
      stem: a.stem, act: a.act, lines, lyrics: lines.length ? assemble().lyrics : "", title: $("#aiName").value.trim() });
    toast("AI 편집을 시작했어요. 「내 노래」에서 진행 상황을 볼 수 있어요");
    E.title = nextTitle(E.title); $("#aiName").value = E.title;
    refresh();
  } catch (err) { toast(err.message); }
  a.busy = false; drawAi();
}
$("#aiGo").addEventListener("click", aiGo);
$("#aiForm").addEventListener("input", (e) => {
  const k = e.target.dataset.ai;
  if (!k || !E) return;
  E.ai[k] = e.target.value;
  if (e.target.tagName === "SELECT") return drawAi();
  // 글자를 칠 때는 다시 그리지 않는다 (커서가 튀지 않게) → 안내 · 버튼만
  const why = aiCheck();
  $("#aiGo").disabled = E.ai.busy || !!why;
  $("#aiSum").textContent = why || `「${AI_OPS.find((o) => o[0] === E.ai.op)[1]}」을 ${E.ai.via === "lyria4" ? "Lyria 4 API" : "Flow Music"}로 해요. 결과는 임시 보관함에 새 버전으로 생겨요.`;
});

function refreshPlan() {
  const p = plan();
  $("#edPlan").innerHTML = p.text;
  $("#edSave").disabled = !!E.saving || !p.ready;
  $("#edFinal").hidden = !p.ready; // 고친 문단을 모두 임시저장해야 나타난다
  drawSum(p);
}

function drawSum(p = plan()) {
  if (!E) return;
  const saved = E.groups.filter((g) => g.saved).length, wip = E.groups.filter(dirty).length;
  $("#draftSum").innerHTML = `문단 ${E.groups.length}개 중 <b>${saved}개</b> 임시저장${wip ? ` · 고치는 중 ${wip}개` : ""}`
    + (p.ready ? `<br><span class="ok">고친 문단은 모두 임시저장했어요. 더 고치거나, 「새 버전 저장」·「편집본 만들기」로 완성하세요.</span>`
      : wip ? `<br><span class="desc">고치는 문단을 모두 임시저장하면 맨 아래에 「편집본 만들기」가 나타나요.</span>` : "");
}

function stopPreview() {
  preview.pause();
  if (E) E.playing = "";
}
preview.addEventListener("ended", () => { stopPreview(); redrawPlay(); });

function redrawPlay() {
  if (!E) return;
  $$("#editor [data-hear]").forEach((b) => {
    const on = E.playing === b.dataset.hear;
    b.classList.toggle("on", on);
    b.querySelector("use").setAttribute("href", on ? "#i-pause" : "#i-play");
    if (b.dataset.label) b.querySelector("span").textContent = on ? "멈추기" : b.dataset.label;
  });
  $("#listenAll span").textContent = E.playing === "all" ? "멈추기" : "임시저장본 전체 듣기";
}

/** id: "p3" 문단 임시저장본, "g3:1" 문단 후보, "all:1" 연주곡 후보, "all" 전체 */
function hear(id, url) {
  if (E.playing === id) { stopPreview(); return redrawPlay(); }
  if (id === "arr" && !url) return listenArr();
  if (!url) {
    const [k, n] = id.split(":");
    if (id[0] === "p") url = E.groups[+id.slice(1)].preview;
    else url = "melody/" + (k === "all" ? E.items : E.groups[+k.slice(1)].items)[+n].file;
  }
  audio.pause();
  preview.src = url;
  preview.play().catch(() => toast("미리듣기를 재생하지 못했어요"));
  E.playing = id;
  redrawPlay();
}

function pick(key, n) {
  if (key === "all") { E.melody = n < 0 ? null : E.items[n]; return drawEdit(); }
  const i = +key.slice(1), g = E.groups[i];
  g.melody = n < 0 ? null : g.items[n];
  drawParts(); refreshPlan(); drawEdit();
}

/** 임시저장할 내용: 지금 저장하는 문단은 지금 모습, 다른 문단은 마지막으로 임시저장한 모습 */
function draftOf(now) {
  return { title: E.title, spec: E.spec, order: E.order, groups: E.groups.map((g, i) => {
    if (i === now || !g.saved) return { name: g.name, orig: g.orig, lyrics: i === now ? g.lyrics : g.orig, count: g.count, melody: i === now ? g.melody : null, saved: i === now };
    return { name: g.name, orig: g.orig, lyrics: g.savedLyrics ?? g.lyrics, count: g.count, melody: g.savedMelody ?? g.melody, saved: true };
  }) };
}

async function savePart(i) {
  const g = E.groups[i];
  g.busy = true; drawPart(i);
  try {
    const r = await api("api/draft/save", { file: E.src.file, draft: draftOf(i), group: i });
    Object.assign(g, { saved: true, snap: groupKey(g), preview: r.preview, savedLyrics: g.lyrics, savedMelody: g.melody });
    toast(r.mode === "synth" ? `임시저장했어요. 원곡 위에 바꿔 부를 수 없어 이 컴퓨터 연주로 들려줘요 (${r.why})`
      : r.warn ? `임시저장했어요. ⚠ ${r.warn}` : `「${partName(g.name)}」 문단을 임시저장했어요. 「이 문단 듣기」로 원곡 위에서 바꾼 가사를 들어 보세요`);
    hear("p" + i, r.preview); // 저장하자마자 들려준다
  } catch (err) { toast(err.message); }
  g.busy = false;
  drawParts(); drawEdit();
}

$("#parts").addEventListener("input", (e) => {
  const i = e.target.dataset.lyr;
  if (i === undefined) return;
  E.groups[i].lyrics = e.target.value;
  drawPart(+i); drawEdit();
  e.target.rows = Math.max(2, e.target.value.split("\n").length + 1);
});

$("#parts").addEventListener("click", async (e) => {
  const b = e.target.closest("button"), d = b?.dataset;
  if (b && d.fitpart !== undefined) {
    const g = E.groups[d.fitpart];
    g.fitting = true; drawPart(+d.fitpart); b.textContent = "맞추는 중";
    try {
      const head = g.name ? `[${g.name}]\n` : "";
      const r = await api("api/edit/fit", { original: head + g.orig, lyrics: head + g.lyrics });
      g.lyrics = sung(r.lyrics).join("\n");
      const off = sung(g.lyrics).filter((l, k) => syl(l) !== syl(sung(g.orig)[k] || "")).length;
      toast(off ? `${off}줄은 아직 음절 수가 달라요. 직접 다듬어 주세요.` : `「${partName(g.name)}」 문단을 멜로디에 맞췄어요`);
    } catch (err) { toast(err.message); }
    g.fitting = false; drawParts(); drawEdit();
  } else if (b && d.resetpart !== undefined) {
    const g = E.groups[d.resetpart];
    if (dirty(g) && !confirm(`「${partName(g.name)}」 문단을 원래 가사와 멜로디로 돌릴까요?`)) return;
    Object.assign(g, { lyrics: g.orig, melody: null });
    drawParts(); drawEdit();
  } else if (b && d.unmel !== undefined) {
    E.groups[d.unmel].melody = null; drawParts(); drawEdit();
  } else if (b && d.melpart !== undefined) recommend("g" + d.melpart);
  else if (b && d.savepart !== undefined) savePart(+d.savepart);
});

// 후보 고르기 (카드를 누르거나 숫자 키 1~5)
$("#editor").addEventListener("click", (e) => {
  const r = e.target.closest(".mel[data-mpick]");
  if (r && !e.target.closest("button")) pick(r.dataset.mpick, +r.dataset.n);
});
$("#editor").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && e.target.matches("input")) e.preventDefault();
  const r = e.target.closest?.(".mel[data-mpick]");
  if (r && (e.key === " " || e.key === "Enter") && e.target === r) { e.preventDefault(); pick(r.dataset.mpick, +r.dataset.n); }
  if (/^[1-5]$/.test(e.key) && !e.target.matches("input, textarea")) {
    const box = e.target.closest?.(".part") || (E.tab === "melody" ? $("#mels") : null);
    const key = box?.dataset.g !== undefined ? "g" + box.dataset.g : box ? "all" : "";
    const list = key === "all" ? E.items : key ? E.groups[key.slice(1)].items : [];
    if (list[e.key - 1]) { hear(`${key}:${e.key - 1}`); pick(key, e.key - 1); }
  }
});

$("#edExtra").addEventListener("input", (e) => { E.spec.extra = e.target.value; refreshPlan(); });
$("#edName").addEventListener("input", (e) => (E.title = e.target.value));

$("#melMake").addEventListener("click", () => recommend("all"));

// 「다른 5개 추천」 · 「‹ 이전」 · 「다음 ›」 (문단 카드와 연주곡 멜로디 모두)
$("#editor").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-again], button[data-turn]");
  if (!b || b.disabled) return;
  if (b.dataset.again) recommend(b.dataset.again);
  else turn(b.dataset.turn, +b.dataset.d);
});

// ── 파일로 나누기 ── 임시저장한 대로(없으면 원곡 그대로) 가사 · 악보 · 목소리 · 연주를 받는다
const SPLIT_INFO = "임시저장한 문단은 고친 가사로, 나머지는 원곡 그대로 나눠요. 악보 PDF는 가사가 붙은 오선 악보, 편집용(.musicxml)은 MuseScore 에서 고칠 수 있고, MIDI는 OpenUtau 에서 열려요. 처음 한 번은 20초쯤 걸려요. 고친 파일은 「고친 파일 다시 넣기」로: 가사 · 악보는 문단 카드에 들어가고(들어 본 뒤 임시저장), 목소리 · 연주는 나눈 다른 쪽과 합쳐 새 버전이 돼요.";

function drawSplit() {
  const busy = !!E.splitBusy;
  $$("#splitDl [data-split], #splitUp [data-up]").forEach((b) => (b.disabled = busy));
  $("#splitSend").disabled = busy;
  $("#splitSend b").textContent = E.splitBusy === "send" ? "Audacity로 보내는 중" : "Audacity로 보내기";
  if (busy) {
    $("#splitInfo").textContent = { pdf: "악보를 그리는 중… 10초쯤 걸려요", send: "나눈 뒤 Audacity 새 창에 트랙 3개를 여는 중… 30초~1분쯤 걸려요",
      score: "고친 악보를 원곡 줄과 맞춰 보는 중… 처음엔 20초쯤 걸려요", stem: "고친 소리를 올려 나눈 다른 쪽과 합치는 중… 1분쯤 걸려요" }[E.splitBusy]
      || "나누는 중… 처음엔 20초쯤, 3분 곡 목소리 분리를 새로 하면 더 걸려요";
    return;
  }
  if (E.sent) { $("#splitInfo").textContent = E.sent; return; }
  const r = E.split;
  $("#splitInfo").textContent = !r ? SPLIT_INFO
    : (r.clean ? "목소리는 demucs 로 깨끗이 뗀 것이에요." : "지금은 빠른 분리라 목소리에 반주가 조금 섞여요." + (r.upgrading ? " 뒤에서 깨끗이 떼는 중(10분 안쪽)이니 끝난 뒤 다시 받으면 더 깨끗해요." : ""))
      + ` 악보 ${r.notes}음` + (r.sheet.bpm ? ` · ${r.sheet.key}장조로 짐작 · 빠르기 ${r.sheet.bpm} · ${r.sheet.bars}마디` : "") + ` · 고친 문단 ${r.edited}개.`
      + (r.sheet.bpm ? " 박자 · 조는 소리에서 짐작한 것이라 MuseScore 에서 다듬으면 더 정확해요." : "");
}

function download(f) {
  const a = document.createElement("a");
  a.href = f.url; a.download = f.name;
  document.body.append(a); a.click(); a.remove();
}

/** 임시저장한 대로 나눈 결과 (같은 내용이면 다시 나누지 않는다). 실패하면 null */
async function ensureSplit() {
  const draft = draftOf(-1);  // 임시저장한 문단만 고친 가사로
  const sig = JSON.stringify(draft);
  if (E.split && E.splitSig === sig) return E.split;
  E.splitBusy = true; drawSplit();
  try { E.split = await api("api/split", { file: E.src.file, draft }); E.splitSig = sig; }
  catch (err) { toast(err.message); E.split = null; }
  E.splitBusy = false; drawSplit();
  return E.split;
}

$("#splitDl").addEventListener("click", async (e) => {
  const b = e.target.closest("[data-split]");
  if (!b || !E || E.splitBusy) return;
  E.sent = "";
  if (!(await ensureSplit())) return;
  if (b.dataset.split !== "pdf") { drawSplit(); return download(E.split.files[b.dataset.split]); }
  E.splitBusy = "pdf"; drawSplit();
  try { download({ url: URL.createObjectURL(await sheetPdf(E.split)), name: `${E.split.title} - 악보.pdf` }); }
  catch (err) { toast("악보를 그리지 못했어요: " + err.message); }
  E.splitBusy = false; drawSplit();
});

$("#splitSend").addEventListener("click", async () => {
  if (!E || E.splitBusy) return;
  E.splitBusy = "send"; E.sent = ""; drawSplit();
  try {
    const r = await api("api/split/audacity", { file: E.src.file, draft: draftOf(-1) });
    E.sent = `PC의 Audacity 새 창에 「${r.tracks.join(" · ")}」 트랙을 열었어요. 목소리 + 연주를 함께 들으면 바꿔 부른 곡 그대로이고, 악보 멜로디는 악보를 소리로 바꾼 안내 트랙이에요(필요 없으면 음소거). `
      + `다듬은 뒤 「파일 → 내보내기 → 오디오 내보내기」로 ${r.export} 에 저장하고 「편곡 · Audacity」 탭의 「가져오기」를 누르면 새 버전이 돼요.`;
    toast("Audacity에 트랙 3개를 보냈어요");
    loadAud();
  } catch (err) { toast(err.message); }
  E.splitBusy = false; drawSplit();
});

// ── OpenUtau 목소리 ── 임시저장한 대로 나눈 MIDI(음표마다 가사)를 고른 음원이 부르고, 연주와 함께 Audacity 새 창에 연다
const OU = { singers: [], phonemizers: [], folder: "", error: "", busy: "", result: null };

async function loadOu(force) {
  if (OU.loaded && !force) return drawOu();
  try { Object.assign(OU, await api("api/openutau"), { loaded: true }); }
  catch (err) { OU.error = err.message; }
  drawOu();
}

function drawOu() {
  const keep = localStorage.getItem("ouSinger") || "", keepPh = localStorage.getItem("ouPh") || "";
  const esc = (t) => String(t).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  $("#ouSinger").innerHTML = OU.singers.length
    ? OU.singers.map((s) => `<option value="${esc(s.id)}"${s.id === keep ? " selected" : ""}>${esc(s.name)}${s.type === "DiffSinger" ? " · DiffSinger" : ""}</option>`).join("")
    : `<option value="">설치된 음원이 없어요</option>`;
  $("#ouPh").innerHTML = `<option value="">음원에 맞게 자동</option>`
    + OU.phonemizers.map((p) => `<option value="${esc(p.id)}"${p.id === keepPh ? " selected" : ""}>${esc(p.tag)} · ${esc(p.name)}</option>`).join("");
  const busy = !!OU.busy || !!(E && E.splitBusy);
  $("#ouSend").disabled = busy || !OU.singers.length;
  $("#ouInstall").disabled = busy;
  $("#ouSend b").textContent = OU.busy === "voice" ? "목소리 만드는 중…" : "목소리 만들기 → Audacity로";
  $("#ouDl").hidden = !OU.result;
  $("#ouInfo").textContent = OU.busy === "voice" ? "악보(MIDI)를 OpenUtau 로 부르는 중… 3분 곡에 1~2분, DiffSinger 음원은 더 걸려요. 끝나면 Audacity 새 창에 「OpenUtau 목소리 · 연주」 두 트랙이 열려요."
    : OU.busy === "install" ? "음원을 음원 폴더에 푸는 중…"
    : OU.done ? OU.done
    : OU.error ? OU.error
    : !OU.singers.length ? `OpenUtau 음원(보이스뱅크)이 아직 없어요. 한국어 음원 .zip 을 「음원 설치」로 넣거나, 음원 폴더(${OU.folder})에 풀어 주세요. OpenUtau 에서 쓰는 UTAU(CVVC · CV · VCV) · DiffSinger 음원이 모두 돼요.`
    : `임시저장한 문단은 고친 가사로, 나머지는 원곡 가사로 MIDI 를 만들어 고른 목소리가 원곡 멜로디 · 박자 그대로 불러요. 원래 목소리 대신 이 목소리를 연주와 합쳐요. 음원 폴더: ${OU.folder}`;
}

$("#ouSinger").addEventListener("change", (e) => localStorage.setItem("ouSinger", e.target.value));
$("#ouPh").addEventListener("change", (e) => localStorage.setItem("ouPh", e.target.value));

$("#ouSend").addEventListener("click", async () => {
  if (!E || OU.busy || E.splitBusy) return;
  const singer = $("#ouSinger").value;
  if (!singer) return toast("목소리(음원)를 먼저 골라 주세요");
  OU.busy = "voice"; OU.done = ""; OU.result = null; drawOu();
  try {
    const r = await api("api/openutau/voice", { file: E.src.file, draft: draftOf(-1), singer, phonemizer: $("#ouPh").value });
    OU.result = r;
    OU.done = `「${r.singer}」(${r.phonemizer}) 목소리를 만들어 PC의 Audacity 새 창에 「${(r.tracks || []).join(" · ")}」 트랙으로 열었어요. 함께 재생하면 합친 곡이에요. `
      + `다듬은 뒤 「파일 → 내보내기 → 오디오 내보내기」로 ${r.export} 에 저장하고 「편곡 · Audacity」 탭의 「가져오기」를 누르면 새 버전이 돼요. 아래에서 합친 곡 · 목소리 · OpenUtau 프로젝트(.ustx, OpenUtau 에서 열어 다듬기)도 받을 수 있어요.`;
    toast("OpenUtau 목소리를 Audacity로 보냈어요");
    loadAud();
  } catch (err) { OU.error = ""; OU.done = err.message; toast(err.message); }
  OU.busy = ""; drawOu();
});

$("#ouDl").addEventListener("click", (e) => {
  const b = e.target.closest("[data-ou]");
  if (b && OU.result) download(OU.result.files[b.dataset.ou]);
});

$("#ouInstall").addEventListener("click", () => { const f = $("#ouFile"); f.value = ""; f.click(); });

$("#ouFile").addEventListener("change", async (e) => {
  const file = e.target.files[0];
  if (!file || OU.busy) return;
  OU.busy = "install"; OU.done = ""; drawOu();
  try {
    const r = await fetch("api/openutau/install?name=" + encodeURIComponent(file.name), { method: "POST", body: file })
      .catch(() => { throw new Error("스튜디오가 꺼져 있어요. start.bat을 실행하세요."); });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.error || "음원을 설치하지 못했어요");
    Object.assign(OU, data, { loaded: true, error: "" });
    const made = OU.singers.find((s) => data.installed.some((d) => s.location.endsWith(d) || s.id.startsWith(d)));
    if (made) localStorage.setItem("ouSinger", made.id);
    OU.done = `음원을 설치했어요: ${data.installed.join(", ")}`;
    toast("음원을 설치했어요");
  } catch (err) { OU.done = err.message; toast(err.message); }
  OU.busy = ""; drawOu();
});

// ── 고친 파일 다시 넣기 ── 가사는 문단 카드에 바로, 악보는 바뀐 줄의 가사 · 멜로디를 문단 카드에, 목소리 · 연주는 새 버전으로
const UP_ACCEPT = { lyrics: ".txt,text/plain", score: ".musicxml,.xml,.mxl,.mid,.midi", vocal: ".wav,.mp3,.flac,.ogg,.m4a,.aiff,audio/*", inst: ".wav,.mp3,.flac,.ogg,.m4a,.aiff,audio/*" };

$("#splitUp").addEventListener("click", (e) => {
  const b = e.target.closest("[data-up]");
  if (!b || !E || E.splitBusy) return;
  const f = $("#upFile");
  f.dataset.kind = b.dataset.up; f.accept = UP_ACCEPT[b.dataset.up]; f.value = "";
  f.click();
});

$("#upFile").addEventListener("change", async (e) => {
  const file = e.target.files[0], kind = e.target.dataset.kind;
  if (!file || !E) return;
  E.sent = "";
  if (kind === "lyrics") return putLyrics(await file.text());
  if (kind === "score") return putScore(file);
  return putStem(kind, file);
});

/** 가사 .txt → 문단 카드. [Verse 1] 같은 머리표(없으면 빈 줄)로 나눠 곡 순서대로 맞춘다. 임시저장은 하지 않는다 */
function putLyrics(text) {
  text = text.replace(/^\uFEFF/, "").replace(/\r/g, "");
  const heads = /^\s*\[.+\]\s*$/m.test(text);
  const parts = heads ? (({ groups, order }) => order.map((i) => groups[i].orig))(splitParts(text))
    : text.split(/\n\s*\n/).map((p) => sung(p).join("\n")).filter(Boolean);
  if (!parts.length) return toast("가사 파일이 비어 있어요");
  const seen = new Set();
  let n = 0, clash = 0;
  E.order.forEach((gi, j) => {
    if (j >= parts.length) return;
    const g = E.groups[gi];
    if (seen.has(gi)) { if (parts[j].trim() !== g.lyrics.trim()) clash++; return; }
    seen.add(gi);
    if (parts[j].trim() !== g.lyrics.trim()) { g.lyrics = parts[j]; n++; }
  });
  drawParts(); drawEdit();
  const more = parts.length !== E.order.length ? ` 문단 수가 달라요(파일 ${parts.length}개 · 곡 ${E.order.length}개) — 앞에서부터 맞췄어요.` : "";
  toast(n ? `가사 파일에서 ${n}개 문단을 바꿨어요. 들어 보고 「이 문단 임시저장」을 누르세요.${more}${clash ? ` 되풀이하는 같은 문단은 처음 나온 것으로 맞췄어요.` : ""}`
    : `가사 파일이 지금 가사와 같아요.${more}`);
}

async function putScore(file) {
  if (file.size > 20e6) return toast("악보 파일이 너무 커요 (20MB 까지)");
  E.splitBusy = "score"; drawSplit();
  try {
    const data = await new Promise((ok, no) => {
      const r = new FileReader();
      r.onload = () => ok(String(r.result).split(",")[1] || ""); r.onerror = () => no(new Error("악보 파일을 읽지 못했어요"));
      r.readAsDataURL(file);
    });
    const r = await api("api/split/score", { file: E.src.file, draft: draftOf(-1), name: file.name, data });
    for (const x of r.groups) {
      const g = E.groups[x.i];
      if (!g) continue;
      g.lyrics = x.lyrics;
      if (x.melody) g.melody = x.melody;
    }
    drawParts(); drawEdit();
    toast(r.lines ? `악보에서 ${r.groups.length}개 문단 ${r.lines}줄이 바뀌었어요${r.melody ? ` (멜로디 바뀐 줄 ${r.melody}개)` : ""}. 들어 보고 「이 문단 임시저장」을 누르세요.`
      + (r.lost ? ` 노래 줄 밖에 있는 음 ${r.lost}개는 넣지 않았어요.` : "")
      : "악보에서 바뀐 곳을 찾지 못했어요. 되풀이하는 문단은 곡에 처음 나오는 자리만 봐요.");
  } catch (err) { toast(err.message); }
  E.splitBusy = false; drawSplit();
}

async function putStem(kind, file) {
  if (!(await ensureSplit())) return;
  E.splitBusy = "stem"; drawSplit();
  try {
    const q = new URLSearchParams({ file: E.src.file, kind, sig: E.split.sig, name: file.name });
    const res = await fetch("api/split/stem?" + q, { method: "POST", body: file }).catch(() => { throw new Error("스튜디오가 꺼져 있어요. start.bat을 실행하세요."); });
    const r = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(r.error || "소리 파일을 넣지 못했어요");
    const label = kind === "vocal" ? "목소리" : "연주";
    E.sent = `고친 ${label}에 나눈 ${kind === "vocal" ? "연주" : "목소리"}를 합쳐 임시 보관함에 「${r.title}」을 만들었어요. 내 노래에서 그 곡의 「편집」으로 이어서 고칠 수 있어요.`
      + (Math.abs(r.diff) > 0.3 ? ` 넣은 파일이 원래보다 ${Math.abs(r.diff)}초 ${r.diff > 0 ? "길어 뒤를 잘랐어요" : "짧아 뒤를 비웠어요"} — 앞을 자르거나 늘였다면 박자가 어긋났을 수 있어요.` : "");
    toast(`「${r.title}」을 임시 보관함에 넣었어요`);
    await refresh();
  } catch (err) { toast(err.message); }
  E.splitBusy = false; drawSplit();
}

// ── 악보 PDF ── MusicXML 을 Verovio(assets/verovio-toolkit-wasm.js, 처음 누를 때만 불러옴)로 A4 쪽마다 그려 PDF 로 묶는다
let vrv = null;
function verovioToolkit() {
  return vrv ||= new Promise((ok, no) => {
    const s = document.createElement("script");
    s.src = "assets/verovio-toolkit-wasm.js";
    s.onload = () => { window.verovio.module.onRuntimeInitialized = () => ok(new window.verovio.toolkit()); };
    s.onerror = () => { vrv = null; no(new Error("악보 그리는 도구를 불러오지 못했어요")); };
    document.head.append(s);
  });
}

async function sheetPdf(split) {
  const xml = await (await fetch(split.files.xml.url)).text();
  if (!xml.trim()) throw new Error("악보로 만들 음이 없어요");
  const tk = await verovioToolkit();
  tk.setOptions({ pageWidth: 2100, pageHeight: 2970, scale: 45, adjustPageHeight: false, pageMarginTop: 80, pageMarginBottom: 80,
    pageMarginLeft: 90, pageMarginRight: 90, header: "auto", footer: "none", breaks: "auto", lyricSize: 4.5, spacingSystem: 14 });
  if (!tk.loadData(xml)) throw new Error("악보 파일을 읽지 못했어요");
  const pages = [];
  for (let i = 1; i <= tk.getPageCount(); i++) pages.push(await svgToJpeg(tk.renderToSVG(i), 1654, 2339));  // A4 · 200dpi
  return pdfOf(pages, 1654, 2339);
}

async function svgToJpeg(svg, w, h) {
  const img = new Image();
  img.src = URL.createObjectURL(new Blob([svg], { type: "image/svg+xml" }));
  await img.decode();
  const c = document.createElement("canvas");
  c.width = w; c.height = h;
  const g = c.getContext("2d");
  g.fillStyle = "#fff"; g.fillRect(0, 0, w, h);
  g.drawImage(img, 0, 0, w, h);
  URL.revokeObjectURL(img.src);
  const blob = await new Promise((ok) => c.toBlob(ok, "image/jpeg", 0.92));
  return new Uint8Array(await blob.arrayBuffer());
}

/** 쪽마다 그림 한 장인 가장 단순한 PDF (A4) */
function pdfOf(jpegs, w, h) {
  const enc = new TextEncoder(), parts = [], offs = [];
  let size = 0;
  const put = (x) => { const b = typeof x === "string" ? enc.encode(x) : x; parts.push(b); size += b.length; };
  const obj = (n, body, stream) => {
    offs[n] = size;
    put(`${n} 0 obj\n${body}\n`);
    if (stream) { put("stream\n"); put(stream); put("\nendstream\n"); }
    put("endobj\n");
  };
  const n = jpegs.length, kids = jpegs.map((_, i) => `${3 + i * 3} 0 R`).join(" ");
  put("%PDF-1.4\n%\xff\xff\n");
  obj(1, "<< /Type /Catalog /Pages 2 0 R >>");
  obj(2, `<< /Type /Pages /Kids [${kids}] /Count ${n} >>`);
  jpegs.forEach((jpg, i) => {
    const p = 3 + i * 3, draw = enc.encode("q 595.28 0 0 841.89 0 0 cm /Im0 Do Q");
    obj(p, `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595.28 841.89] /Resources << /XObject << /Im0 ${p + 2} 0 R >> >> /Contents ${p + 1} 0 R >>`);
    obj(p + 1, `<< /Length ${draw.length} >>`, draw);
    obj(p + 2, `<< /Type /XObject /Subtype /Image /Width ${w} /Height ${h} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${jpg.length} >>`, jpg);
  });
  const total = 3 + n * 3, xref = size;
  put(`xref\n0 ${total}\n0000000000 65535 f \n` + offs.slice(1, total).map((o) => String(o).padStart(10, "0") + " 00000 n \n").join(""));
  put(`trailer\n<< /Size ${total} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`);
  return new Blob(parts, { type: "application/pdf" });
}

$("#listenAll").addEventListener("click", async () => {
  if (E.playing === "all") { stopPreview(); return redrawPlay(); }
  const b = $("#listenAll");
  b.disabled = true; $("#listenAll span").textContent = "이어 붙이는 중";
  try { const r = await api("api/draft/listen", { file: E.src.file }); hear("all", r.url); if (r.mode === "synth") toast(`원곡 위에 바꿔 부를 수 없어 이 컴퓨터 연주로 들려줘요 (${r.why})`); else if (r.warn) toast("⚠ " + r.warn); }
  catch (err) { toast(err.message); }
  b.disabled = false; redrawPlay();
});

$("#keepDraft").addEventListener("click", async () => {
  E.keeping = true; drawEdit();
  try {
    await api("api/draft/keep", { file: E.src.file, title: E.title.trim() });
    toast("원곡에 고친 가사를 바꿔 부른 새 버전을 임시 보관함에 넣었어요. 임시저장은 남아 있어 계속 고칠 수 있어요");
    await refresh();
    E.title = nextTitle(E.title); $("#edName").value = E.title;
  } catch (err) { toast(err.message); }
  E.keeping = false; drawEdit();
});

$("#dropDraft").addEventListener("click", async () => {
  if (!confirm("임시저장한 문단을 모두 지우고 원곡 상태로 돌릴까요?")) return;
  try {
    await api("api/draft/delete", { file: E.src.file });
    stopPreview();
    E.groups.forEach((g) => Object.assign(g, { lyrics: g.orig, melody: null, saved: false, snap: null, preview: "", savedLyrics: undefined, savedMelody: undefined }));
    drawParts(); drawEdit(); refresh();
  } catch (err) { toast(err.message); }
});

$("#edPlay").addEventListener("click", () => { stopPreview(); redrawPlay(); play(E.src); });

$("#editor").addEventListener("submit", async (e) => {
  e.preventDefault();
  const p = plan();
  if (!p.ready) return;
  E.saving = true; refreshPlan();
  try {
    const { lyrics, melody } = assemble();
    const r = await api("api/edit/save", { file: E.src.file, cond: p.cond, draft: p.cond === "original" ? arrDraft() : undefined,
      spec: { ...E.spec, lyrics: inst() ? "" : lyrics, title: E.title.trim() || nextTitle(E.src.title),
      melody: inst() ? "" : melody, seed: inst() ? E.melody?.seed || 0 : 0 } });
    stopPreview();
    toast(r.mode === "original" ? "원곡에 바꾼 가사를 넣은 편집본을 임시 보관함에 만들었어요. 들어 보고 「저장」을 누르세요" + (r.warn ? " ⚠ " + r.warn : "")
      : "편집본을 만들기 시작했어요. 다 되면 들어 보고 「저장」을 누르세요");
    E.saving = false;
    go("songs"); await refresh();
    $("#lib .list").scrollTop = 0;
    return;
  } catch (err) { toast(err.message); }
  E.saving = false; refreshPlan();
});

// ── 편곡 · Audacity 4 ── 악기별 트랙(노래 · 멜로디 · 반주 · 베이스 · 드럼)을 Audacity 에 열고, 말로 편곡 · 재생을 시킨다
const AUD_IDEAS = ["Audacity로 열어 줘", "재생", "멈춰", "처음부터 재생", "드럼 빼고 들려줘", "베이스 크게, 노래는 조금 작게", "10% 빠르게, 키 2 올려 줘",
  "반주를 피아노로, 드럼은 보사노바로", "후렴만 열어 줘", "후렴을 한 번 더 넣고 끝은 페이드 아웃", "원곡도 같이 열어 줘", "편곡 처음으로"];
const AUD_IDEAS_ORIG = ["Audacity로 열어 줘", "재생", "멈춰", "처음부터 재생", "노래 빼고 반주만 들려줘", "노래는 조금 크게, 반주는 작게",
  "후렴만 열어 줘", "끝은 5초 페이드 아웃", "원곡도 같이 열어 줘", "편곡 처음으로"];
const AUD_NOW = /^(재생|멈춰|처음부터 재생|Audacity로 열어 줘|편곡 처음으로)$/; // 누르면 바로 보내는 말

/** 지금 편집 상태 그대로 (임시저장 전 가사도) 편곡해 들려준다 */
function arrDraft() {
  return { title: E.title, spec: E.spec, order: E.order, seed: E.melody?.seed || 0,
    groups: inst() ? [] : E.groups.map((g) => ({ name: g.name, orig: g.orig, lyrics: g.lyrics, count: g.count, melody: g.melody, saved: g.saved })) };
}

async function loadAud() {
  try { E.aud = await api("api/audacity?file=" + encodeURIComponent(E.src.file)); E.arr = E.aud.arr; }
  catch (err) { E.aud = null; }
  if (E.tab === "arr") drawAud();
}

function audStatus() {
  const a = E.aud;
  if (!a) return "Audacity 상태를 읽는 중이에요";
  if (!a.installed) return `<span class="warn">Audacity 4 를 찾지 못했어요.</span> 설치하거나 AUDACITY_EXE 환경변수에 Audacity4.exe 경로를 적어 주세요.`;
  const s = a.session;
  if (s.open) return `<span class="ok">● Audacity 창 「${esc(s.title)}」</span> — ${s.playing ? "<b>재생 중</b>" : "멈춰 있어요"}. 트랙마다 소리 크기 · 음소거 · 효과를 Audacity 에서 바로 바꿀 수 있어요.`;
  return a.running ? "Audacity 4 가 켜져 있어요. 「Audacity로 열기」를 누르면 이 곡의 편곡을 악기별 트랙으로 새 창에 열어요."
    : "Audacity 4 가 꺼져 있어요. 「Audacity로 열기」를 누르면 켜고 악기별 트랙으로 열어요.";
}

function drawAud() {
  if (!E) return;
  $("#audStatus").innerHTML = audStatus();
  $("#audOpen span").textContent = E.audBusy === "open" ? "트랙 만드는 중" : E.aud?.session.open ? "다시 열기 (편곡 반영)" : "Audacity로 열기";
  $("#audOpen").disabled = !!E.audBusy || !E.aud?.installed;
  // 재생은 창이 없어도 누를 수 있다 (트랙을 만들어 열고 재생). 멈춤 · 처음으로는 열린 창이 있어야
  $$("[data-akey]").forEach((b) => (b.disabled = !!E.audBusy || !E.aud?.installed || (b.dataset.akey !== "play" && !E.aud?.session.open)));
  const orig = !!E.aud?.orig && !inst();
  $("#audBusy").textContent = (orig
    ? { open: "원곡을 원곡 노래 · 바꾼 가사 · 원곡 반주 트랙으로 나눠 Audacity 에 여는 중… 30초쯤 걸려요", prompt: "알아듣고 하는 중…",
        listen: "원곡에 고친 가사를 넣는 중… 10초쯤 걸려요", key: "Audacity 에 보내는 중…" }
    : { open: "편곡을 악기별 트랙으로 만들어 Audacity 에 여는 중… 3분 곡은 1분쯤 걸려요", prompt: "알아듣고 하는 중… 트랙을 새로 만들면 1분쯤 걸려요",
        listen: "편곡 믹스를 만드는 중… 3분 곡은 30초쯤 걸려요", key: "Audacity 에 보내는 중…" })[E.audBusy] || "";
  $("#audSend").disabled = !!E.audBusy;
  $("#audSend span").textContent = E.audBusy === "prompt" ? "하는 중" : "보내기";
  $("#audIdeas").innerHTML = (orig ? AUD_IDEAS_ORIG : AUD_IDEAS).map((t) => `<button type="button" data-aidea="${esc(t)}">${esc(t)}</button>`).join("");
  $("#audLog").innerHTML = (E.log || []).map(([k, t]) => `<p class="${k}">${esc(t)}</p>`).join("");
  $("#audLog").scrollTop = 1e6;
  $("#audExport").textContent = E.aud?.export || "";
  const a = E.arr, o = E.aud?.options;
  if (!a || !o) { $("#arrMix").innerHTML = $("#arrOpts").innerHTML = ""; return; }
  const desc = orig ? E.aud.desc.filter((t) => !/^(빠르기|키 |잔향|반주 →|멜로디 악기|드럼|베이스|멜로디 |순서)/.test(t)) : E.aud.desc;
  $("#arrDesc").textContent = (orig ? "원곡 그대로 (템포 · 멜로디 · 반주 원곡), 고친 가사 줄만 바꿔 불러요. 트랙: 원곡 노래 · 바꾼 가사 · 원곡 반주. " : "")
    + (desc.length ? "지금 편곡: " + desc.join(" · ") : orig ? "" : "아직 장르 그대로예요. 아래를 바꾸거나 위에 말로 적어 보세요.");
  const buses = orig ? ["vocal", "comp"] : inst() ? ["melody", "comp", "bass", "drums"] : ["vocal", "melody", "comp", "bass", "drums"];
  const busName = (b) => orig ? { vocal: "원곡 노래 · 바꾼 가사", comp: "원곡 반주" }[b] : o.bus[b];
  $("#arrMix").innerHTML = buses.map((b) => { const m = a.mute.includes(b); return `<label class="${m ? "muted" : ""}"><span>${busName(b)}<b>${m ? "뺌" : (a.gain[b] > 0 ? "+" : "") + a.gain[b] + "dB"}</b></span>
    <input type="range" min="-24" max="6" step="1" value="${a.gain[b]}" data-gain="${b}" aria-label="${o.bus[b]} 소리 크기">
    <button type="button" class="pill mute" data-amute="${b}" aria-pressed="${m}">${m ? "다시 넣기" : "빼기"}</button></label>`; }).join("");
  const sel = (k, list, label) => `<label><span>${label}</span><select data-apart="${k}"><option value="">장르 그대로</option>${Object.entries(list).map(([v, t]) => `<option value="${v}" ${a.parts[k] === v ? "selected" : ""}>${esc(t)}</option>`).join("")}</select></label>`;
  const rng = (k, min, max, st, label, unit) => `<label><span>${label}<b>${(k === "transpose" && a[k] > 0 ? "+" : "") + a[k]}${unit}</b></span><input type="range" min="${min}" max="${max}" step="${st}" value="${a[k]}" data-aval="${k}" data-unit="${unit}"></label>`;
  $("#arrOpts").innerHTML = (orig ? "" : rng("tempo", 70, 140, 1, "빠르기", "%") + rng("transpose", -6, 6, 1, "키 (반음)", "") + rng("reverb", 0, 200, 5, "잔향", "%")
    + sel("comp", o.instruments, "반주 악기") + sel("lead", o.instruments, "멜로디 악기") + sel("drums", o.drums, "드럼") + sel("bass", o.bass, "베이스"))
    + rng("fade_in", 0, 10, 0.5, "페이드 인", "초") + rng("fade_out", 0, 15, 0.5, "페이드 아웃", "초")
    + `<label class="check"><input type="checkbox" data-aorig ${a.original ? "checked" : ""}> 원곡도 비교용 트랙으로 함께 열기</label>`;
}

let arrTimer = 0;
/** 손으로 바꾼 편곡은 잠시 뒤 저장한다 (Audacity 에는 「다시 열기」로 반영) */
function arrChanged() {
  clearTimeout(arrTimer);
  arrTimer = setTimeout(async () => {
    try { const r = await api("api/audacity/arr", { file: E.src.file, draft: arrDraft(), arr: E.arr }); Object.assign(E.aud, r); E.arr = r.arr; drawAud(); }
    catch (err) { toast(err.message); }
  }, 400);
}

async function audDo(what, extra = {}) {
  E.audBusy = what; drawAud();
  try {
    const r = await api("api/audacity/" + what, { file: E.src.file, draft: arrDraft(), arr: E.arr, ...extra });
    if (r.arr) { E.aud = { ...E.aud, ...r }; E.arr = r.arr; }
    return r;
  } catch (err) { E.log.push(["warn", err.message]); toast(err.message); }
  finally { E.audBusy = ""; drawAud(); }
}

async function listenArr() {
  const b = $("#arrListen");
  b.disabled = true; b.querySelector("span").textContent = "편곡 만드는 중";
  const r = await audDo("listen");
  b.disabled = false; b.querySelector("span").textContent = "브라우저에서 듣기";
  if (r?.url) hear("arr", r.url);
}

async function askAud(text) {
  text = text.trim();
  if (!text) return toast("Audacity 에 시킬 일을 적어 주세요");
  E.log.push(["me", text]);
  $("#audAsk").value = "";
  const r = await audDo("prompt", { text });
  if (r) {
    if (r.reply) E.log.push(["", r.reply]);
    for (const d of r.did || []) E.log.push([d.startsWith("⚠") ? "warn" : "", d]);
    if (r.url) hear("arr", r.url);
  }
  drawAud();
}

function toggleMute(bus) {
  const list = E.arr.mute;
  E.arr.mute = list.includes(bus) ? list.filter((x) => x !== bus) : [...list, bus];
  arrChanged(); drawAud();
}

$("#audSend").addEventListener("click", () => askAud($("#audAsk").value));
$("#audAsk").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); askAud(e.target.value); } });
$("#audOpen").addEventListener("click", async () => {
  stopPreview(); redrawPlay();
  const r = await audDo("open");
  if (r) { r.did.forEach((d) => E.log.push(["", d])); drawAud(); toast(r.did[0]); }
});
$("#audFolder").addEventListener("click", () => audDo("folder"));
$("#audImport").addEventListener("click", async () => {
  const r = await audDo("import", { title: E.title.trim() });
  if (r?.file) { toast("Audacity 에서 다듬은 곡을 임시 보관함에 넣었어요. 들어 보고 「저장」을 누르세요"); refresh(); }
});
$("#arrReset").addEventListener("click", () => { E.arr = JSON.parse(JSON.stringify(E.aud.default)); arrChanged(); drawAud(); });
$("[data-pane=arr]").addEventListener("click", async (e) => {
  const b = e.target.closest("button"), d = b?.dataset;
  if (!d) return;
  if (d.aidea) { if (AUD_NOW.test(d.aidea)) askAud(d.aidea); else { $("#audAsk").value = d.aidea; $("#audAsk").focus(); } }
  else if (d.akey) {
    stopPreview(); redrawPlay();
    if (d.akey === "play" && !E.aud?.session.open) return askAud("재생"); // 열린 창이 없으면 열고 재생
    const r = await audDo("key", { action: d.akey });
    if (r) { E.log.push(["", r.did[0]]); drawAud(); toast(r.did[0]); }
  }
  else if (d.amute) toggleMute(d.amute);
});
$("[data-pane=arr]").addEventListener("input", (e) => {
  const d = e.target.dataset;
  if (d.gain) E.arr.gain[d.gain] = +e.target.value;
  else if (d.aval) E.arr[d.aval] = +e.target.value;
  else if (d.apart !== undefined) E.arr.parts[d.apart] = e.target.value;
  else if (d.aorig !== undefined) E.arr.original = e.target.checked;
  else return;
  const lab = e.target.closest("label")?.querySelector("span b");
  if (lab && e.target.type === "range") {
    const v = +e.target.value;
    lab.textContent = d.gain ? `${v > 0 ? "+" : ""}${v}dB` : `${d.aval === "transpose" && v > 0 ? "+" : ""}${v}${d.unit || ""}`;
  }
  arrChanged();
});
// Audacity 창을 닫았는지 · 재생이 끝났는지 가끔 확인
setInterval(() => { if (E && E.tab === "arr" && !E.audBusy && document.visibilityState === "visible") loadAud(); }, 5000);

// ── 재생 ──
function mark() {
  const on = !audio.paused;
  $$("[data-file]").forEach((r) => {
    const me = !!current && r.dataset.file === current;
    r.classList.toggle("on", me);
    r.querySelector(".cover use")?.setAttribute("href", me && on ? "#i-pause" : "#i-play");
  });
  $("#toggle use").setAttribute("href", on ? "#i-pause" : "#i-play");
  $("#toggle").setAttribute("aria-label", on ? "멈춤" : "재생");
}

function start() {
  audio.play().catch((e) => { if (e.name !== "AbortError") toast("이 노래를 재생하지 못했어요"); });
}

function play(s) {
  if (current === s.file) return audio.paused ? start() : audio.pause();
  current = s.file;
  document.body.classList.add("playing");
  $("#now").textContent = s.title;
  $("#nowCover").style.setProperty("--art", art(s.title, s.spec?.genre));
  const src = s.src || "music/" + s.file; // 옛 서버는 src 를 보내지 않는다
  audio.src = src.replace(/[^/]+$/, (name) => encodeURIComponent(name));
  start();
}

function step(d) {
  const list = songs.filter((s) => s.audio), i = list.findIndex((s) => s.file === current);
  if (!list.length) return;
  const rest = list.filter((s) => s.file !== current);
  const s = $("#shuffle").ariaPressed === "true" && rest.length ? any(rest) : list[i < 0 ? 0 : (i + d + list.length) % list.length];
  if (s.file === current) { audio.currentTime = 0; start(); } else play(s);
}

function tick() {
  const d = audio.duration || 0, p = d ? audio.currentTime / d : 0;
  $("#cur").textContent = time(audio.currentTime);
  $("#dur").textContent = d ? time(d) : "--:--";
  $("#seek").value = p * 1000;
  $("#seek").style.setProperty("--p", p * 100 + "%");
}
["play", "pause"].forEach((e) => audio.addEventListener(e, mark));
["timeupdate", "loadedmetadata", "seeked"].forEach((e) => audio.addEventListener(e, tick));
audio.addEventListener("ended", () => step(1));
$("#seek").addEventListener("input", (e) => { if (audio.duration) audio.currentTime = (e.target.value / 1000) * audio.duration; });
$("#toggle").addEventListener("click", () => (current ? (audio.paused ? start() : audio.pause()) : step(0)));
$("#prev").addEventListener("click", () => step(-1));
$("#next").addEventListener("click", () => step(1));
const press = (b) => (b.ariaPressed = String(b.ariaPressed !== "true")) === "true";
$("#shuffle").addEventListener("click", (e) => press(e.currentTarget));
$("#repeat").addEventListener("click", (e) => (audio.loop = press(e.currentTarget)));
$("#mute").addEventListener("click", (e) => {
  audio.muted = press(e.currentTarget);
  $("#mute use").setAttribute("href", audio.muted ? "#i-mute" : "#i-vol");
});

// ── 누르기 ──
function toPrompt() {
  go("home");
  $("#home").scrollTo({ top: 0, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  $("#quick .topic").focus({ preventScroll: true });
}

document.addEventListener("click", async (e) => {
  const b = e.target.closest("button"), d = b?.dataset;
  if (!d || !options) return;
  if (d.go) go(d.go);
  else if (d.do) DO[d.do]();
  else if (d.pick) { if (b.closest("#quick")) homePick = homePick === d.pick ? "" : d.pick; else makerPick = d.pick; sync(); }
  else if (d.set) { set(d.set, d.set === "seconds" ? +d.v : d.v); sync(); }
  else if (d.idea) { useIdea(IDEAS[d.idea]); toPrompt(); }
  else if (d.genre) { set("genre", d.genre); sync(); toPrompt(); toast(`${labelOf("genre", d.genre)}로 골랐어요`); }
  else if (d.slide) $("#rail").scrollBy({ left: d.slide * 612, behavior: "smooth" });
  else if (d.clear) { e.preventDefault(); S[d.clear] = ""; sync(); }
  else if (d.add) { if (!S.extra.includes(d.add)) S.extra = [S.extra.trim(), d.add].filter(Boolean).join(", "); sync(); }
  else if (d.edit) openEdit(songs[d.edit]);
  else if (d.tab) { E.tab = d.tab; stopPreview(); drawEdit(); }
  else if (d.aivia) { E.ai.via = d.aivia; drawAi(); }
  else if (d.aiop) { E.ai.op = d.aiop; drawAi(); }
  else if (d.aicur) { const p = !preview.paused ? preview : audio; E.ai[d.aicur] = time(p.currentTime || 0); drawAi(); }
  else if (d.eset) { setEd(d.eset, d.v); drawParts(); drawEdit(); }
  else if (d.eadd) { if (!E.spec.extra.includes(d.eadd)) E.spec.extra = $("#edExtra").value = [E.spec.extra.trim(), d.eadd].filter(Boolean).join(", "); drawEdit(); }
  else if (d.hear) {
    hear(d.hear);
    const [k, n] = d.hear.split(":"); // 후보를 들으면 그 후보를 고른 것으로
    if (n !== undefined && E.playing === d.hear) pick(k, +n);
  } else if (d.keep) {
    try { await api("api/song/save", { file: d.keep }); toast("구글 드라이브 music 폴더에 저장했어요"); } catch (err) { toast(err.message); }
    refresh();
  } else if (d.drop) {
    const s = songs.find((x) => x.file === d.drop);
    if (!s || !confirm(s.saved ? `「${s.title}」을 구글 드라이브 music 폴더에서 뺄까요?\n이 컴퓨터의 makemusic/data/trash 로 옮겨 두니 되살릴 수 있어요.` : `임시 보관함의 「${s.title}」을 지울까요? 되살릴 수 없어요.`)) return;
    if (current === s.file) { audio.pause(); audio.removeAttribute("src"); current = ""; document.body.classList.remove("playing"); }
    try { await api("api/song/delete", { file: d.drop }); toast(s.saved ? "data/trash 로 옮겼어요" : "지웠어요"); } catch (err) { toast(err.message); }
    refresh();
  }
  else if (d.play) play(songs[d.play]);
  else if (d.rename) startRename(d.rename);
  else if (d.words) { const f = songs[d.words].file; openWords = openWords === f ? "" : f; drawSongs(); }
  else if (d.load) {
    const s = songs[d.load], old = s.spec || { voice: lastVoice };
    for (const k of ["genre", "mood", "engine", "voice", "tempo", "seconds"]) if (k in old) set(k, old[k]);
    Object.assign(S, { topic: "", title: s.title, lyrics: s.lyrics, extra: old.extra || "" });
    sync(); go("create"); toast("설정을 불러왔어요");
  } else if (d.act) {
    try { await api("api/" + d.act, { id: d.id }); } catch (err) { toast(err.message); }
    refresh();
  }
});

// ── 제미나이 사용료 (studio/usage.py) ──
let usageRate = 1450;
const usd = (v) => `$${(+v || 0).toFixed(2)}`;
const won = (v) => `약 ${Math.round((+v || 0) * usageRate).toLocaleString("ko-KR")}원`;

function drawUsage(u) {
  usageRate = u.budget.rate || 1450;
  $("#uLinkUsage").href = u.links.usage;
  $("#uLinkBilling").href = u.links.billing;
  const f = $("#budget");
  if (document.activeElement?.form !== f) {
    f.credit.value = u.budget.credit ?? "";
    f.since.value = u.budget.since || new Date().toLocaleDateString("sv");
    f.limit.value = u.budget.limit ?? "";
    f.rate.value = u.budget.rate || "";
  }
  const tile = (label, v, sub, warn) => `<div class="tile${warn ? " warn" : ""}"><small>${label}</small><b>${v}</b><span>${sub}</span></div>`;
  const left = u.left === null
    ? tile("남은 돈 (어림)", "—", "아래에 잔액을 적으면 보여요")
    : tile("남은 돈 (어림)", usd(u.left), `${won(u.left)} · ${esc(u.budget.since)} 잔액 ${usd(u.budget.credit)}에서 뺌`, u.left < 1);
  const limit = u.limit_left === null ? ""
    : tile("이번 달 예산 남음", usd(u.limit_left), `${won(u.limit_left)} · 예산 ${usd(u.budget.limit)}`, u.limit_left < 0);
  const pend = u.gate.pending.length ? `<p class="note">승인 기다리는 제미나이 작업 ${u.gate.pending.length}건 — ${u.gate.pending.map((p) => `${esc(p.project)} · ${esc(p.what)} (${esc(p.cost)})`).join(", ")}. 승인은 대시보드의 「제미나이 결제 승인」에서 해요.</p>` : "";
  const free = u.gate.free_key === false ? `<p class="note">아직 무료 키를 넣지 않았어요. 지금은 글 · 분석 호출도 결제가 붙은 키라 승인을 받아야 해요.</p>` : "";
  const maybe = u.maybe.n ? `<p class="note">요청은 보냈는데 답을 못 받은 것 ${u.maybe.n}번 (${usd(u.maybe.usd)}) — 요금이 나갔을 수 있어 위 합계에는 넣지 않았어요. AI Studio 사용량에서 확인하세요.</p>` : "";
  const max = Math.max(...u.months.map((m) => m.usd), 0.01);
  const rows = (list, cells) => (list.length ? list.map(cells).join("") : `<tr><td colspan="3" class="desc">아직 없어요</td></tr>`);
  $("#usage").innerHTML = `<div class="tiles">
      ${tile("이번 달", usd(u.month.usd), `${won(u.month.usd)} · ${u.month.n}번`)}
      ${tile("오늘", usd(u.today.usd), `${won(u.today.usd)} · ${u.today.n}번`)}
      ${tile("기록 전체", usd(u.total.usd), `${won(u.total.usd)} · ${u.total.n}번${u.since_log ? ` · ${esc(u.since_log)}부터` : ""}`)}
      ${left}${limit}
    </div>
    ${pend}${free}${maybe}
    <p class="desc ufoot">무료 키 호출(가사 위치 찾기 · 읽기 음성) 오늘 ${u.free_today}번, 전체 ${u.free_total}번 — 요금 없음. 요금표: Lyria 3.5 곡당 ${usd(u.price.gemini)}, Lyria 4 요청당 ${usd(u.price.lyria4)} (<a href="${esc(u.links.pricing)}" target="_blank" rel="noopener">구글 가격표</a>). ${esc(u.checked)} 기준.</p>
    <h3>무엇에 썼나</h3>
    <table class="utable"><thead><tr><th>항목</th><th class="n">횟수</th><th class="n">요금</th></tr></thead><tbody>
      ${rows(u.by, (b) => `<tr><td>${esc(b.what)}</td><td class="n">${b.n}번</td><td class="n">${usd(b.usd)} · ${won(b.usd)}</td></tr>`)}
    </tbody></table>
    <h3>달마다</h3>
    <table class="utable"><thead><tr><th>달</th><th class="w"></th><th class="n">요금</th></tr></thead><tbody>
      ${rows(u.months, (m) => `<tr><td>${esc(m.month)}</td><td><i class="bar" style="width:${(m.usd / max) * 100}%" title="${esc(m.month)} ${usd(m.usd)}"></i></td><td class="n">${usd(m.usd)} · ${won(m.usd)}</td></tr>`)}
    </tbody></table>
    <h3>최근 기록</h3>
    <table class="utable"><thead><tr><th>때</th><th>무엇</th><th class="n">요금</th></tr></thead><tbody>
      ${rows(u.recent, (r) => `<tr><td>${esc((r.t || "").replace("T", " ").slice(0, 16))}</td><td>${esc(r.what)}${r.title ? ` — ${esc(r.title)}` : ""}${r.project && r.project !== "makemusic" ? ` (${esc(r.project)})` : ""}${r.kind === "maybe" ? " · 답 못 받음" : ""}</td><td class="n">${usd(r.usd)}</td></tr>`)}
    </tbody></table>`;
}

async function loadUsage() {
  try { drawUsage(await api("api/usage")); } catch (e) {
    const old = e.message === "요청을 처리하지 못했어요"; // 옛 서버는 이 주소가 없어 404
    $("#usage").innerHTML = `<p class="empty">${esc(old ? "스튜디오 서버가 옛 버전이라 사용료를 못 읽어요. start.bat 창을 닫고 다시 실행하세요" : e.message)}</p>`;
  }
}

$("#usageReload").addEventListener("click", loadUsage);
$("#budget").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.currentTarget;
  try {
    const u = await api("api/usage/budget", { credit: f.credit.value, since: f.since.value, limit: f.limit.value, rate: f.rate.value });
    document.activeElement?.blur();
    drawUsage(u);
    toast("잔액을 적어 뒀어요");
  } catch (err) { toast(err.message); }
});

go("home");
refresh();
