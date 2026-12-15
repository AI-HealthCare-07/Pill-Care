import { NotReadyError, REQUIRED_CONSENTS, login, signup } from "../api.js";
import { errorNotice, field, h, prepNotice, selectField } from "../ui.js";

const GENDERS = [["MALE", "남성"], ["FEMALE", "여성"]];
// 백엔드 필수 동의 5개. 모두 체크해야 가입됩니다.
const CONSENT_LABELS = {
  TERMS: "이용약관에 동의해요",
  PRIVACY: "개인정보 수집·이용에 동의해요",
  SENSITIVE_HEALTH_INFO: "민감정보(복약·건강 정보) 처리에 동의해요",
  AI_NOTICE: "AI가 만든 안내는 참고용이며 의료진 판단을 대신하지 않는다는 점을 확인했어요",
  AGE_14_PLUS: "만 14세 이상이에요",
};

function formShell(title, sub, form, footer) {
  return h("div", { class: "stack", style: "max-width:480px" },
    h("header", { class: "page-head" }, h("div", null, h("h1", null, title), sub ? h("p", { class: "sub" }, sub) : null)),
    h("div", { class: "card" }, form),
    footer,
    h("a", { class: "small", href: "#/" }, "← 처음 화면으로"));
}

function wire(form, btn, msgBox, task) {
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    msgBox.replaceChildren();
    btn.disabled = true;
    const original = btn.textContent;
    btn.textContent = "잠시만요…";
    try { await task(new FormData(form)); }
    catch (err) {
      msgBox.replaceChildren(err instanceof NotReadyError ? prepNotice(err) : errorNotice(err.message || "처리하지 못했어요."));
    } finally { btn.disabled = false; btn.textContent = original; }
  });
}

export function loginPage() {
  const msg = h("div", { "aria-live": "assertive" });
  const btn = h("button", { class: "btn lg block", type: "submit" }, "로그인");
  const form = h("form", { class: "stack" },
    field({ id: "email", label: "이메일", type: "email", autocomplete: "username", required: true, placeholder: "name@example.com" }),
    field({ id: "password", label: "비밀번호", type: "password", autocomplete: "current-password", required: true }),
    msg, btn);
  wire(form, btn, msg, async (fd) => {
    await login(String(fd.get("email")).trim(), String(fd.get("password")));
    location.hash = "#/";
  });
  return formShell("로그인", null, form,
    h("p", { class: "muted" }, "처음이신가요? ", h("a", { href: "#/signup" }, "회원가입")));
}

export function signupPage() {
  const msg = h("div", { "aria-live": "assertive" });
  const btn = h("button", { class: "btn lg block", type: "submit" }, "가입하기");
  const form = h("form", { class: "stack" },
    field({ id: "email", label: "이메일", type: "email", autocomplete: "username", required: true }),
    field({ id: "password", label: "비밀번호", type: "password", autocomplete: "new-password", required: true, hint: "영문 대·소문자, 숫자, 특수문자를 섞어 8자 이상으로 만들어 주세요." }),
    field({ id: "name", label: "이름", required: true, maxlength: "50", autocomplete: "name" }),
    field({ id: "birth_year", label: "출생연도 (선택)", type: "number", placeholder: "예: 1980", autocomplete: "bday-year" }),
    selectField({ id: "gender", label: "성별 (선택)", options: GENDERS, placeholder: "선택 안 함" }),
    h("fieldset", { class: "stack", style: "border:0;padding:0;margin:0" },
      h("legend", { class: "small muted" }, "필수 동의"),
      REQUIRED_CONSENTS.map((c) => h("label", { class: "row agree", for: `c_${c}`, style: "gap:10px;align-items:flex-start;flex-wrap:nowrap" },
        h("input", { id: `c_${c}`, name: `c_${c}`, type: "checkbox", required: true, style: "width:20px;height:20px;flex:none;margin-top:3px;accent-color:var(--brand)" }),
        h("span", null, `${CONSENT_LABELS[c]} (필수)`)))),
    msg, btn);
  wire(form, btn, msg, async (fd) => {
    if (REQUIRED_CONSENTS.some((c) => !fd.get(`c_${c}`))) throw new Error("필수 동의 항목에 모두 동의해 주세요.");
    const email = String(fd.get("email")).trim();
    const password = String(fd.get("password"));
    const birth = String(fd.get("birth_year") || "").trim();
    await signup({
      email, password, name: String(fd.get("name")).trim(),
      birthYear: birth ? Number(birth) : undefined, gender: String(fd.get("gender") || "") || undefined,
      consents: REQUIRED_CONSENTS.map((c) => ({ consent_type: c, agreed: true })),
    });
    await login(email, password);
    location.hash = "#/";
  });
  return formShell("회원가입", "가입 정보는 서비스 제공 목적으로만 사용해요.", form,
    h("p", { class: "muted" }, "이미 계정이 있나요? ", h("a", { href: "#/login" }, "로그인")));
}
