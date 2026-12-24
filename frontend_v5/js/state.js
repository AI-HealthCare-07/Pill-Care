// 화면 사이에서 잠깐 공유하는 값. 처방 결과의 원본은 서버 DB에 있고(사용자가 폐기하면 삭제),
// 새로고침했을 때 다시 불러오지 않도록 이 탭의 sessionStorage에만 잠깐 둡니다. (탭을 닫으면 사라짐)
const RESULT_KEY = "pc-result";
const read = (area, key) => { try { return JSON.parse(window[area].getItem(key) || "null"); } catch { return null; } };

export const state = {
  ocr: null,        // 1차 확인 화면의 작업 데이터 (아래 ocrFromResponse / manualOcr 참고)
  analysis: null,   // POST /analysis/driving-cautions 응답
  guide: null,      // POST /guides/generate 응답
  chatSessionId: null,
  chatGuideId: null, // chatSessionId가 속한 가이드. 가이드가 바뀌면 새 대화로 시작합니다.
  chatSelected: null, // AI 상담에서 고른 "상담할 약" (같은 가이드 상담 안에서만 유지)
  card: { meds: [], allergies: [], symptoms: [], candidates: [], removed: [], dismissed: [], savedId: null, savedAt: null, savedLife: null, prefilled: false, rxId: null }, // 진료 질문지. savedId·savedAt = 지금 보고 있는 저장한 질문지, savedLife = 그 질문지에 저장된 생활 습관. candidates = 복용약 후보(내 정보·검색), removed = 사용자가 질문지에서 뺀 약(다시 자동으로 담지 않음)
};

// 한 번에 올릴 수 있는 사진 수 (서버 UPLOAD_MAX_FILES와 같게)
export const MAX_FILES = 5;

// 질문지에 저장하는 글 모양(공백 정리, 60자). 담긴 항목인지 비교할 때도 같은 모양으로 바꿔서 봅니다.
export const cardText = (text) => String(text || "").replace(/\s+/g, " ").trim().slice(0, 60);

// 진료 질문지(#/questions)에 항목 추가. 챗봇·가이드·내 정보·직접 입력 어디서든 같은 함수를 씁니다.
// kind: meds | allergies | symptoms, from: user | chat | guide | me | search
export const CARD_KINDS = { meds: "복용 중인 약", allergies: "알러지", symptoms: "증상" };
export function addToCard(kind, text, from = "user") {
  const t = cardText(text);
  const list = state.card[kind];
  if (!t || !list) return false;
  if (list.some((x) => x.text === t)) return false; // 중복 방지
  if (kind === "meds") state.card.removed = state.card.removed.filter((x) => x !== t); // 사용자가 직접 다시 넣은 약
  else state.card.dismissed = state.card.dismissed.filter((x) => x !== `${kind}:${t}`);
  list.push({ text: t, from });
  cardChanged();
  return true;
}

// 처방 결과·AI 상담에서 나온 약은 질문지의 "복용 중인 약"에 자동으로 담습니다. (사용자가 뺀 약은 다시 담지 않아요)
// rx = 약이 나온 처방(가이드) id. 새 처방이 오면 이전 처방에서 담긴 약·후보를 비우고 새 처방 약만 남깁니다. (내 정보·복약 기록 약은 그대로)
export function autoAddMed(text, from, rx = null) {
  const t = cardText(text);
  const c = state.card;
  if (rx != null) {
    rx = String(rx);
    if (c.rxId && c.rxId !== rx) {
      c.meds = c.meds.filter((x) => !x.rx || x.rx === rx);
      c.candidates = c.candidates.filter((x) => !x.rx || x.rx === rx);
      c.removed = [];
      cardChanged();
    }
    c.rxId = rx;
  }
  if (!t || c.meds.some((x) => x.text === t) || c.removed.includes(t)) return false;
  c.candidates = c.candidates.filter((x) => x.text !== t); // 후보에 있던 약이면 후보에서 옮김
  c.meds.push(rx != null ? { text: t, from, rx } : { text: t, from });
  cardChanged();
  return true;
}
// 내 정보에서 가져오는 알러지·증상을 질문지에 자동으로 담습니다. 사용자가 뺀 항목은 다시 담지 않아요.
export function autoAddInfo(kind, text, from) {
  const t = cardText(text);
  if (!t || state.card.dismissed.includes(`${kind}:${t}`)) return false;
  return addToCard(kind, t, from);
}
export function dismissInfo(kind, text) {
  const d = state.card.dismissed, k = `${kind}:${text}`;
  if (!d.includes(k)) d.push(k);
}
// 질문지에서 약을 뺍니다. 지우지 않고 "후보 약"으로 내려놓아 다시 눌러 넣을 수 있고, 새 처방·상담이 와도 자동으로 되돌리지 않습니다.
export function removeMed(index) {
  const c = state.card;
  const [it] = c.meds.splice(index, 1);
  if (!it) return;
  if (!c.removed.includes(it.text)) c.removed.push(it.text);
  if (!c.candidates.some((x) => x.text === it.text)) c.candidates.push({ text: it.text, from: it.from, ...(it.rx ? { rx: it.rx } : {}) });
  cardChanged();
}

// 내 약에서 삭제한 약: 질문지의 약 목록·후보에서도 완전히 뺍니다 (나중에 다시 등록하면 자동으로 담길 수 있게 '뺀 약' 기록도 지웁니다).
export function forgetMed(name) {
  const c = state.card, t = cardText(name);
  if (!t) return;
  c.meds = c.meds.filter((x) => x.text !== t);
  c.candidates = c.candidates.filter((x) => x.text !== t);
  c.removed = c.removed.filter((x) => x !== t);
  cardChanged();
}

// 복용약 후보: 내 정보·검색에서 알게 된 약 이름. 질문지에는 사용자가 골라서 넣습니다.
export function addCandidate(text, from) {
  const t = cardText(text);
  const c = state.card;
  if (!t || c.candidates.some((x) => x.text === t) || c.meds.some((x) => x.text === t)) return false;
  c.candidates.push({ text: t, from });
  if (c.candidates.length > 12) c.candidates.splice(0, c.candidates.length - 12); // 찾아본 약이 끝없이 쌓이지 않게 최근 12개만
  cardChanged();
  return true;
}

// 후보에서 뺍니다. 질문지에서 뺐던 약이면 '뺀 약' 기록(removed)이 남아 있어 자동으로 다시 담기지 않습니다.
export function dropCandidate(text) {
  state.card.candidates = state.card.candidates.filter((x) => x.text !== text);
}
export function clearCandidates() {
  state.card.candidates = [];
}

// 로그인·로그아웃·비회원 시작으로 사용자가 바뀌면 질문지를 비웁니다.
// (앞 사용자의 약·증상이 남아 보이거나, 앞 사용자가 저장한 질문지 번호로 "수정"을 보내 404가 나는 것을 막습니다)
export function resetCard() {
  Object.assign(state.card, { meds: [], allergies: [], symptoms: [], candidates: [], removed: [], dismissed: [], savedId: null, savedAt: null, savedLife: null, prefilled: false, rxId: null });
  state.savedSheets = 0;
  // 계정이 바뀌면 앞 사람의 상담 대화·고른 약도 이어 쓰지 않습니다.
  state.chatSessionId = null; state.chatGuideId = null; state.chatSelected = null;
  cardChanged();
}

export const cardCount = () => Object.keys(CARD_KINDS).reduce((n, k) => n + state.card[k].length, 0);
// 질문지 항목 수가 바뀌면 알립니다. (모바일 플로팅 버튼의 개수 표시를 갱신)
export const cardChanged = () => window.dispatchEvent(new Event("card-change"));

export const DOC_TYPES = [
  ["PRESCRIPTION", "처방전"],
  ["PILL_ENVELOPE", "약봉투"],
  ["DRUG_PACKAGE", "의약품 포장지"],
  ["OTHER", "기타"],
];

export function persistResult() {
  const { guide, analysis } = state;
  if (!guide || !guide.guide_id) return;
  try { sessionStorage.setItem(RESULT_KEY, JSON.stringify({ guide, analysis })); } catch { /* 무시 */ }
}
export function forgetResult() {
  try { sessionStorage.removeItem(RESULT_KEY); sessionStorage.removeItem("pc-last-guide"); } catch { /* 무시 */ }
  state.guide = null;
  state.analysis = null;
  // 폐기한 처방에서 담긴 약은 질문지에서도 뺍니다.
  const c = state.card;
  c.meds = c.meds.filter((x) => !x.rx); c.candidates = c.candidates.filter((x) => !x.rx); c.removed = []; c.rxId = null;
  cardChanged();
}
// 목록에서 처방 결과 하나를 폐기했을 때: 지금 들고 있는 결과면 전부 비우고, 아니면 그 처방에서 담긴 약만 뺍니다.
export function forgetGuide(id) {
  id = String(id);
  if (state.guide && String(state.guide.guide_id) === id) { forgetResult(); return; }
  const c = state.card;
  c.meds = c.meds.filter((x) => x.rx !== id); c.candidates = c.candidates.filter((x) => x.rx !== id);
  cardChanged();
}
// 새로고침한 경우: 이 탭에서 받아 둔 결과를 되살립니다.
{
  const r = read("sessionStorage", RESULT_KEY);
  if (r && r.guide) { state.guide = r.guide; state.analysis = r.analysis || null; }
}

let keySeq = 0;
export function blankItem() {
  return {
    key: `i${++keySeq}`, index: null, medication_id: null, raw: "", drug_name: "", strength: "",
    dose_per_time: "", dose_per_time_max: null, dose_unit: "", times_per_day: "", times_per_day_max: null,
    route: "", total_days: "", condition_text: "", daily_max: "", cautions: [],
    unconfirmed: [], match_status: "UNMATCHED", candidates: [], selected: null,
    ocr_confidence: null, possible_repeat: false,
  };
}

function normItem(it, i) {
  const pd = it.prescribed_dosage || {};
  const cands = it.candidates || [];
  const auto = it.match_status === "AUTO_MATCHED" || it.match_status === "CONFIRMED";
  const v = (x) => (x == null ? "" : x);
  return {
    ...blankItem(),
    index: it.item_index ?? i, medication_id: it.medication_id ?? null, raw: it.raw_ocr_text || "",
    drug_name: v(it.drug_name), strength: v(it.strength),
    dose_per_time: v(pd.dose_per_time), dose_per_time_max: pd.dose_per_time_max ?? null, dose_unit: v(pd.dose_unit),
    times_per_day: v(pd.times_per_day), times_per_day_max: pd.times_per_day_max ?? null,
    route: v(pd.route), total_days: v(pd.total_days), condition_text: v(pd.condition_text),
    unconfirmed: it.unconfirmed_fields || [],
    match_status: it.match_status || "UNMATCHED", candidates: cands,
    // 자동 일치했거나, 후보가 하나뿐이면 그 제품을 자동으로 선택합니다. (후보가 여러 개면 사용자가 고릅니다)
    selected: cands[0] && (auto || cands.length === 1) ? cands[0].item_seq : null,
  };
}

// OCR 성공 응답 → 1차 확인 화면 데이터
export function ocrFromResponse(r, images, documentType) {
  const meta = r.extracted_metadata || {};
  const items = (r.extracted_items || []).map(normItem);
  // 처방 의료기관이 읽히지 않았으면(일반 의약품 사진 등) 처방 정보(의료기관·처방일)는 보여 주지 않고 약만 확인합니다.
  const otc = !meta.hospital_name;
  return {
    otc,
    sessionId: r.session_id, documentType, images, notReady: null,
    quality: r.image_quality || null,
    hospital_name: meta.hospital_name || "", prescribed_date: meta.prescribed_date || "", confidence: meta.ocr_confidence ?? null,
    items,
  };
}

// OCR을 쓸 수 없을 때: 사진을 보면서 직접 입력하는 빈 확인 화면
export function manualOcr(images, documentType, notReadyError) {
  return {
    otc: true, sessionId: null, documentType, images, notReady: notReadyError, quality: null,
    hospital_name: "", prescribed_date: "", confidence: null, items: [blankItem()],
  };
}

const num = (x) => (x === "" || x == null || Number.isNaN(Number(x)) ? null : Number(x));
export const toNum = num;

// 서버에는 1일 최대 복용량을 담을 칸이 아직 없어서, "복용 조건" 한 칸에 합쳐 저장합니다 (300자 제한).
export function composeCondition(it) {
  const parts = [it.condition_text.trim(), it.daily_max.trim() && `1일 최대 ${it.daily_max.trim()}`].filter(Boolean);
  return parts.length ? parts.join(" / ").slice(0, 300) : null;
}

// 확인 화면의 항목 → confirmOcrItems()의 confirmed_items 원소
export function toConfirmedItem(it, i) {
  return {
    item_index: it.index ?? i, selected_item_seq: it.selected, drug_name: it.drug_name.trim(),
    medication_id: it.medication_id, drug_id: ((it.candidates || []).find((c) => c.item_seq === it.selected) || {}).drug_id,
    prescribed_dosage: {
      dose_per_time: num(it.dose_per_time), dose_per_time_max: it.dose_per_time_max,
      dose_unit: it.dose_unit.trim() || null, times_per_day: num(it.times_per_day), times_per_day_max: it.times_per_day_max,
      route: it.route.trim() || null, total_days: num(it.total_days), condition_text: composeCondition(it),
    },
    user_confirmed: true,
  };
}

// 개인 처방 복용법 원문 문자열 (가이드 생성 요청용). 입력한 값만 사용하고 임의로 채우지 않습니다.
export function dosageRaw(it) {
  const parts = [];
  if (it.dose_per_time !== "") parts.push(`1회 ${it.dose_per_time}${it.dose_unit || ""}`);
  if (it.times_per_day !== "") parts.push(`1일 ${it.times_per_day}회`);
  if (it.route) parts.push(it.route);
  if (it.condition_text) parts.push(it.condition_text);
  return parts.length ? parts.join(", ") : null;
}

/* ---- 1차 확인 화면: 새로고침해도 그대로 ----
   건강 정보라 처방 결과와 같이 이 탭의 sessionStorage에만 둡니다(탭을 닫으면 사라짐).
   사진은 줄여서 글자(data URL)로 담고, 용량이 넘치면 입력 내용만 남깁니다. */
const SCAN_KEY = "pc-scan";
const PHOTO_MAX_SIDE = 1600;

const readDataUrl = (blob) => new Promise((ok, fail) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = () => fail(r.error); r.readAsDataURL(blob); });
async function encodePhoto(file) {
  if (file.type === "application/pdf") return readDataUrl(file);
  const bmp = await createImageBitmap(file);
  const scale = Math.min(1, PHOTO_MAX_SIDE / Math.max(bmp.width, bmp.height));
  const c = document.createElement("canvas");
  c.width = Math.round(bmp.width * scale); c.height = Math.round(bmp.height * scale);
  c.getContext("2d").drawImage(bmp, 0, 0, c.width, c.height);
  bmp.close();
  return c.toDataURL("image/jpeg", 0.85);
}
function decodePhoto({ name, isPdf, data }) {
  const [head, body] = data.split(",");
  const type = head.slice(5, head.indexOf(";"));
  const file = new File([Uint8Array.from(atob(body), (ch) => ch.charCodeAt(0))], name, { type });
  return { name, isPdf, data, file, url: isPdf ? null : URL.createObjectURL(file) };
}

export function forgetScan() {
  state.ocr = null;
  try { sessionStorage.removeItem(SCAN_KEY); } catch { /* 무시 */ }
}
function writeScan() {
  const o = state.ocr;
  if (!o) return;
  try {
    if (o.done) { sessionStorage.removeItem(SCAN_KEY); return; } // 제출을 마친 내용은 남기지 않음
    const nr = o.notReady && { reason: o.notReady.reason, what: o.notReady.what };
    const json = (images) => JSON.stringify({ ...o, notReady: nr, images });
    try {
      sessionStorage.setItem(SCAN_KEY, json(o.images.filter((im) => im.data).map(({ name, isPdf, data }) => ({ name, isPdf, data }))));
    } catch {
      sessionStorage.setItem(SCAN_KEY, json([]));
    }
  } catch { /* 저장소를 못 쓰면 메모리에만 */ }
}
// 입력 내용은 바로, 사진은 변환이 끝나는 대로 저장합니다.
export async function keepScan() {
  const o = state.ocr;
  if (!o) return;
  writeScan();
  for (const im of o.images) {
    if (!im.data && im.file) { try { im.data = await encodePhoto(im.file); } catch { /* 못 읽는 사진은 건너뜀 */ } }
  }
  writeScan();
}
window.addEventListener("pagehide", writeScan); // 새로고침 직전에 고친 내용까지 저장
{
  const o = read("sessionStorage", SCAN_KEY);
  if (o && Array.isArray(o.items)) {
    o.images = (o.images || []).flatMap((im) => { try { return [decodePhoto(im)]; } catch { return []; } });
    keySeq = o.items.reduce((n, it) => Math.max(n, Number(String(it.key).slice(1)) || 0), 0); // 새로 추가하는 약의 번호가 겹치지 않게
    state.ocr = o;
  }
}
