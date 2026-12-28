// 챗봇 API 클라이언트. 로그인 토큰·대화 ID는 localStorage에 보관한다 (막혀 있어도 동작).
// 챗봇 대화는 회원 전용: 로그인(POST /api/v1/auth/login)으로 받은 access_token을
// 주소 끝에 #token=... 으로 한 번 붙여 열면 저장된다. 토큰이 없으면 화면에서
// '데모 계정으로 시작'(POST /api/v1/auth/demo, 팀 프론트의 '데모 계정으로 둘러보기'와 같은 API)을 누를 수 있다.
// (#뒤의 값은 서버로 전송되지 않아 접속 로그·Referer에 남지 않는다. ?token= 은 쓰지 않는다.)
const BASE = "/api/v1/chatbot";
export const TOKEN_KEY = "pillcare.accessToken";
export const SESSION_KEY = "pillcare.chatSessionId";

export function loadValue(key) {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

export function saveValue(key, value) {
  try {
    if (value == null) localStorage.removeItem(key);
    else localStorage.setItem(key, value);
  } catch {
    /* 저장소를 쓸 수 없는 환경 */
  }
}

export function captureTokenFromUrl() {
  try {
    const url = new URL(window.location.href);
    const token = new URLSearchParams(url.hash.replace(/^#/, "")).get("token");
    // 예전 방식(?token=)으로 열렸다면 저장하지 않고 주소에서만 지운다
    const hadQuery = url.searchParams.has("token");
    if (hadQuery) url.searchParams.delete("token");
    if (token) {
      saveValue(TOKEN_KEY, token);
      url.hash = "";
    }
    if (token || hadQuery) window.history.replaceState(null, "", url);
  } catch {
    /* 주소를 읽을 수 없는 환경 */
  }
}

async function request(path, { method = "GET", body } = {}) {
  const headers = { Accept: "application/json" };
  const token = loadValue(TOKEN_KEY);
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body) headers["Content-Type"] = "application/json";
  const res = await fetch(BASE + path, { method, headers, body: body ? JSON.stringify(body) : undefined });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = new Error(data.error_detail || `HTTP ${res.status}`);
    err.status = res.status;
    throw err;
  }
  return data;
}

export const getPresets = () => request("/presets");

export const searchDrugs = (q) => request(`/drugs?q=${encodeURIComponent(q)}`);

export async function sendMessage({ question, chatSessionId, itemSeqs, presetId }) {
  const data = await request("/messages", {
    method: "POST",
    body: {
      question,
      chat_session_id: chatSessionId || undefined,
      item_seqs: itemSeqs,
      preset_id: presetId || undefined,
      input_mode: presetId ? "BUTTON" : "TEXT",
    },
  });
  saveValue(SESSION_KEY, data.chat_session_id);
  return data;
}

// 필수 동의(consents)를 보내고 데모 계정 토큰을 받아 저장한다. 동의가 빠지면 서버가 422로 거절한다. 다른 사용자의 대화 ID가 남아 있으면 쓸 수 없으므로 지운다
export async function demoLogin(consents) {
  const res = await fetch("/api/v1/auth/demo", {
    method: "POST",
    headers: { Accept: "application/json", "Content-Type": "application/json" },
    body: JSON.stringify({ consents }),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok || !data.access_token) {
    const err = new Error(data.error_detail || `HTTP ${res.status}`);
    err.status = res.status;
    throw err;
  }
  saveValue(TOKEN_KEY, data.access_token);
  saveValue(SESSION_KEY, null);
  return data;
}

export const getHistory = (chatSessionId) => request(`/sessions/${chatSessionId}/messages`);
