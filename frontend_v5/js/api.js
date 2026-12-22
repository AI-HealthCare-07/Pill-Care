// 백엔드 호출은 전부 이 파일에서만 합니다. 기준: 「03_필케어_API명세서」 (/api/v1, 같은 도메인 + 프록시 전제)
//
// 인증: 모든 API는 로그인 토큰(Authorization: Bearer)이 필요합니다. 비회원은 "로그인 없이 시작"(필수 동의 후 POST /auth/demo)으로 임시 토큰을 받습니다.
// 서버/DB/AI 연결 문제(서버 꺼짐, API 미구현, 5xx)는 NotReadyError → 화면에는 "준비중입니다. (구체적 원인)"으로 보여줍니다.
// 그 외(입력 오류, 401, 409 등)는 ApiError → 사용자가 고칠 수 있는 오류 메시지로 보여줍니다.

const BASE = "/api/v1";

export class NotReadyError extends Error {
  constructor(what, reason) { super(`준비중입니다. (${reason})`); this.name = "NotReadyError"; this.what = what; this.reason = reason; }
}
export class ApiError extends Error {
  constructor(message, status, data) { super(message); this.name = "ApiError"; this.status = status; this.data = data; }
}

const run = (name, args, real) => real(...args);

/* ---------- 저장소(실패해도 동작) ---------- */
const store = {
  get(area, k) { try { return window[area].getItem(k); } catch { return null; } },
  set(area, k, v) { try { window[area].setItem(k, v); } catch { /* 무시 */ } },
  del(area, k) { try { window[area].removeItem(k); } catch { /* 무시 */ } },
};

/* ---------- 인증 상태 ----------
   access_token은 이 탭의 sessionStorage에만 보관합니다. 만료되면 HttpOnly 쿠키의 refresh token으로 /auth/token/refresh를 한 번 시도합니다. */
let accessToken = null;
let accessExp = 0;
(() => {
  try {
    const t = JSON.parse(store.get("sessionStorage", "pc-token") || "null");
    if (t && t.exp > Date.now()) { accessToken = t.token; accessExp = t.exp; } else store.del("sessionStorage", "pc-token");
  } catch { /* 무시 */ }
})();

const listeners = new Set();
// reason = "expired"면 토큰만 만료된 것이라 사용자는 그대로입니다. (로그인·로그아웃·비회원 시작은 reason 없음)
const notify = (reason) => listeners.forEach((fn) => fn(reason));

// 만료됐거나 서버가 거절한 토큰은 버려서, 이후 요청이 만료된 토큰으로 계속 실패하지 않게 합니다.
function dropToken() {
  if (!accessToken) return;
  accessToken = null;
  accessExp = 0;
  store.del("sessionStorage", "pc-token");
  notify("expired");
}

// 서버가 expires_in을 주지 않아서 JWT의 exp를 읽습니다. 읽지 못하면 10분으로 봅니다.
function expOf(token) {
  try {
    const b64 = token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
    const exp = JSON.parse(atob(b64)).exp;
    if (exp) return exp * 1000;
  } catch { /* 무시 */ }
  return Date.now() + 10 * 60 * 1000;
}
function setToken(token, isDemo) {
  accessToken = token;
  accessExp = expOf(token);
  store.set("sessionStorage", "pc-token", JSON.stringify({ token, exp: accessExp }));
  if (isDemo) store.set("sessionStorage", "pc-guest", "1"); else store.del("sessionStorage", "pc-guest");
}
// 쿠키의 refresh token으로 새 access token을 받습니다. 실패하면 false.
async function refreshToken() {
  try {
    const res = await fetch(BASE + "/auth/token/refresh", { method: "POST", credentials: "same-origin" });
    if (!res.ok) return false;
    const data = await res.json();
    setToken(data.access_token, !!data.is_demo);
    return true;
  } catch { return false; }
}

export const auth = {
  get loggedIn() { return !!accessToken; },
  // 질문지에 표시하는 사용자 이름. 로그인 후 /users/me의 이름, 없으면 이메일 아이디 부분.
  get displayName() { return store.get("sessionStorage", "pc-name") || ""; },
  // 비회원(로그인 없이 시작)으로 이용 중인지
  get guest() { return this.loggedIn && store.get("sessionStorage", "pc-guest") === "1"; },
  get entered() { return this.loggedIn; },
  onChange(fn) { listeners.add(fn); },
  // "로그인 없이 시작": 필수 동의를 받은 뒤 임시(비회원) 계정을 만들고 토큰을 받습니다. 동의 내용(consents)도 함께 보냅니다.
  async startGuest(consents) {
    const data = await request("/auth/demo", { method: "POST", body: { consents }, what: "로그인 없이 시작" });
    setToken(data.access_token, true);
    store.del("sessionStorage", "pc-name");
    notify();
  },
  async logout() {
    try { await fetch(BASE + "/auth/logout", { method: "POST", credentials: "same-origin" }); } catch { /* 서버가 꺼져 있어도 이 기기에서는 로그아웃 */ }
    accessToken = null;
    accessExp = 0;
    store.del("sessionStorage", "pc-token");
    store.del("sessionStorage", "pc-name");
    store.del("sessionStorage", "pc-guest");
    store.del("sessionStorage", "pc-last-guide");
    store.del("sessionStorage", "pc-result");
    notify();
  },
};

/* ---------- 공통 요청 ---------- */
const NO_SERVER = "백엔드 서버에 연결할 수 없습니다.";

// FastAPI(pydantic) 검증 오류는 영어 문장이라 그대로 보여 주지 않고 한글로 바꿉니다. (서버가 한글로 준 "Value error, …"는 그대로 사용)
const FIELD_NAMES = { email: "이메일", password: "비밀번호", name: "이름", keyword: "검색어", birth_year: "출생연도", guide_id: "가이드 번호", item_seq: "약 번호", question: "질문" };
function validationMessage(e) {
  const msg = String((e && e.msg) || "");
  if (/[가-힣]/.test(msg)) return msg.replace(/^Value error, /, "");
  const field = FIELD_NAMES[(e.loc || [])[e.loc.length - 1]] || "입력값";
  const n = e.ctx && (e.ctx.min_length ?? e.ctx.max_length ?? e.ctx.ge ?? e.ctx.le);
  switch (e.type) {
    case "string_too_short": return `${field}: ${n}글자 이상 입력해 주세요.`;
    case "string_too_long": return `${field}: ${n}글자 이하로 입력해 주세요.`;
    case "too_short": return `${field}: 하나 이상 선택해 주세요.`;
    case "missing": return `${field}: 입력해 주세요.`;
    case "int_parsing": case "int_type": case "int_from_float": return `${field}: 올바른 숫자를 입력해 주세요.`;
    case "greater_than_equal": case "less_than_equal": return `${field}: 입력 범위를 확인해 주세요.`;
    case "value_error": return /email/i.test(msg) ? "이메일 형식을 확인해 주세요." : `${field}: 값을 확인해 주세요.`;
    default: return `${field}: 값을 확인해 주세요.`;
  }
}

function messageFrom(data, status) {
  if (data) {
    if (typeof data.error_detail === "string") return data.error_detail;
    if (typeof data.detail === "string") return data.detail;
    if (Array.isArray(data.detail)) return data.detail.map(validationMessage).filter(Boolean).join("\n");
    const vals = Object.values(data).filter((v) => typeof v === "string");
    if (vals.length) return vals.join("\n"); // {"필드명": "메시지"} 형태
  }
  if (status === 401) return "로그인이 필요해요.";
  return "요청을 처리하지 못했어요.";
}

// noAuth: 로그인·가입처럼 토큰 없이 부르는 요청. 기존(게스트) 토큰을 보내지 않고, 401을 "토큰 거절"로 취급하지 않는다.
async function request(path, { method = "GET", body, query, form, what, blob = false, noAuth = false } = {}) {
  let url = BASE + path;
  if (query) {
    const qs = new URLSearchParams(Object.entries(query).filter(([, v]) => v != null && v !== ""));
    if ([...qs].length) url += "?" + qs;
  }
  if (!noAuth && accessToken && accessExp <= Date.now() && !(await refreshToken())) dropToken(); // 요청 전에 만료 확인
  const sentToken = !noAuth && !!accessToken;
  const send = () => {
    const headers = {};
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (accessToken && !noAuth) headers.Authorization = `Bearer ${accessToken}`;
    return fetch(url, { method, headers, credentials: "same-origin", body: form || (body !== undefined ? JSON.stringify(body) : undefined) });
  };

  let res;
  try {
    res = await send();
    // 토큰이 거절되면 refresh로 한 번만 다시 시도합니다.
    if (res.status === 401 && sentToken && (await refreshToken())) res = await send();
  } catch {
    throw new NotReadyError(what, NO_SERVER);
  }
  if (res.ok && blob) {
    const cd = res.headers.get("Content-Disposition") || "";
    const m = cd.match(/filename="?([^";]+)"?/);
    return { blob: await res.blob(), filename: m ? m[1] : "download" };
  }
  let data = null;
  try { data = await res.json(); } catch { /* 본문 없음 */ }
  if (res.ok) return data;

  if (res.status === 401 && sentToken) dropToken(); // 서버가 토큰을 거절 → 로그아웃 상태로 되돌림
  if (res.status === 502 || res.status === 504) throw new NotReadyError(what, NO_SERVER);
  // FastAPI 기본 404/405 = 서버에 이 주소의 API가 아직 없다는 뜻
  if ((res.status === 404 || res.status === 405) && data && (data.detail === "Not Found" || data.detail === "Method Not Allowed")) {
    throw new NotReadyError(what, "서버에 이 API가 아직 구현되지 않았습니다.");
  }
  if (res.status >= 500) {
    // 서버가 원인을 직접 알려 주면(error_detail) 그대로 보여 줍니다.
    if (data && typeof data.error_detail === "string") throw new NotReadyError(what, data.error_detail);
    throw new NotReadyError(what, `서버 내부 오류로 처리하지 못했습니다. (HTTP ${res.status}) DB 연결 등 서버 준비 상태를 확인해야 합니다.`);
  }
  throw new ApiError(messageFrom(data, res.status), res.status, data);
}

/* ================= 회원 ================= */
// 필수 동의 5개(TERMS, PRIVACY, SENSITIVE_HEALTH_INFO, AI_NOTICE, AGE_14_PLUS)가 모두 agreed여야 가입됩니다.
// 생활정보 활용 동의(LIFE_INFO_USE)도 가입·비회원 시작 때 함께 받습니다. (내 정보 화면에서는 다시 묻지 않아요)
export const REQUIRED_CONSENTS = ["TERMS", "PRIVACY", "SENSITIVE_HEALTH_INFO", "AI_NOTICE", "AGE_14_PLUS", "LIFE_INFO_USE"];
export const CONSENT_LABELS = {
  TERMS: "이용약관에 동의해요",
  PRIVACY: "개인정보 수집·이용에 동의해요",
  SENSITIVE_HEALTH_INFO: "민감정보(복약·건강 정보) 처리에 동의해요",
  AI_NOTICE: "AI가 만든 안내는 참고용이며 의료진 판단을 대신하지 않는다는 점을 확인했어요",
  AGE_14_PLUS: "만 14세 이상이에요",
  LIFE_INFO_USE: "생활정보를 수집하고 상담 질문지 만들기에 활용하는 것에 동의해요",
};
export async function signup({ email, password, name, birthYear, gender, consents }) {
  return request("/auth/signup", {
    method: "POST", what: "회원가입", noAuth: true,
    body: { email, password, name, birth_year: birthYear || undefined, gender: gender || undefined, consents },
  });
}
export async function login(email, password) {
  const data = await request("/auth/login", { method: "POST", what: "로그인", noAuth: true, body: { email, password } });
  setToken(data.access_token, false);
  store.del("sessionStorage", "pc-name");
  try {
    const me = await request("/users/me", { what: "내 정보 조회" });
    store.set("sessionStorage", "pc-name", String((me && me.name) || String(email).split("@")[0]));
  } catch { store.set("sessionStorage", "pc-name", String(email).split("@")[0]); }
  notify();
}

/* ================= 생활정보 ================= */
// 내 약: 확인(저장)된 복용 중인 약 목록 (GET /medications?active_only=true)
export const listMyMedications = () => run("listMyMedications", [], () => request("/medications", { query: { active_only: "true" }, what: "내 약 목록" }));
// 내 약 삭제 (DELETE /medications/{id})
export const deleteMyMedication = (id) => run("deleteMyMedication", [id], () =>
  request(`/medications/${encodeURIComponent(id)}`, { method: "DELETE", what: "내 약 삭제" }));
export const getProfile = () => run("getProfile", [], () => request("/users/me/profile", { what: "생활정보 조회" }));
export const putProfile = (body) => run("putProfile", [body], () =>
  request("/users/me/profile", { method: "PUT", body, what: "생활정보 저장" }));

/* ================= 비동기 작업 대기 =================
   OCR·가이드는 202로 바로 응답하고 백그라운드에서 처리합니다. status가 DONE/FAILED가 될 때까지 조회합니다. */
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function pollUntilDone(path, what, { tries = 40, ms = 1500 } = {}) {
  for (let i = 0; i < tries; i++) {
    const data = await request(path, { what });
    if (data.status === "DONE" || data.status === "FAILED") return data;
    await sleep(ms);
  }
  throw new NotReadyError(what, "처리가 오래 걸리고 있어요. 잠시 뒤에 다시 시도해 주세요.");
}

/* ================= OCR (문서 업로드 → 인식된 약 목록) ================= */
// 백엔드: POST /documents → GET /documents/{id} (상태) → GET /medications?document_id= 를
// 화면이 기대하던 한 덩어리({ session_id, extracted_items, ... })로 합쳐 돌려줍니다.
const orEmpty = (v) => (v == null ? null : v);
function toOcrItem(m, i) {
  const cands = (m.match_candidates || []).map((c) => ({ drug_id: c.drug_id, item_seq: c.item_seq, item_name: c.item_name, entp_name: c.entp_name }));
  if (m.drug && !cands.some((c) => c.item_seq === m.drug.item_seq)) {
    cands.unshift({ drug_id: m.drug.drug_id, item_seq: m.drug.item_seq, item_name: m.drug.item_name, entp_name: m.drug.entp_name });
  }
  const dose = { dose_per_time: orEmpty(m.dose_per_time), dose_per_time_max: orEmpty(m.dose_per_time_max), dose_unit: orEmpty(m.dose_unit),
    times_per_day: orEmpty(m.times_per_day), times_per_day_max: orEmpty(m.times_per_day_max), route: orEmpty(m.route),
    total_days: orEmpty(m.total_days), condition_text: orEmpty(m.condition_text) };
  return {
    medication_id: m.id, item_index: i, raw_ocr_text: m.prescription_text || m.raw_name, drug_name: m.raw_name, strength: "",
    prescribed_dosage: dose,
    unconfirmed_fields: ["dose_per_time", "times_per_day", "total_days"].filter((k) => dose[k] == null),
    match_status: m.match_status, candidates: cands,
  };
}
export const uploadOcr = (files, documentType) => run("uploadOcr", [files, documentType], async () => {
  const what = "이미지 인식(OCR)";
  const form = new FormData();
  files.forEach((f) => form.append("files", f));
  form.append("doc_type", documentType);
  const up = await request("/documents", { method: "POST", form, what });
  const docs = [];
  for (const d of up.documents) docs.push(await pollUntilDone(`/documents/${d.id}`, what));
  if (docs.every((d) => d.status === "FAILED")) {
    const why = docs.map((d) => d.ocr_result && d.ocr_result.error_message).find(Boolean);
    throw new NotReadyError(what, why || "사진에서 글자를 읽지 못했어요.");
  }
  const items = [];
  for (const d of docs.filter((x) => x.status === "DONE")) {
    const meds = await request("/medications", { query: { document_id: d.id }, what: "인식된 약 목록" });
    meds.forEach((m) => items.push(toOcrItem(m, items.length)));
  }
  const first = docs.find((d) => d.status === "DONE") || docs[0];
  const lowQ = docs.some((d) => d.quality_status === "LOW_QUALITY");
  return {
    session_id: up.upload_group_id,
    image_quality: lowQ ? { status: "LOW_QUALITY", retake_recommended: true } : { status: "OK", retake_recommended: false },
    extracted_metadata: { hospital_name: first.institution_name || "", prescribed_date: first.issued_date || "", ocr_confidence: first.ocr_result ? first.ocr_result.avg_confidence : null },
    extracted_items: items,
  };
});

// 확인 화면에서 고친 약을 저장하고 "확인 완료"로 바꿉니다. 사용자 확인 전의 약은 분석·가이드에 쓰이지 않습니다(SAF-004).
// 돌려주는 값: { medication_ids }
export const confirmOcrItems = (sessionId, body) => run("confirmOcrItems", [sessionId, body], async () => {
  const ids = [];
  const freshIds = []; // 사진 없이 직접 추가한 약 (확정 호출이 따로 필요)
  for (const it of body.confirmed_items) {
    const d = it.prescribed_dosage || {};
    const fields = { drug_id: it.drug_id || undefined, dose_per_time: d.dose_per_time, dose_per_time_max: d.dose_per_time_max, dose_unit: d.dose_unit,
      times_per_day: d.times_per_day, times_per_day_max: d.times_per_day_max, route: d.route, total_days: d.total_days, condition_text: d.condition_text };
    if (it.medication_id) {
      const m = await request(`/medications/${it.medication_id}`, { method: "PATCH", body: { ...fields, confirm: true }, what: "인식 결과 확정" });
      ids.push(m.id);
    } else {
      // 사진 없이 직접 입력한 약
      const m = await request("/medications", { method: "POST", body: { ...fields, raw_name: it.drug_name }, what: "약 추가" });
      ids.push(m.id);
      freshIds.push(m.id);
    }
  }
  if (freshIds.length) await request("/medications/confirm", { method: "POST", body: { medication_ids: freshIds }, what: "인식 결과 확정" });
  return { medication_ids: ids };
});

/* ================= 의약품 ================= */
export const searchDrugs = (keyword, page = 1, size = 10) => run("searchDrugs", [keyword, page, size], () =>
  request("/drugs/search", { query: { keyword, page, size }, what: "의약품 검색" }));
export const getDrug = (itemSeq) => run("getDrug", [itemSeq], () =>
  request(`/drugs/${encodeURIComponent(itemSeq)}`, { what: "의약품 정보 조회" }));
export const analyzeDriving = (itemSeqs) => run("analyzeDriving", [itemSeqs], () =>
  request("/analysis/driving-cautions", { method: "POST", body: { item_seqs: itemSeqs }, what: "운전 주의정보 분석" }));

/* ================= 가이드 ================= */
// 백엔드는 { guide_id, status, content: {...} } 로 주므로 content를 펼쳐 { guide_id, ...content } 로 돌려줍니다.
// 약별 안내는 화면이 읽는 이름(driving_caution_code 등)을 함께 채웁니다.
const normMedGuide = (m) => {
  const d = m.driving || {};
  // "공식 주의문구 원문"에는 운전 근거 문장을 먼저 씁니다 (일반 주의사항 목록은 운전과 관계없는 문장일 수 있어요).
  const raw = (d.sentences || []).join("\n") || (m.cautions || []).map((c) => c.text).filter(Boolean).join("\n");
  return { ...m, driving_check_status: m.driving_check_status || d.check_status, driving_caution_code: m.driving_caution_code || d.caution_code, driving_guide_plain: m.driving_guide_plain || d.display_label || "", official_caution_raw: m.official_caution_raw || raw };
};
// LLM이 쓴 문장은 저장 이름(overview, ai_explanation)과 화면 이름이 달라서, 서버 응답 최상위의 화면용 필드
// (compat.guide_spec_fields: overall_summary, 약별 easy_summary와 source_labels)를 함께 씁니다.
const flattenGuide = (g) => {
  const c = g.content || {};
  const spec = g.medication_guides || [];
  const withSpec = (m, i) => {
    const s = spec[i];
    return s && s.medication_id === m.medication_id ? { ...m, easy_summary: s.easy_summary, source_labels: s.source_labels } : m;
  };
  return { ...c, overall_summary: g.overall_summary || c.overall_summary, medication_guides: (c.medication_guides || []).map((m, i) => normMedGuide(withSpec(m, i))), guide_id: g.guide_id, status: g.status };
};
async function finishGuide(g) {
  const done = g.status === "DONE" && g.content ? g : await pollUntilDone(`/guides/${g.guide_id}`, "복약·운전 가이드 조회");
  if (done.status === "FAILED") throw new NotReadyError("복약·운전 가이드 생성(AI)", done.error_message || "가이드를 만들지 못했어요.");
  return flattenGuide(done);
}
export const generateGuide = (body) => run("generateGuide", [body], async () => {
  const g = await request("/guides", { method: "POST", body: { medication_ids: body.medication_ids, regenerate: !!body.regenerate }, what: "복약·운전 가이드 생성(AI)" });
  return finishGuide(g);
});
export const getGuide = (id) => run("getGuide", [id], async () =>
  finishGuide(await request(`/guides/${encodeURIComponent(id)}`, { what: "가이드 조회" })));

// 처방 결과 이력(서버 저장)과 폐기 (사용자가 원할 때)
export const listGuides = () => run("listGuides", [], () => request("/guides", { query: { limit: 20 }, what: "처방 결과 목록" }));
// 서버에 삭제 API(DELETE /guides/{id})가 없으면 이 기기의 화면 기록만 지우고 넘어갑니다.
export const discardGuide = (id) => run("discardGuide", [id], () =>
  request(`/guides/${encodeURIComponent(id)}`, { method: "DELETE", what: "처방 결과 폐기" })
    .catch((e) => { if (e instanceof NotReadyError) return { detail: "local-only" }; throw e; }));

// 가이드 평가 (👍/👎 + 이유). 프롬프트 버전별로 모아 개선에 사용
export const sendGuideFeedback = (id, body) => run("sendGuideFeedback", [id, body], () =>
  request(`/guides/${encodeURIComponent(id)}/feedback`, { method: "POST", body, what: "가이드 평가" }));

// 음성 번호 명령: 브라우저 음성 인식 결과("1번")를 보내면 해당 질문 버튼의 답변을 돌려줍니다.
export const sendVoiceCommand = (body) => run("sendVoiceCommand", [body], () =>
  request("/chatbot/voice-commands", { method: "POST", body, what: "음성 선택" }));
// 답변 읽어주기: 서버가 읽기 좋게 문장을 나눠 주고, 소리는 브라우저(speechSynthesis)로 냅니다.
export const getSpeechSegments = (messageId) => run("getSpeechSegments", [messageId], () =>
  request("/tts/synthesize", { method: "POST", body: { message_id: messageId }, what: "읽어주기" }));

/* ================= 챗봇 ================= */
// AI 상담에서 "상담할 약"을 고를 때 쓰는 검색. 결과에 운전주의 분류(driving_class·driving_label)가 같이 옵니다.
export const searchChatDrugs = (q) => run("searchChatDrugs", [q], () =>
  request("/chatbot/drugs", { query: { q }, what: "상담할 약 검색" }));
// AI 상담 "운전 관련 질문" 버튼. 고른 약에 졸음 유발 항히스타민제가 있으면 감기약 질문(1번)도 함께 옵니다.
export const getDrivingQuestions = (itemSeqs = []) => run("getDrivingQuestions", [itemSeqs], () =>
  request("/chatbot/driving-questions" + (itemSeqs.length ? "?" + itemSeqs.map((s) => "item_seqs=" + encodeURIComponent(s)).join("&") : ""), { what: "운전 관련 질문" }));
export const getPresets = (guideId) => run("getPresets", [guideId], () =>
  request("/chatbot/presets", { query: guideId == null ? {} : { guide_id: String(guideId) }, what: "질문 버튼 목록" }));
// 서버는 guide_id·preset_id·item_seqs를 문자열로만 받습니다. 가이드 번호가 숫자로 와도 문자열로 바꿔 보냅니다.
const chatBody = (b) => ({ ...b,
  guide_id: b.guide_id == null ? undefined : String(b.guide_id),
  preset_id: b.preset_id == null ? undefined : String(b.preset_id),
  item_seqs: b.item_seqs ? b.item_seqs.map(String) : undefined });
export const sendMessage = (body) => run("sendMessage", [body], () =>
  request("/chatbot/messages", { method: "POST", body: chatBody(body), what: "AI 챗봇 답변" }));
// 답변을 글자가 이어 붙는 모양으로 받습니다 (SSE). on.onStatus(글) / on.onDelta(글 조각) 을 부르고, 끝나면 일반 응답과 같은 모양을 돌려줍니다.
// 서버가 안전 검사를 마친 글만 내보내므로 화면에 보이는 글은 최종 답변과 같습니다.
export const sendMessageStream = (body, on = {}) => {
  // 서버에 스트리밍 API(/chatbot/messages/stream)가 없으면 일반 응답(/chatbot/messages)으로 대신 받습니다.
  return streamMessage(body, on).catch((e) => {
    if (!(e instanceof NotReadyError) || !/구현되지 않았/.test(e.reason || "")) throw e;
    return sendMessage(body).then((a) => { if (on.onDelta) on.onDelta(a.answer || ""); return a; });
  });
};
async function streamMessage(body, on) {
  const what = "AI 챗봇 답변";
  if (accessToken && accessExp <= Date.now() && !(await refreshToken())) dropToken();
  const sentToken = !!accessToken;
  const send = () => fetch(BASE + "/chatbot/messages/stream", {
    method: "POST", credentials: "same-origin", body: JSON.stringify(chatBody(body)),
    headers: { "Content-Type": "application/json", Accept: "text/event-stream", ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}) },
  });
  let res;
  try {
    res = await send();
    if (res.status === 401 && sentToken && (await refreshToken())) res = await send();
  } catch { throw new NotReadyError(what, NO_SERVER); }
  if (!res.ok || !res.body) {
    let data = null;
    try { data = await res.json(); } catch { /* 본문 없음 */ }
    if (res.status === 401 && sentToken) dropToken();
    if (res.status === 404 || res.status === 405 || res.status === 502 || res.status === 504) throw new NotReadyError(what, res.status >= 500 ? NO_SERVER : "서버에 이 API가 아직 구현되지 않았습니다.");
    if (res.status >= 500) throw new NotReadyError(what, (data && data.error_detail) || `서버 내부 오류로 처리하지 못했습니다. (HTTP ${res.status})`);
    throw new ApiError(messageFrom(data, res.status), res.status, data);
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "", result = null;
  const handle = (block) => {
    let ev = "message", data = "";
    for (const line of block.split("\n")) {
      if (line.startsWith("event:")) ev = line.slice(6).trim();
      else if (line.startsWith("data:")) data += line.slice(5).trim();
    }
    if (!data) return; // ": keepalive" 같은 주석 줄
    const d = JSON.parse(data);
    if (ev === "status" && on.onStatus) on.onStatus(d.text || "");
    else if (ev === "delta" && on.onDelta) on.onDelta(d.text || "");
    else if (ev === "done") result = d;
    else if (ev === "error") throw (d.status >= 500 ? new NotReadyError(what, d.error_detail || "서버 오류") : new ApiError(d.error_detail || "답변을 가져오지 못했어요.", d.status || 400, d));
  };
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += decoder.decode(value, { stream: true }).replace(/\r\n/g, "\n");
      let i;
      while ((i = buf.indexOf("\n\n")) >= 0) { handle(buf.slice(0, i)); buf = buf.slice(i + 2); }
    }
    if (buf.trim()) handle(buf);
  } catch (e) {
    if (e instanceof ApiError || e instanceof NotReadyError) throw e;
    throw new NotReadyError(what, NO_SERVER); // 받는 도중 연결이 끊김
  }
  if (!result) throw new NotReadyError(what, "답변을 끝까지 받지 못했습니다.");
  return result;
}
export const sendMessageFeedback = (messageId, body) => run("sendMessageFeedback", [messageId, body], () =>
  request(`/chatbot/messages/${encodeURIComponent(messageId)}/feedback`, { method: "POST", body, what: "답변 평가" }));

/* ================= 상담 질문지 =================
   백엔드: POST /consultations → { questionnaire_id, questions[], card_content }. 화면이 쓰는 모양으로 바꿔 돌려줍니다. */
export const generateQuestions = (body) => run("generateQuestions", [body], async () => {
  const q = await request("/consultations", {
    method: "POST", what: "상담 질문지 생성(AI)",
    body: { discomfort_text: body.discomfort_text || undefined, other_medications_text: body.other_medications_text || undefined },
  });
  const questions = q.questions || [];
  const card = q.card_content || {};
  return {
    question_id: q.questionnaire_id, safety_verified: !!q.safety_passed,
    card_news_slides: questions.map((t, i) => ({ slide_no: i + 1, title: `질문 ${i + 1}`, body: t })),
    full_question_text: questions.map((t, i) => `${i + 1}. ${t}`).join("\n"),
    privacy_notice: card.notice || null,
  };
});
// 인쇄용 HTML. 새 창에서 열어 "인쇄 → PDF로 저장"으로 저장합니다(서버 PNG·PDF 변환은 없음).
export const exportQuestions = (id) => run("exportQuestions", [id], () =>
  request(`/consultations/${encodeURIComponent(id)}/export`, { blob: true, what: "질문지 저장" }));

/* ================= 진료 질문지 카드 (내가 만든 질문지 저장 · DB) =================
   서버가 준비되면 바로 동작하도록 만든 연결부입니다. 요청/응답 형식은 frontend/API_QUESTION_CARDS.md 참고.
   로그인(JWT)·비로그인(X-Session-Token) 모두 request()가 알아서 헤더를 붙입니다. */
export const listQuestionCards = (page = 1, size = 20) => run("listQuestionCards", [page, size], () =>
  request("/question-cards", { query: { page, size }, what: "지난 질문지 목록" }));
export const createQuestionCard = (body) => run("createQuestionCard", [body], () =>
  request("/question-cards", { method: "POST", body, what: "질문지 저장" }));
export const updateQuestionCard = (id, body) => run("updateQuestionCard", [id, body], () =>
  request(`/question-cards/${encodeURIComponent(id)}`, { method: "PUT", body, what: "질문지 수정" }));
export const deleteQuestionCard = (id) => run("deleteQuestionCard", [id], () =>
  request(`/question-cards/${encodeURIComponent(id)}`, { method: "DELETE", what: "질문지 삭제" }));
export const deleteAllQuestionCards = () => run("deleteAllQuestionCards", [], () =>
  request("/question-cards", { method: "DELETE", what: "질문지 전체 삭제" }));
