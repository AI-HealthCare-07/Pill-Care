// 필케어 v4 — 자동차 "안"에서 창밖을 보는 화면.
// - 자동차 내부와 창문 프레임은 화면에 고정되어 있고, 창문(overflow:hidden) 안의 도시 풍경 레이어만 움직입니다.
// - 평소에는 풍경도 정지. 메뉴(주요 페이지)로 이동할 때만 풍경이 수평으로 지나가고, 끝나면 다시 멈춥니다.
//   (가까운 층일수록 빠르게, 먼 층일수록 느리게 — 패럴랙스)
// - 2D(SVG 배경 + GSAP)라 가볍고, 실패해도 페이지 이동에는 영향이 없습니다. (모든 동작을 try/catch로 감쌈)
// 공개 API(main.js가 사용): world.init(el) / setNight(bool) / setWeather(kind) / setSection(key) / go(key) / setEnabled(bool)

const TW = 1200, DH = 400; // 풍경 한 타일의 가로(단위)와 장면의 높이(단위). 화면 크기에 맞춰 통째로 비율 조정됩니다.
function rng(seed) { let s = seed >>> 0; return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296); }

const PAL = {
  day: { skyTop: "#bcd7ec", skyBot: "#f4efe2", far: "#c9d6e3", mid: "#a8bfd4", midWin: "#e6f0f8", midLit: "#e6f0f8", near: "#ece8dd", nearWin: "#9fb8cd", mint: "#a9ddcc", navy: "#1f2d4a", road: "#7f8893", roadEdge: "#c9d0d9", dash: "#ffffff", walk: "#e4dfd2", tree: "#8fcdb4", tree2: "#a9dcc6", glow: "#dfe7ef", roof: "#ffffff" },
  night: { skyTop: "#08112a", skyBot: "#31446e", far: "#1c2a47", mid: "#273858", midWin: "#33476b", midLit: "#ffd98a", near: "#34476a", nearWin: "#3f5379", mint: "#6fc5ad", navy: "#0b1426", road: "#182032", roadEdge: "#55627d", dash: "#d9e1ee", walk: "#27324d", tree: "#2c6a5e", tree2: "#3a8173", glow: "#ffe3a8", roof: "#5a6c92" },
};

// ---------- 풍경 타일(SVG) 만들기 ----------
const svg = (body) => `url("data:image/svg+xml,${encodeURIComponent(`<svg xmlns='http://www.w3.org/2000/svg' width='${TW}' height='${DH}' viewBox='0 0 ${TW} ${DH}'>${body}</svg>`)}")`;
const R = (x, y, w, h, f, rx = 0, extra = "") => `<rect x='${x.toFixed(1)}' y='${y.toFixed(1)}' width='${w.toFixed(1)}' height='${h.toFixed(1)}' rx='${rx}' fill='${f}' ${extra}/>`;

// 가로로 이어 붙인 건물 목록: 폭의 합이 정확히 TW가 되어 타일이 끊김 없이 반복됩니다.
function row(seed, wmin, wmax, gmin, gmax) {
  const r = rng(seed), items = []; let x = 0;
  while (x < TW) {
    let w = wmin + r() * (wmax - wmin); const g = gmin + r() * (gmax - gmin);
    if (TW - x - w - g < wmin) w = TW - x - g;
    if (w < 20) break;
    items.push({ x, w, r: r() }); x += w + g;
  }
  return items;
}
function windows(x, y, w, h, c, lit, seed, step = [14, 18], size = [8, 11]) {
  const r = rng(seed); let s = "";
  for (let yy = y + 10; yy + size[1] < y + h - 4; yy += step[1]) for (let xx = x + 8; xx + size[0] < x + w - 4; xx += step[0]) s += R(xx, yy, size[0], size[1], lit && r() < 0.4 ? lit : c, 1.5);
  return s;
}
const layerFar = (p) => svg(row(3, 50, 95, 0, 8).map((b) => { const h = 110 + b.r * 140; return R(b.x, 300 - h, b.w, h + 30, p.far, 2); }).join(""));
function layerMid(p, night) {
  let s = ""; const items = row(8, 70, 130, 10, 22);
  items.forEach((b, i) => { if (i === 4) return; const h = 130 + b.r * 110, y = 316 - h; s += R(b.x, y, b.w, h + 20, p.mid, 3) + windows(b.x, y, b.w, h, p.midWin, night ? p.midLit : null, 40 + i); if (b.r > 0.55) s += R(b.x + b.w * 0.2, y - 10, b.w * 0.6, 10, p.mid, 2); });
  // 약병 모양 타워(서비스 정체성): 마개·라벨이 있는 둥근 타워
  const bx = items[4] ? items[4].x : 520, bw = items[4] ? Math.min(items[4].w, 120) : 100;
  s += R(bx, 150, bw, 180, p.mid, 22) + R(bx + bw * 0.18, 124, bw * 0.64, 28, p.roof, 5) + R(bx + bw * 0.12, 104, bw * 0.76, 24, p.navy, 6) + R(bx - 1, 205, bw + 2, 60, p.mint, 4) + R(bx + bw / 2 - 3, 218, 6, 34, p.roof, 1) + R(bx + bw / 2 - 17, 232, 34, 6, p.roof, 1);
  return svg(s);
}
function layerNear(p, night) {
  let s = ""; const items = row(21, 130, 200, 36, 60);
  items.forEach((b, i) => {
    const h = 56 + b.r * 50, y = 324 - h;
    s += R(b.x, y, b.w, h + 6, p.near, 3) + windows(b.x + 4, y + 4, b.w - 8, h - 10, p.nearWin, night ? p.midLit : null, 90 + i, [20, 20], [11, 12]) + R(b.x - 3, y - 5, b.w + 6, 7, p.roof, 2);
    if (i === 2) s += R(b.x, y + h - 20, b.w, 14, p.mint, 3); // 민트 차양
  });
  // 약국 간판(십자), 캡슐 조형물, 나무, 버스 쉘터
  const ph = items[1];
  if (ph) { const cx = ph.x + ph.w / 2; s += R(cx - 22, 214, 44, 44, p.navy, 22) + R(cx - 5, 222, 10, 28, p.mint, 2) + R(cx - 14, 231, 28, 10, p.mint, 2); }
  s += R(780, 304, 70, 20, p.navy, 4) + R(800, 270, 30, 38, p.navy, 4) + `<g transform='rotate(-36 815 240)'>${R(802, 210, 26, 30, p.roof, 13)}${R(802, 240, 26, 30, p.mint, 13)}</g>`;
  for (const tx of [110, 250, 640, 700, 960, 1130]) s += R(tx - 2, 296, 4, 30, p.navy, 1) + `<ellipse cx='${tx}' cy='284' rx='19' ry='22' fill='${p.tree}'/><ellipse cx='${tx + 8}' cy='292' rx='11' ry='13' fill='${p.tree2}'/>`;
  s += R(1000, 282, 120, 5, p.roof, 2) + R(1002, 287, 4, 36, p.navy, 1) + R(1114, 287, 4, 36, p.navy, 1) + R(1006, 292, 108, 26, p.glow, 2, "opacity='.55'");
  return svg(s);
}
function layerLamps(p, night) {
  let s = "";
  for (let i = 0; i < 3; i++) { const x = 80 + i * 400; s += R(x - 3, 140, 6, 200, p.navy, 2) + R(x - 3, 140, 52, 5, p.navy, 2) + `<ellipse cx='${x + 50}' cy='150' rx='10' ry='6' fill='${p.glow}'/>`; if (night) s += `<ellipse cx='${x + 50}' cy='182' rx='34' ry='34' fill='${p.glow}' opacity='.14'/>`; }
  s += R(1050, 120, 6, 220, p.navy, 2) + R(1038, 112, 30, 62, p.navy, 6) + `<circle cx='1053' cy='128' r='6' fill='#d98a84'/><circle cx='1053' cy='143' r='6' fill='#e4cf8a'/><circle cx='1053' cy='158' r='6' fill='#8fd3b5'/>`;
  return svg(s);
}
const layerDash = (p) => svg(Array.from({ length: 6 }, (_, i) => R(i * 200 + 20, 372, 96, 6, p.dash, 3, "opacity='.9'")).join(""));
const layerFore = (p) => svg(R(690, -20, 26, 380, p.navy, 5) + R(676, 326, 54, 14, p.navy, 3) + R(60, 120, 10, 240, p.navy, 4));
const sceneRoad = (p) => svg(R(0, 322, TW, 24, p.walk) + R(0, 346, TW, 54, p.road) + R(0, 346, TW, 4, p.roadEdge) + R(0, 392, TW, 3, p.roadEdge, 0, "opacity='.6'"));

// 층 정의: f = 이동 속도 배율(가까울수록 큼). road는 면 자체라 움직이지 않고, 차선·가로등이 흐릅니다.
const LAYERS = [
  { k: "far", f: 0.1, make: layerFar }, { k: "mid", f: 0.24, make: layerMid }, { k: "near", f: 0.5, make: layerNear },
  { k: "road", f: 0, make: sceneRoad }, { k: "dash", f: 1.0, make: layerDash }, { k: "lamps", f: 0.9, make: layerLamps }, { k: "fore", f: 1.9, make: layerFore },
];

export const world = {
  ready: false, moving: false, enabled: true, _api: null, _night: false, _weather: "clear",
  init(el) { return boot(el).catch((e) => { console.warn("창밖 풍경을 쓸 수 없어 일반 화면으로 표시합니다.", e); document.body.classList.add("no-3d"); return null; }); },
  setNight(n) { this._night = !!n; this._api?.setNight(!!n); },
  setWeather(k) { this._weather = k; this._api?.setWeather(k); },
  setSection() {},
  go(k) { try { this._api?.go(k); } catch (e) { console.warn(e); this.moving = false; } },
  setEnabled(on) { this.enabled = on; this._api?.setEnabled(on); },
};

async function boot(host) {
  const gsap = window.gsap; if (!gsap) throw new Error("gsap 없음");
  const mqReduce = matchMedia("(prefers-reduced-motion: reduce)");
  host.replaceChildren();
  host.insertAdjacentHTML("beforeend", `
    <div class="cab-trim"><div class="cab-win">
      <div class="cab-sky"></div><div class="cab-scene"></div><div class="cab-glass"></div><div class="cab-wx"></div>
    </div></div>
    <div class="cab-mirror"><i></i></div>
    <div class="cab-charm"><b></b><span></span></div>
    <div class="cab-dash"><i></i></div>`);
  const win = host.querySelector(".cab-win"), scene = host.querySelector(".cab-scene"), glass = host.querySelector(".cab-glass"), wx = host.querySelector(".cab-wx");
  const els = LAYERS.map((L) => { const d = document.createElement("div"); d.className = `cab-l cab-${L.k}`; scene.appendChild(d); return d; });
  const S = { night: world._night, kind: world._weather, phase: 0, last: 0, tween: null };

  function paint() {
    const p = PAL[S.night ? "night" : "day"];
    host.dataset.theme = S.night ? "night" : "day";
    win.style.setProperty("--sky-top", p.skyTop); win.style.setProperty("--sky-bot", p.skyBot);
    LAYERS.forEach((L, i) => { els[i].style.backgroundImage = L.make(p, S.night); });
  }
  function place() {
    LAYERS.forEach((L, i) => { const x = L.f ? -((S.phase * L.f) % TW) : 0; els[i].style.transform = `translate3d(${x.toFixed(2)}px,0,0)`; });
  }
  function setBlur(px) { // 빠르게 지나가는 가까운 층에만 가벼운 모션 블러
    els[6].style.filter = px < 0.15 ? "none" : `blur(${px.toFixed(2)}px)`;
    els[5].style.filter = px < 0.15 ? "none" : `blur(${(px * 0.5).toFixed(2)}px)`;
  }
  function fit() { // 창문 높이에 맞춰 장면 전체를 비율 조정(창문 밖으로는 overflow:hidden)
    const h = win.clientHeight || 200, k = h / DH;
    scene.style.transform = `scale(${k})`; scene.style.width = `${Math.ceil((win.clientWidth || 400) / k) + 8}px`;
  }
  new ResizeObserver(fit).observe(win);

  function setWeatherKind(k) { S.kind = ["rain", "snow", "fog", "wind"].includes(k) ? k : "clear"; wx.dataset.kind = S.kind; }
  function finish() { S.tween = null; setBlur(0); world.moving = false; host.classList.remove("driving"); }
  function go() {
    if (!world.enabled || S.tween) return; // 이동 중 중복 실행 방지(페이지 이동 자체는 막지 않음)
    if (mqReduce.matches) { S.phase += 900; place(); return; } // 모션 줄이기: 연출 없이 위치만 바꿈
    world.moving = true; host.classList.add("driving"); S.last = S.phase;
    const dist = Math.min(2600, Math.max(1500, (win.clientWidth || 600) * 2.4));
    S.tween = gsap.to(S, {
      phase: S.phase + dist, duration: 1.45, ease: "power3.inOut",
      onUpdate() { place(); const v = Math.abs(S.phase - S.last); S.last = S.phase; setBlur(Math.min(2.4, v * 0.09)); },
      onComplete: finish, onInterrupt: finish,
    });
  }
  document.addEventListener("visibilitychange", () => { if (document.hidden && S.tween) S.tween.progress(1); });

  S.night = world._night; setWeatherKind(world._weather); paint(); fit(); place();
  host.classList.add("on"); world.ready = true;
  world._api = {
    setNight(n) { S.night = n; paint(); }, setWeather: setWeatherKind, go,
    setEnabled(on) { if (!on && S.tween) S.tween.progress(1); },
  };
  return world._api;
}
