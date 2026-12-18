import { ApiError, NotReadyError, getGuide, getPresets, getSpeechSegments, sendMessageFeedback, sendMessageStream, sendVoiceCommand } from "../api.js";
import { autoAddMed, state } from "../state.js";
import { DISCLAIMER, errorNotice, h, icon, prepNotice, srcLabel, toast } from "../ui.js";

const REASONS = [["HARD_TO_UNDERSTAND", "이해하기 어려워요"], ["WRONG_INFO", "내용이 달라요"], ["NOT_HELPFUL", "도움이 안 돼요"]];
const DEFAULT_NOTICE = "운전 중에는 사용하지 마세요. 안전한 곳에 정차한 뒤 이용해 주세요.";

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
  const guideId = args[0] || (state.guide && state.guide.guide_id);
  const head = h("header", { class: "page-head" }, h("div", null, h("h1", null, "AI 상담"), h("p", { class: "sub" }, "공식 의약품 정보를 바탕으로 답해 드려요.")));
  if (!guideId) {
    return h("div", { class: "stack" }, head, h("div", { class: "card empty" }, icon("chat"),
      h("h2", null, "먼저 처방전을 제출해 주세요"),
      h("p", { class: "muted" }, "상담은 확인한 약 정보를 바탕으로 해요. 처방전을 올려 결과를 만든 뒤 이용할 수 있어요."),
      h("a", { class: "btn", href: "#/" }, "처방전 올리러 가기")));
  }

  // 질문 버튼 목록과 가이드(약 목록)를 동시에 불러옵니다.
  const cached = state.guide && String(state.guide.guide_id) === guideId ? state.guide : null;
  const [presetRes, guideRes] = await Promise.allSettled([getPresets(guideId), cached || getGuide(guideId)]);

  let presets = [], notice = DEFAULT_NOTICE, presetErr = null;
  if (presetRes.status === "fulfilled") { presets = presetRes.value.presets || []; notice = presetRes.value.driving_safety_notice || DEFAULT_NOTICE; }
  else presetErr = presetRes.reason;

  // 가이드의 약 목록(item_seq)을 질문과 함께 보내, 챗봇이 처방받은 약 기준으로 답하게 합니다.
  const g = guideRes.status === "fulfilled" ? guideRes.value : null;
  const itemSeqs = [...new Set(((g && g.medication_guides) || []).map((m) => m.item_seq).filter(Boolean))];
  // 상담 중 나온 약(처방받은 약, 답변 근거의 약)은 진료 질문지의 "복용 중인 약"에 자동으로 담습니다. (질문지에서 뺄 수 있어요)
  ((g && g.medication_guides) || []).forEach((m) => autoAddMed(m.item_name, "chat", g.guide_id));
  const noItemsNote = itemSeqs.length ? null
    : h("p", { class: "muted small", role: "status" }, "처방받은 약 목록을 불러오지 못했어요. 질문할 때 약 이름을 함께 적어 주세요.");

  const log = h("div", { class: "chat", "aria-live": "polite", "aria-label": "대화" });
  log.append(h("div", { class: "bubble" }, h("div", { class: "by" }, srcLabel("ai")),
    "복용 중인 약과 운전에 관해 궁금한 점을 골라 보세요. 진단이나 처방 변경, 운전 가능 여부 판단은 도와드릴 수 없어요."));

  /* ---- 복약 주의사항 카드: 위에 AI 안내(크게), 구분선, 아래에 출처와 공식 원문(작게) ----
     원문은 서버가 준 글자 그대로 큰따옴표로 감싸 보여 주고, 없으면 원문 칸을 만들지 않습니다(임의 생성 금지). */
  function cautionCard(c) {
    const orig = c.original || [];
    return h("section", { class: "caution-card", "aria-label": c.title },
      h("h3", { class: "cc-title" }, c.title),
      h("p", { class: "cc-guide" }, c.guide),
      orig.length ? h("details", { class: "cc-orig-box" },
        h("summary", { class: "cc-sum" }, "공식 원문 보기"),
        h("div", { class: "cc-orig" },
          h("div", { class: "cc-meta" }, c.source_label),
          orig.map((o) => h("blockquote", { class: "cc-quote" },
            orig.some((x) => x.item_name !== o.item_name) ? h("div", { class: "cc-meta" }, o.item_name) : null,
            `"${o.text}"`)),
          h("div", { class: "cc-meta" }, c.original_caption))) : null);
  }

  /* ---- 답변 말풍선 ---- */
  function answerBubble(a, asked) {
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

    const card = a.caution_card;
    const readBtn = canSpeak && a.message_id
      ? h("button", { class: "btn ghost", type: "button", style: "min-height:36px;padding:0 12px", "aria-label": "답변 읽어주기", onclick: () => speak(a.message_id, a.answer) }, "읽어주기")
      : null;
    return h("div", { class: "bubble" },
      h("div", { class: "by row", style: "justify-content:space-between" }, srcLabel("ai"), readBtn),
      card ? cautionCard(card) : h("p", null, a.answer),
      a.safety_flag === "REFUSED" || a.is_within_scope === false
        ? h("div", { class: "srcline" }, "이 질문은 서비스 범위 밖이라 답변하지 않았어요.") : null,
      !card && (a.citations || []).length ? h("div", { class: "srcline" }, h("b", null, "근거"),
        h("ul", { style: "margin:4px 0 0;padding-left:18px" }, a.citations.map((c) => h("li", null, `${c.item_name} · ${c.source_name}${c.excerpt ? ` — “${c.excerpt}”` : ""}`)))) : null,
      fb);
  }

  // 답변을 기다리는 동안에는 새 질문을 보내지 않습니다(대화 세션이 여러 개 생기는 것 방지).
  let busy = false;
  function setBusy(v) {
    busy = v;
    qbtns.querySelectorAll("button").forEach((b) => { b.disabled = v; });
    form.querySelector("button[type=submit]").disabled = v;
  }

  async function ask(presetId, text, mode) {
    if (busy) return;
    setBusy(true);
    qbtns.hidden = true; // 질문을 고르면 다른 질문 버튼은 숨기고 답변을 보여 줍니다
    moreQ.hidden = true;
    log.append(h("div", { class: "bubble me" }, text));
    const pending = h("div", { class: "bubble muted" }, "답변을 찾는 중이에요…");
    log.append(pending);
    pending.scrollIntoView({ block: "nearest" });
    try {
      // 다른 가이드의 대화 세션은 이어 쓰지 않습니다.
      const sessionId = state.chatGuideId === guideId ? state.chatSessionId : null;
      // 답변 글이 이어 붙는 동안 임시 말풍선에 보여 주고, 끝나면 카드·근거가 있는 최종 말풍선으로 바꿉니다.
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
      const a = await sendMessageStream({ chat_session_id: sessionId || undefined, guide_id: guideId, item_seqs: itemSeqs.length ? itemSeqs : undefined, question: text, preset_id: presetId || undefined, input_mode: mode }, {
        onStatus: (t) => { if (!live) pending.textContent = t; },
        onDelta: (t) => {
          if (!live) {
            const body = h("p", { style: "white-space:pre-wrap;margin:0" });
            live = { body };
            pending.className = "bubble";
            pending.replaceChildren(h("div", { class: "by" }, srcLabel("ai")), body);
          }
          queue += t;
          if (!timer) timer = setInterval(paint, 30);
        },
      });
      await drain(); // 화면에 다 보여 준 뒤에 카드·근거가 있는 최종 말풍선으로 바꿉니다
      state.chatSessionId = a.chat_session_id;
      state.chatGuideId = guideId;
      pending.replaceWith(answerBubble(a, text));
    } catch (e) {
      pending.replaceWith(e instanceof NotReadyError ? prepNotice(e) : errorNotice(e instanceof ApiError ? e.message : "답변을 가져오지 못했어요."));
    } finally {
      setBusy(false);
      moreQ.hidden = presets.length === 0;
    }
  }

  const qbtns = h("div", { class: "qbtns", role: "group", "aria-label": "자주 묻는 질문" },
    presets.map((p) => h("button", { class: "qbtn", type: "button", "data-preset": p.preset_id, onclick: () => ask(p.preset_id, p.question_text, "BUTTON") },
      h("span", { class: "no" }, p.button_number), p.question_text)));

  // 답변을 본 뒤 다른 질문을 고르고 싶을 때 버튼 목록을 다시 엽니다.
  const moreQ = h("button", { class: "btn ghost", type: "button", hidden: true, onclick: () => { qbtns.hidden = false; moreQ.hidden = true; qbtns.scrollIntoView({ block: "nearest" }); } }, "다른 질문 보기");

  const form = h("form", { class: "composer", onsubmit: (e) => {
    e.preventDefault();
    const t = e.target.msg.value.trim();
    if (!t || busy) return;
    e.target.msg.value = "";
    ask(null, t, "TEXT");
  } },
    h("label", { class: "sr", for: "msg" }, "질문 입력"),
    h("input", { id: "msg", name: "msg", class: "input", placeholder: "궁금한 점을 입력하세요", autocomplete: "off", maxlength: "200" }),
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
      const sessionId = state.chatGuideId === guideId ? state.chatSessionId : null;
      const r = await sendVoiceCommand({ recognized_text: text, chat_session_id: sessionId || undefined, item_seqs: itemSeqs.length ? itemSeqs : undefined, guide_id: guideId });
      if (r.answer) {
        // 어떤 질문으로 알아들었는지 보여 줌: 번호·핵심어면 추천 질문, 아니면 말한 문장 그대로 질문
        if (r.question_text && r.preset_id) mine.append(h("div", { class: "small", style: "opacity:.85;margin-top:4px" }, `→ ${r.parsed_number ? `${r.parsed_number}번 ` : ""}${r.question_text}`));
        state.chatSessionId = r.answer.chat_session_id;
        state.chatGuideId = guideId;
        // 번호를 알아들으면 "2번"이 말풍선에 뜨고, 질문 목록은 부드럽게 접힌 뒤 답변으로 넘어갑니다.
        const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
        if (r.preset_id && !qbtns.hidden) {
          qbtns.classList.add("leaving");
          if (!calm) await new Promise((res) => setTimeout(res, 350));
          qbtns.hidden = true; qbtns.classList.remove("leaving");
        }
        moreQ.hidden = presets.length === 0;
        const bubble = answerBubble(r.answer, r.question_text || text);
        bubble.classList.add("enter");
        log.append(bubble);
        bubble.scrollIntoView({ block: "start", behavior: calm ? "auto" : "smooth" });
        if (canSpeak) speak(r.answer.message_id, r.answer.answer); // 음성으로 물었으면 답도 읽어 줌
      } else {
        log.append(h("div", { class: "bubble muted" }, r.guide_text || "다시 말씀해 주세요."));
      }
    } catch (e) {
      log.append(e instanceof NotReadyError ? prepNotice(e) : errorNotice(e instanceof ApiError ? e.message : "음성 선택을 처리하지 못했어요."));
    } finally {
      setBusy(false);
    }
  }

  return h("div", { class: "stack" }, head,
    presetErr ? (presetErr instanceof NotReadyError ? prepNotice(presetErr) : errorNotice(presetErr.message)) : null,
    noItemsNote,
    log, qbtns, moreQ, form,
    voiceBtn,
    h("div", { class: "notice drive" }, icon("car"), h("div", null, h("b", null, "운전 중에는 사용하지 마세요"), notice)),
    h("p", { class: "disclaimer" }, DISCLAIMER),
  );
}
