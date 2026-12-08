import "./demo.js"; // [임시] 데모. 지우려면 이 줄과 js/demo.js 파일을 삭제하세요.
import { auth, demoHook } from "./api.js";
import { cardCount } from "./state.js";
import { h, icon } from "./ui.js";

import home from "./pages/home.js";
import landing from "./pages/landing.js";
import scan from "./pages/scan.js";
import guide from "./pages/guide.js";
import drug from "./pages/drug.js";
import meds from "./pages/meds.js";
import search from "./pages/search.js";
import chat from "./pages/chat.js";
import questions from "./pages/questions.js";
import consult from "./pages/consult.js";
import me from "./pages/me.js";
import { loginPage, signupPage } from "./pages/auth.js";

// 해시 라우터: #/경로/인자
// 홈("")은 아직 시작하지 않았으면 시작 화면(landing), 시작했으면(로그인·비로그인·데모) 업로드 화면입니다.
const ROUTES = {
  "": (ctx) => (auth.entered ? home(ctx) : landing(ctx)),
  scan, guide, drug, meds, search, chat, consult, questions, me, login: loginPage, signup: signupPage,
};
const NAV = [
  { href: "#/", key: "", label: "홈", icon: "home" },
  { href: "#/meds", key: "meds", label: "내 약", icon: "pill" },
  { href: "#/search", key: "search", label: "검색", icon: "search" },
  { href: "#/chat", key: "chat", label: "상담", icon: "chat" },
  { href: "#/questions", key: "questions", label: "질문지", icon: "doc", sideOnly: true }, // 웹(사이드바)에만. 모바일은 플로팅 버튼
  { href: "#/me", key: "me", label: "내 정보", icon: "user" },
];
const TITLES = { "": "필케어", scan: "1차 확인", guide: "운전 주의정보", drug: "약 상세", meds: "내 약", search: "약 검색", chat: "AI 상담", consult: "의료진 상담 질문지", questions: "진료 질문지", me: "내 정보", login: "로그인", signup: "회원가입" };
const SECTION = { scan: "", guide: "meds", drug: "meds", consult: "chat", login: "me", signup: "me" }; // 하위 화면이 속한 메뉴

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

function renderNav() {
  const { name } = parse();
  const active = Object.hasOwn(SECTION, name) ? SECTION[name] : name;
  document.getElementById("side").replaceChildren(
    h("a", { class: "brand", href: "#/" }, h("span", { class: "logo" }, icon("pill")), "필케어"),
    ...NAV.map((n) => h("a", { class: "nav-link", href: n.href, "aria-current": n.key === active ? "page" : null }, icon(n.icon), n.label)),
    h("p", { class: "foot" }, "운전 중에는 사용하지 마세요. 안전한 곳에 정차한 뒤 확인해 주세요."),
  );
  document.getElementById("tabs").replaceChildren(
    ...NAV.filter((n) => !n.sideOnly).map((n) => h("a", { class: n.key === "search" ? "tab center" : "tab", href: n.href, "aria-current": n.key === active ? "page" : null }, icon(n.icon), n.label)),
  );
}

// 모바일 플로팅 질문지 버튼(오른쪽 아래). CSS에서 900px 이상·질문지 화면·시작 화면에서는 숨깁니다.
const fab = h("a", { class: "qfab", href: "#/questions", "aria-label": "진료 질문지 열기" }, icon("doc"), h("span", { class: "qfab-n", "aria-hidden": "true" }));
document.body.append(fab);
const FAB_HIDDEN = ["questions", "scan", "me", "chat", "login", "signup"];
function paintFab() {
  const n = cardCount();
  const badge = fab.querySelector(".qfab-n");
  badge.textContent = n > 99 ? "99+" : String(n);
  badge.hidden = n === 0;
  fab.setAttribute("aria-label", n ? `진료 질문지 열기, 담긴 항목 ${n}개` : "진료 질문지 열기");
  fab.hidden = FAB_HIDDEN.includes(parse().name); // 입력창·버튼과 겹치는 화면에서는 숨김
}
window.addEventListener("card-change", paintFab);

let renderId = 0;
async function render() {
  const myId = ++renderId; // 화면 전환이 빠르게 겹쳐도 가장 마지막 요청만 화면에 반영합니다
  const { name, args } = parse();
  const page = Object.hasOwn(ROUTES, name) ? ROUTES[name] : ROUTES[""];
  // 시작 전(시작·로그인·가입 화면)에는 메뉴를 숨겨 깔끔하게 보여줍니다
  document.body.classList.toggle("bare", !auth.entered && ["", "login", "signup"].includes(name));
  document.title = TITLES[name] && name ? `${TITLES[name]} · 필케어` : "필케어";
  renderNav();
  paintFab();
  const banner = demoHook.enabled() && demoHook.banner ? demoHook.banner(render) : null;
  let node;
  try {
    node = await page({ args, rerender: render });
  } catch (e) {
    console.error(e);
    node = h("div", { class: "notice err", role: "alert" }, icon("alert"), "화면을 불러오지 못했어요. 새로고침해 주세요.");
  }
  if (myId !== renderId) return;
  view.replaceChildren(...[banner, node].filter(Boolean));
  window.scrollTo(0, 0);
  view.focus({ preventScroll: true });
}

window.addEventListener("hashchange", render);
auth.onChange(render);
render();
