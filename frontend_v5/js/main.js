import { auth, listGuides, listQuestionCards } from "./api.js";
import { cardCount, forgetResult, forgetScan, resetCard, state } from "./state.js";
import { h, icon } from "./ui.js";
import { world } from "./world.js";
import { reveal } from "./reveal.js";
import { WX_LABEL, getCity, isGps, loadWeather } from "./weather.js";

import home from "./pages/home.js";
import landing from "./pages/landing.js";
import scan from "./pages/scan.js";
import guide from "./pages/guide.js";
import drug from "./pages/drug.js";
import search from "./pages/search.js";
import chat from "./pages/chat.js";
import questions from "./pages/questions.js";
import consult from "./pages/consult.js";
import me from "./pages/me.js";
import mymeds from "./pages/mymeds.js";
import { loginPage, signupPage } from "./pages/auth.js";
import { glideTo, stopGlide } from "./scroll.js";

// 해시 라우터: #/경로/인자
// 홈("")은 아직 시작하지 않았으면 시작 화면(landing), 시작했으면(로그인·비로그인) 업로드 화면입니다.
const ROUTES = {
  "": (ctx) => (auth.entered ? home(ctx) : landing(ctx)),
  scan, guide, drug, search, chat, consult, questions, me, mymeds, login: loginPage, signup: signupPage,
};
const NAV = [
  { href: "#/", key: "", label: "홈", icon: "home" },
  { href: "#/search", key: "search", label: "검색", icon: "search", sideOnly: true }, // 웹(사이드바)에만. 모바일은 홈 화면의 "약 검색" 타일로 들어갑니다
  { href: "#/chat", key: "chat", label: "상담", icon: "chat" },
  { href: "#/", key: "result", label: "처방 결과", icon: "pill" }, // 모바일 하단 탭의 가운데(튀어나온 버튼). 주소는 renderNav에서 정합니다
  { href: "#/questions", key: "questions", label: "질문지", icon: "doc" },
  { href: "#/me", key: "me", label: "내 정보", icon: "user" },
];
const TITLES = { "": "필케어", scan: "1차 확인", guide: "운전 주의정보", drug: "약 상세", search: "약 검색", chat: "AI 상담", consult: "자동 질문 만들기", questions: "진료 질문지", me: "내 정보", mymeds: "내 약", login: "로그인", signup: "회원가입" };
const SECTION = { scan: "", guide: "result", drug: "result", consult: "questions", mymeds: "me", login: "me", signup: "me" }; // 하위 화면이 속한 메뉴

const view = document.getElementById("view");

// ===== v4: 3D 도시 배경(world.js)과의 연결. 기존 라우팅·화면 로직은 그대로이고, 전환 연출만 덧붙입니다. =====
const sectionOf = (name) => (Object.hasOwn(SECTION, name) ? SECTION[name] : name);
const FX_KEY = "pc-v4-fx";
const fxOff = () => { try { return localStorage.getItem(FX_KEY) === "off" || new URLSearchParams(location.search).get("3d") === "off"; } catch { return false; } };
let lastSection = null;
const reduceMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
const fxBtn = document.getElementById("fx-toggle");
const wxChip = document.getElementById("wx-chip");
function setFxButton() { const on = !fxOff(); fxBtn.setAttribute("aria-pressed", String(on)); fxBtn.classList.toggle("off", !on); }
fxBtn.addEventListener("click", () => {
  const next = fxOff();
  try { localStorage.setItem(FX_KEY, next ? "on" : "off"); } catch { /* 무시 */ }
  setFxButton();
  if (next && !world.ready) boot3d(); else world.setEnabled(next);
  document.body.classList.toggle("no-3d", !next);
  wxChip.hidden = !next;
});
let booting = false;
function boot3d() {
  if (booting || world.ready) return;
  booting = true;
  world.init(document.getElementById("cabin")).then((api) => { if (api) { document.body.classList.remove("no-3d"); loadWeather().then(applyWeather); } });
}
// 기기의 다크/라이트 모드에 맞춰 화면 전체(UI + 3D 배경)가 밤/낮으로 바뀝니다. (바뀌면 바로 반영)
const mqDark = matchMedia("(prefers-color-scheme: dark)");
function applyTime() { document.documentElement.dataset.time = mqDark.matches ? "night" : "day"; world.setNight(mqDark.matches); }
mqDark.addEventListener?.("change", applyTime);
applyTime();
// 주변 날씨(비·눈·바람) — 3D가 켜진 뒤 한 번 조회
function applyWeather(kind) {
  document.body.dataset.weather = kind; world.setWeather(kind);
  const city = getCity();
  // 칩: "서울 · 비". 기기 위치(GPS)의 도시 단위로만 표시합니다. 위치를 못 쓰면 서울로 둡니다.
  const label = h("span", null, `${{ rain: "🌧", snow: "❄️", fog: "🌫", wind: "🌬" }[kind] || "☀️"} ${isGps() ? "📍" : ""}${city.name} · ${WX_LABEL[kind]}`);
  wxChip.replaceChildren(label);
  wxChip.hidden = fxOff();
}
setFxButton();
if (fxOff()) document.body.classList.add("no-3d");

// 잘못된 % 인코딩이 있어도 라우터가 멈추지 않게 원본 문자열을 그대로 씁니다.
const decode = (s) => { try { return decodeURIComponent(s); } catch { return s; } };

function parse() {
  const raw = location.hash.replace(/^#\/?/, "");
  const [path, ...rest] = raw.split("?")[0].split("/");
  return { name: path || "", args: rest.map(decode) };
}

// 건너뛰기 링크: 해시를 바꾸면 라우터가 홈으로 보내 버리므로 포커스만 옮깁니다.
document.querySelector(".skip")?.addEventListener("click", (e) => { e.preventDefault(); view.focus(); });

// 가장 최근에 받은 처방 결과로 가는 주소. 아직 결과가 없으면 처방전 올리는 화면(홈)으로 보냅니다.
const LAST_GUIDE = "pc-last-guide";
function resultHref() {
  return "#/?shoot"; // "처방 결과"를 누르면 사진 촬영·앨범 선택 화면으로
}

function renderNav() {
  const { name, args } = parse();
  if (name === "guide" && args[0]) { try { sessionStorage.setItem(LAST_GUIDE, args[0]); } catch { /* 무시 */ } }
  // 약 상세는 주소에 가이드 번호가 있을 때(#/drug/<item_seq>/<guide_id>)만 처방 결과에서 온 것이고, 없으면 검색에서 연 것으로 봅니다.
  const active = name === "drug" && !args[1] ? "search" : Object.hasOwn(SECTION, name) ? SECTION[name] : name;
  document.getElementById("side").replaceChildren(
    h("a", { class: "brand", href: "#/" }, h("span", { class: "logo" }, icon("pill")), "필케어"),
    ...NAV.map((n) => h("a", { class: "nav-link", href: n.key === "result" ? resultHref() : n.href, "aria-current": n.key === active ? "page" : null }, icon(n.icon), n.label)),
    h("p", { class: "foot" }, "운전 중에는 사용하지 마세요. 안전한 곳에 정차한 뒤 확인해 주세요."),
  );
  document.getElementById("tabs").replaceChildren(
    ...NAV.filter((n) => !n.sideOnly).map((n) => n.key === "result" && name === "chat"
      // 상담 화면에서는 가운데 버튼이 "처방 결과" 대신 "음성으로 물어보기"가 됩니다 (chat.js가 voice-ask 이벤트를 받아 음성 인식을 시작)
      ? h("button", { class: "tab center", type: "button", "aria-label": "음성으로 물어보기", onclick: () => window.dispatchEvent(new Event("voice-ask")) }, icon("mic"), "음성 질문")
      : h("a", { class: n.key === "result" ? "tab center" : "tab", href: n.key === "result" ? resultHref() : n.href, "aria-current": n.key === active ? "page" : null },
      icon(n.icon), n.label, n.key === "questions" ? cardBadge() : null)),
  );
  // 모바일: 약 검색은 하단 탭 대신 오른쪽 아래에 페이지 위로 떠 있는 버튼으로 둡니다 (웹은 상단 메뉴의 "검색" 사용)
  let fab = document.getElementById("fab-search");
  if (!fab) {
    fab = h("a", { id: "fab-search", class: "fab-search", href: "#/search", "aria-label": "약 검색" }, icon("search"), h("span", null, "약 검색"));
    document.body.append(fab);
  }
  fab.hidden = name === "search" || name === "scan"; // 1차 확인 화면에서는 약 검색 대신 제출하기 버튼이 그 자리에 나옵니다
  // 1차 확인을 제출하기 전에 다른 화면으로 가면, 약 검색 버튼 위에 돌아가기 버튼을 띄웁니다.
  let resume = document.getElementById("fab-resume");
  if (!resume) {
    resume = h("a", { id: "fab-resume", class: "fab-resume", href: "#/scan" }, icon("pill"), h("span", null, "돌아가기"));
    document.body.append(resume);
  }
  resume.hidden = !state.ocr || !!state.ocr.done || name === "scan";
  resume.classList.toggle("solo", fab.hidden); // 약 검색 버튼이 없는 화면에서는 그 자리로 내려옵니다
  window.dispatchEvent(new Event("nav-rendered")); // 상담 화면이 음성 버튼 상태(듣는 중·읽는 중)를 다시 칠하도록
}

// 질문지에 담긴 항목 수 (0개면 표시하지 않음)
function cardBadge() {
  // 알림에는 담긴 약·항목 수가 아니라 "질문지"의 수를 보여 줍니다: 저장한 질문지 + 아직 저장하지 않은 작성 중인 질문지 1장
  const n = (state.savedSheets || 0) + (cardCount() > 0 && !state.card.savedId ? 1 : 0);
  return n ? h("span", { class: "tab-n", "aria-label": `질문지 ${n}개` }, n > 99 ? "99+" : String(n)) : null;
}
// 저장한 질문지 개수는 한 번만 불러옵니다(실패해도 화면에는 영향 없음). 질문지 화면에서 저장·삭제하면 그쪽에서 갱신합니다.
let sheetsAsked = false;
function loadSheetCount() {
  if (sheetsAsked || !auth.entered) return;
  sheetsAsked = true;
  listQuestionCards().then((r) => { state.savedSheets = ((r && r.items) || []).length; renderNav(); }).catch(() => { state.savedSheets = 0; });
}
window.addEventListener("card-change", renderNav);
// 메뉴를 눌렀는데 이미 그 화면이면(예: 홈에서 "처방 결과"), 주소는 그대로라 아무 일도 없으니 맨 위로 부드럽게 올려 줍니다.
document.addEventListener("click", (e) => {
  const a = e.target.closest?.(".side .nav-link, .tabs .tab, .side .brand");
  if (!a || e.defaultPrevented || e.metaKey || e.ctrlKey || e.shiftKey) return;
  const norm = (hash) => (hash || "#/").replace(/^#\/?/, "").split("?")[0];
  const to = a.getAttribute("href") || "";
  if (to.includes("?shoot") && norm(location.hash) === "" && typeof window.pcShoot === "function") {
    e.preventDefault();
    window.pcShoot(); // 이미 홈이면 주소는 그대로 두고 촬영·앨범 선택 영역으로
    return;
  }
  if (to.startsWith("#") && norm(to) === norm(location.hash)) {
    e.preventDefault();
    if (a.classList.contains("brand") && location.hash.includes("?")) history.replaceState(null, "", "#/"); // 홈의 "?shoot" 표시를 지움
    glideTo(0);
  }
});


let renderId = 0;
async function render(e) {
  // 주소(해시)가 바뀌어 화면이 바뀔 때만 전환 애니메이션을 씁니다 (처음 로딩·재렌더링 제외)
  const animate = e instanceof HashChangeEvent;
  const myId = ++renderId; // 화면 전환이 빠르게 겹쳐도 가장 마지막 요청만 화면에 반영합니다
  const { name, args } = parse();
  const page = Object.hasOwn(ROUTES, name) ? ROUTES[name] : ROUTES[""];
  // 시작 전(시작·로그인·가입 화면)에는 메뉴를 숨겨 깔끔하게 보여줍니다
  document.body.classList.toggle("bare", !auth.entered && ["", "login", "signup"].includes(name));
  document.title = TITLES[name] && name ? `${TITLES[name]} · 필케어` : "필케어";
  renderNav();
  loadSheetCount();
  const section = sectionOf(name);
  // 다른 메뉴로 이동할 때: 풍경이 잠깐 빨라지며 이어지고, 콘텐츠는 페이드·슬라이드로 바뀝니다.
  const changed = animate && lastSection !== null && section !== lastSection;
  if (changed && world.ready && !fxOff()) world.go(section); else world.setSection(section);
  // 스크롤이 내려간 채로 이동하면 맨 위로 올라가는 순간이 그대로 보이므로, 같은 메뉴 안에서도 직접 페이드로 가립니다.
  const manualFade = animate && !reduceMotion() && (changed || window.scrollY > 40);
  const fadeStart = performance.now();
  if (manualFade) view.animate([{ opacity: 1 }, { opacity: 0, transform: "translateY(-8px)" }], { duration: 180, easing: "cubic-bezier(.4,0,.2,1)", fill: "forwards" });
  lastSection = section;
  let node;
  try {
    node = await page({ args, rerender: render });
  } catch (e) {
    console.error(e);
    node = h("div", { class: "notice err", role: "alert" }, icon("alert"), "화면을 불러오지 못했어요. 새로고침해 주세요.");
  }
  if (myId !== renderId) return;
  // 페이지가 너무 빨리 준비돼도 사라지는 효과가 끝난 뒤에 바꿔서 화면이 뚝 끊기지 않게 합니다.
  if (manualFade) {
    const left = 180 - (performance.now() - fadeStart);
    if (left > 0) await new Promise((r) => setTimeout(r, left));
    if (myId !== renderId) return;
  }
  let swapped = false;
  const swap = () => {
    if (swapped || myId !== renderId) return; // 이미 반영했거나, 그 사이 더 새로운 화면 요청이 있었으면 건너뜁니다
    swapped = true;
    view.getAnimations().forEach((an) => an.cancel());
    // 배경(창문) 높이 변화도 내용이 바뀌는 이 순간에 함께 시작해서 움직임이 한 번에 이어지게 합니다.
    document.body.dataset.page = name || "home";
    view.replaceChildren(node);
    reveal(view);
    if (manualFade) view.animate([{ opacity: 0, transform: "translateY(22px)" }, { opacity: 1, transform: "none" }], { duration: 440, easing: "cubic-bezier(.16,1,.3,1)" });
    
    stopGlide(); // 이동 중이던 부드러운 스크롤이 새 화면에서 이어지지 않게
    window.scrollTo(0, 0);
    view.focus({ preventScroll: true });
  };
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (animate && !manualFade && !reduce && document.startViewTransition && document.visibilityState === "visible") {
    // 이전 화면은 위로 사라지고 새 화면이 아래에서 올라옵니다. 전환이 중단돼도 오류로 번지지 않게 합니다.
    const t = document.startViewTransition(swap);
    t.ready.catch(() => {});
    t.finished.catch(() => {});
    t.updateCallbackDone.catch(() => {});
    setTimeout(swap, 300); // 화면 그리기가 멈춘 상태(백그라운드 탭 등)에서도 내용은 반드시 바뀌도록 하는 안전장치
  } else {
    swap();
  }
}

window.addEventListener("hashchange", render);
// 로그인 상태면 서버에 저장된 가장 최근 처방 결과를 찾아 "처방 결과" 탭이 거기로 가게 합니다. (폐기했으면 없음 → 홈)
async function syncLastGuide() {
  if (!auth.loggedIn) return;
  try {
    if (sessionStorage.getItem(LAST_GUIDE)) return;
    const done = (await listGuides()).find((x) => x.status === "DONE");
    if (done) { sessionStorage.setItem(LAST_GUIDE, String(done.guide_id)); renderNav(); }
  } catch { /* 무시: 탭은 홈으로 갑니다 */ }
}
// 사용자가 바뀌면(로그인·로그아웃·비회원 시작) 질문지부터 비우고 다시 그립니다. 토큰 만료만이면 작성 중인 질문지를 지키지 않습니다.
auth.onChange((reason) => {
  // 사용자가 바뀌면 앞 사람의 처방 결과·질문지가 남지 않게 비웁니다
  if (reason !== "expired") { resetCard(); forgetResult(); sheetsAsked = false; }
  forgetScan(); render(); syncLastGuide();
});
syncLastGuide();
if (!auth.loggedIn) forgetScan(); // 로그인이 만료된 채 새로 열었으면 저장해 둔 1차 확인 내용을 보여 주지 않습니다
render();
// 3D 배경은 첫 화면을 그린 뒤에 불러옵니다 (초기 로딩 최적화). 실패해도 일반 화면으로 동작합니다.
if (!fxOff()) (window.requestIdleCallback || ((f) => setTimeout(f, 200)))(boot3d, { timeout: 1500 });
