import { ApiError, NotReadyError, analyzeDriving, confirmOcrItems, generateGuide, getDrug, searchDrugs, uploadOcr } from "../api.js";
import { MAX_FILES, blankItem, keepScan, ocrFromResponse, persistResult, state, toConfirmedItem } from "../state.js";
import { cautionGroupNodes, groupCautions } from "./raw-drawer.js";
import { errorNotice, h, icon, openImageViewer, prepNotice, srcLabel, toast } from "../ui.js";
import { openProgress, settleRoute } from "../progress.js";
import { glideTo } from "../scroll.js";

// 입력칸을 글자 길이에 맞춥니다(한글은 2칸으로 셈). 칸 전체를 채우지 않고 이름까지만 보여 줍니다.
const fitCh = (t) => Math.max(4, [...t].reduce((n, c) => n + (c.charCodeAt(0) > 127 ? 1.9 : 1), 0)) + 3;
const fitWidth = (el) => { el.style.width = `calc(${fitCh(el.value || el.placeholder || "")}ch + 24px)`; };
const rxCountText = (items) => (items.length ? `검색된 약 ${items.length}개` : "검색된 약이 없어요");

const STATUS_CHIP = {
  AUTO_MATCHED: ["제품 자동 일치", ""], CONFIRMED: ["확인됨", ""],
  NEEDS_CONFIRM: ["제품 확인 필요", "check"], UNMATCHED: ["제품 미확인", "check"],
};
// 화면에 보이는 입력 항목: 약 이름 / 1회 복용량(+단위) / 1일 최대 복용량 / 투여 방법(식전·식후 등) / 주의사항
const LIMITS = { condition_text: 60, daily_max: 30 }; // 저장할 때 300자 안에 들어가도록 칸마다 길이를 제한

// 원문(OCR 텍스트)에서 용량·횟수·기간 등을 찾아냅니다. 못 찾은 항목은 빈 값으로 둡니다.
const UNITS = "정|캡슐|알|포|앰플|바이알|방울|매|패치|스푼|mL|ml|ML|g|mg";
export function parseRaw(raw) {
  const t = String(raw || "").replace(/\s+/g, " ");
  const out = {};
  // mg·g 은 함량이므로 복용 단위 후보에서 제외
  const MAX1 = new RegExp(`(?:1일\\s*)?최대\\s*(\\d+(?:\\.\\d+)?\\s*(?:${UNITS}))(?![a-zA-Z])`);
  const MAX2 = new RegExp(`1일\\s*(\\d+(?:\\.\\d+)?\\s*(?:${UNITS}))\\s*(?:을\\s*)?(?:초과|이하|까지)`);
  // "최대 8정", "1일 6정을 초과하지 않도록"은 1일 최대량이므로 1회 복용량 후보에서 뺀다
  const tDose = t.replace(new RegExp(MAX1.source, "g"), " ").replace(new RegExp(MAX2.source, "g"), " ");
  let m = [...tDose.matchAll(new RegExp(`(\\d+(?:\\.\\d+)?)\\s*(${UNITS})(?![a-zA-Z])`, "g"))].find((x) => !/^(mg|g)$/i.test(x[2]));
  if (m) { out.dose_per_time = m[1]; out.dose_unit = m[2]; }
  m = t.match(/(?:1일|하루|매일)\s*(\d+)\s*(?:회|번)/);
  if (m) out.times_per_day = m[1];
  m = t.match(/(\d+)\s*일\s*(?:분|간|치)/) || t.replace(/(?:1일|하루|매일)\s*\d+\s*(?:회|번)/g, " ").match(/(\d+)\s*일(?![가-힣])/);
  if (m) out.total_days = m[1];
  m = t.match(MAX1) || t.match(MAX2);
  if (m) out.daily_max = m[1].replace(/\s+/g, "");
  m = t.match(/(식전|식후|식간)(?:\s*(\d+)\s*분)?/) || t.match(/공복|취침\s*전|아침|점심|저녁/);
  if (m) out.condition_text = m[0].trim();
  m = t.match(/경구|점안|점이|외용|주사|흡입|질정|좌약/);
  if (m) out.route = m[0];
  m = t.match(/(\d+(?:\.\d+)?\s*(?:mg|mcg|μg|㎎|g|IU|mL|ml))/i);
  if (m) out.strength = m[1].replace(/\s+/g, "");
  return out;
}

// 1차 확인 화면: 올린 사진을 보면서 인식 결과를 고치고, 제출하면 분석 → 가이드 생성으로 넘어갑니다.
export default function scan() {
  const o = state.ocr;
  if (!o) {
    return h("div", { class: "card empty" }, icon("doc"),
      h("h2", null, "확인할 사진이 없어요"),
      h("p", { class: "muted" }, "처방전이나 약봉투 사진을 먼저 올려 주세요."),
      h("a", { class: "btn", href: "#/?shoot" }, "사진 올리러 가기"));
  }

  const itemsBox = h("div", { class: "stack" });
  const result = h("div", { class: "stack", "aria-live": "polite" });
  const submitBtn = h("button", { class: "btn lg shot-submit", type: "button" }, "제출하기");

  const missingChip = (it, k) => (it.unconfirmed.includes(k) && String(it[k]) === "" ? h("span", { class: "chip check", style: "margin-left:8px" }, "미확인") : null);
  const field = (it, k, label, attrs) => h("div", { class: "field" },
    h("label", { for: `${it.key}-${k}` }, label, missingChip(it, k)),
    h("input", { id: `${it.key}-${k}`, class: "input", value: it[k], ...attrs, oninput: (e) => { it[k] = e.target.value; e.target.closest(".field").querySelector(".from-db")?.remove(); } }));

  /* ---- 약 한 개 카드 ---- */
  function itemCard(it, idx) {
    const [chipText, chipCls] = STATUS_CHIP[it.match_status] || STATUS_CHIP.UNMATCHED;
    const cands = h("fieldset", { class: "cands" });
    const finder = h("div", { class: "stack", style: "gap:8px" });

    // 제품을 고르면 약 이름·함량을 채우고, 원문에 있는 복용량·횟수 등도 빈 칸에 채웁니다 (입력해 둔 값은 덮어쓰지 않음).
    const setField = (k, val) => {
      if (val == null || String(val) === "" || String(it[k]) !== "") return;
      it[k] = String(val);
      it.unconfirmed = it.unconfirmed.filter((x) => x !== k);
      const el = document.getElementById(`${it.key}-${k}`);
      if (el) el.value = it[k];
    };
    const applyCandidate = (c) => {
      it.selected = c.item_seq;
      paintPick();
      setField("drug_name", c.item_name);
      const found = parseRaw(it.raw);
      setField("strength", c.strength || found.strength);
      for (const k of ["dose_per_time", "dose_unit", "daily_max", "times_per_day", "total_days", "condition_text", "route"]) setField(k, found[k]);
      loadHints();
    };

    // 약품 DB에 1일 최대 복용량·투여 방법이 있으면 빈 칸에 채우고(고칠 수 있음), 주의사항은 약품 정보의 원문 문장을 그대로 보여 줍니다.
    const cautionBox = h("div", { class: "stack", style: "gap:6px", "aria-live": "polite" });
    const cautionSum = h("summary", { class: "caution-sum" });
    const paintCautions = (msg) => {
      // 같은 종류(알러지 등)는 태그를 하나만 달고 그 아래에 문장을 모아 보여 줍니다
      const groups = groupCautions(it.cautions);
      cautionSum.replaceChildren(h("span", null, "주의사항"), h("span", { class: "chip", style: "margin-left:8px" }, "약품 정보"),
        h("span", { class: "muted small", style: "margin-left:8px" }, groups.length ? groups.map((g) => g.label).join(" · ") : ""));
      cautionBox.replaceChildren(
        ...cautionGroupNodes(groups),
        ...(!groups.length ? [h("p", { class: "muted small" }, msg || (it.selected ? "약품 정보에서 알러지·영양제·음식 관련 주의사항을 찾지 못했어요." : "약을 고르면 약품 정보의 주의사항이 여기에 나와요."))] : []));
    };
    const fromDb = (k, val) => {
      const before = it[k];
      setField(k, val);
      if (String(before) === "" && String(it[k]) !== "") {
        const lab = document.querySelector(`label[for="${it.key}-${k}"]`);
        if (lab && !lab.querySelector(".from-db")) lab.append(h("span", { class: "chip from-db", style: "margin-left:8px" }, "약품 정보"));
      }
    };
    async function loadHints() {
      const seq = it.selected;
      it.cautions = [];
      if (!seq) { paintCautions(); return; }
      paintCautions("약품 정보를 불러오는 중이에요…");
      try {
        const d = await getDrug(seq);
        if (it.selected !== seq) return; // 그 사이 다른 약을 골랐으면 무시
        const hint = d.form_hints || {};
        it.cautions = hint.cautions || [];
        fromDb("daily_max", hint.daily_max);
        fromDb("condition_text", hint.administration);
        paintCautions();
      } catch (e) {
        if (it.selected === seq) paintCautions(e instanceof NotReadyError ? "약품 정보를 불러오지 못했어요." : "약품 정보에서 주의사항을 가져오지 못했어요.");
      }
    }

    // 제품을 아직 안 골랐으면 눈에 띄게 알려 줍니다 (고르면 사라짐)
    const pickNote = h("div", { class: "notice drive", role: "alert" });
    const paintPick = () => {
      pickNote.hidden = !!it.selected;
      pickNote.replaceChildren(icon("alert"), h("div", null, h("b", null, "약을 골라 주세요"),
        it.candidates.length ? "아래 후보 중 맞는 제품을 하나 선택해야 제출할 수 있어요." : "맞는 후보가 없어요. 위에서 약 이름으로 제품을 찾아 선택해 주세요."));
    };

    // 후보가 있으면 제품 찾기는 숨깁니다. 맞는 후보가 없을 때만 "다른 제품 찾기"로 다시 열 수 있습니다.
    let showFinder = false;
    const moreBtn = h("button", { class: "btn ghost", type: "button", style: "min-height:36px;padding:0 12px", onclick: () => { showFinder = true; paintCands(); finderInput.focus(); } }, "찾는 약이 없나요? 다른 제품 찾기");
    const paintCands = () => {
      paintPick();
      finder.hidden = it.candidates.length > 0 && !showFinder;
      moreBtn.hidden = !(it.candidates.length > 0 && !showFinder);
      cands.replaceChildren(
        it.candidates.length ? h("legend", { style: "font-weight:700;margin-bottom:6px" }, "맞는 제품을 골라 주세요") : null,
        ...it.candidates.map((c) => h("label", { class: "cand" },
          h("input", { type: "radio", name: `${it.key}-c`, value: c.item_seq, checked: it.selected === c.item_seq, onchange: () => applyCandidate(c) }),
          h("span", null, c.item_name, h("span", { class: "muted small" }, ` · ${c.entp_name || ""} ${c.strength || ""}`.trimEnd()),
            c.source === "user_correction" ? h("span", { class: "chip check", style: "margin-left:6px" }, "이전 수정 이력 · 맞는지 확인해 주세요") : null))),
      );
      cands.hidden = it.candidates.length === 0;
    };

    const finderInput = h("input", { class: "input", type: "search", placeholder: "약 이름으로 제품 찾기", "aria-label": "제품 직접 찾기" });
    const finderMsg = h("div", { "aria-live": "polite" });
    // 엔터로도 검색 (한글 입력 중 조합 상태의 엔터는 무시해 중복 실행을 막습니다)
    finderInput.addEventListener("keydown", (e) => {
      if (e.key !== "Enter" || e.isComposing) return;
      e.preventDefault();
      doFind();
    });
    const doFind = async () => {
      const q = finderInput.value.trim();
      if (!q) return;
      finderMsg.replaceChildren(h("p", { class: "muted small", role: "status" }, "찾는 중이에요…"));
      try {
        const r = await searchDrugs(q);
        if (!r.items.length) { finderMsg.replaceChildren(h("p", { class: "muted small" }, "확인 불가: 맞는 제품을 찾지 못했어요. 철자를 확인해 주세요.")); return; }
        for (const d of r.items) {
          if (!it.candidates.some((c) => c.item_seq === d.item_seq)) it.candidates.push({ drug_id: d.drug_id, item_seq: d.item_seq, item_name: d.item_name, entp_name: d.entp_name, strength: d.strength });
        }
        finderMsg.replaceChildren();
        paintCands();
      } catch (e) {
        finderMsg.replaceChildren(e instanceof NotReadyError ? prepNotice(e) : errorNotice(e.message));
      }
    };
    finder.append(h("div", { class: "row" },
      h("div", { style: "flex:1;min-width:180px" }, finderInput),
      h("button", { class: "btn secondary", type: "button", onclick: doFind }, icon("search"), "제품 찾기")), finderMsg);
    paintCands();
    paintCautions();
    if (it.selected) loadHints(); // 자동으로 일치한 약도 약품 정보를 불러옵니다

    return h("section", { class: "card ocr-item", id: `${it.key}-card`, "aria-labelledby": `${it.key}-t` },
      h("div", { class: "head" },
        h("h2", { id: `${it.key}-t` }, `약 ${idx + 1}`),
        h("span", { class: "row" }, srcLabel("ocr"), h("span", { class: `chip ${chipCls}` }, chipCls ? icon("alert") : null, chipText))),
      h("div", { class: "item-err", id: `${it.key}-err`, "aria-live": "assertive" }),
      it.raw ? h("p", { class: "small muted" }, "인식된 원문: ", it.raw) : null,
      finder, pickNote, cands, moreBtn,
      h("div", { class: "form-grid two" },
        field(it, "drug_name", "약 이름", { type: "text" }),
        h("div", { class: "field" },
          h("label", { for: `${it.key}-dose_per_time` }, "1회 복용량", missingChip(it, "dose_per_time")),
          h("div", { class: "row", style: "gap:8px;flex-wrap:nowrap" },
            h("input", { id: `${it.key}-dose_per_time`, class: "input", type: "number", step: "any", min: "0", inputmode: "decimal", placeholder: "미확인", value: it.dose_per_time, oninput: (e) => { it.dose_per_time = e.target.value; } }),
            h("input", { id: `${it.key}-dose_unit`, class: "input", style: "max-width:96px", type: "text", placeholder: "정, 포…", "aria-label": "1회 복용량 단위", value: it.dose_unit, oninput: (e) => { it.dose_unit = e.target.value; } }))),
        field(it, "daily_max", "1일 최대 복용량", { type: "text", placeholder: "예: 6정 (모르면 비워 두세요)", maxlength: LIMITS.daily_max }),
        field(it, "condition_text", "투여 방법 (식전·식후 등)", { type: "text", placeholder: "예: 식후 30분, 경구", maxlength: LIMITS.condition_text })),
      // 주의사항은 접어 두고, 펼치면 보입니다
      h("details", { class: "caution-fold" },
        cautionSum,
        cautionBox,
        h("p", { class: "muted small" }, "식약처 공식 자료의 문장을 그대로 보여 드려요. 직접 적지 않아도 돼요.")),
      h("div", null, h("button", { class: "btn ghost", type: "button", onclick: () => { o.items.splice(idx, 1); paintItems(); } }, "이 약 지우기")),
    );
  }
  const showMeta = !o.otc || ["PRESCRIPTION", "PILL_ENVELOPE"].includes(o.documentType);
  const countEl = h("p", { class: "muted small", id: "rx-count", role: "status", "aria-live": "polite" }, rxCountText(o.items));
  function paintItems() {
    countEl.textContent = rxCountText(o.items);
    itemsBox.replaceChildren(...o.items.map(itemCard));
    if (!o.items.length) itemsBox.append(h("p", { class: "muted" }, "약이 없어요. 아래에서 추가해 주세요."));
  }

  /* ---- 제출: 저장 → 분석 → 가이드 ---- */
  let submitting = false;
  async function submit() {
    const errors = [];
    const perItem = new Map(); // 약 카드 안에 보여 줄 메시지
    document.querySelectorAll(".item-err, #add-err").forEach((el) => el.replaceChildren());
    if (!o.items.length) errors.push("약을 한 개 이상 추가해 주세요.");
    o.items.forEach((it, i) => {
      let m = null;
      if (!it.drug_name.trim()) m = "약 이름을 입력해 주세요.";
      else if (!it.selected) m = "맞는 제품을 골라 주세요. 후보가 없으면 '제품 찾기'를 이용해 주세요.";
      if (m) { errors.push(`약 ${i + 1}${it.drug_name.trim() ? ` (${it.drug_name})` : ""}: ${m}`); perItem.set(it, m); }
    });
    const errNode = (msgs) => h("div", { class: "notice err", role: "alert" }, icon("alert"), h("div", null, h("b", null, "확인이 필요해요"), msgs.map((m) => h("span", null, m))));
    if (errors.length) {
      // 이동한 곳에서 바로 원인이 보이도록, 문제 있는 약 카드 안(또는 '약 추가하기' 위)에도 같은 안내를 띄웁니다
      for (const [it, m] of perItem) document.getElementById(`${it.key}-err`)?.replaceChildren(errNode([m]));
      if (!o.items.length) document.getElementById("add-err")?.replaceChildren(errNode(errors));
      // 문제가 있는 첫 곳으로 이동합니다: 약이 없으면 '약 추가하기', 이름이 비었으면 그 칸, 제품을 안 골랐으면 그 약 카드
      const noName = o.items.find((it) => !it.drug_name.trim());
      const noPick = o.items.find((it) => it.drug_name.trim() && !it.selected);
      const flash = (el) => { if (!el) return; el.classList.remove("flash"); void el.offsetWidth; el.classList.add("flash"); setTimeout(() => el.classList.remove("flash"), 2200); };
      if (!o.items.length) { const b = document.getElementById("add-err"); if (b) { glideTo(b, { block: "center" }); flash(document.getElementById("add-item-btn")); } }
      else if (noName) {
        const inp = document.getElementById(`${noName.key}-drug_name`);
        if (inp) { glideTo(document.getElementById(`${noName.key}-err`) || inp, { block: "center" }); flash(inp); setTimeout(() => inp.focus({ preventScroll: true }), 450); }
      } else if (noPick) { const c = document.getElementById(`${noPick.key}-card`); if (c) { glideTo(c, { block: "center" }); flash(c); } }
      result.replaceChildren(h("div", { class: "notice err", role: "alert" }, icon("alert"), h("div", null, h("b", null, "확인이 필요해요"), errors.map((m) => h("span", null, m)))));
      return;
    }
    if (submitting) return; // 처리 중에는 다시 제출되지 않게
    submitting = true;
    submitBtn.disabled = true;
    result.replaceChildren();
    // 단계 표시는 실제 API 호출이 끝날 때마다 바뀝니다(저장 → 운전 주의 분석 → AI 가이드 생성).
    const pg = openProgress({
      steps: [
        { label: "업로드 문서 확인", detail: "올린 문서와 확인하신 약 목록을 점검하고 있어요." },
        { label: "OCR 및 의약품 정보 매칭", detail: "확인한 약과 제품 정보를 맞춰 저장하는 중이에요." },
        { label: "의약품 주의사항 분석", detail: "공식 자료에서 운전 관련 주의사항을 찾는 중이에요.", slow: [[20, "자료가 많은 약은 조금 더 걸려요. 계속 분석하고 있어요."]] },
        { label: "LLM 맞춤형 가이드 생성", detail: "AI가 쉬운 설명을 작성하는 중이에요. 보통 수십 초 걸려요.",
          slow: [[15, "AI 응답을 기다리고 있어요. 아직 처리 중이에요."], [40, "평소보다 오래 걸리고 있어요. 창을 닫지 말고 조금만 더 기다려 주세요."]] },
        { label: "결과 표시", detail: "결과 화면을 준비하는 중이에요." },
      ],
      onRetry: () => { submitting = false; submit(); },
      onClose: () => { submitting = false; submitBtn.disabled = false; },
    });
    try {
      pg.set(0);
      // 사진 없이 직접 입력한 약도 여기서 저장해야 가이드에 쓸 수 있습니다.
      pg.set(1);
      const confirmed = o.items.map(toConfirmedItem);
      let saved;
      try { saved = await confirmOcrItems(o.sessionId, { confirmed_items: confirmed }); }
      finally {
        confirmed.forEach((c, i) => { if (c.medication_id) o.items[i].medication_id = c.medication_id; });
        keepScan();
      }
      pg.set(2);
      const analysis = await analyzeDriving(o.items.map((it) => it.selected));
      pg.set(3);
      const guide = await generateGuide({ medication_ids: saved.medication_ids });
      // 가이드 응답에는 의료기관·처방일이 없어서, 확인 화면에서 본 값을 요약에 합칩니다.
      guide.prescription_summary = { ...(guide.prescription_summary || {}), hospital_name: o.hospital_name.trim() || undefined, prescribed_date: o.prescribed_date || undefined, otc: o.otc || undefined };
      state.analysis = analysis;
      state.guide = guide;
      o.done = true; // 결과까지 마쳤으니 "돌아가기" 버튼을 띄우지 않습니다
      keepScan(); // 제출한 1차 확인 내용은 저장소에서 지움
      persistResult(); // 새로고침하거나 껐다 켜도 결과를 다시 볼 수 있게 기억
      await pg.finish(); // 마지막 단계를 보여 준 뒤 결과 화면으로 자연스럽게 전환
      location.hash = `#/guide/${encodeURIComponent(guide.guide_id)}`;
      await settleRoute("guide");
      pg.close();
      submitting = false;
    } catch (e) {
      const msg = e instanceof NotReadyError ? e.message : (e instanceof ApiError ? e.message : "제출하지 못했어요.");
      result.replaceChildren(
        e instanceof NotReadyError ? prepNotice(e) : errorNotice(e instanceof ApiError ? e.message : "제출하지 못했어요."),
        h("p", { class: "muted small" }, "입력하신 내용은 그대로 남아 있어요. 고친 뒤 다시 제출할 수 있어요."));
      pg.fail(e instanceof NotReadyError ? { reason: e.reason || msg } : { message: msg });
    }
  }
  submitBtn.addEventListener("click", submit);

  /* ---- 화면 ---- */
  /* ---- 올린 사진: 오른쪽 위 ✕로 빼고, 옆의 + 버튼으로 참고용 사진을 더 붙입니다 ---- */
  const thumbsBox = h("div", { class: "thumbs" });
  // 사진을 더하거나 뺐으면 '사진 다시 인식하기'가 나타납니다 (지금 사진 전체를 다시 읽어 약 목록을 새로 만듭니다)
  let imagesChanged = false, rereading = false;
  const reBtn = h("button", { class: "btn secondary reocr-btn", type: "button", hidden: true }, icon("search"), "사진 다시 인식하기");
  const reMsg = h("div", { "aria-live": "polite" });
  async function reocr() {
    if (rereading) return;
    const files = o.images.filter((im) => im.file).map((im) => im.file);
    if (!files.length) { toast("다시 인식할 사진이 없어요."); return; }
    if (!confirm("지금 사진으로 다시 인식할까요? 지금 고친 약 정보와 고른 제품은 새 인식 결과로 바뀌어요.")) return;
    rereading = true; reBtn.disabled = true; reMsg.replaceChildren();
    const pg = openProgress({
      title: "사진을 다시 읽고 있어요",
      steps: [
        { label: "업로드 문서 확인", detail: "올린 사진을 확인했어요." },
        { label: "OCR 및 의약품 정보 매칭", detail: "사진 속 글자를 읽고 약 정보를 찾는 중이에요.", slow: [[12, "사진이 많거나 글자가 작으면 조금 더 걸려요. 계속 읽고 있어요."]] },
        { label: "확인 화면 표시", detail: "인식 결과 확인 화면을 준비하는 중이에요." },
      ],
      onRetry: () => { rereading = false; reocr(); },
      onClose: () => { rereading = false; reBtn.disabled = false; },
    });
    pg.set(1);
    try {
      const r = await uploadOcr(files, o.documentType || "PRESCRIPTION");
      state.ocr = ocrFromResponse(r, o.images, o.documentType || "PRESCRIPTION");
      await pg.finish();
      window.dispatchEvent(new HashChangeEvent("hashchange")); // 같은 화면을 새 결과로 다시 그립니다
      await settleRoute("scan");
      pg.close(); rereading = false;
    } catch (e) {
      const msg = e instanceof NotReadyError ? e.message : (e instanceof ApiError ? e.message : "다시 인식하지 못했어요.");
      reMsg.replaceChildren(e instanceof NotReadyError ? prepNotice(e) : errorNotice(msg));
      pg.fail(e instanceof NotReadyError ? { reason: e.reason || msg } : { message: msg });
    }
  }
  reBtn.addEventListener("click", reocr);
  const addInput = h("input", { type: "file", accept: "image/jpeg,image/png,image/webp", multiple: true, class: "sr", tabindex: "-1", "aria-label": "사진 추가" });
  addInput.addEventListener("change", () => {
    const room = Math.max(0, MAX_FILES - o.images.length), picked = [...addInput.files];
    if (picked.length > room) toast(`최대 ${MAX_FILES}장까지 올릴 수 있어요.`);
    for (const f of picked.slice(0, room)) o.images.push({ name: f.name, isPdf: false, file: f, url: URL.createObjectURL(f) });
    addInput.value = "";
    if (room && picked.length) { imagesChanged = true; paintThumbs(); }
  });
  function paintThumbs() {
    thumbsBox.replaceChildren(...o.images.map((im, i) => h("div", { class: "thumb" },
      im.isPdf ? h("div", { class: "pdf" }, icon("doc"), h("span", { class: "small" }, im.name))
        : h("button", { class: "thumb-open", type: "button", "aria-label": `올린 사진 ${i + 1} 크게 보기`, onclick: () => openImageViewer(o.images, i) },
          h("img", { decoding: "async", src: im.url, alt: `올린 사진 ${i + 1}` }), h("span", { class: "thumb-zoom", "aria-hidden": "true" }, icon("search"))),
      h("button", { class: "thumb-x", type: "button", "aria-label": `사진 ${i + 1} 삭제`, title: "사진 삭제",
        onclick: () => { if (im.url) URL.revokeObjectURL(im.url); o.images.splice(i, 1); imagesChanged = true; paintThumbs(); } }, icon("x")))),
      o.images.length < MAX_FILES ? h("button", { class: "thumb thumb-add", type: "button", "aria-label": "사진 추가하기", onclick: () => addInput.click() }, h("span", { "aria-hidden": "true" }, "+"), h("span", { class: "small" }, "사진 추가")) : null,
      addInput);
    reBtn.hidden = !imagesChanged;
    keepScan(); // 새로고침해도 입력 내용과 사진이 남게
  }
  paintThumbs();
  const q = o.quality;
  const noName = !o.notReady && !o.items.length;
  const blurry = !!(q && (q.retake_recommended || q.status !== "OK"));
  paintItems();
  // 제출하기 버튼이 스크롤로 화면 밖에 나가면, 화면 아래에 떠 있는 제출 버튼을 보여 줍니다.
  const floatSubmit = h("button", { class: "btn float-submit", type: "button", hidden: true, onclick: () => submitBtn.click() }, "제출하기");
  // 맨 아래(약 추가하기 밑)에도 같은 제출 버튼을 둡니다. 위·아래 제출 버튼 중 하나라도 보이면 떠 있는 버튼은 숨깁니다.
  const bottomSubmit = h("button", { class: "btn lg shot-submit", type: "button", onclick: () => submitBtn.click() }, "제출하기");
  const seen = new Map();
  if ("IntersectionObserver" in window) {
    const io = new IntersectionObserver((entries) => {
      for (const e of entries) seen.set(e.target, e.isIntersecting);
      floatSubmit.hidden = !submitBtn.isConnected || [...seen.values()].some(Boolean);
    });
    io.observe(submitBtn); io.observe(bottomSubmit);
  }
  new MutationObserver(() => { floatSubmit.disabled = bottomSubmit.disabled = submitBtn.disabled; }).observe(submitBtn, { attributes: true, attributeFilter: ["disabled"] });
  return h("div", { class: "stack" },
    floatSubmit,
    h("header", { class: "page-head" },
      h("div", null, h("h1", null, "1차 확인"),
        h("p", { class: "sub" }, "올린 사진과 비교하면서 인식된 내용을 확인하고, 틀린 곳은 직접 고쳐 주세요."))),
    h("div", { class: "shotbar" },
    thumbsBox,
    submitBtn),
    h("div", { class: "stack", style: "gap:8px" }, reBtn, reMsg),
    result,
    o.images.some((im) => im.url) ? h("p", { class: "muted small" }, "사진을 누르면 크게 볼 수 있어요.") : null,
    o.notReady ? prepNotice(o.notReady, []) : null,
    o.notReady ? h("p", { class: "muted small" }, "사진을 보면서 아래에 직접 입력해 주세요.") : null,
    // 안내가 둘 다 나와도 "다시 촬영하기"는 하나만: 사진 품질 안내가 있으면 그쪽(아래)에, 없으면 이름 안내에 둡니다.
    noName
      ? h("div", { class: "notice", role: "note" }, icon("camera"),
        h("div", null, h("b", null, "약 이름을 읽지 못했어요"),
          "의약품 상자라면 제품명이 크게 보이는 면을 가까이에서 밝게 찍어 다시 올려 주세요. 아니면 아래 ‘제품 찾기’에 약 이름을 입력해 추가할 수 있어요.",
          blurry ? null : h("div", { class: "actions" }, h("a", { class: "btn secondary", href: "#/?retake" }, "다시 촬영하기"))))
      : null,
    blurry
      ? h("div", { class: "notice drive", role: "alert" }, icon("camera"),
        h("div", null, h("b", null, "사진이 흐리거나 읽기 어려워요"), q.message || "밝은 곳에서 문서 전체가 보이게 다시 촬영해 주세요.", h("div", { class: "actions" }, h("a", { class: "btn secondary", href: "#/?retake" }, "다시 촬영하기"))))
      : null,
    o.typeMessage ? h("div", { class: "notice", role: "note" }, icon("alert"), h("div", null, o.typeMessage)) : null,
    (o.notices || []).length ? h("section", { class: "card stack", "aria-labelledby": "nt-h" },
      h("div", { class: "row" }, h("h2", { id: "nt-h" }, "약봉투 안내문구"), srcLabel("ocr")),
      h("ul", { style: "margin:0;padding-left:20px" }, o.notices.map((t) => h("li", null, t))),
      h("p", { class: "muted small" }, "사진에서 읽은 문구 그대로예요. 결과 화면의 증상 안전수칙에도 함께 보여 드려요.")) : null,
    h("p", { class: "disclaimer" }, "읽지 못한 항목은 '미확인'으로 비워 두었어요. 임의로 채우지 않으니 약봉투와 비교해 확인해 주세요."),
    // 처방전·약봉투는 의료기관이 안 읽혀도 처방 정보 칸을 보여 줍니다(직접 적을 수 있게). 일반 의약품 사진만 감춥니다.
    showMeta ? h("section", { class: "card stack", "aria-labelledby": "meta-h" },
      h("div", { class: "row" }, h("h2", { id: "meta-h" }, "처방 정보"), srcLabel("ocr")),
      countEl,
      h("div", { style: "display:flex;flex-wrap:wrap;gap:14px 28px;align-items:flex-start" },
        h("div", { class: "field" }, h("label", { for: "hosp" }, "처방 의료기관"),
          h("input", { id: "hosp", class: "input fit", style: `width:calc(${fitCh(o.hospital_name || "미확인")}ch + 24px)`, value: o.hospital_name, placeholder: "미확인", oninput: (e) => { o.hospital_name = e.target.value; fitWidth(e.target); } })),
        h("div", { class: "field" }, h("label", { for: "pdate" }, "처방일"),
          h("input", { id: "pdate", class: "input fit date", type: "date", value: o.prescribed_date, onclick: (e) => { try { e.target.showPicker(); } catch { /* 지원 안 하면 기본 동작 */ } }, oninput: (e) => { o.prescribed_date = e.target.value; } })))) : countEl, // 처방 정보 칸이 없을 땐 개수만 따로 보여 줍니다
    itemsBox,
    h("div", { id: "add-err", "aria-live": "assertive" }),
    h("p", { class: "muted small" }, "약 인식이 안 되었다면 아래 버튼으로 약을 직접 추가해 주세요."),
    h("button", { id: "add-item-btn", class: "btn secondary", type: "button", onclick: () => { o.items.push(blankItem()); paintItems(); } }, "+ 약 추가하기"),
    bottomSubmit,
    h("button", { class: "btn ghost to-top", type: "button", onclick: () => glideTo(0) }, "↑ 맨 위로 올라가기"),
    h("a", { class: "btn ghost", href: "#/" }, "처음으로 돌아가기"),
  );
}
