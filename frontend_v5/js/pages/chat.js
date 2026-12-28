import { ApiError, NotReadyError, getDrivingQuestions, getGuide, getPresets, getSpeechSegments, searchChatDrugs, sendMessageFeedback, sendMessageStream, sendVoiceCommand } from "../api.js";
import { autoAddMed, state } from "../state.js";
import { DISCLAIMER, errorNotice, h, icon, prepNotice, srcLabel, toast } from "../ui.js";

const REASONS = [["HARD_TO_UNDERSTAND", "이해하기 어려워요"], ["WRONG_INFO", "내용이 달라요"], ["NOT_HELPFUL", "도움이 안 돼요"]];
const DEFAULT_NOTICE = "운전 중에는 사용하지 마세요. 안전한 곳에 정차한 뒤 이용해 주세요.";
// 운전주의 예시 약: 모두 식약처 주의사항 원문에 운전·기계조작 문장이 있는 일반의약품 (chatbot-ui DrivingExamples와 같은 5개)
const DRIVING_QUESTION = "이 약 먹고 운전해도 돼요?";
const DRIVING_EXAMPLES = [
  { item_seq: "196800036", name: "판콜에이내복액", use: "종합감기" },
  { item_seq: "201101292", name: "테라플루 나이트타임", use: "감기(야간용)" },
  { item_seq: "198501415", name: "키미테패취", use: "멀미" },
  { item_seq: "200903737", name: "쿨드림연질캡슐", use: "수면보조" },
  { item_seq: "200906877", name: "스트렙실 허니앤레몬", use: "인후통" },
];
// "아모디핀정5밀리그램(암로디핀캄실산염)" → "아모디핀정5밀리그램"
const shortName = (name = "") => String(name).replace(/\s*\(.*$/, "").trim() || String(name);
// 계기판 4단계 → 칩 색: 운전 삼가 빨강 / 졸음·집중 주의 노랑 / 주의 없음 녹색 / 분류 없음 회색
const TONES = { "DW-01": "danger", "DW-02": "warn", "DW-03": "warn", "DW-04": "ok" };
const tone = (c) => TONES[c] || "mute";

// AI 상담: 가이드(guide_id)를 근거로 버튼식 질문 + 직접 입력 + 음성 번호 선택("1번") + 답변 읽어주기.
// 음성 인식·읽기는 브라우저 기능(Web Speech API)을 쓰고, 지원하지 않는 브라우저에서는 버튼을 숨기거나 막습니다.
const Recognition = typeof window !== "undefined" && (window.SpeechRecognition || window.webkitSpeechRecognition);
const canSpeak = typeof window !== "undefined" && "speechSynthesis" in window;

// 음성 버튼 상태: idle(대기) / listening(듣는 중) / speaking(답변 읽는 중)
let voiceMode = "idle";
let speakToken = 0;
function setMode(m) { voiceMode = m; window.dispatchEvent(new Event("voice-mode")); }
function stopSpeaking() { speakToken++; window.speechSynthesis.cancel(); if (voiceMode === "speaking") setMode("idle"); }
async function speak(messageId, fallbackText) {
  window.speechSynthesis.cancel();
  const token = ++speakToken;
  setMode("speaking");
  let segments = [fallbackText];
  try { segments = (await getSpeechSegments(messageId)).segments || segments; } catch { /* 서버 실패 시 원문 그대로 읽기 */ }
  if (token !== speakToken) return; // 불러오는 사이 정지됐으면 읽지 않음
  segments.forEach((text, i) => {
    const u = new SpeechSynthesisUtterance(text);
    u.lang = "ko-KR";
    const done = () => { if (token === speakToken && i === segments.length - 1) setMode("idle"); };
    u.onend = done; u.onerror = done;
    window.speechSynthesis.speak(u);
  });
}
export default async function chat({ args }) {
  // 처방 결과(가이드)에서 열면 그 처방의 약으로 시작하고, 처방 없이 열어도 약을 골라 상담할 수 있습니다. (chatbot-ui 화면과 같은 흐름)
  const guideId = args[0] || (state.guide && state.guide.guide_id) || null;
  const head = h("header", { class: "page-head" }, h("div", null, h("h1", null, "AI 상담"),
    h("p", { class: "sub" }, "공식 의약품 정보를 바탕으로, 선택한 약 기준으로 답해 드려요.")));

  // 질문 버튼 목록과 가이드(약 목록)를 동시에 불러옵니다.
  const cached = guideId && state.guide && String(state.guide.guide_id) === String(guideId) ? state.guide : null;
  const [presetRes, guideRes] = await Promise.allSettled([getPresets(guideId), guideId ? (cached || getGuide(guideId)) : Promise.resolve(null)]);

  let presets = [], notice = DEFAULT_NOTICE, presetErr = null;
  if (presetRes.status === "fulfilled") { presets = presetRes.value.presets || []; notice = presetRes.value.driving_safety_notice || DEFAULT_NOTICE; }
  else presetErr = presetRes.reason;

  // 상담할 약: 처방이 있으면 처방의 약, 없으면 이 탭에서 전에 고른 약. 질문할 때마다 item_seqs로 보내 챗봇이 이 약 기준으로 답하게 합니다.
  const g = guideRes.status === "fulfilled" ? guideRes.value : null;
  const sameChat = String(state.chatGuideId ?? "") === String(guideId ?? "");
  let selected = sameChat && state.chatSelected ? state.chatSelected
    : ((g && g.medication_guides) || []).filter((m) => m.item_seq)
      .map((m) => ({ item_seq: String(m.item_seq), item_name: m.item_name, driving_class: m.driving_class || m.dw_code || null, driving_label: m.driving_label || null }));
  selected = selected.filter((d, i, a) => a.findIndex((x) => x.item_seq === d.item_seq) === i);
  const itemSeqsNow = () => selected.map((d) => d.item_seq);
  // 약을 모두 뺐으면 빈 목록을 보내 서버가 기억하던 약도 비웁니다. 보내지 않으면 서버가 전에 고른 약이나 처방의 약으로 답해 뺀 약이 다시 나타납니다.
  // 고른 적 없이 비어 있을 때(처방의 약 목록을 불러오지 못했을 때 등)는 보내지 않아 서버가 처방의 약으로 시작하게 합니다.
  let picked = sameChat && !!state.chatSelected;
  const itemSeqsToSend = () => (picked || selected.length ? itemSeqsNow() : undefined);
  // 상담 중 나온 약(처방받은 약, 답변 근거의 약)은 진료 질문지의 "복용 중인 약"에 자동으로 담습니다. (질문지에서 뺄 수 있어요)
  ((g && g.medication_guides) || []).forEach((m) => autoAddMed(m.item_name, "chat", g.guide_id));
  const guideNote = guideId && !g
    ? h("p", { class: "muted small", role: "status" }, "처방받은 약 목록을 불러오지 못했어요. 아래 '상담할 약'에서 약을 추가하거나, 질문할 때 약 이름을 함께 적어 주세요.") : null;

  /* ---- 상담할 약 (chatbot-ui DrugPicker와 같은 동작) ---- */
  const picker = h("section", { class: "ac-picker", "aria-label": "상담할 약" });
  let pickerOpen = false, searchTimer = null, searchSeq = 0;
  function setSelected(list) {
    selected = list;
    picked = true;
    state.chatSelected = selected;
    paintPicker();
    loadDrivingQs();
  }
  function paintPicker() {
    const row = h("div", { class: "ac-picker-row" }, h("span", { class: "ac-label" }, "상담할 약"),
      selected.length ? null : h("span", { class: "muted small" }, "약을 고르지 않으면 질문 속 약 이름으로 찾아요."),
      selected.map((d) => h("span", { class: `chip ac-dw ${tone(d.driving_class)}` },
        shortName(d.item_name), d.driving_label ? ` · ${d.driving_label}` : "",
        h("button", { type: "button", class: "ac-chip-x", "aria-label": `${shortName(d.item_name)} 빼기`, onclick: () => setSelected(selected.filter((x) => x.item_seq !== d.item_seq)) }, "×"))),
      pickerOpen ? null : h("button", { type: "button", class: "chip ac-add", onclick: () => { pickerOpen = true; paintPicker(); picker.querySelector("input")?.focus(); } }, "+ 약 추가"));
    if (!pickerOpen) { picker.replaceChildren(row); return; }
    const results = h("ul", { class: "ac-results", role: "listbox", "aria-label": "검색 결과" });
    const msg = h("p", { class: "ac-msg", role: "status" });
    const input = h("input", { type: "search", class: "input", placeholder: "약 이름을 입력하세요", "aria-label": "약 이름 검색", autocomplete: "off", maxlength: "50" });
    input.addEventListener("input", () => {
      clearTimeout(searchTimer);
      const term = input.value.trim();
      if (!term) { results.replaceChildren(); msg.textContent = ""; return; }
      const seq = ++searchSeq;
      searchTimer = setTimeout(async () => {
        try {
          const r = await searchChatDrugs(term);
          if (seq !== searchSeq) return; // 더 최근 검색이 있으면 버림
          const items = (r && r.items) || [];
          msg.textContent = items.length ? "" : "찾는 약이 없어요. 이름을 조금 다르게 입력해 보세요.";
          results.replaceChildren(...items.map((d) => h("li", null, h("button", { type: "button", role: "option", "aria-selected": "false", onclick: () => {
            if (!selected.some((x) => x.item_seq === d.item_seq)) selected = [...selected, d];
            pickerOpen = false; setSelected(selected);
          } }, h("span", null, shortName(d.item_name)), d.driving_label ? h("span", { class: `chip ac-dw ${tone(d.driving_class)}` }, d.driving_label) : null))));
        } catch { if (seq === searchSeq) msg.textContent = "검색하지 못했어요. 잠시 후 다시 시도해 주세요."; }
      }, 300);
    });
    picker.replaceChildren(row, h("div", { class: "ac-search" }, input,
      h("button", { type: "button", class: "btn secondary", onclick: () => { pickerOpen = false; paintPicker(); } }, "닫기"), msg, results));
  }
  paintPicker();

  /* ---- 운전 관련 질문 예시: 고른 약이 바뀔 때마다 서버에서 다시 받습니다 (감기약 질문은 항히스타민제가 든 약일 때만)
     누르는 버튼이 아니라 이렇게 물어보면 된다는 예시 글입니다. 질문은 아래 입력창에 직접 적어요. ---- */
  const drivingQs = h("section", { class: "ac-dq", "aria-label": "운전 관련 질문 예시", hidden: true });
  let dqSeq = 0;
  async function loadDrivingQs() {
    const seq = ++dqSeq;
    let qs = [];
    try { qs = (await getDrivingQuestions(itemSeqsNow().slice(0, 20))).questions || []; } catch { qs = []; } // 서버는 약 20개까지 봅니다
    if (seq !== dqSeq) return; // 더 최근 요청이 있으면 버림
    drivingQs.replaceChildren(h("p", { class: "ac-dq-title" }, "운전 관련 질문 예시"),
      h("ul", { class: "ac-dq-list" }, qs.map((q) => h("li", { class: "ac-dq-item", "data-question": q.question_id },
        h("span", { class: "ac-dq-icon", "aria-hidden": "true" }, icon("car")),
        h("span", null, q.question_text, q.reason ? h("small", { class: "ac-dq-why" }, q.reason) : null)))));
    drivingQs.hidden = qs.length === 0;
  }

  /* ---- 운전주의 예시 약: 누르면 그 약 하나로 새 상담을 시작해 운전 질문을 바로 보냅니다 ---- */
  const examples = h("section", { class: "ac-examples", "aria-label": "운전주의 예시 약" },
    h("p", { class: "ac-label" }, "운전주의 예시 약으로 바로 물어보기"),
    h("div", { class: "ac-examples-list" }, DRIVING_EXAMPLES.map((ex) => h("button", { type: "button", onclick: () => {
      setSelected([{ item_seq: ex.item_seq, item_name: ex.name, driving_class: null, driving_label: null }]);
      ask(null, DRIVING_QUESTION, "BUTTON", { fresh: true });
    } }, h("span", { class: "ac-ex-name" }, ex.name), h("span", { class: "ac-ex-use" }, ex.use)))));

  const log = h("div", { class: "chat", "aria-live": "polite", "aria-label": "대화" });
  // 첫 안내는 고정 문구라 AI가 쓴 글이 아니므로 "AI 설명" 이름표를 붙이지 않습니다.
  log.append(h("div", { class: "bubble" },
    "상담할 약을 고르고 궁금한 점을 물어보세요. 예: “자몽 주스 마셔도 돼요?” 진단이나 처방 변경, 운전 가능 여부 판단은 도와드릴 수 없어요."));

  /* ---- 답변 말풍선 (chatbot-ui AnswerCard와 같은 구성) ----
     ① 운전주의 분류 이름표 ② 요약·항목 ③ 약 후보 버튼 ④ 더보기(출처·근거 원문). 원문은 서버가 준 글자 그대로 보여 줍니다(임의 생성 금지). */
  function answerBubble(a) {
    (a.citations || []).forEach((c) => autoAddMed(c.item_name, "chat", state.chatGuideId));
    const fb = h("div", { class: "row small", style: "margin-top:8px" });
    const mk = (label, aria, fn) => h("button", { class: "btn ghost", type: "button", style: "min-height:36px;padding:0 12px", "aria-label": aria, onclick: fn }, label);
    const paintFb = (done) => {
      // null을 replaceChildren에 넘기면 "null" 글자로 찍히므로 빼고 넘깁니다.
      fb.replaceChildren(
        h("span", { class: "muted" }, done ? "평가해 주셔서 고마워요" : "도움이 됐나요?"),
        ...(done ? [] : [
          mk("도움이 됐어요", "도움이 됐어요", () => rate("UP")),
          mk("아쉬워요", "도움이 안 됐어요", () => askReason()),
        ]),
      );
    };
    async function rate(rating, reason) {
      const btns = [...fb.querySelectorAll("button")];
      btns.forEach((b) => { b.disabled = true; }); // 처리 중 중복 클릭 방지
      try { await sendMessageFeedback(a.message_id, { rating, reason }); paintFb(true); }
      catch (e) { btns.forEach((b) => { b.disabled = false; }); toast(e instanceof NotReadyError ? `준비중입니다. (${e.reason})` : (e.message || "평가하지 못했어요.")); }
    }
    function askReason() {
      fb.replaceChildren(h("span", { class: "muted" }, "어떤 점이 아쉬웠나요?"),
        ...REASONS.map(([v, l]) => h("button", { class: "btn ghost", type: "button", style: "min-height:36px;padding:0 12px", onclick: () => rate("DOWN", v) }, l)));
    }
    paintFb(false);

    const readBtn = canSpeak && a.message_id
      ? h("button", { class: "btn ghost", type: "button", style: "min-height:36px;padding:0 12px", "aria-label": "답변 읽어주기", onclick: () => speak(a.message_id, a.answer) }, "읽어주기")
      : null;
    const dc = a.driving_cautions || [];
    const points = a.points || [];
    const cands = a.drug_candidates || [];
    const cites = a.citations || [];
    const summary = a.summary || a.answer || "";
    const cls = ["bubble", "ac-answer"];
    if (a.safety_flag === "ESCALATED") cls.push("escalated");
    if (summary.startsWith("⚠")) cls.push("danger");
    return h("div", { class: cls.join(" ") },
      // "AI 설명"은 LLM이 쓴 답에만 붙입니다. 규칙 기반 답(LLM 실패, 응급, 범위 밖 질문)은 서버가 ai_generated=false로 줍니다.
      h("div", { class: "by row", style: "justify-content:space-between" }, a.ai_generated ? srcLabel("ai") : h("span"), readBtn),
      // ① 운전주의 분류 이름표 ② 결론·행동 안내. 원문과 출처는 아래 '더보기'에 접어 둡니다.
      dc.length ? h("div", { class: "ac-flags", "aria-label": "운전주의" }, dc.map((c) =>
        h("span", { class: `chip ac-dw ${tone(c.driving_class)}` }, `${shortName(c.item_name)} · ${c.driving_label}`))) : null,
      h("p", { class: "ac-summary" }, summary),
      points.length ? h("ul", { class: "ac-points" }, points.map((p) => h("li", null, p))) : null,
      cands.length ? h("div", { class: "ac-cands" }, cands.map((c) => h("button", { type: "button", onclick: () => ask(null, `${c.number}번`, "TEXT") },
        h("span", null, `${c.number}. ${shortName(c.item_name)}`), c.driving_label ? h("span", { class: `chip ac-dw ${tone(c.driving_class)}` }, c.driving_label) : null))) : null,
      a.safety_flag === "REFUSED" || a.is_within_scope === false
        ? h("div", { class: "srcline" }, "이 질문은 서비스 범위 밖이라 답변하지 않았어요.") : null,
      cites.length || dc.length ? h("details", { class: "ac-src" },
        h("summary", null, "더보기 · 공식 원문과 출처"),
        // 근거 목록에는 운전주의 원문도 들어 있어, 목록이 있으면 같은 문장을 따로 다시 보여 주지 않습니다. ([n] 번호 = 목록 순서)
        cites.length ? [
          h("p", null, `출처 · ${cites[0].source_name}`),
          h("ol", null, cites.map((c) => h("li", null, h("b", null, shortName(c.item_name)), " ", c.excerpt))),
        ] : dc.map((c) => h("p", null, h("b", null, shortName(c.item_name)), " ",
          (c.sentences || []).length ? c.sentences.map((s) => h("span", { class: "ac-dc-s" }, s)) : "운전 관련 주의 분류가 있어요. 의사·약사와 확인하세요."))) : null,
      fb);
  }

  // 답변을 기다리는 동안에는 새 질문을 보내지 않습니다(대화 세션이 여러 개 생기는 것 방지).
  let busy = false;
  function setBusy(v) {
    busy = v;
    [qbtns, followBox, examples, drivingQs].forEach((box) => box.querySelectorAll("button").forEach((b) => { b.disabled = v; }));
    form.querySelector("button[type=submit]").disabled = v;
  }

  // 답변 뒤 이어서 물어볼 질문(서버 추천). 없으면 숨깁니다.
  const followBox = h("div", { class: "qbtns ac-follow", role: "group", "aria-label": "이어서 물어보기", hidden: true });
  function paintFollowups(list) {
    followBox.replaceChildren(...(list || []).map((q, i) => h("button", { class: "qbtn", type: "button", onclick: () => ask(null, q, "BUTTON") }, h("span", { class: "no" }, i + 1), q)));
    followBox.hidden = !(list || []).length;
  }

  // fresh = 예시 약처럼 지금 대화와 상관없이 새 상담으로 보냅니다.
  async function ask(presetId, text, mode, { fresh = false } = {}) {
    if (busy) return;
    setBusy(true);
    qbtns.hidden = true; // 질문을 고르면 다른 질문 버튼은 숨기고 답변을 보여 줍니다
    moreQ.hidden = true;
    followBox.hidden = true;
    if (fresh) { state.chatSessionId = null; log.querySelectorAll(".bubble:not(:first-child), .notice").forEach((el) => el.remove()); }
    log.append(h("div", { class: "bubble me" }, text));
    const pending = h("div", { class: "bubble muted" }, "답변을 찾는 중이에요…");
    log.append(pending);
    pending.scrollIntoView({ block: "nearest" });
    try {
      // 다른 가이드(또는 처방 없는 상담)의 대화 세션은 이어 쓰지 않습니다.
      const sessionId = sameChatNow() ? state.chatSessionId : null;
      // 답변 글이 이어 붙는 동안 임시 말풍선에 보여 주고, 끝나면 운전주의·근거가 있는 최종 말풍선으로 바꿉니다.
      // 서버가 글을 한 번에 줘도(스트리밍 API가 없을 때) 글자가 이어 붙는 모양으로 보여 줍니다.
      let live = null, queue = "", timer = null, flushed = null;
      const calm = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
      const paint = () => {
        const n = calm ? queue.length : Math.max(2, Math.ceil(queue.length / 40)); // 밀린 글이 길수록 빨리 따라잡습니다
        live.body.textContent += queue.slice(0, n);
        queue = queue.slice(n);
        pending.scrollIntoView({ block: "nearest" });
        if (!queue) { clearInterval(timer); timer = null; if (flushed) flushed(); }
      };
      const drain = () => (queue ? new Promise((r) => { flushed = r; }) : Promise.resolve());
      const a = await sendMessageStream({ chat_session_id: sessionId || undefined, guide_id: guideId || undefined, item_seqs: itemSeqsToSend(), question: text, preset_id: presetId || undefined, input_mode: mode }, {
        onStatus: (t) => { if (!live) pending.textContent = t; },
        onDelta: (t) => {
          if (!live) {
            const body = h("p", { style: "white-space:pre-wrap;margin:0" });
            live = { body };
            pending.className = "bubble";
            // 글이 써지는 동안에는 LLM 답인지 아직 모르므로 이름표 없이 보여 주고, 최종 말풍선(answerBubble)에서 정합니다.
            pending.replaceChildren(body);
          }
          queue += t;
          if (!timer) timer = setInterval(paint, 30);
        },
      });
      await drain(); // 화면에 다 보여 준 뒤에 최종 말풍선으로 바꿉니다
      afterAnswer(a);
      pending.replaceWith(answerBubble(a));
    } catch (e) {
      pending.replaceWith(e instanceof NotReadyError ? prepNotice(e) : errorNotice(e instanceof ApiError ? e.message : "답변을 가져오지 못했어요."));
    } finally {
      setBusy(false);
      moreQ.hidden = presets.length === 0;
    }
  }
  const sameChatNow = () => String(state.chatGuideId ?? "") === String(guideId ?? "");
  // 답변을 받은 뒤: 대화 번호를 기억하고, 서버가 정한 상담 약(분류 포함)으로 칩을 맞추고, 이어서 물어볼 질문을 보여 줍니다.
  function afterAnswer(a) {
    state.chatSessionId = a.chat_session_id;
    state.chatGuideId = guideId;
    if ((a.selected_drugs || []).length) setSelected(a.selected_drugs);
    paintFollowups(a.suggested_followups);
  }

  const qbtns = h("div", { class: "qbtns", role: "group", "aria-label": "자주 묻는 질문" },
    presets.map((p) => h("button", { class: "qbtn", type: "button", "data-preset": p.preset_id, onclick: () => ask(p.preset_id, p.question_text, "BUTTON") },
      h("span", { class: "no" }, p.button_number), p.question_text)));

  // 답변을 본 뒤 다른 질문을 고르고 싶을 때 버튼 목록을 다시 엽니다.
  const moreQ = h("button", { class: "btn ghost", type: "button", hidden: true, onclick: () => { qbtns.hidden = false; moreQ.hidden = true; qbtns.scrollIntoView({ block: "nearest" }); } }, "자주 묻는 질문 보기");

  const form = h("form", { class: "composer", onsubmit: (e) => {
    e.preventDefault();
    const t = e.target.msg.value.trim();
    if (!t || busy) return;
    e.target.msg.value = "";
    ask(null, t, "TEXT");
  } },
    h("label", { class: "sr", for: "msg" }, "질문 입력"),
    h("input", { id: "msg", name: "msg", class: "input", placeholder: "궁금한 점을 물어보세요", autocomplete: "off", maxlength: "500" }),
    h("button", { class: "btn", type: "submit" }, "보내기"));

  /* ---- 음성 번호 선택 ---- */
  const voiceBtn = h("button", { class: "btn ghost", type: "button", disabled: !Recognition, "aria-disabled": String(!Recognition) },
    icon("mic"), Recognition ? "음성으로 선택 (예: \"1번\")" : "이 브라우저는 음성 인식을 지원하지 않아요");
  let rec = null, cancelled = false;
  const MIC_LABEL = "음성으로 선택 (예: \"1번\")";
  function startVoice() {
    if (!Recognition) { toast("이 브라우저는 음성 인식을 지원하지 않아요."); return; }
    if (voiceMode === "speaking") { stopSpeaking(); return; } // 읽는 중에 누르면 정지
    if (voiceMode === "listening") { cancelled = true; rec?.abort(); return; } // 듣는 중에 다시 누르면 취소
    if (busy) return;
    cancelled = false;
    rec = new Recognition();
    rec.lang = "ko-KR";
    rec.interimResults = false;
    rec.onresult = (ev) => { if (!cancelled) voiceAsk(ev.results[0][0].transcript); };
    rec.onerror = () => { if (!cancelled) toast("음성을 알아듣지 못했어요. 다시 눌러 주세요."); };
    rec.onend = () => { if (voiceMode === "listening") setMode("idle"); };
    try { rec.start(); setMode("listening"); } catch { setMode("idle"); }
  }
  // 모드가 바뀔 때마다 화면 속 버튼, 하단 탭 가운데 버튼, "듣고 있어요" 표시를 맞춰 칠합니다.
  let ind = null;
  function paintVoice() {
    const tab = document.querySelector("#tabs button.tab.center");
    const listening = voiceMode === "listening", speaking = voiceMode === "speaking";
    if (tab) {
      tab.classList.toggle("listening", listening);
      tab.classList.toggle("speaking", speaking);
      tab.setAttribute("aria-label", listening ? "듣기 취소" : speaking ? "음성 답변 정지" : "음성으로 물어보기");
      tab.replaceChildren(icon(speaking ? "stop" : "mic"), listening ? "듣기 취소" : speaking ? "정지" : "음성 질문");
    }
    voiceBtn.replaceChildren(icon(speaking ? "stop" : "mic"), listening ? "듣는 중이에요… (누르면 취소)" : speaking ? "음성 답변 정지" : MIC_LABEL);
    if (listening && !ind) {
      ind = h("div", { class: "listening-ind", role: "status", "aria-live": "assertive" }, h("span", { class: "pulse" }, icon("mic")), h("b", null, "듣고 있어요…"));
      document.body.append(ind);
    } else if (!listening && ind) { ind.remove(); ind = null; }
  }
  // 다른 화면으로 가면 듣기·읽기를 멈춥니다. (안 보이는 화면에서 질문이 보내지거나 답을 읽지 않게)
  let left = false;
  window.addEventListener("hashchange", () => {
    left = true; cancelled = true; rec?.abort();
    if (canSpeak) stopSpeaking();
  }, { once: true });
  // 답변을 읽는 동안에는 마이크를 켜 두고, "정지·멈춰·그만·스톱"이라고 말하면 읽기를 멈춥니다.
  let stopRec = null, stopWatch = false;
  const STOP_WORDS = /정지|멈춰|멈춤|그만|스톱|중지|stop/i;
  function watchStopWord() {
    const want = voiceMode === "speaking" && Recognition;
    if (want && !stopWatch) {
      stopWatch = true;
      const run = () => {
        if (!stopWatch) return;
        const r = new Recognition();
        stopRec = r;
        r.lang = "ko-KR"; r.continuous = true; r.interimResults = true;
        r.onresult = (ev) => { for (let i = ev.resultIndex; i < ev.results.length; i++) if (STOP_WORDS.test(ev.results[i][0].transcript)) { stopSpeaking(); return; } };
        r.onerror = (ev) => { if (ev.error === "not-allowed" || ev.error === "service-not-allowed") stopWatch = false; };
        r.onend = () => { if (stopWatch) setTimeout(run, 200); }; // 인식이 끊기면 읽는 동안 다시 켬
        try { r.start(); } catch { stopWatch = false; }
      };
      run();
    } else if (!want && stopWatch) {
      stopWatch = false;
      try { stopRec?.abort(); } catch { /* 무시 */ }
      stopRec = null;
    }
  }
  const onMode = () => { paintVoice(); watchStopWord(); };
  if (window.__voiceModeHandler) { window.removeEventListener("voice-mode", window.__voiceModeHandler); window.removeEventListener("nav-rendered", window.__voiceModeHandler); }
  window.__voiceModeHandler = onMode;
  window.addEventListener("voice-mode", onMode);
  window.addEventListener("nav-rendered", onMode);
  voiceBtn.addEventListener("click", startVoice);
  // 하단 탭 가운데의 "음성 질문" 버튼(main.js)이 보내는 신호. 화면을 다시 그릴 때마다 이전 핸들러는 지웁니다.
  if (window.__voiceAskHandler) window.removeEventListener("voice-ask", window.__voiceAskHandler);
  window.__voiceAskHandler = startVoice;
  window.addEventListener("voice-ask", startVoice);
  async function voiceAsk(text) {
    if (busy) return;
    setBusy(true);
    const mine = h("div", { class: "bubble me" }, icon("mic"), ` ${text}`);
    log.append(mine);
    try {
      const sessionId = sameChatNow() ? state.chatSessionId : null;
      const r = await sendVoiceCommand({ recognized_text: text, chat_session_id: sessionId || undefined, item_seqs: itemSeqsToSend(), guide_id: guideId || undefined });
      if (r.answer) {
        // 어떤 질문으로 알아들었는지 보여 줌: 번호·핵심어면 추천 질문, 아니면 말한 문장 그대로 질문
        if (r.question_text && r.preset_id) mine.append(h("div", { class: "small", style: "opacity:.85;margin-top:4px" }, `→ ${r.parsed_number ? `${r.parsed_number}번 ` : ""}${r.question_text}`));
        afterAnswer(r.answer);
        // 번호를 알아들으면 "2번"이 말풍선에 뜨고, 질문 목록은 부드럽게 접힌 뒤 답변으로 넘어갑니다.
        const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
        if (r.preset_id && !qbtns.hidden) {
          qbtns.classList.add("leaving");
          if (!calm) await new Promise((res) => setTimeout(res, 350));
          qbtns.hidden = true; qbtns.classList.remove("leaving");
        }
        moreQ.hidden = presets.length === 0;
        const bubble = answerBubble(r.answer);
        bubble.classList.add("enter");
        log.append(bubble);
        bubble.scrollIntoView({ block: "start", behavior: calm ? "auto" : "smooth" });
        if (canSpeak && !left) speak(r.answer.message_id, r.answer.answer); // 음성으로 물었으면 답도 읽어 줌
      } else {
        log.append(h("div", { class: "bubble muted" }, r.guide_text || "다시 말씀해 주세요."));
      }
    } catch (e) {
      log.append(e instanceof NotReadyError ? prepNotice(e) : errorNotice(e instanceof ApiError ? e.message : "음성 선택을 처리하지 못했어요."));
    } finally {
      setBusy(false);
    }
  }

  loadDrivingQs(); // 처음 고른 약(처방 약 등) 기준으로 운전 관련 질문을 불러옵니다
  return h("div", { class: "stack ac" }, head,
    h("div", { class: "notice drive" }, icon("car"), h("div", null, h("b", null, "운전 중에는 사용하지 마세요"), notice)),
    presetErr ? (presetErr instanceof NotReadyError ? prepNotice(presetErr) : errorNotice(presetErr.message)) : null,
    guideNote,
    picker,
    examples,
    log, followBox, qbtns, moreQ, form,
    drivingQs,
    voiceBtn,
    h("p", { class: "disclaimer" }, DISCLAIMER),
  );
}
