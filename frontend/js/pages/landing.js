import { NotReadyError, auth } from "../api.js";
import { DISCLAIMER, errorNotice, h, icon, prepNotice } from "../ui.js";

// 시작 화면: 로그인 / 로그인 없이 바로 시작 / 회원가입
export default function landing() {
  const guestMsg = h("div", { "aria-live": "assertive" });
  const startGuest = async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true;
    guestMsg.replaceChildren();
    try { await auth.startGuest(); location.hash = "#/"; }
    catch (err) { guestMsg.replaceChildren(err instanceof NotReadyError ? prepNotice(err) : errorNotice(err.message || "시작하지 못했어요.")); }
    finally { btn.disabled = false; }
  };
  return h("div", { class: "landing" },
    h("div", { class: "landing-hero" },
      h("span", { class: "logo-lg", "aria-hidden": "true" }, icon("pill")),
      h("h1", null, "필케어"),
      h("p", { class: "tagline" }, "복용 중인 약이 운전에 영향을 주는지\n공식 자료로 쉽게 확인해요"),
    ),
    h("ul", { class: "points" },
      h("li", null, icon("camera"), "처방전·약봉투 사진만 올리면 돼요"),
      h("li", null, icon("doc"), "공식 원문과 함께 운전 주의사항을 보여드려요"),
      h("li", null, icon("chat"), "궁금한 점은 AI 상담으로 물어보세요"),
    ),
    h("div", { class: "landing-actions" },
      h("a", { class: "btn lg block", href: "#/login" }, "로그인"),
      h("button", { class: "btn secondary lg block", type: "button", onclick: startGuest }, "로그인 없이 바로 시작"),
      guestMsg,
      h("a", { class: "btn ghost lg block", href: "#/signup" }, "회원가입"),
    ),
    h("p", { class: "small muted", style: "text-align:center" }, "운전 중에는 사용하지 마세요. 안전한 곳에 정차한 뒤 이용해 주세요."),
    h("p", { class: "disclaimer" }, DISCLAIMER),
  );
}
