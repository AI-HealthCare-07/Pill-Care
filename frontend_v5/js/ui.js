// 작은 DOM 헬퍼. 사용자 입력은 항상 textContent로만 넣어 XSS를 막습니다(innerHTML 사용 금지).
const SVG_NS = "http://www.w3.org/2000/svg";

// replaceChildren(null)은 화면에 "null" 글자를 찍어 버립니다. 빈 값(null·undefined·false)은 건너뛰도록 한 번만 보정합니다.
if (typeof Element !== "undefined" && !Element.prototype.__rcSafe) {
  const rc = Element.prototype.replaceChildren;
  Element.prototype.replaceChildren = function (...nodes) { return rc.apply(this, nodes.flat(Infinity).filter((n) => n != null && n !== false)); };
  Element.prototype.__rcSafe = true;
}

export function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2).toLowerCase(), v);
    else if (v === true) el.setAttribute(k, "");
    else el.setAttribute(k, v);
  }
  append(el, kids);
  return el;
}

export function append(el, kids) {
  for (const kid of kids.flat(Infinity)) {
    if (kid == null || kid === false) continue;
    el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  }
  return el;
}

export function icon(name, cls = "") {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("class", `ic ${cls}`.trim());
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS(SVG_NS, "use");
  use.setAttribute("href", `#i-${name}`);
  svg.append(use);
  return svg;
}

/* 사진 확대 보기(모달). 네이티브 <dialog>라 포커스 가두기·Esc 닫기를 브라우저가 처리합니다.
   images: [{ url, name }], start: 처음 보여 줄 번호. PDF처럼 url이 없는 항목은 건너뜁니다. */
export function openImageViewer(images, start = 0) {
  const shown = images.map((im, idx) => ({ ...im, idx })).filter((im) => im.url);
  if (!shown.length) return;
  let pos = Math.max(0, shown.findIndex((im) => im.idx === start));
  let zoomed = false;
  const opener = document.activeElement;

  let dragMoved = false; // 끌어서 움직인 뒤에는 클릭(확대/축소)으로 보지 않는다
  const img = h("img", { class: "iv-img", draggable: "false", onclick: () => { if (dragMoved) { dragMoved = false; return; } setZoom(!zoomed); } });
  const stage = h("div", { class: "iv-stage" }, img);
  const count = h("span", { class: "iv-count", "aria-live": "polite" });
  const zoomBtn = h("button", { class: "iv-btn", type: "button", onclick: () => setZoom(!zoomed) });
  const prev = h("button", { class: "iv-btn", type: "button", "aria-label": "이전 사진", onclick: () => go(-1) }, icon("chevron", "iv-prev"));
  const next = h("button", { class: "iv-btn", type: "button", "aria-label": "다음 사진", onclick: () => go(1) }, icon("chevron"));
  const close = h("button", { class: "iv-btn", type: "button", "aria-label": "닫기", onclick: dismiss }, icon("x"));
  const dlg = h("dialog", { class: "iv", "aria-label": "올린 사진 확대 보기" },
    h("div", { class: "iv-bar" }, count, h("span", { class: "iv-spacer" }), zoomBtn, close),
    stage,
    shown.length > 1 ? h("div", { class: "iv-nav" }, prev, next) : null);

  function setZoom(on) {
    zoomed = on;
    img.classList.toggle("zoomed", on);
    zoomBtn.textContent = on ? "축소" : "확대";
    zoomBtn.setAttribute("aria-label", on ? "사진 축소" : "사진 확대");
    if (!on) stage.scrollTo(0, 0);
    else requestAnimationFrame(() => stage.scrollTo((stage.scrollWidth - stage.clientWidth) / 2, (stage.scrollHeight - stage.clientHeight) / 2)); // 확대하면 사진 가운데부터 보여 준다
  }

  // 확대한 사진을 마우스로 끌어서 움직입니다. (터치는 손가락으로 밀면 기본 스크롤이 처리)
  let drag = null;
  stage.addEventListener("pointerdown", (e) => {
    if (!zoomed || e.pointerType !== "mouse" || e.button !== 0) return;
    drag = { x: e.clientX, y: e.clientY, left: stage.scrollLeft, top: stage.scrollTop };
    dragMoved = false;
    stage.setPointerCapture(e.pointerId);
    stage.classList.add("dragging");
  });
  stage.addEventListener("pointermove", (e) => {
    if (!drag) return;
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    if (Math.abs(dx) + Math.abs(dy) > 4) dragMoved = true;
    stage.scrollLeft = drag.left - dx;
    stage.scrollTop = drag.top - dy;
  });
  const endDrag = (e) => {
    if (!drag) return;
    drag = null;
    stage.classList.remove("dragging");
    if (stage.hasPointerCapture(e.pointerId)) stage.releasePointerCapture(e.pointerId);
    setTimeout(() => { dragMoved = false; }, 0); // 끌기 직후 따라오는 click만 무시
  };
  stage.addEventListener("pointerup", endDrag);
  stage.addEventListener("pointercancel", endDrag);
  function show() {
    const im = shown[pos];
    img.src = im.url;
    img.alt = `올린 사진 ${im.idx + 1}${im.name ? ` (${im.name})` : ""}`;
    count.textContent = `${pos + 1} / ${shown.length}`;
    setZoom(false);
  }
  // 닫을 때: 사라지는 애니메이션이 끝난 뒤에 실제로 닫는다 (동작 줄이기 설정이면 바로 닫음)
  let closing = false;
  function dismiss() {
    if (closing) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) { dlg.close(); return; }
    closing = true;
    dlg.classList.add("closing");
    dlg.addEventListener("animationend", (e) => { if (e.target === dlg) dlg.close(); });
    setTimeout(() => dlg.close(), 400); // animationend가 오지 않아도 닫히게 하는 안전장치
  }
  function go(d) { pos = (pos + d + shown.length) % shown.length; show(); }

  dlg.addEventListener("keydown", (e) => {
    if (shown.length > 1 && e.key === "ArrowLeft") go(-1);
    else if (shown.length > 1 && e.key === "ArrowRight") go(1);
  });
  // 사진 바깥(어두운 배경)을 누르면 닫습니다.
  dlg.addEventListener("click", (e) => { if (dragMoved) return; if (e.target === dlg || e.target === stage) dismiss(); }); // 끌기를 마친 직후의 click은 닫기로 보지 않는다
  dlg.addEventListener("cancel", (e) => { e.preventDefault(); dismiss(); }); // Esc도 닫힘 애니메이션을 거친다
  dlg.addEventListener("close", () => {
    document.documentElement.classList.remove("iv-open");
    dlg.remove();
    if (opener && opener.focus) opener.focus();
  });

  show();
  document.body.append(dlg);
  document.documentElement.classList.add("iv-open"); // 뒤 화면 스크롤 잠금
  dlg.showModal();
  zoomBtn.focus();
}

let toastTimer;
export function toast(message) {
  const box = document.getElementById("toast");
  box.replaceChildren(h("div", { class: "t" }, message));
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => box.replaceChildren(), 2600);
}

// 프론트엔드·API 영역 밖의 문제(서버 미연결, API 미구현, DB 미연결 등)는 모두 이 "준비중" 안내로 보여줍니다.
// err는 api.js의 NotReadyError({ what, reason })
export function prepNotice(err, actions = []) {
  return h("div", { class: "notice wip", role: "status" },
    h("span", { class: "wip-emoji", "aria-hidden": "true" }, "🚧"),
    h("div", null,
      h("b", null, "준비중입니다."),
      h("span", null, `(${err.reason})`),
      err.what ? h("span", { class: "small", style: "opacity:.85" }, `관련 기능: ${err.what}`) : null,
      actions.length ? h("div", { class: "actions" }, actions) : null,
    ),
  );
}

export function errorNotice(message) {
  return h("div", { class: "notice err", role: "alert" }, icon("alert"), h("div", null, message));
}

export function field({ id, label, hint, type = "text", tag = "input", ...rest }) {
  // textarea는 value 속성이 화면에 반영되지 않아 내용으로 넣습니다 (저장된 값 다시 보여주기)
  const { value, ...attrs } = rest;
  const control = tag === "textarea"
    ? h("textarea", { id, name: id, class: "input", rows: "3", ...attrs }, value ?? "")
    : h("input", { id, name: id, type, class: "input", ...rest });
  return h("div", { class: "field" },
    h("label", { for: id }, label),
    control,
    hint ? h("span", { class: "hint", id: `${id}-hint` }, hint) : null,
  );
}

export function selectField({ id, label, options, value, required, placeholder }) {
  return h("div", { class: "field" },
    h("label", { for: id }, label),
    h("select", { id, name: id, class: "input", required },
      placeholder ? h("option", { value: "" }, placeholder) : null,
      options.map(([v, l]) => h("option", { value: v, selected: v === value }, l))),
  );
}

// 운전 주의 분류(DW-01~04). 색만으로 구분하지 않도록 아이콘과 글자를 함께 씁니다.
// 이름은 12/17 팀 확정안: 운전 삼가(빨강) / 졸음 주의, 집중 주의(노랑, 같은 등급) / 주의 없음(녹색)
export const DW = {
  "DW-01": { cls: "dw1", icon: "stop", label: "운전 삼가", short: "운전 삼가" },
  "DW-02": { cls: "dw2", icon: "moon", label: "졸음 주의", short: "졸음 주의" },
  "DW-03": { cls: "dw3", icon: "eye", label: "집중 주의", short: "집중 주의" },
  "DW-04": { cls: "dw4", icon: "check", label: "주의 없음", short: "주의 없음" },
};
// 단계별 풀이 (계기판 아래, 약 상세). '주의 없음'은 안전하다는 뜻이 아니므로 사실만 말한다 (SAF-002)
export const DW_DESC = {
  "DW-01": "복용 중에는 운전을 피하라는 공식 안내가 있어요.",
  "DW-02": "졸음이나 나른함이 올 수 있어요.",
  "DW-03": "어지러움, 시야 흐림 등으로 운전 중 집중이 흐려질 수 있어요.",
  "DW-04": "공식 자료에 운전 관련 주의 안내가 없어요. 졸리거나 어지러우면 운전을 멈추고 약사와 상담하세요.",
};
export const DW_ORDER = ["DW-01", "DW-02", "DW-03", "DW-04"];

// 허가가 끝난 약(취하·유효기간만료 등)은 눈에 띄게 표시합니다. 정상이거나 값이 없으면 아무것도 보여주지 않습니다.
export function cancelChip(status) {
  if (!status || status === "정상") return null;
  return h("span", { class: "chip check", title: "식약처 허가 상태" }, icon("alert"), status === "취하" ? "허가 취하" : status === "유효기간만료" ? "유효기간 만료" : status);
}

// 자동차 계기판 모양의 운전 주의 단계 표시. 왼쪽 "운전 삼가" → 오른쪽 "주의 없음".
// 졸음 주의와 집중 주의는 증상만 다른 같은 등급이라 같은 노란색. 약이 섞여 있으면 가장 왼쪽 단계를 가리킵니다.
const GAUGE_ZONES = [
  { code: "DW-01", lines: ["운전", "삼가"], fill: "#B96C68" },
  { code: "DW-02", lines: ["졸음", "주의"], fill: "#A18A52" },
  { code: "DW-03", lines: ["집중", "주의"], fill: "#647C9A" },
  { code: "DW-04", lines: ["주의", "없음"], fill: "#648A73" },
].map((z) => ({ ...z, label: DW[z.code].label }));
export function gaugeLevel(counts) {
  if (counts["DW-01"]) return 0;
  if (counts["DW-02"]) return 1;
  if (counts["DW-03"]) return 2;
  return 3; // 운전 주의 문구가 있는 약이 없으면 '주의 없음' (안전하다는 뜻은 아니라는 풀이를 함께 보여 준다)
}
export function driveGauge(counts) {
  const level = gaugeLevel(counts);
  const CX = 200, CY = 204, RO = 170, RI = 114, RM = 142;
  const pt = (deg, r) => [CX - r * Math.cos((deg * Math.PI) / 180), CY - r * Math.sin((deg * Math.PI) / 180)];
  const f = (n) => n.toFixed(1);
  const zones = GAUGE_ZONES.map((z, i) => {
    const a0 = i * 45 + 1.4, a1 = (i + 1) * 45 - 1.4, mid = i * 45 + 22.5;
    const [ox0, oy0] = pt(a0, RO), [ox1, oy1] = pt(a1, RO), [ix1, iy1] = pt(a1, RI), [ix0, iy0] = pt(a0, RI);
    const [tx, ty] = pt(mid, RM);
    const d = `M${f(ox0)} ${f(oy0)}A${RO} ${RO} 0 0 1 ${f(ox1)} ${f(oy1)}L${f(ix1)} ${f(iy1)}A${RI} ${RI} 0 0 0 ${f(ix0)} ${f(iy0)}Z`;
    const lines = z.lines.map((t, k) => `<tspan x="${f(tx)}" dy="${k ? 15 : -7.5 * (z.lines.length - 1)}">${t}</tspan>`).join("");
    return `<g class="gz${i === level ? " on" : ""}" style="--zc:${z.fill}"><path d="${d}" fill="${z.fill}"/><path d="${d}" fill="url(#gg-sheen)"/><text x="${f(tx)}" y="${f(ty)}" text-anchor="middle" class="gz-t">${lines}</text></g>`;
  }).join("");
  // 눈금: 굵은 눈금(구간 경계)과 가는 눈금
  const ticks = Array.from({ length: 37 }, (_, i) => {
    const major = i % 9 === 0, [x0, y0] = pt(i * 5, RI - 5), [x1, y1] = pt(i * 5, RI - (major ? 17 : i % 3 === 0 ? 12 : 8));
    return `<line class="${major ? "mj" : ""}" x1="${f(x0)}" y1="${f(y0)}" x2="${f(x1)}" y2="${f(y1)}"/>`;
  }).join("");
  // 현재 단계 표시: 해당 구간 바깥쪽에 같은 색 호를 둘러 바늘이 가리키는 구간과 아래 상태 표시를 이어 줍니다
  const ringZ = GAUGE_ZONES[level], rr = RO + 5, ra0 = level * 45 + 1.4, ra1 = (level + 1) * 45 - 1.4;
  const [rx0, ry0] = pt(ra0, rr), [rx1, ry1] = pt(ra1, rr);
  const ring = `<path class="gz-ring" d="M${f(rx0)} ${f(ry0)}A${rr} ${rr} 0 0 1 ${f(rx1)} ${f(ry1)}" fill="none" stroke="${ringZ.fill}" stroke-width="4" stroke-linecap="round"/>`;
  const [bx0, by0] = pt(0, RO + 14), [bx1, by1] = pt(180, RO + 14);
  const target = level * 45 + 22.5 - 90; // 구간 가운데 각도 (위쪽 기준)
  const svg = `<svg viewBox="0 0 400 236" role="img" aria-label="운전 주의 계기판: ${GAUGE_ZONES[level].label}">
    <defs>
      <radialGradient id="gg-face" cx="50%" cy="100%" r="105%"><stop offset="0" stop-color="#2a3d68"/><stop offset=".6" stop-color="#18284c"/><stop offset="1" stop-color="#0e1832"/></radialGradient>
      <linearGradient id="gg-bezel" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#b9c0da"/><stop offset=".35" stop-color="#5d6685"/><stop offset=".7" stop-color="#2a3048"/><stop offset="1" stop-color="#6c7595"/></linearGradient>
      <linearGradient id="gg-sheen" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".28"/><stop offset=".5" stop-color="#fff" stop-opacity="0"/><stop offset="1" stop-color="#000" stop-opacity=".22"/></linearGradient>
      <linearGradient id="gg-glass" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".16"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>
      <linearGradient id="gg-needle" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#fff"/><stop offset="1" stop-color="#b9c0dc"/></linearGradient>
      <radialGradient id="gg-hub" cx="35%" cy="30%" r="80%"><stop offset="0" stop-color="#fff"/><stop offset="1" stop-color="#8a92b2"/></radialGradient>
    </defs>
    <path d="M${f(bx1)} ${CY}A${RO + 14} ${RO + 14} 0 0 1 ${f(bx0)} ${CY}L${f(bx0 - 8)} ${CY + 8}L${f(bx1 + 8)} ${CY + 8}Z" fill="url(#gg-bezel)"/>
    <path d="M${CX - RO - 8} ${CY}A${RO + 8} ${RO + 8} 0 0 1 ${CX + RO + 8} ${CY}Z" fill="url(#gg-face)"/>
    ${zones}
    ${ring}
    <g class="gticks">${ticks}</g>
    <path d="M${CX - RI + 14} ${CY - 6}A${RI - 14} ${RI - 14} 0 0 1 ${CX + RI - 14} ${CY - 6}" fill="none" stroke="rgba(255,255,255,.07)" stroke-width="2"/>
    <path d="M${CX - RO - 2} ${CY - 6}A${RO + 2} ${RO + 2} 0 0 1 ${CX + RO + 2} ${CY - 6}L${CX + RO - 30} ${CY - 60}A${RO - 30} ${RO - 30} 0 0 0 ${CX - RO + 30} ${CY - 60}Z" fill="url(#gg-glass)" pointer-events="none"/>
    <g class="gneedle" style="transform:rotate(-90deg)" data-target="${target}">
      <polygon points="${CX - 7},${CY} ${CX},${CY - 108} ${CX + 7},${CY}" fill="url(#gg-needle)"/>
      <polygon points="${CX - 7},${CY} ${CX},${CY - 108} ${CX},${CY}" fill="#000" opacity=".16"/>
      <polygon points="${CX - 2.4},${CY - 70} ${CX},${CY - 108} ${CX + 2.4},${CY - 70}" fill="${GAUGE_ZONES[level].fill}"/>
    </g>
    <circle cx="${CX}" cy="${CY}" r="16" fill="url(#gg-hub)" stroke="#2a3050" stroke-width="2"/><circle cx="${CX}" cy="${CY}" r="5.5" fill="#0d1019"/>
  </svg>`;
  const art = h("div", { class: "gauge-art" });
  art.innerHTML = svg;
  const needle = art.querySelector(".gneedle");
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (reduce) { needle.style.transition = "none"; needle.style.transform = `rotate(${target}deg)`; }
  else requestAnimationFrame(() => requestAnimationFrame(() => { needle.style.transform = `rotate(${target}deg)`; })); // 왼쪽 끝에서 출발해 해당 구간으로 움직인다
  // 현재 단계는 색과 글자를 함께 보여 준다 (색에만 의존하지 않음)
  const code = GAUGE_ZONES[level].code;
  return h("div", { class: "gauge" }, art,
    h("div", { class: `gauge-now g${level}`, style: `--zc:${GAUGE_ZONES[level].fill}`, "aria-live": "polite" }, icon(DW[code].icon), GAUGE_ZONES[level].label),
    h("p", { class: "gauge-desc" }, DW_DESC[code]));
}

// 자동차 계기판 경고등 모양의 분류 표시. 켜진 등(개수 1 이상)만 색이 들어오고, 0이면 꺼진 상태로 보입니다.
// 색만으로 구분하지 않도록 모양·글자·개수를 함께 씁니다.
const LAMPS = {
  "DW-01": { name: DW["DW-01"].label, sub: "운전 피하라는 안내", cls: "lamp-red",
    svg: '<circle cx="32" cy="32" r="17" fill="none" stroke="currentColor" stroke-width="4"/><path d="M13 22a24 24 0 0 0 0 20M51 22a24 24 0 0 1 0 20" fill="none" stroke="currentColor" stroke-width="4" stroke-linecap="round"/><path d="M32 23v12" stroke="currentColor" stroke-width="5" stroke-linecap="round"/><circle cx="32" cy="43" r="3" fill="currentColor"/>' },
  "DW-02": { name: DW["DW-02"].label, sub: "졸음, 나른함", cls: "lamp-amber",
    svg: '<path d="M52 39A21 21 0 1 1 25 12a17 17 0 0 0 27 27Z" fill="none" stroke="currentColor" stroke-width="4.5" stroke-linejoin="round"/><path d="M42 12h8l-8 9h8" fill="none" stroke="currentColor" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round"/>' },
  "DW-03": { name: DW["DW-03"].label, sub: "어지러움, 시야 흐림", cls: "lamp-slate",
    svg: '<path d="M6 32C14 19 23 14 32 14s18 5 26 18c-8 13-17 18-26 18S14 45 6 32Z" fill="none" stroke="currentColor" stroke-width="4" stroke-linejoin="round"/><circle cx="32" cy="32" r="8" fill="none" stroke="currentColor" stroke-width="4"/><path d="M10 54l8-5M54 54l-8-5" stroke="currentColor" stroke-width="3.5" stroke-linecap="round"/>' },
  "DW-04": { name: DW["DW-04"].label, sub: "운전 주의 안내 없음", cls: "lamp-green",
    svg: '<circle cx="32" cy="32" r="22" fill="none" stroke="currentColor" stroke-width="4"/><path d="M22 33l7 7 13-14" fill="none" stroke="currentColor" stroke-width="4.5" stroke-linecap="round" stroke-linejoin="round"/>' },
};
export function warnLamps(counts, { onPick } = {}) {
  const wrap = h("div", { class: "lamps", role: "group", "aria-label": "운전 주의 분류별 약 개수. 칸을 누르면 해당 약이 약 목록 맨 위로 올라와요" });
  const tiles = {};
  for (const code of DW_ORDER) {
    const l = LAMPS[code], n = counts[code] || 0;
    const tile = h("button", { type: "button", class: `lamp ${l.cls}${n ? " on" : ""}`, "aria-pressed": "false", disabled: !n,
      "aria-label": `${l.name} ${n}개 (${l.sub})${n ? ", 누르면 해당 약을 약 목록 맨 위로 올려요" : ""}`, onclick: () => onPick && onPick(code) });
    const art = h("div", { class: "lamp-art" });
    art.innerHTML = `<svg viewBox="0 0 64 64" aria-hidden="true">${l.svg}</svg>`;
    tile.append(art, h("div", { class: "lamp-name" }, l.name), h("div", { class: "lamp-sub" }, l.sub), h("div", { class: "lamp-n" }, `${n}개`));
    tiles[code] = tile;
    wrap.append(tile);
  }
  wrap.setActive = (code) => { for (const c of DW_ORDER) tiles[c].setAttribute("aria-pressed", String(c === code)); };
  return wrap;
}

export function dwBadge(code) {
  const d = DW[code] || DW["DW-04"];
  return h("span", { class: `badge ${d.cls}` }, icon(d.icon), d.label);
}

export function srcLabel(kind) {
  const map = { ocr: "OCR 원문", official: "공식 정보", ai: "AI 설명", personal: "개인 처방" };
  return h("span", { class: `src ${kind === "personal" ? "ocr" : kind}` }, map[kind]);
}

// 원문에서 키워드를 <mark>로 강조 (텍스트 노드만 만들어서 안전)
export function highlight(text, keywords = []) {
  const keys = [...new Set(keywords.filter(Boolean))].sort((a, b) => b.length - a.length);
  if (!text || !keys.length) return [text || ""];
  const re = new RegExp(`(${keys.map((k) => k.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})`, "g");
  return text.split(re).map((part) => (keys.includes(part) ? h("mark", null, part) : part));
}

export const DISCLAIMER =
  "이 서비스는 공식 의약품 정보를 쉽게 정리해 보여 드립니다. 진단·처방 변경·운전 가능 여부 판단은 하지 않으며, 의사·약사와 상담을 대신하지 않습니다.";

export const fmtDate = (d) => (d ? String(d).slice(0, 10) : "미확인");
