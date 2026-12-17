import { CONSENT_LABELS, NotReadyError, REQUIRED_CONSENTS, auth } from "../api.js";
import { DISCLAIMER, errorNotice, h, icon, prepNotice } from "../ui.js";

// 시작 화면: 로그인 / 로그인 없이 바로 시작(필수 동의 후 시작) / 회원가입
export default function landing() {
  const guestMsg = h("div", { "aria-live": "assertive" });
  let startBtn = null;

  // 로그인 없이 시작하기 전에 회원가입과 같은 필수 동의 6개(생활정보 활용 포함)를 받습니다. 모두 체크해야 시작할 수 있어요.
  function askConsent() {
    const opener = document.activeElement;
    const boxes = REQUIRED_CONSENTS.map((c) => h("input", { id: `g_${c}`, type: "checkbox", class: "consent-box" }));
    const all = h("input", { id: "g_all", type: "checkbox", class: "consent-box" });
    const go = h("button", { class: "btn lg block", type: "submit", disabled: true }, "동의하고 시작");
    const err = h("div", { "aria-live": "assertive" });
    const sync = () => { go.disabled = !boxes.every((b) => b.checked); all.checked = boxes.every((b) => b.checked); };
    all.addEventListener("change", () => { boxes.forEach((b) => { b.checked = all.checked; }); sync(); });
    boxes.forEach((b) => b.addEventListener("change", sync));
    const form = h("form", { class: "stack", novalidate: true },
      h("h2", { id: "cs-h" }, "시작하기 전에 동의해 주세요"),
      h("p", { class: "muted small" }, "회원가입과 같은 필수 동의예요. 로그인 없이 쓰는 기록은 이 기기에서만 이어서 볼 수 있어요."),
      h("label", { class: "row agree all", for: "g_all" }, all, h("b", null, "필수 항목에 모두 동의해요")),
      h("fieldset", { class: "stack", style: "border:0;padding:0;margin:0" },
        h("legend", { class: "small muted" }, "필수 동의"),
        REQUIRED_CONSENTS.map((c, i) => h("label", { class: "row agree", for: `g_${c}` }, boxes[i], h("span", null, `${CONSENT_LABELS[c]} (필수)`)))),
      err,
      h("div", { class: "row" }, go, h("button", { class: "btn ghost lg", type: "button", onclick: () => dlg.close() }, "취소")));
    const dlg = h("dialog", { class: "consent-dlg", "aria-labelledby": "cs-h" }, form);
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!boxes.every((b) => b.checked)) { err.replaceChildren(errorNotice("필수 동의 항목에 모두 동의해 주세요.")); return; }
      go.disabled = true; err.replaceChildren();
      try {
        await auth.startGuest(REQUIRED_CONSENTS.map((c) => ({ consent_type: c, agreed: true })));
        dlg.close();
        location.hash = "#/";
      } catch (ex) {
        go.disabled = false;
        err.replaceChildren(ex instanceof NotReadyError ? prepNotice(ex) : errorNotice(ex.message || "시작하지 못했어요."));
      }
    });
    dlg.addEventListener("click", (e) => { if (e.target === dlg) dlg.close(); }); // 바깥을 누르면 닫힘
    dlg.addEventListener("close", () => { dlg.remove(); if (opener && opener.focus) opener.focus(); });
    document.body.append(dlg);
    dlg.showModal();
    boxes[0].focus();
  }
  const startGuest = () => { guestMsg.replaceChildren(); askConsent(); };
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
