import { auth, listGuides } from "./api.js";
import { cardCount } from "./state.js";
import { h, icon } from "./ui.js";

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
const TITLES = { "": "필케어", scan: "1차 확인", guide: "운전 주의정보", drug: "약 상세", search: "약 검색", chat: "AI 상담", consult: "의료진 상담 질문지", questions: "진료 질문지", me: "내 정보", mymeds: "내 약", login: "로그인", signup: "회원가입" };
const SECTION = { scan: "", guide: "result", drug: "result", consult: "chat", mymeds: "me", login: "me", signup: "me" }; // 하위 화면이 속한 메뉴

const view = document.getElementById("view");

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
  let id = null;
  try { id = sessionStorage.getItem(LAST_GUIDE); } catch { /* 무시 */ }
  return id ? `#/guide/${encodeURIComponent(id)}` : "#/";
}

function renderNav() {
  const { name, args } = parse();
  if (name === "guide" && args[0]) { try { sessionStorage.setItem(LAST_GUIDE, args[0]); } catch { /* 무시 */ } }
  const active = Object.hasOwn(SECTION, name) ? SECTION[name] : name;
  document.getElementById("side").replaceChildren(
    h("a", { class: "brand", href: "#/" }, h("span", { class: "logo" }, icon("pill")), "필케어"),
    ...NAV.map((n) => h("a", { class: "nav-link", href: n.key === "result" ? resultHref() : n.href, "aria-current": n.key === active ? "page" : null }, icon(n.icon), n.label)),
    h("p", { class: "foot" }, "운전 중에는 사용하지 마세요. 안전한 곳에 정차한 뒤 확인해 주세요."),
  );
  document.getElementById("tabs").replaceChildren(
    ...NAV.filter((n) => !n.sideOnly).map((n) => h("a", { class: n.key === "result" ? "tab center" : "tab", href: n.key === "result" ? resultHref() : n.href, "aria-current": n.key === active ? "page" : null },
      icon(n.icon), n.label, n.key === "questions" ? cardBadge() : null)),
  );
}

// 질문지에 담긴 항목 수 (0개면 표시하지 않음)
function cardBadge() {
  const n = cardCount();
  return n ? h("span", { class: "tab-n", "aria-label": `담긴 항목 ${n}개` }, n > 99 ? "99+" : String(n)) : null;
}
window.addEventListener("card-change", renderNav);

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
  let node;
  try {
    node = await page({ args, rerender: render });
  } catch (e) {
    console.error(e);
    node = h("div", { class: "notice err", role: "alert" }, icon("alert"), "화면을 불러오지 못했어요. 새로고침해 주세요.");
  }
  if (myId !== renderId) return;
  let swapped = false;
  const swap = () => {
    if (swapped || myId !== renderId) return; // 이미 반영했거나, 그 사이 더 새로운 화면 요청이 있었으면 건너뜁니다
    swapped = true;
    view.replaceChildren(node);
    window.scrollTo(0, 0);
    view.focus({ preventScroll: true });
  };
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (animate && !reduce && document.startViewTransition && document.visibilityState === "visible") {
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
auth.onChange(() => { render(); syncLastGuide(); });
syncLastGuide();
render();
