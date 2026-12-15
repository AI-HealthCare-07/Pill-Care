// 작은 DOM 헬퍼. 사용자 입력은 항상 textContent로만 넣어 XSS를 막습니다(innerHTML 사용 금지).
const SVG_NS = "http://www.w3.org/2000/svg";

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

  const img = h("img", { class: "iv-img", draggable: "false", onclick: () => setZoom(!zoomed) });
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
  }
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
  dlg.addEventListener("click", (e) => { if (e.target === dlg || e.target === stage) dismiss(); });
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
  const control = tag === "textarea"
    ? h("textarea", { id, name: id, class: "input", rows: "3", ...rest })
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
export const DW = {
  "DW-01": { cls: "dw1", icon: "stop", label: "운전 회피 경고", short: "운전 회피" },
  "DW-02": { cls: "dw2", icon: "moon", label: "졸음 주의", short: "졸음" },
  "DW-03": { cls: "dw3", icon: "eye", label: "어지러움·시야 주의", short: "어지러움·시야" },
  "DW-04": { cls: "dw4", icon: "help", label: "졸음 주의사항 확인되지 않음", short: "졸음 주의 미확인" },
};
export const DW_ORDER = ["DW-01", "DW-02", "DW-03", "DW-04"];

// 허가가 끝난 약(취하·유효기간만료 등)은 눈에 띄게 표시합니다. 정상이거나 값이 없으면 아무것도 보여주지 않습니다.
export function cancelChip(status) {
  if (!status || status === "정상") return null;
  return h("span", { class: "chip check", title: "식약처 허가 상태" }, icon("alert"), status === "취하" ? "허가 취하" : status === "유효기간만료" ? "유효기간 만료" : status);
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
