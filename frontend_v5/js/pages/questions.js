import { ApiError, NotReadyError, auth, createQuestionCard, deleteAllQuestionCards, deleteQuestionCard, getProfile, listMyMedications, listQuestionCards, putProfile, updateQuestionCard } from "../api.js";
import { CARD_KINDS, addCandidate, addToCard, autoAddInfo, autoAddMed, cardChanged, cardCount, clearCandidates, dismissInfo, dropCandidate, removeMed, state } from "../state.js";
import { DISCLAIMER, append, errorNotice, h, icon, prepNotice, toast } from "../ui.js";
import { ALCOHOL_FREQ, DRIVING_FREQ, STALE_DAYS, daysSince, fmtDate, keepLifeChecked, lifeCheckedAt } from "./me.js";
// 비어 있는 자리(null·false)를 "null" 글자로 찍지 않도록, 지우고 append로 다시 채웁니다
const fill = (el, ...kids) => { el.replaceChildren(); return append(el, kids); };

const FROM_LABEL = { chat: "AI 상담", guide: "처방", me: "내 정보", search: "검색", record: "복약 기록" };
const KIND_ICON = { meds: "pill", allergies: "alert", symptoms: "info" };
const KINDS = Object.keys(CARD_KINDS); // meds, allergies, symptoms
// 화면 ↔ API 필드 대응 (자세한 형식은 API_QUESTION_CARDS.md)
const API_FIELD = { meds: "medications", allergies: "allergies", symptoms: "symptoms" };
const FOOTER = "필케어에서 만든 질문지입니다. 진단이 아니며, 정확한 판단은 의사·약사와 상담해 주세요.";
const fmtWhen = (t) => (t ? new Date(t).toLocaleString("ko-KR", { month: "long", day: "numeric", hour: "2-digit", minute: "2-digit" }) : "");
// 입력한 정보로 만드는 추천 질문(규칙 기반, 최대 3개). 증상·알러지·약이 있는 만큼만 만들고, 공통 질문으로 채우지 않습니다.
// 내 정보(생활정보)를 질문지에 넣을 줄 글로 바꿉니다. 입력한 것만 담고, 없으면 빈 목록입니다.
const labelOf = (list, v) => (list.find(([k]) => k === v) || [])[1];
function lifeLines(p) {
  if (!p) return [];
  const out = [];
  if (p.occupation) out.push(`직업·운전 형태: ${p.occupation}`);
  const drive = [labelOf(DRIVING_FREQ, p.driving_frequency), p.driving_hours_per_day ? `하루 평균 ${p.driving_hours_per_day}시간` : null].filter(Boolean);
  if (drive.length) out.push(`운전: ${drive.join(", ")}`);
  const alc = labelOf(ALCOHOL_FREQ, p.alcohol_frequency);
  if (alc) out.push(`음주: ${alc}`);
  return out;
}
function recommend(card, p) {
  const meds = card.meds.map((x) => x.text), first = (l) => l[0] && l[0].text;
  const list = [];
  if (card.symptoms.length) list.push(meds.length ? `"${first(card.symptoms)}" 증상이 지금 먹는 약 때문일 수 있나요?` : `"${first(card.symptoms)}" 증상의 원인이 무엇일까요?`);
  if (card.allergies.length) list.push(`${first(card.allergies)} 알러지가 있는데, 먹는 약에 같은 성분이나 계열이 있나요?`);
  if (meds.length > 1) list.push("지금 먹는 약들을 함께 먹어도 괜찮은가요?");
  else if (meds.length === 1) list.push(`${meds[0]}을(를) 먹는 동안 피해야 할 음식이나 약이 있나요?`);
  // 내 정보에 있는 운전·음주 습관은 약과 함께 물어볼 만한 내용으로 바꿉니다.
  if (meds.length && p && p.driving_frequency && p.driving_frequency !== "RARELY") list.push("운전을 하는 편인데, 먹는 약이 졸음이나 어지러움을 일으켜 운전에 영향을 줄 수 있나요?");
  if (meds.length && p && p.alcohol_frequency && p.alcohol_frequency !== "NONE") list.push("술을 마시는 편인데, 먹는 약과 함께 마셔도 되나요?");
  return [...new Set(list)].slice(0, 3);
}
const today = () => { const d = new Date(); return [d.getFullYear(), d.getMonth() + 1, d.getDate()].map((n) => String(n).padStart(2, "0")).join("."); };

// 질문지에서 새로 적은 알러지·증상을 내 정보(생활정보)에도 더합니다. 내 정보에서 지우지는 않습니다.
// 서버 제한(알러지 20개, 증상 10개)을 넘으면 기존 내용을 먼저 두고 나머지는 담지 않습니다. 더한 개수를 돌려줍니다.
const PROFILE_LIMIT = { allergies: 20, discomfort_symptoms: 10 };
async function addToProfile(profile, allergies, symptoms) {
  const p = profile || {};
  const merge = (key, extra) => {
    const base = p[key] || [];
    const added = extra.filter((t) => t.length <= (key === "allergies" ? 60 : 100) && !base.includes(t));
    return { list: [...base, ...added].slice(0, PROFILE_LIMIT[key]), n: Math.max(0, Math.min(added.length, PROFILE_LIMIT[key] - base.length)) };
  };
  const a = merge("allergies", allergies), s = merge("discomfort_symptoms", symptoms);
  if (!a.n && !s.n) return { profile, added: 0 };
  const saved = await putProfile({
    occupation: p.occupation ?? null, work_start_time: p.work_start_time ?? null, work_end_time: p.work_end_time ?? null,
    driving_hours_per_day: p.driving_hours_per_day ?? null, driving_frequency: p.driving_frequency ?? null, alcohol_frequency: p.alcohol_frequency ?? null,
    supplements: p.supplements || [], allergies: a.list, discomfort_symptoms: s.list,
    consent_to_use: true, // 생활정보 활용 동의는 가입·비회원 시작 때 이미 받았습니다 (내 정보 화면과 같음)
  });
  // 질문지가 더한 것뿐이라 '마지막 확인' 날짜(함께 먹는 약 등을 직접 본 날)는 그대로 둡니다
  keepLifeChecked(profile, saved);
  return { profile: saved || profile, added: a.n + s.n };
}

export default async function questions() {
  const card = state.card;
  // 내 정보는 열 때마다 새로 읽어서, 고친 내용이 바로 반영되게 합니다 (없거나 서버가 준비되지 않아도 질문지는 만들 수 있습니다).
  let profile = null;
  try { profile = await getProfile(); } catch { /* 무시 */ }
  let life = lifeLines(profile);
  // 저장한 질문지를 보고 있으면 그때 저장한 생활 습관을, 아니면 지금 내 정보를 보여 줍니다.
  const shownLife = () => (card.savedId && card.savedLife && card.savedLife.length ? card.savedLife : life);

  // 저장한 질문지를 보는 중에는 담긴 내용을 바꾸지 않습니다. (섞인 채 '고친 내용 저장'을 누르면 옛 질문지를 덮어씁니다)
  if (!card.savedId) {
    // 처방 결과의 약은 열 때마다 "복용 중인 약"에 자동으로 담습니다. (이미 있거나 사용자가 뺀 약은 건너뜀)
    ((state.guide && state.guide.medication_guides) || []).forEach((m) => autoAddMed(m.item_name, "guide", state.guide.guide_id));

    // 열 때마다 내 정보·복약 기록을 질문지에 자동으로 담습니다. (이미 있거나 사용자가 뺀 항목은 건너뜀)
    //  - 내 정보: 알러지·불편한 증상·함께 먹는 약
    //  - 복약 기록: 처방 확인을 마친 복용 중인 약
    card.prefilled = true;
    const p = profile || {};
    (p.allergies || []).forEach((t) => autoAddInfo("allergies", t, "me"));
    (p.discomfort_symptoms || []).forEach((t) => autoAddInfo("symptoms", t, "me"));
    (p.supplements || []).forEach((t) => autoAddMed(t, "me"));
    // 방금 본 처방 결과가 있으면 그 처방의 약만 담습니다. (복약 기록 전체를 매번 합치면 지난 처방 약이 계속 쌓여서, 처방 결과가 없을 때만 기록을 씁니다)
    try {
      if (!(state.guide && state.guide.guide_id)) {
        ((await listMyMedications()) || []).filter((m) => m.is_active !== false)
          .forEach((m) => autoAddMed((m.drug && m.drug.item_name) || m.raw_name, "record"));
      }
    } catch { /* 복약 기록을 못 불러와도 직접 입력할 수 있습니다 */ }
  }

  const preview = h("div", { class: "qpreview" });
  const editor = h("div", { class: "stack qedit" });

  /* ---------- 질문지 만들기 ---------- */
  function listEditor(kind, placeholder, note) {
    const chips = h("div", { class: "qchips" });
    const cands = kind === "meds" ? h("div", { class: "qcands" }) : null;
    const input = h("input", { class: "input", id: `add-${kind}`, placeholder, maxlength: 60, autocomplete: "off" });
    const paint = () => {
      fill(chips, ...card[kind].map((it, i) =>
        h("span", { class: "qchip" + (kind === "allergies" ? " warn" : "") },
          it.from !== "user" ? h("em", null, FROM_LABEL[it.from]) : null, it.text,
          h("button", { type: "button", "aria-label": kind === "meds" ? `${it.text} 질문지에서 빼기` : `${it.text} 지우기`, title: kind === "meds" ? "질문지에서 빼기" : "지우기",
            onclick: () => { if (kind === "meds") removeMed(i); else { if (it.from === "me") dismissInfo(kind, it.text); card[kind].splice(i, 1); cardChanged(); } paint(); renderPreview(); } }, icon("x")))));
      if (cands) {
        fill(cands, ...(card.candidates.length ? [
          h("div", { class: "qcands-top" },
            h("div", { class: "qcands-h" }, "후보 약 (누르면 추가, ✕를 누르면 후보에서 빠져요)"),
            card.candidates.length > 1 ? h("button", { class: "qcands-clear", type: "button", onclick: () => {
              if (!confirm(`후보 약 ${card.candidates.length}개를 모두 뺄까요? 복용 중인 약은 그대로예요.`)) return;
              clearCandidates(); paint();
            } }, "모두 빼기") : null),
          h("div", { class: "qchips" }, card.candidates.map((c, i) =>
            h("span", { class: "qcand" },
              h("button", { class: "qcand-add", type: "button", "aria-label": `${c.text} 질문지에 추가`, onclick: () => {
                card.candidates.splice(i, 1); addToCard("meds", c.text, c.from); paint(); renderPreview();
              } }, h("span", { class: "plus", "aria-hidden": "true" }, "+"), h("span", null, c.text), h("em", null, FROM_LABEL[c.from])),
              h("button", { class: "qcand-x", type: "button", "aria-label": `${c.text} 후보에서 빼기`, title: "후보에서 빼기",
                onclick: () => { dropCandidate(c.text); paint(); } }, icon("x"))))),
        ] : [h("p", { class: "muted small" }, "내 정보·검색·AI 상담에서 알게 된 약이 여기에 후보로 올라와요.")]));
      }
    };
    const add = () => {
      if (addToCard(kind, input.value, "user")) { input.value = ""; paint(); renderPreview(); }
      else if (input.value.trim()) toast("이미 있는 항목이에요.");
    };
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); add(); } });
    paint();
    return h("section", { class: `qsec ${kind}` },
      h("label", { class: "qsec-h", for: `add-${kind}` }, icon(KIND_ICON[kind]), CARD_KINDS[kind]),
      note ? h("p", { class: "muted small" }, note) : null,
      kind === "meds" ? h("p", { class: "muted small" }, "처방 결과와 AI 상담에서 나온 약은 자동으로 담겨요. 빼고 싶은 약은 ✕를 눌러 주세요. 뺀 약은 아래 후보로 내려가요. ", h("a", { href: "#/mymeds" }, "내 약 보기")) : null,
      chips, cands,
      h("div", { class: "qadd" }, input, h("button", { class: "btn secondary", type: "button", onclick: add }, "추가")));
  }

  // 복용 중인 약 위 한 줄: 내 정보의 함께 먹는 약·건강기능식품을 언제 확인했는지, 오래됐으면 바뀌었는지 묻기
  function suppNote() {
    const sup = (profile && profile.supplements) || [];
    const checkedAt = lifeCheckedAt(profile);
    const days = daysSince(checkedAt);
    const fix = h("a", { href: "#/me" }, "내 정보에서 고치기");
    if (!sup.length) return h("span", null, "함께 먹는 건강기능식품이 있으면 내 정보에 적어 두세요. 질문지에 자동으로 담겨요. ", fix);
    const stale = days !== null && days >= STALE_DAYS;
    return h("span", { class: stale ? "q-supp-stale" : null },
      `내 정보의 함께 먹는 약·건강기능식품 ${sup.length}개가 담겨 있어요` + (days !== null ? ` (마지막 확인 ${fmtDate(checkedAt)})` : "") + ". ",
      stale ? h("b", null, `확인한 지 ${days}일 지났어요. 요즘도 그대로 드시나요? `) : "바뀌었으면 ",
      fix);
  }

  function refresh() {
    fill(editor, 
      listEditor("meds", "약 이름을 직접 입력", suppNote()),
      listEditor("allergies", "예: 페니실린, 갑각류", "내 정보에 적은 알러지는 자동으로 담겨요. 더 있으면 직접 적어 주세요."),
      listEditor("symptoms", "예: 낮에 졸려요"));
    renderPreview();
  }

  /* ---------- 질문지 보기 ---------- */
  function renderPreview() {
    const chipsOf = (list, cls) => list.length
      ? h("div", { class: "cchips" }, list.map((x) => h("span", { class: "cchip " + (cls || "") }, x.text)))
      : h("p", { class: "cnone" }, "없음");
    const recs = recommend(card, profile);
    const name = auth.displayName || (auth.loggedIn ? "" : "내 질문지");
    fill(preview, h("div", { class: "qtrack", role: "list", "aria-label": "진료 질문지" },
      h("section", { class: "qcard cover", role: "listitem" },
        h("div", { class: "who" }, h("div", { class: "avatar" }, (name || "?")[0]),
          h("div", null, h("b", null, name || "사용자"), h("span", null, today()))),
        h("div", { class: "blk" }, h("div", { class: "lb" }, icon("pill"), "복용 중인 약"), chipsOf(card.meds)),
        h("div", { class: "blk" }, h("div", { class: "lb" }, icon("alert"), "알러지"), chipsOf(card.allergies, "warn")),
        h("div", { class: "blk" }, h("div", { class: "lb" }, icon("info"), "증상"),
          card.symptoms.length ? h("p", null, card.symptoms.map((x) => x.text).join(", ")) : h("p", { class: "cnone" }, "없음")),
        (() => {
          const lines = shownLife();
          const label = lines === life ? "생활 습관 (내 정보)" : "생활 습관 (저장 당시)";
          return lines.length ? h("div", { class: "blk" }, h("div", { class: "lb" }, icon("user"), label), h("p", null, lines.map((t, i) => [i ? h("br") : null, t]))) : null;
        })(),
        h("div", { class: "foot" }, FOOTER)),
      recs.length ? h("section", { class: "qcard", role: "listitem" },
        h("span", { class: "tag" }, "추천 질문"),
        h("h2", { class: "qh" }, "진료받을 때 이렇게 물어보세요"),
        h("ol", { class: "qlist" }, recs.map((q, i) => h("li", null, h("span", { class: "n" }, i + 1), q)))) : null));
  }

  refresh();

  // 화면: 질문지 보기 / 질문지 만들기 / 지난 질문지 (한 번에 하나만 보여 줍니다)
  const hist = { status: "loading", items: [], error: null, justSaved: null }; // 지난 질문지(서버 목록). status: loading | ready | error
  let view = cardCount() > 0 ? "cards" : "edit";
  const grid = h("div", { class: "qgrid", "data-view": view });
  const viewSeg = h("div", { class: "seg qviews", role: "group", "aria-label": "화면 전환" });
  const go = (to) => { view = to; paintView(); window.scrollTo(0, 0); };
  const paintView = () => {
    grid.dataset.view = view;
    const n = hist.status === "ready" && hist.items.length ? ` ${hist.items.length}` : "";
    fill(viewSeg, ...[["cards", "질문지 보기"], ["edit", "질문지 만들기"], ["hist", `지난 질문지${n}`]].map(([k, l]) =>
      h("button", { type: "button", "aria-pressed": String(view === k), onclick: () => go(k) }, l)));
    paintSavedNote();
    paintActions();
  };
  const failNotice = (e) => (e instanceof NotReadyError ? prepNotice(e) : errorNotice(e instanceof ApiError ? e.message : "처리하지 못했어요."));
  const errText = (err, fallback) => (err instanceof NotReadyError ? `준비중입니다. (${err.reason})` : (err.message || fallback));

  // 지금 보고 있는 질문지가 저장한 것인지 알려 줍니다. (보기·만들기 화면 위)
  const savedNotes = [h("p", { class: "qsaved", role: "status" }), h("p", { class: "qsaved", role: "status" })];
  function paintSavedNote() {
    savedNotes.forEach((el) => {
      el.hidden = !card.savedId;
      el.textContent = card.savedId ? `저장한 질문지(${fmtWhen(card.savedAt) || "지난 질문지"})를 보고 있어요. 고친 뒤 저장하면 이 질문지에 덮어써요.` : "";
    });
  }

  // 저장한 질문지를 화면에 불러옵니다. to = cards(보기) | edit(수정)
  function openSaved(it, to) {
    card.savedId = it.card_id;
    card.savedAt = it.updated_at || it.created_at || null;
    card.savedLife = Array.isArray(it.lifestyle) ? it.lifestyle : null;
    KINDS.forEach((k) => { card[k] = (it[API_FIELD[k]] || []).map((text) => ({ text, from: "user" })); });
    cardChanged(); refresh(); go(to);
  }
  function startNew() {
    card.savedId = null; card.savedAt = null; card.savedLife = null; KINDS.forEach((k) => { card[k] = []; });
    cardChanged(); refresh(); go("edit");
  }

  /* ---------- 지난 질문지 (서버 DB) ---------- */
  const histBox = h("div", { class: "stack" });
  function paintHist() {
    if (hist.status === "loading") { fill(histBox, h("p", { class: "muted", role: "status", style: "font-size:1rem" }, "지난 질문지를 불러오는 중이에요…")); return; }
    if (hist.status === "error") {
      fill(histBox, failNotice(hist.error), h("button", { class: "btn secondary", type: "button", onclick: reloadHist }, "다시 불러오기"));
      return;
    }
    const items = hist.items.map((it) => {
      const n = (k) => (it[API_FIELD[k]] || []).length;
      const peek = [(it.medications || []).slice(0, 3).join(", "), (it.symptoms || [])[0]].filter(Boolean).join(" · ");
      const badge = it.card_id === hist.justSaved ? "방금 저장" : (it.card_id === card.savedId ? "보고 있는 질문지" : null);
      return h("li", { class: "qhist" + (badge ? " is-current" : "") },
        h("div", { class: "qhist-top" }, h("b", null, fmtWhen(it.updated_at || it.created_at) || "저장한 질문지"), badge ? h("span", { class: "tag" }, badge) : null),
        h("p", { class: "qhist-sum" }, `약 ${n("meds")} · 알러지 ${n("allergies")} · 증상 ${n("symptoms")}`),
        peek ? h("p", { class: "qhist-peek" }, peek) : null,
        h("div", { class: "row", style: "gap:8px;flex-wrap:wrap" },
          h("button", { class: "btn", type: "button", onclick: () => openSaved(it, "cards") }, "보기"),
          h("button", { class: "btn secondary", type: "button", onclick: () => openSaved(it, "edit") }, "수정"),
          h("button", { class: "btn ghost", type: "button", onclick: async (e) => {
            if (!confirm("이 질문지를 삭제할까요? 되돌릴 수 없어요.")) return;
            const btn = e.currentTarget;
            btn.disabled = true;
            try { await deleteQuestionCard(it.card_id); if (card.savedId === it.card_id) { card.savedId = null; card.savedAt = null; card.savedLife = null; } await reloadHist(); }
            catch (err) { btn.disabled = false; toast(errText(err, "삭제하지 못했어요.")); }
          } }, "삭제")));
    });
    histBox.replaceChildren();
    append(histBox, [
      h("div", { class: "row", style: "justify-content:space-between" },
        h("h2", { class: "qpane-h2" }, "지난 질문지"),
        h("button", { class: "btn secondary", type: "button", onclick: startNew }, "새로 작성")),
      items.length ? h("ul", { class: "qhists" }, items) : h("p", { class: "muted", style: "font-size:1rem" }, "저장한 질문지가 없어요. 질문지 보기에서 \"저장하기\"를 누르면 여기에 남아요."),
      items.length ? h("button", { class: "btn ghost", type: "button", onclick: async () => {
        if (!confirm("저장한 질문지를 모두 삭제할까요? 되돌릴 수 없어요.")) return;
        try { await deleteAllQuestionCards(); card.savedId = null; card.savedAt = null; card.savedLife = null; await reloadHist(); }
        catch (err) { toast(errText(err, "삭제하지 못했어요.")); }
      } }, "저장한 질문지 모두 삭제") : null]);
  }
  async function reloadHist() {
    hist.status = "loading"; paintHist(); paintView();
    try { const r = await listQuestionCards(); hist.items = (r && r.items) || []; hist.status = "ready"; state.savedSheets = hist.items.length; cardChanged(); }
    catch (e) { hist.error = e; hist.status = "error"; }
    paintHist(); paintView();
  }

  // asNew = true면 불러온 질문지는 그대로 두고 새 질문지로 저장합니다.
  let saving = false;
  async function saveCurrent(e, asNew = false) {
    if (saving) return;
    if (!cardCount()) { toast("저장할 내용이 없어요. 질문지 만들기에서 약·알러지·증상을 넣어 주세요."); return; }
    const body = {};
    KINDS.forEach((k) => { body[API_FIELD[k]] = card[k].map((x) => x.text); });
    body.lifestyle = life; // 저장할 때의 내 정보(직업·운전·음주)를 함께 남깁니다
    saving = true;
    const btn = e && e.currentTarget; if (btn) btn.disabled = true;
    try {
      let updating = !!card.savedId && !asNew;
      let saved = null, fellBack = false;
      if (updating) {
        try { saved = await updateQuestionCard(card.savedId, body); }
        catch (err) {
          // 이미 지웠거나 다른 계정에서 저장한 질문지면(404) 새 질문지로 저장합니다.
          if (!(err instanceof ApiError && err.status === 404)) throw err;
          updating = false; fellBack = true;
        }
      }
      if (!updating) saved = await createQuestionCard(body);
      card.savedId = (saved && saved.card_id) || null;
      card.savedAt = (saved && (saved.updated_at || saved.created_at)) || new Date().toISOString();
      card.savedLife = (saved && saved.lifestyle) || body.lifestyle;
      hist.justSaved = card.savedId;
      // 질문지에서 새로 적은 알러지·증상은 내 정보에도 담습니다. (실패해도 질문지 저장은 이미 끝났어요)
      let profileNote = "";
      try {
        const r = await addToProfile(profile, body.allergies, body.symptoms);
        if (r.added) { profile = r.profile; life = lifeLines(profile); profileNote = " 새로 적은 알러지·증상은 내 정보에도 담았어요."; }
      } catch { profileNote = " (내 정보에는 담지 못했어요. 내 정보 화면에서 직접 적어 주세요.)"; }
      toast((updating ? "저장한 질문지를 고쳐 저장했어요." : (fellBack ? "원래 질문지를 찾지 못해 새 질문지로 저장했어요." : "질문지를 저장했어요. 지난 질문지에 추가됐어요.")) + profileNote);
      renderPreview();
      go("hist"); // 저장한 결과를 바로 보여 주고, 목록은 뒤에서 불러옵니다
      reloadHist();
    } catch (err) {
      toast(errText(err, "저장하지 못했어요."));
    } finally { saving = false; if (btn) btn.disabled = false; }
  }

  // 질문지 보기 아래 버튼. 저장한 질문지를 보고 있으면 "고친 내용 저장"과 "새 질문지로 저장"을 나눠 보여 줍니다.
  const actions = h("div", { class: "row qactions" });
  function paintActions() {
    const loaded = !!card.savedId;
    // replaceChildren은 null을 "null" 글자로 넣어 버려서, h()의 append로 빈 값을 건너뜁니다
    actions.replaceChildren();
    append(actions, [
      h("button", { class: "btn", type: "button", onclick: (e) => saveCurrent(e) }, icon("doc"), loaded ? "고친 내용 저장" : "저장하기"),
      loaded ? h("button", { class: "btn secondary", type: "button", onclick: (e) => saveCurrent(e, true) }, icon("doc"), "새 질문지로 저장") : null,
      h("button", { class: "btn secondary", type: "button", onclick: () => go("edit") }, "수정하기"),
      h("button", { class: "btn secondary", type: "button", onclick: () => window.print() }, icon("upload"), "인쇄·PDF로 저장"),
      h("a", { class: "btn secondary", href: state.guide ? `#/chat/${encodeURIComponent(state.guide.guide_id)}` : "#/chat" }, icon("chat"), "AI 상담에서 약 추가하기")]);
  }

  paintHist();
  paintView();
  reloadHist(); // 화면은 먼저 그리고, 지난 질문지는 뒤에서 불러옵니다

  grid.append(
    h("section", { class: "qpane qpane-edit" }, h("h2", { class: "qpane-h" }, "질문지 만들기"),
      savedNotes[0],
      h("p", { class: "qflow" }, "① 작성하면 \"질문지 보기\"에서 바로 확인할 수 있어요."),
      // 처방 결과가 있으면 질문 문장을 자동으로 만드는 화면으로 갈 수 있습니다.
      state.guide ? h("a", { class: "btn secondary block", href: `#/consult/${encodeURIComponent(state.guide.guide_id)}` }, icon("help"), "자동 질문 만들기") : null,
      editor,
      h("button", { class: "btn lg block qmake", type: "button", onclick: () => go("cards") }, icon("doc"), "질문지로 만들기")),
    h("div", { class: "qpane qpane-cards stack" },
      savedNotes[1],
      h("p", { class: "qflow" }, "② 마음에 들면 \"저장하기\"를 눌러 두세요. \"지난 질문지\"에서 다시 볼 수 있어요."), preview,
      actions),
    h("section", { class: "qpane qpane-hist" }, histBox));

  return h("div", { class: "stack" },
    h("header", { class: "page-head" }, h("div", null, h("h1", null, "진료 질문지"),
      h("p", { class: "sub" }, "병원·약국에서 보여 드릴 질문지예요. AI 상담에서 담은 내용도 여기에 모여요."))),
    viewSeg,
    grid,
    h("p", { class: "disclaimer" }, DISCLAIMER));
}
