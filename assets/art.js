// 표지 그림: 장르마다 색과 무늬가 정해져 있고, 노래 제목에 따라 조금씩 달라진다.
const ART = {
  ballad: ["rings", "#23304f", "#f2b8a0", "#8fa6d9", "#fbe9dc"],
  kpop: ["bars", "#3a0ca3", "#ff4fa3", "#4cc9f0", "#ffe14d"],
  trot: ["rays", "#7a1020", "#ffcf33", "#ff6b3d", "#fff3d6"],
  indie: ["waves", "#2f5d50", "#f4d58d", "#e07a5f", "#f8f1e0"],
  rock: ["shards", "#141417", "#e02f2f", "#f4f1ea", "#6d6d75"],
  hiphop: ["tiles", "#1c1a3a", "#f5a623", "#7b5cff", "#ffe9c2"],
  rnb: ["rings", "#35123f", "#e86fa6", "#8a4fd1", "#ffd2c4"],
  citypop: ["sun", "#14245c", "#ff7a9a", "#ffd166", "#39c3d6"],
  folk: ["hills", "#e9c58c", "#b98a4f", "#7d8f5a", "#fff1d4"],
  jazz: ["tiles", "#12263a", "#e9a13b", "#c8553d", "#f4e6c8"],
  bossa: ["waves", "#0e5a54", "#ffd25a", "#f2785c", "#dff3e4"],
  lofi: ["hills", "#5a4f86", "#c9a7d8", "#8fa3c9", "#ffd3bf"],
  edm: ["bars", "#0b0b2e", "#19f0d0", "#ff2fb0", "#6a4dff"],
  cinema: ["hills", "#2b1d1a", "#8f4a2c", "#c98b3c", "#ffe0a3"],
  gugak: ["rings", "#16382f", "#d8c08a", "#b6463a", "#e9efe2"],
  kids: ["dots", "#2f8fe0", "#ffd93b", "#ff6f61", "#ffffff"],
};

const DRAW = {
  rings: (r, a, b, c) => { const x = 40 + r() * 120, y = 60 + r() * 90; return [150, 118, 86, 56, 28].map((s, i) => `<circle cx="${x}" cy="${y}" r="${s}" fill="${[b, a, b, a, c][i]}" opacity="${0.35 + i * 0.15}"/>`).join(""); },
  bars: (r, a, b, c) => Array.from({ length: 10 }, (_, i) => { const h = 30 + r() * 130; return `<rect x="${i * 20 + 3}" y="${100 - h / 2}" width="14" height="${h}" rx="7" fill="${[a, b, c][i % 3]}"/>`; }).join(""),
  rays: (r, a, b, c) => { const o = r() * 30; return Array.from({ length: 12 }, (_, i) => `<path d="M100 120 40-160h120z" transform="rotate(${i * 30 + o} 100 120) scale(.5) translate(100 120)" fill="${i % 2 ? a : b}"/>`).join("") + `<circle cx="100" cy="120" r="34" fill="${c}"/>`; },
  waves: (r, a, b, c) => [40, 80, 120, 160].map((y, i) => { const k = 18 + r() * 22; return `<path d="M0 ${y}c33-${k} 67-${k} 100 0s67 ${k} 100 0v200H0z" fill="${[c, a, b, a][i]}" opacity="${[0.35, 0.9, 1, 0.55][i]}"/>`; }).join(""),
  shards: (r, a, b, c) => Array.from({ length: 7 }, (_, i) => `<path d="M${r() * 200} ${-10 + r() * 60}L${r() * 200} ${140 + r() * 70}L${r() * 200} ${60 + r() * 90}z" fill="${[a, c, a, b][i % 4]}" opacity=".9"/>`).join(""),
  tiles: (r, a, b, c) => Array.from({ length: 16 }, (_, i) => { const x = (i % 4) * 50, y = (i >> 2) * 50; return `<path d="M0 0h50a50 50 0 0 1-50 50z" transform="translate(${x} ${y}) rotate(${Math.floor(r() * 4) * 90} 25 25)" fill="${[a, b, c][Math.floor(r() * 3)]}"/>`; }).join(""),
  sun: (r, a, b, c, bg) => { const x = 70 + r() * 60; return `<circle cx="${x}" cy="96" r="62" fill="${b}"/><circle cx="${x}" cy="96" r="62" fill="${a}" opacity=".55"/>` + [98, 112, 126, 140].map((y, i) => `<path d="M0 ${y}h200v${3 + i * 2}H0z" fill="${bg}"/>`).join("") + `<path d="M0 152h200v48H0z" fill="${c}"/>` + [160, 172, 186].map((y) => `<path d="M${r() * 60} ${y}h${60 + r() * 80}" stroke="${bg}" stroke-width="3"/>`).join(""); },
  hills: (r, a, b, c, bg) => `<circle cx="${50 + r() * 100}" cy="${50 + r() * 20}" r="24" fill="${c}"/>` + [95, 125, 155].map((y, i) => `<path d="M0 ${y + r() * 20}Q${30 + r() * 40} ${y - 40} 100 ${y}T200 ${y - 10 + r() * 20}V200H0z" fill="${[a, b, bg][i]}"/>`).join(""),
  dots: (r, a, b, c) => Array.from({ length: 16 }, (_, i) => `<circle cx="${25 + (i % 4) * 50}" cy="${25 + (i >> 2) * 50}" r="${8 + r() * 15}" fill="${[a, b, c][Math.floor(r() * 3)]}"/>`).join(""),
};

const artCache = new Map();
/** CSS background 값. 장르를 모르는 노래는 이름으로 하나 고른다. */
function art(name, genre) {
  const key = name + "|" + genre;
  if (artCache.has(key)) return artCache.get(key);
  let h = 2166136261;
  for (const ch of name) h = Math.imul(h ^ ch.codePointAt(0), 16777619) >>> 0;
  const kinds = Object.keys(ART), [draw, bg, a, b, c] = ART[genre] || ART[kinds[h % kinds.length]];
  const rnd = () => { h = (Math.imul(h, 1664525) + 1013904223) >>> 0; return Math.round((h / 4294967296) * 1000) / 1000; };
  for (let i = 0; i < 4; i++) rnd();
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200"><path d="M0 0h200v200H0z" fill="${bg}"/>${DRAW[draw](rnd, a, b, c, bg)}</svg>`;
  const css = `url("data:image/svg+xml,${encodeURIComponent(svg).replace(/'/g, "%27")}") center / cover`;
  artCache.set(key, css);
  return css;
}
