import { getProfile } from "../api.js";
import { CARD_KINDS, addToCard, state } from "../state.js";
import { DISCLAIMER, h, icon, toast } from "../ui.js";

const ROLES = { doctor: "의사", pharmacist: "약사" };
const FROM_LABEL = { chat: "챗봇", guide: "처방", me: "내 정보" };
const PER_CARD = 3;

// 입력된 정보로 만든 추천 질문(규칙 기반). 사용자가 "추가"를 눌러야 카드에 들어갑니다.
function suggestions(card) {
  const r = ROLES[card.role];
  const out = [];
  const first = (l) => l[0] && l[0].text;
  if (card.symptoms.length) out.push(`${first(card.symptoms)} 증상이 먹는 약 때문일 수 있나요?`);
  if (card.meds.length > 1) out.push("지금 먹는 약들을 함께 먹어도 괜찮은가요?");
  if (card.meds.length) out.push(card.role === "pharmacist" ? "이 약을 먹을 때 피해야 할 음식이나 약이 있나요?" : "이 약은 얼마나 오래 먹어야 하나요?");
  if (card.allergies.length) out.push(`${first(card.allergies)} 알러지와 겹치는 성분이 있나요?`);
  out.push(card.role === "pharmacist" ? "복용 중 이상 반응이 생기면 어떻게 해야 하나요?" : "증상이 계속되면 언제 다시 와야 하나요?");
  return out.filter((q) => !card.questions.some((x) => x.text === q)).slice(0, 5).map((q) => ({ q, r }));
}

export default async function questions() {
  const card = state.card;

  // 처음 열 때 한 번만 처방 가이드의 약, 내 정보(함께 먹는 약·불편 증상)를 채웁니다. 이후에는 사용자가 지운 것을 되살리지 않습니다.
  if (!card.prefilled) {
    card.prefilled = true;
    ((state.guide && state.guide.medication_guides) || []).forEach((m) => addToCard("meds", m.item_name, "guide"));
    try {
      const p = await getProfile();
      (p.supplements || []).forEach((t) => addToCard("meds", t, "me"));
      (p.discomfort_symptoms || []).forEach((t) => addToCard("symptoms", t, "me"));
    } catch { /* 내 정보가 없거나 서버가 준비되지 않아도 직접 입력할 수 있습니다 */ }
  }

  const preview = h("div", { class: "qpreview" });
  const editor = h("div", { class: "stack qedit" });

  /* ---------- 편집 영역 ---------- */
  function listEditor(kind, placeholder) {
    const chips = h("div", { class: "qchips" });
    const input = h("input", { class: "input", id: `add-${kind}`, placeholder, maxlength: kind === "questions" ? 200 : 60, autocomplete: "off" });
    const paint = () => chips.replaceChildren(...card[kind].map((it, i) =>
      h("span", { class: "qchip" + (kind === "allergies" ? " warn" : "") },
        it.from !== "user" ? h("em", null, FROM_LABEL[it.from]) : null, it.text,
        h("button", { type: "button", "aria-label": `${it.text} 지우기`, onclick: () => { card[kind].splice(i, 1); paint(); renderPreview(); } }, icon("x")))));
    const add = () => {
      if (addToCard(kind, input.value, "user")) { input.value = ""; paint(); renderPreview(); }
      else if (input.value.trim()) toast("이미 있는 항목이에요.");
    };
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); add(); } });
    paint();
    return h("div", { class: "field" }, h("label", { for: `add-${kind}` }, CARD_KINDS[kind]), chips,
      h("div", { class: "row", style: "gap:8px;flex-wrap:nowrap" }, input, h("button", { class: "btn secondary", type: "button", onclick: add }, "추가")));
  }

  const nameInput = h("input", { class: "input", id: "qname", placeholder: "이름", maxlength: 20, value: card.name, autocomplete: "name",
    oninput: (e) => { card.name = e.target.value; renderPreview(); } });
  const roleSeg = h("div", { class: "seg", role: "group", "aria-label": "누구에게 보여줄까요?" });
  const paintRole = () => roleSeg.replaceChildren(...Object.entries(ROLES).map(([k, l]) =>
    h("button", { type: "button", "aria-pressed": String(card.role === k), onclick: () => { card.role = k; paintRole(); paintSuggest(); renderPreview(); } }, `${l}에게`)));
  paintRole();

  const sugBox = h("div", { class: "field" });
  function paintSuggest() {
    const list = suggestions(card);
    sugBox.replaceChildren(h("span", { class: "lbl" }, "추천 질문"),
      ...list.map(({ q }) => h("button", { class: "qsug", type: "button", onclick: () => { addToCard("questions", q, "user"); refresh(); } }, icon("chevron"), q)));
  }

  function refresh() { editor.replaceChildren(...build()); paintSuggest(); renderPreview(); }
  function build() {
    return [
      h("div", { class: "field" }, h("label", { for: "qname" }, "이름"), nameInput),
      listEditor("meds", "약 이름을 입력하고 추가"),
      listEditor("allergies", "예: 페니실린, 갑각류"),
      listEditor("symptoms", "예: 낮에 졸려요"),
      listEditor("questions", "직접 묻고 싶은 질문"),
      sugBox,
    ];
  }

  /* ---------- 카드뉴스 미리보기 ---------- */
  function renderPreview() {
    paintSuggest();
    const r = ROLES[card.role];
    const qs = card.questions.map((q) => q.text);
    const pages = [];
    for (let i = 0; i < qs.length; i += PER_CARD) pages.push(qs.slice(i, i + PER_CARD));
    const total = 1 + pages.length;
    const chipsOf = (list, cls) => list.length
      ? h("div", { class: "cchips" }, list.map((x) => h("span", { class: "cchip " + (cls || "") }, x.text)))
      : h("p", { class: "cnone" }, "없음");
    const cover = h("section", { class: "qcard cover", role: "listitem" },
      h("div", { class: "no" }, `1 / ${total} · 내 정보`),
      h("div", { class: "who" }, h("div", { class: "avatar" }, (card.name.trim() || "?")[0]),
        h("div", null, h("b", null, card.name.trim() || "이름 미입력"), h("span", null, `${r}에게 · ${new Date().toISOString().slice(0, 10).replaceAll("-", ".")}`))),
      h("div", { class: "blk" }, h("div", { class: "lb" }, icon("pill"), "복용 중인 약"), chipsOf(card.meds)),
      h("div", { class: "blk" }, h("div", { class: "lb" }, icon("alert"), "알러지"), chipsOf(card.allergies, "warn")),
      h("div", { class: "blk" }, h("div", { class: "lb" }, icon("info"), "증상"),
        card.symptoms.length ? h("p", null, card.symptoms.map((x) => x.text).join(", ")) : h("p", { class: "cnone" }, "없음")),
      h("div", { class: "foot" }, "필케어에서 만든 카드 · 진단이 아니에요"));
    const qcards = pages.map((p, i) => h("section", { class: "qcard", role: "listitem" },
      h("div", { class: "no" }, `${i + 2} / ${total} · 질문`),
      h("span", { class: "tag" }, `${r}에게 묻기`),
      h("ol", { class: "qlist" }, p.map((q, j) => h("li", null, h("span", { class: "n" }, i * PER_CARD + j + 1), q))),
      h("div", { class: "note" }, "이 질문은 약을 바꾸거나 복용 시간을 정해 주지 않아요.")));
    preview.replaceChildren(
      h("div", { class: "qtrack", role: "list", "aria-label": "질문지 카드뉴스" }, cover, ...qcards),
      qcards.length ? null : h("p", { class: "muted small" }, "질문을 추가하면 질문 카드가 만들어져요."));
  }

  refresh();

  return h("div", { class: "stack" },
    h("header", { class: "page-head" }, h("div", null, h("h1", null, "진료 질문지"),
      h("p", { class: "sub" }, "병원·약국에서 보여 드릴 카드예요. AI 상담에서 담은 내용도 여기에 모여요."))),
    roleSeg,
    h("div", { class: "qgrid" },
      h("section", { class: "card stack" }, h("h2", null, "내용 채우기"), editor),
      h("div", { class: "stack" }, preview,
        h("div", { class: "row qactions" },
          h("button", { class: "btn", type: "button", onclick: () => window.print() }, icon("upload"), "인쇄·PDF로 저장"),
          h("a", { class: "btn secondary", href: state.guide ? `#/chat/${encodeURIComponent(state.guide.guide_id)}` : "#/chat" }, icon("chat"), "AI 상담에서 더 담기")))),
    h("p", { class: "disclaimer" }, "입력한 내용은 이 기기의 화면에만 있고, 새로고침하면 사라져요. " + DISCLAIMER));
}
