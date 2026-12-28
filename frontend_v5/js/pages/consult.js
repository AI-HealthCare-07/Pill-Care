import { ApiError, NotReadyError, exportQuestions, generateQuestions, getProfile, getQuestions } from "../api.js";
import { state } from "../state.js";
import { DISCLAIMER, errorNotice, field, fmtDate, h, icon, prepNotice } from "../ui.js";

// 진료 질문지 > 자동 질문 만들기: 생활정보 + 확인한 약 → 카드뉴스 → PNG/PDF 저장 (저장·공유는 사용자가 직접)
const LAST_KEY = "pc-last-consult";
const rememberQuestions = (id, guideId) => { try { localStorage.setItem(LAST_KEY, JSON.stringify({ id, guideId: String(guideId) })); } catch { /* 무시 */ } };
const lastQuestionsId = (guideId) => {
  try { const v = JSON.parse(localStorage.getItem(LAST_KEY)); return v && v.guideId === String(guideId) ? v.id : null; } catch { return null; }
};

export default async function consult({ args }) {
  const guideId = args[0] || (state.guide && state.guide.guide_id);
  const head = h("header", { class: "page-head" }, h("div", null, h("h1", null, "자동 질문 만들기"),
    h("p", { class: "sub" }, "복용 중인 약과 생활정보로 진료 때 물어볼 질문을 만들어 드려요.")));
  if (!guideId) {
    return h("div", { class: "stack" }, head, h("div", { class: "card empty" }, icon("doc"),
      h("h2", null, "먼저 처방전을 제출해 주세요"), h("p", { class: "muted" }, "질문지는 확인한 약 정보를 바탕으로 만들어요."), h("a", { class: "btn", href: "#/" }, "처방전 올리러 가기")));
  }

  // 질문지는 생활정보(직업·운전 습관 등)가 필요합니다
  let profile = null, profileNote = null;
  try { profile = await getProfile(); }
  catch (e) {
    if (e instanceof NotReadyError) profileNote = prepNotice(e);
    else if (e instanceof ApiError && e.status === 404) profileNote = null;
    else profileNote = errorNotice(e.message);
  }
  // 이미 알고 있는 정보로 입력칸을 미리 채웁니다. (고치거나 지워도 됩니다)
  //  - 건강기능식품 등 다른 약: 내 정보의 함께 먹는 약 (복용 중으로 확인한 약은 서버가 이미 알고 있어 넣지 않음)
  //  - 걱정되는 점: 내 정보의 불편한 증상
  const preOthers = (profile && profile.supplements) || [];
  const preConcern = ((profile && profile.discomfort_symptoms) || []).join(", ").slice(0, 300);
  const result = h("div", { class: "stack", "aria-live": "polite" });
  const btn = h("button", { class: "btn lg block", type: "submit" }, "질문지 만들기");
  // 처방받은 약은 가이드(guide_id)로 서버가 알고 있으므로, 여기에는 "그 밖에" 먹는 약만 채웁니다(생활정보의 복용 약·건강기능식품).
  const form = h("form", { class: "stack" },
    field({ id: "existing", label: "함께 복용 중인 다른 약·건강기능식품 (선택)", value: preOthers.join(", ").slice(0, 300), maxlength: "300", hint: "내 정보에서 자동으로 채웠어요. 쉼표(,)로 구분해 고치거나 더할 수 있어요." }),
    field({ id: "concern", label: "걱정되는 점 (선택)", tag: "textarea", placeholder: "예: 약을 먹고 나서 졸음이 와요", maxlength: "300" }),
    btn);

  form.querySelector("#concern").value = preConcern; // textarea는 속성(value)이 아니라 값을 직접 넣어야 합니다

  function showResult(q) {
    result.replaceChildren(
      h("div", { class: "row" }, h("h2", null, "만들어진 질문지"), q.created_at ? h("span", { class: "muted small" }, `${fmtDate(q.created_at)}에 만듦`) : null, q.safety_verified ? h("span", { class: "chip" }, "안전성 검증 완료") : h("span", { class: "chip check" }, icon("alert"), "안전성 검증 미완료")),
      h("div", { class: "slides", role: "list", "aria-label": "카드뉴스" }, (q.card_news_slides || []).map((s) =>
        h("section", { class: "slide card", role: "listitem" }, h("div", { class: "small muted" }, `${s.slide_no} / ${(q.card_news_slides || []).length}`), h("h3", null, s.title), h("p", null, s.body)))),
      h("section", { class: "card stack" }, h("h3", null, "전체 질문"), h("p", { style: "white-space:pre-line" }, q.full_question_text)),
      h("div", { class: "row" },
        h("button", { class: "btn secondary", type: "button", onclick: async (e) => {
          const b = e.currentTarget; b.disabled = true;
          try { const { blob } = await exportQuestions(q.question_id); window.open(URL.createObjectURL(blob), "_blank", "noopener"); }
          catch (err) { result.append(err instanceof NotReadyError ? prepNotice(err) : errorNotice(err.message || "저장하지 못했어요.")); }
          finally { b.disabled = false; }
        } }, icon("upload"), "인쇄·PDF로 저장")),
      h("p", { class: "muted small" }, "열린 창에서 인쇄 → PDF로 저장을 선택하세요."),
      q.privacy_notice ? h("p", { class: "disclaimer" }, q.privacy_notice) : null);
  }

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    btn.disabled = true;
    result.replaceChildren(h("p", { class: "muted", role: "status" }, "질문지를 만드는 중이에요…"));
    const existing = String(new FormData(form).get("existing") || "").split(",").map((t) => t.trim()).filter(Boolean);
    try {
      const q = await generateQuestions({
        other_medications_text: existing.length ? existing.join(", ") : undefined,
        discomfort_text: String(new FormData(form).get("concern") || "").trim() || undefined,
      });
      showResult(q);
      rememberQuestions(q.question_id, guideId);
    } catch (err) {
      result.replaceChildren(err instanceof NotReadyError ? prepNotice(err) : errorNotice(err instanceof ApiError ? err.message : "만들지 못했어요."));
    } finally { btn.disabled = false; }
  });

  // 마지막으로 만든 질문을 다시 보여 줍니다. 지워졌거나 다른 사용자의 것이면(404) 조용히 넘어갑니다.
  const last = lastQuestionsId(guideId);
  if (last) getQuestions(last).then((q) => { if (!result.childElementCount) showResult(q); }).catch(() => {});

  return h("div", { class: "stack" }, h("a", { class: "small", href: "#/questions" }, "← 진료 질문지"), head,
    profileNote,
    h("section", { class: "card" }, form),
    result,
    h("p", { class: "disclaimer" }, "이 질문지는 약을 바꾸거나 복용 시간을 정해 주지 않아요. 의료진에게 확인할 질문만 정리해 드려요. " + DISCLAIMER));
}
