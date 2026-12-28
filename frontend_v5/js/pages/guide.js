import { NotReadyError, discardGuide, getGuide, sendGuideFeedback } from "../api.js";
import { buildReminderIcs, downloadText } from "../reminders.js";
import { autoAddMed, forgetResult, persistResult, state } from "../state.js";
import { lazyRawDrawers } from "./raw-drawer.js";
import { DISCLAIMER, DW, DW_DESC, DW_ORDER, dwBadge, errorNotice, fmtDate, h, icon, prepNotice, srcLabel, toast, warnLamps, driveGauge } from "../ui.js";
import { glideTo } from "../scroll.js";

const REASONS = [["HARD_TO_UNDERSTAND", "이해하기 어려워요"], ["WRONG_INFO", "내용이 달라요"], ["NOT_HELPFUL", "도움이 안 돼요"]];

// AI 쉬운 설명은 응답 뒤에 채워지므로(ai_pending), 잠시 뒤 다시 불러와 화면을 갱신합니다.
function waitForAi(id, tries = 6) {
  if (tries <= 0) return;
  setTimeout(async () => {
    if (!location.hash.startsWith(`#/guide/${encodeURIComponent(id)}`)) return; // 다른 화면으로 이동함
    try {
      const fresh = await getGuide(id);
      if (fresh.generation && fresh.generation.ai_pending) { waitForAi(id, tries - 1); return; }
      const prev = state.guide && state.guide.guide_id === String(fresh.guide_id) ? state.guide : {};
      // 조회 API는 guide_id를 숫자로 줘서, 화면 비교·저장 요청에 쓰도록 문자열로 맞춤
      state.guide = { ...prev, ...fresh, guide_id: String(fresh.guide_id) };
      window.dispatchEvent(new HashChangeEvent("hashchange"));
    } catch { /* 다시 시도하지 않음: 템플릿 안내로 충분 */ }
  }, 2500);
}

function feedbackBox(guideId) {
  const box = h("div", { class: "row small", "aria-live": "polite" });
  const mk = (label, aria, fn) => h("button", { class: "btn ghost", type: "button", style: "min-height:36px;padding:0 12px", "aria-label": aria, onclick: fn }, label);
  async function rate(rating, reason) {
    box.querySelectorAll("button").forEach((b) => { b.disabled = true; });
    try { await sendGuideFeedback(guideId, { rating, reason }); box.replaceChildren(h("span", { class: "muted" }, "평가해 주셔서 고마워요")); }
    catch (e) { box.querySelectorAll("button").forEach((b) => { b.disabled = false; }); toast(e instanceof NotReadyError ? `준비중입니다. (${e.reason})` : (e.message || "평가하지 못했어요.")); }
  }
  const askReason = () => box.replaceChildren(h("span", { class: "muted" }, "어떤 점이 아쉬웠나요?"),
    ...REASONS.map(([v, l]) => mk(l, l, () => rate("DOWN", v))));
  box.append(h("span", { class: "muted" }, "이 안내가 도움이 됐나요?"), mk("도움이 됐어요", "도움이 됐어요", () => rate("UP")), mk("아쉬워요", "도움이 안 됐어요", askReason));
  return box;
}


// 제출 결과: 처방 요약 + 약별 운전 주의정보 + 증상 안전수칙
// 복용량·횟수가 비어 있으면(null) 글자로 찍지 않고 있는 값만 보여 줍니다.
function dosageMeta(d) {
  if (!d) return "";
  const freq = d.daily_frequency ? `${/^(1일|하루)/.test(String(d.daily_frequency)) ? "" : "1일 "}${d.daily_frequency}` : "";
  return [d.dose_per_intake ? `1회 ${d.dose_per_intake}` : "", freq].filter(Boolean).join(" · ");
}

export default async function guide({ args }) {
  const id = args[0];
  let g = state.guide && String(state.guide.guide_id) === id ? state.guide : null;
  const back = h("a", { href: "#/", class: "small" }, "← 처음으로");
  // 주소에 가이드 번호가 없거나 숫자가 아니면 서버에 묻지 않고(422 "올바른 숫자" 문구 대신) 빈 화면 안내를 보여 줍니다.
  if (!g && !/^\d+$/.test(id || "")) {
    return h("div", { class: "card empty" }, icon("doc"),
      h("h2", null, "볼 처방 결과가 없어요"),
      h("p", { class: "muted" }, "처방전이나 약봉투 사진을 올리면 운전 주의정보를 정리해 드려요."),
      h("a", { class: "btn", href: "#/?shoot" }, "사진 올리러 가기"));
  }
  if (!g) {
    try {
      g = await getGuide(id);
      // 분석 요약은 방금 제출한 처방의 것입니다. 다른 처방을 불러오면 섞이지 않게 버립니다.
      if (!state.guide || String(state.guide.guide_id) !== String(g.guide_id)) state.analysis = null;
      state.guide = g; persistResult();
    }
    catch (e) { return h("div", { class: "stack" }, back, e instanceof NotReadyError ? prepNotice(e) : errorNotice(e.message)); }
  }
  const sum = g.prescription_summary || {};
  const gen = g.generation || {};
  if (gen.ai_pending) waitForAi(g.guide_id);
  const meds = g.medication_guides || [];
  meds.forEach((m) => autoAddMed(m.item_name, "guide", g.guide_id)); // 처방 결과의 약은 진료 질문지에 자동으로 담깁니다 (질문지에서 뺄 수 있어요)
  const counts = Object.fromEntries(DW_ORDER.map((c) => [c, meds.filter((m) => m.driving_caution_code === c).length]));
  // 분석 결과는 지금 보는 가이드와 같은 제출에서 나온 것일 때만 씁니다(다른 처방의 요약이 섞이지 않게).
  const analysis = state.guide && state.guide.guide_id === g.guide_id ? state.analysis : null;


  function medDrawer(m) {
    const more = h("div", { class: "stack", style: "gap:8px" }); // 허가 용법·이상반응 원문 서랍이 들어갈 자리
    const host = h("details", { class: `med-more mc-${String(m.driving_caution_code || "DW-04").replace("DW-0", "dw")}` },
      h("summary", { class: "item" },
        h("div", { class: "grow" },
          h("div", { class: "name" }, m.item_name),
          h("div", { class: "med-tags" }, dwBadge(m.driving_caution_code), dosageMeta(m.dosage_card) ? h("span", { class: "meta" }, dosageMeta(m.dosage_card)) : null)),
        icon("chevron", "go")),
      h("div", { class: "stack med-body" },
        m.driving_guide_plain ? h("p", null, m.driving_guide_plain) : null,
        m.official_caution_raw ? h("details", { class: "orig", open: true }, h("summary", null, "공식 주의문구 원문"),
          h("blockquote", { style: "white-space:pre-line;overflow-wrap:anywhere" }, m.official_caution_raw)) : null,
        !m.driving_guide_plain && !m.official_caution_raw ? h("p", { class: "muted small" }, DW_DESC["DW-04"]) : null,
        more));
    lazyRawDrawers(host, more, m.item_seq, { caution: !m.official_caution_raw, ordered: true });
    return host;
  }

  // 처방 결과 폐기: 서버에 저장된 결과를 사용자가 원할 때 지웁니다 (한 번 더 확인).
  function discardBox(guideId) {
    const msg = h("div", { "aria-live": "polite" });
    const ask = h("div", { class: "row", hidden: true },
      h("span", { class: "small" }, "이 처방 결과를 서버에서 지울까요? 이 결과로 추가된 복용 중인 약도 함께 지워지고, 되돌릴 수 없어요."),
      h("button", { class: "btn danger", type: "button", onclick: async (e) => {
        e.currentTarget.disabled = true;
        try { await discardGuide(guideId); forgetResult(); location.hash = "#/"; }
        catch (err) { e.currentTarget.disabled = false; msg.replaceChildren(errorNotice(err.message || "폐기하지 못했어요.")); }
      } }, "네, 폐기할게요"),
      h("button", { class: "btn ghost", type: "button", onclick: () => { ask.hidden = true; open.hidden = false; } }, "취소"));
    const open = h("button", { class: "btn ghost", type: "button", onclick: () => { ask.hidden = false; open.hidden = true; } }, "처방 결과 폐기");
    return h("section", { class: "stack", style: "gap:8px" }, open, ask, msg);
  }

  // 한눈에 보기의 칸을 누르면: 약 목록으로 내려가고, 그 분류의 약을 맨 위로 올려 강조합니다. 같은 칸을 다시 누르면 원래대로.
  const drawers = meds.map((m) => medDrawer(m)); // 펼친 상태가 유지되도록 한 번만 만든다
  const medList = h("ul", { class: "list", id: "med-list", "aria-label": "약 목록", tabindex: "-1" });
  const pickBar = h("div", { class: "pickbar", hidden: true, role: "status", "aria-live": "polite" });
  let picked = null;
  const lamps = warnLamps(counts, { onPick: (code) => pick(code) });
  function paintMeds() {
    const idx = meds.map((_, i) => i);
    const first = picked ? idx.filter((i) => meds[i].driving_caution_code === picked) : [];
    const rest = idx.filter((i) => !first.includes(i));
    medList.replaceChildren(...[...first, ...rest].map((i) => h("li", { class: first.includes(i) ? "med-hl" : "" }, drawers[i])));
    lamps.setActive(picked);
    if (!picked) { pickBar.hidden = true; pickBar.replaceChildren(); return; }
    pickBar.hidden = false;
    pickBar.replaceChildren(h("span", null, `${DW[picked].label} 약 ${first.length}개를 맨 위로 올렸어요.`));
  }
  function pick(code) {
    picked = picked === code ? null : code;
    paintMeds();
    if (!picked) return;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    glideTo(pickBar, { offset: 92 });
    medList.focus({ preventScroll: true });
  }
  paintMeds();
  // 화면이 바뀌어 이 결과가 나타나면 운전 계기판이 한 화면에 다 보이도록, 가려질 때만 필요한 만큼 내려갑니다. (제목은 최대한 함께 보이게)
  (function showGauge(tries = 0) {
    const el = document.getElementById("gauge-card");
    if (!el || !el.isConnected) { if (tries < 40) setTimeout(() => showGauge(tries + 1), 50); return; }
    const hero = document.querySelector("#view .hero");
    const fit = () => {
      if (!el.isConnected) return;
      const r = el.getBoundingClientRect(), hr = hero && hero.isConnected ? hero.getBoundingClientRect() : r;
      // 제목(hero)부터 계기판 끝까지 한 화면에 들어오면 제목이 메뉴 아래에 오게, 아니면 계기판이 한 화면에 다 보이게 맞춥니다.
      const heroFits = r.bottom - hr.top + 68 <= innerHeight - 4;
      const y = window.scrollY + (heroFits ? hr.top - 68 : r.top - 72);
      if (r.bottom > innerHeight - 4 || (heroFits ? Math.abs(hr.top - 68) > 24 : r.top < 72)) glideTo(y);
    };
    fit();
    setTimeout(fit, 1500); // 배경(창문) 높이가 줄어드는 동안 위치가 밀릴 수 있어 자리가 잡힌 뒤 한 번 더
  })();

  return h("div", { class: "stack" },
    h("header", { class: "hero drive" },
      h("span", { class: "hi" }, [sum.hospital_name, fmtDate(sum.prescribed_date)].filter((x) => x && x !== "미확인").join(" · ") || "제출 결과"),
      h("h1", null, "운전 주의정보"),
      h("p", null, "제출하신 약을 공식 자료로 확인한 결과예요.")),

    h("section", { class: "card stack", id: "gauge-card", "aria-labelledby": "gg-h" },
      h("h2", { id: "gg-h" }, "운전 계기판"),
      // 공식 문서를 분석했는데 운전 경고가 없는 약(NO_WARNING_TEXT)은 안전 쪽으로, 문서가 없거나 미분석인 약만 "운전 조심"으로 봅니다.
      driveGauge({ ...counts, "DW-04": meds.filter((m) => m.driving_caution_code === "DW-04" && m.driving_check_status !== "NO_WARNING_TEXT").length })),

    g.overall_summary || gen.ai_pending ? h("section", { class: "card stack", "aria-labelledby": "ov-h" },
      h("div", { class: "row" }, h("h2", { id: "ov-h" }, "쉬운 요약"), srcLabel("ai")),
      g.overall_summary ? h("p", null, g.overall_summary) : h("p", { class: "muted small", role: "status" }, "AI가 쉬운 설명을 정리하는 중이에요…")) : null,

    h("section", { class: "card stack", "aria-labelledby": "sm-h" },
      h("h2", { id: "sm-h" }, "한눈에 보기"),
      lamps,
      (counts["DW-01"] || counts["DW-02"] || counts["DW-03"]) ? h("div", { class: "drowsy-note", role: "note" }, icon("alert"),
        h("div", null, h("b", null, "운전 시 주의가 필요한 약이 있어요."), " 자세한 사항은 의사, 약사에게 문의해 주세요.",
          h("span", { class: "note-src" }, "공식 의약품 자료에 근거한 안내예요."))) : null,
      analysis && analysis.integrated_summary ? h("p", null, analysis.integrated_summary) : null,
      h("p", { class: "muted small" }, (analysis && analysis.safety_notice) || "‘주의 없음’은 공식 자료에서 운전 관련 주의문구를 찾지 못했다는 뜻이며, 운전해도 안전하다는 뜻은 아니에요.")),

    h("section", { class: "card stack", "aria-labelledby": "ps-h" },
      h("h2", { id: "ps-h" }, sum.otc ? "약 요약" : "처방 요약"),
      h("dl", { class: "kv" },
        sum.otc ? null : h("dt", null, "의료기관"), sum.otc ? null : h("dd", null, sum.hospital_name || "미확인"),
        sum.otc ? null : h("dt", null, "처방일"), sum.otc ? null : h("dd", null, fmtDate(sum.prescribed_date)),
        sum.otc ? null : h("dt", null, "복용 기간"), sum.otc ? null : h("dd", null, sum.max_duration_days ? `최대 ${sum.max_duration_days}일` : "미확인"),
        h("dt", null, "약 개수"), h("dd", null, `${sum.total_drug_count ?? meds.length}개`))),

    // 약을 누르면 다른 페이지로 가지 않고, 그 자리에서 아래로 펼쳐져 내용(원문 서랍 포함)을 볼 수 있습니다.
    pickBar,
    medList,

    (g.life_guides || []).length ? h("section", { class: "card stack", "aria-labelledby": "lg-h" },
      h("div", { class: "row" }, h("h2", { id: "lg-h" }, "생활 습관 안내"), g.life_guides.some((t) => t.ai_generated) ? srcLabel("ai") : null),
      h("ul", { style: "margin:0;padding-left:20px;display:grid;gap:8px" }, g.life_guides.map((t) => h("li", null, h("b", null, t.title), h("div", null, t.body))))) : null,

    (g.symptom_safety_checklist || []).length ? h("section", { class: "card stack", "aria-labelledby": "ck-h" },
      h("h2", { id: "ck-h" }, "이런 증상이 있으면"),
      h("ul", { style: "margin:0;padding-left:20px;display:grid;gap:6px" }, g.symptom_safety_checklist.map((t) => h("li", null, t)))) : null,

    h("section", { class: "card stack", "aria-labelledby": "rm-h" },
      h("h2", { id: "rm-h" }, "복약 알림"),
      h("p", { class: "muted small" }, "처방 횟수·기간으로 캘린더 알림 파일을 만들어요. 휴대폰이나 PC 캘린더에 추가하면 정해진 시간에 알림이 와요. 시간은 캘린더에서 바꿀 수 있어요."),
      h("button", { class: "btn secondary", type: "button", onclick: () => {
        const ics = buildReminderIcs(g, { startDate: sum.prescribed_date });
        if (!ics) { toast("복용 횟수가 확인된 약이 없거나 복용 기간이 끝나 알림을 만들 수 없어요."); return; }
        downloadText(ics, `복약알림_${g.guide_id}.ics`, "text/calendar;charset=utf-8");
        toast("캘린더 파일을 받았어요. 열어서 캘린더에 추가해 주세요.");
      } }, icon("doc"), "캘린더에 복약 알림 추가")),

    feedbackBox(g.guide_id),
    g.grounding_verified === false ? h("p", { class: "chip check" }, icon("alert"), "근거 검증이 끝나지 않은 안내예요. 공식 원문을 꼭 확인해 주세요.") : null,

    h("div", { class: "row" },
      h("a", { class: "btn", href: `#/chat/${encodeURIComponent(g.guide_id)}` }, icon("chat"), "AI 상담"),
      h("a", { class: "btn secondary", href: "#/questions" }, icon("doc"), "진료 질문지")),

    discardBox(g.guide_id),

    h("div", { class: "notice drive", role: "note" }, icon("car"), h("div", null, h("b", null, "운전 중에는 사용하지 마세요"), "안전한 곳에 정차한 뒤 확인해 주세요.")),

    h("p", { class: "disclaimer" }, g.safety_disclaimer || DISCLAIMER),
  );
}
