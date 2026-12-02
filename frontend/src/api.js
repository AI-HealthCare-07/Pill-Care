// 챗봇 API 클라이언트. 세션 토큰·대화 ID는 localStorage에 보관한다 (막혀 있어도 동작).
const BASE = "/api/v1/chatbot";
export const TOKEN_KEY = "pillcare.sessionToken";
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

async function request(path, { method = "GET", body } = {}) {
  const headers = { Accept: "application/json" };
  const token = loadValue(TOKEN_KEY);
  if (token) headers["X-Session-Token"] = token;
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
  if (data.session_token) saveValue(TOKEN_KEY, data.session_token);
  saveValue(SESSION_KEY, data.chat_session_id);
  return data;
}

export const getHistory = (chatSessionId) => request(`/sessions/${chatSessionId}/messages`);
