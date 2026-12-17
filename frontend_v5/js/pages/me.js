import { ApiError, NotReadyError, auth, getProfile, putProfile } from "../api.js";
import { errorNotice, field, h, icon, prepNotice, selectField, toast } from "../ui.js";

export const DRIVING_FREQ = [["RARELY", "거의 안 해요"], ["SOMETIMES", "가끔"], ["WEEKLY_3_PLUS", "주 3회 이상"], ["DAILY", "매일"]];
export const ALCOHOL_FREQ = [["NONE", "마시지 않아요"], ["MONTHLY_1_2", "월 1~2회"], ["WEEKLY_1_2", "주 1~2회"], ["WEEKLY_3_PLUS", "주 3회 이상"]];

// 내 정보: 계정 상태 + 생활정보(직업·운전 습관 등) 등록·수정. 로그인 또는 비회원(로그인 없이 시작)으로 사용.
export default async function me() {
  const head = h("header", { class: "page-head" }, h("div", null, h("h1", null, "내 정보")));

  const account = h("section", { class: "card stack", "aria-labelledby": "acc-h" },
    h("h2", { id: "acc-h" }, "계정"),
    auth.loggedIn && !auth.guest ? h("div", { class: "welcome" }, h("p", { style: "font-weight:700;font-size:1.1rem;margin:0" }, `${auth.displayName || "회원"}님, 환영합니다.`), h("p", { class: "muted", style: "margin:4px 0 0" }, "오늘도 건강한 하루를 시작해 보세요."))
      : h("p", { class: "muted" }, auth.guest ? "로그인 없이 이용 중이에요. 로그인하면 기록을 계정에 보관할 수 있어요." : "로그인하지 않았어요."),
    h("div", { class: "row" },
      h("a", { class: "btn secondary", href: "#/mymeds" }, icon("pill"), "내 약 보기"),
      auth.loggedIn && !auth.guest ? null : h("a", { class: "btn", href: "#/login" }, "로그인"),
      auth.loggedIn && !auth.guest ? null : h("a", { class: "btn secondary", href: "#/signup" }, "회원가입"),
      auth.entered ? h("button", { class: "btn ghost", type: "button", onclick: async () => { await auth.logout(); location.hash = "#/"; location.reload(); } }, auth.loggedIn ? "로그아웃" : "처음 화면으로") : null));

  let profile = null, note = null;
  try { profile = await getProfile(); }
  catch (e) {
    if (e instanceof NotReadyError) note = prepNotice(e);
    else if (!(e instanceof ApiError && e.status === 404)) note = errorNotice(e.message);
  }
  const p = profile || {};

  const msg = h("div", { "aria-live": "polite" });
  const btn = h("button", { class: "btn lg block", type: "submit" }, "저장");
  const form = h("form", { class: "stack" },
    h("p", { class: "muted small" }, "상담 질문지를 만들 때만 사용해요. 입력은 모두 선택이고, 입력하지 않은 내용은 사용하지 않아요."),
    h("div", { class: "form-grid two" },
      field({ id: "occupation", label: "직업·운전 형태", value: p.occupation || "", placeholder: "예: 야간 택시 운전기사" }),
      selectField({ id: "driving_frequency", label: "운전 빈도", options: DRIVING_FREQ, value: p.driving_frequency, placeholder: "선택 안 함" }),
      field({ id: "daily_driving_hours", label: "평균 운전 시간", type: "number", min: "0", max: "24", step: "0.5", value: p.driving_hours_per_day ?? "", hint: "하루 평균, 시간 단위" }),
      selectField({ id: "alcohol_frequency", label: "음주 빈도", options: ALCOHOL_FREQ, value: p.alcohol_frequency, placeholder: "선택 안 함" })),
    h("div", { class: "form-grid" },
      field({ id: "allergies", label: "알러지 (선택)", value: (p.allergies || []).join(", "), placeholder: "예: 페니실린, 갑각류", hint: "쉼표(,)로 구분해 적어 주세요." }),
      field({ id: "supplements", label: "함께 먹는 약·건강기능식품 (선택)", value: (p.supplements || []).join(", "), placeholder: "예: 비타민D, 오메가3", hint: "쉼표(,)로 구분해 적어 주세요." }),
      field({ id: "discomfort", label: "불편한 증상 (선택)", value: (p.discomfort_symptoms || []).join(", "), placeholder: "예: 낮에 졸려요", hint: "쉼표(,)로 구분해 적어 주세요." })),
    h("p", { class: "muted small" }, "여기에 적은 알러지·약·증상은 진료 질문지와 의료진 상담 질문지에 자동으로 담겨요."),
    msg, btn);

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    msg.replaceChildren();
    const fd = new FormData(form);
    const s = (k) => String(fd.get(k) || "").trim();
    const hours = s("daily_driving_hours");
    const list = (k) => [...new Set(s(k).split(/[,，、\n]/).map((t) => t.trim()).filter(Boolean))];
    btn.disabled = true;
    try {
      await putProfile({
        occupation: s("occupation") || null, driving_hours_per_day: hours === "" ? null : Number(hours), driving_frequency: s("driving_frequency") || null, alcohol_frequency: s("alcohol_frequency") || null,
        allergies: list("allergies"), supplements: list("supplements"), discomfort_symptoms: list("discomfort"),
        consent_to_use: true, // 생활정보 활용 동의는 가입·비회원 시작 때 이미 받았습니다
      });
      toast("저장했어요");
    } catch (err) {
      msg.replaceChildren(err instanceof NotReadyError ? prepNotice(err) : errorNotice(err instanceof ApiError ? err.message : "저장하지 못했어요."));
    } finally { btn.disabled = false; }
  });

  return h("div", { class: "stack", style: "max-width:720px" }, head, account,
    h("section", { class: "card stack", "aria-labelledby": "life-h" }, h("h2", { id: "life-h" }, "생활정보"), note, form));
}
