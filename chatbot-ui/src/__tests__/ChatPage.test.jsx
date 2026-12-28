import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import ChatPage from "../ChatPage.jsx";

const PRESETS = {
  driving_safety_notice: "정차 후 이용해 주세요.",
  presets: [
    { button_number: 1, preset_id: "Q1", question_text: "이 약은 졸음을 유발하나요?", voice_trigger_phrases: [] },
    { button_number: 2, preset_id: "Q2", question_text: "운전할 때 주의할 사항이 있나요?", voice_trigger_phrases: [] },
  ],
};
const REQUIRED = ["TERMS", "PRIVACY", "SENSITIVE_HEALTH_INFO", "AI_NOTICE", "AGE_14_PLUS"];
const DRUG = { item_seq: "1", item_name: "페니라민정", driving_class: "DW-03", driving_label: "집중 주의" };
const ANSWER = {
  chat_session_id: 1,
  message_id: 2,
  answer: "…",
  summary: "자몽 주스는 피하는 편이 좋아요.",
  points: ["복용 중에는 자몽을 피하세요."],
  selected_drugs: [DRUG],
  is_within_scope: true,
  safety_flag: null,
  citations: [],
  suggested_followups: ["같이 먹으면 안 되는 약", "복용 시간을 놓쳤어요"],
  medical_consult_recommended: true,
  driving_safety_notice: "",
  latency_ms: 10,
  extracted: {},
  drug_candidates: [],
};

function json(body, status = 200) {
  return Promise.resolve({ ok: status < 400, status, json: () => Promise.resolve(body) });
}

beforeEach(() => {
  localStorage.clear();
  globalThis.fetch = vi.fn((url) => {
    if (url.includes("/presets")) return json(PRESETS);
    if (url.includes("/drugs")) return json({ items: [DRUG] });
    if (url.includes("/messages")) return json(ANSWER);
    return json({}, 404);
  });
});
afterEach(() => vi.restoreAllMocks());

test("ChatPage sends selected drugs with the question and shows follow-up chips", async () => {
  localStorage.setItem("pillcare.accessToken", "jwt");
  render(<ChatPage />);
  expect(await screen.findByRole("button", { name: "이 약은 졸음을 유발하나요?" })).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "+ 약 추가" }));
  fireEvent.change(screen.getByLabelText("약 이름 검색"), { target: { value: "아모디" } });
  fireEvent.click(await screen.findByRole("option", { name: /페니라민정/ }));

  fireEvent.change(screen.getByLabelText("질문 입력"), { target: { value: "자몽 주스 마셔도 돼요?" } });
  fireEvent.click(screen.getByRole("button", { name: "보내기" }));

  expect(await screen.findByRole("button", { name: "복용 시간을 놓쳤어요" })).toBeInTheDocument();
  const call = fetch.mock.calls.find(([u]) => u.includes("/chatbot/messages"));
  expect(JSON.parse(call[1].body)).toMatchObject({ question: "자몽 주스 마셔도 돼요?", item_seqs: ["1"] });
  expect(call[1].headers.Authorization).toBe("Bearer jwt");
  expect(screen.getByText("자몽 주스 마셔도 돼요?")).toBeInTheDocument();
  expect(localStorage.getItem("pillcare.chatSessionId")).toBe("1");
});

test("ChatPage ignores empty input", async () => {
  render(<ChatPage />);
  await screen.findByRole("button", { name: "이 약은 졸음을 유발하나요?" });
  fireEvent.click(screen.getByRole("button", { name: "보내기" }));
  await waitFor(() => expect(fetch.mock.calls.filter(([u]) => u.includes("/messages"))).toHaveLength(0));
});

test("ChatPage shows an error card with retry when the request fails", async () => {
  fetch.mockImplementation((url) => (url.includes("/presets") ? json(PRESETS) : Promise.reject(new Error("down"))));
  render(<ChatPage />);
  fireEvent.change(screen.getByLabelText("질문 입력"), { target: { value: "졸려요?" } });
  fireEvent.click(screen.getByRole("button", { name: "보내기" }));
  expect(await screen.findByText("답변을 가져오지 못했어요. 잠시 후 다시 시도해 주세요.")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "다시 보내기" })).toBeInTheDocument();
});

test("ChatPage asks to log in when the API answers 401", async () => {
  fetch.mockImplementation((url) =>
    url.includes("/presets") ? json(PRESETS) : json({ detail: "Not authenticated" }, 401),
  );
  render(<ChatPage />);
  fireEvent.change(screen.getByLabelText("질문 입력"), { target: { value: "졸려요?" } });
  fireEvent.click(screen.getByRole("button", { name: "보내기" }));
  expect(await screen.findByText(/로그인이 필요해요/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "데모 계정으로 시작" })).toBeInTheDocument();
});

test("ChatPage demo login gets a token and resends the example question with its drug", async () => {
  localStorage.setItem("pillcare.accessToken", "expired");
  localStorage.setItem("pillcare.chatSessionId", "9");
  let loggedIn = false;
  fetch.mockImplementation((url, opts) => {
    if (url.includes("/presets")) return json(PRESETS);
    if (url.includes("/sessions/9/messages")) return json({}, 401);
    if (url === "/api/v1/auth/demo") {
      // 서버와 같은 기준: 필수 동의 5개가 모두 있어야 계정을 만든다
      const agreed = JSON.parse(opts.body || "{}").consents?.filter((c) => c.agreed).map((c) => c.consent_type) || [];
      if (!REQUIRED.every((c) => agreed.includes(c))) return json({}, 422);
      loggedIn = true;
      return json({ access_token: "demo-token", is_demo: true }, 201);
    }
    if (url.includes("/chatbot/messages")) {
      return opts?.headers?.Authorization === "Bearer demo-token" && loggedIn ? json(ANSWER) : json({}, 401);
    }
    return json({}, 404);
  });
  render(<ChatPage />);
  const examples = await screen.findByRole("region", { name: "운전주의 예시 약" });
  fireEvent.click(within(examples).getByRole("button", { name: /키미테패취/ }));

  fireEvent.click(await screen.findByRole("button", { name: "데모 계정으로 시작" }));
  fireEvent.click(screen.getByRole("checkbox", { name: "모두 동의해요" }));
  fireEvent.click(screen.getByRole("button", { name: "동의하고 시작" }));

  expect(await screen.findByText("자몽 주스는 피하는 편이 좋아요.")).toBeInTheDocument();
  expect(localStorage.getItem("pillcare.accessToken")).toBe("demo-token");
  const posts = fetch.mock.calls.filter(([u, o]) => u.includes("/chatbot/messages") && o?.method === "POST");
  const last = JSON.parse(posts.at(-1)[1].body);
  // 예시 약을 그대로, 예전 사용자의 대화 ID 없이 새 상담으로
  expect(last).toMatchObject({ question: "이 약 먹고 운전해도 돼요?", item_seqs: ["198501415"] });
  expect(last.chat_session_id).toBeUndefined();
  expect(screen.queryByText(/로그인이 필요해요/)).not.toBeInTheDocument();
});

async function openConsent() {
  fetch.mockImplementation((url) => (url.includes("/presets") ? json(PRESETS) : json({}, 401)));
  render(<ChatPage />);
  fireEvent.change(screen.getByLabelText("질문 입력"), { target: { value: "졸려요?" } });
  fireEvent.click(screen.getByRole("button", { name: "보내기" }));
  fireEvent.click(await screen.findByRole("button", { name: "데모 계정으로 시작" }));
}
const demoCalls = () => fetch.mock.calls.filter(([u]) => u.includes("/auth/demo"));

test("ChatPage does not create a demo account until every required consent is checked", async () => {
  await openConsent();
  const boxes = screen.getAllByRole("checkbox", { name: /\(필수\)$/ });
  expect(boxes).toHaveLength(REQUIRED.length);
  boxes.forEach((b) => expect(b).not.toBeChecked()); // 미리 체크해 두지 않는다
  const start = screen.getByRole("button", { name: "동의하고 시작" });
  boxes.slice(1).forEach((b) => fireEvent.click(b));
  expect(start).toBeDisabled();
  fireEvent.click(start);
  expect(demoCalls()).toHaveLength(0);
  fireEvent.click(boxes[0]);
  expect(start).toBeEnabled();
});

test("ChatPage keeps the checked consents when creating the demo account fails", async () => {
  await openConsent();
  fireEvent.click(screen.getByRole("checkbox", { name: "모두 동의해요" }));
  fireEvent.click(screen.getByRole("button", { name: "동의하고 시작" }));
  expect(await screen.findByText(/데모 계정을 만들지 못했어요/)).toBeInTheDocument();
  expect(screen.getByRole("checkbox", { name: "모두 동의해요" })).toBeChecked();
  await waitFor(() => expect(screen.getByRole("button", { name: "동의하고 시작" })).toBeEnabled());
});

test("ChatPage retry after a server error keeps the example drug", async () => {
  let calls = 0;
  fetch.mockImplementation((url, opts) => {
    if (url.includes("/presets")) return json(PRESETS);
    if (url.includes("/chatbot/messages") && opts?.method === "POST") {
      calls += 1;
      return calls === 1 ? json({}, 500) : json(ANSWER);
    }
    return json({}, 404);
  });
  render(<ChatPage />);
  const examples = await screen.findByRole("region", { name: "운전주의 예시 약" });
  fireEvent.click(within(examples).getByRole("button", { name: /키미테패취/ }));
  fireEvent.click(await screen.findByRole("button", { name: "다시 보내기" }));

  expect(await screen.findByText("자몽 주스는 피하는 편이 좋아요.")).toBeInTheDocument();
  const posts = fetch.mock.calls.filter(([u, o]) => u.includes("/chatbot/messages") && o?.method === "POST");
  expect(JSON.parse(posts[1][1].body).item_seqs).toEqual(["198501415"]);
});

test("ChatPage driving example starts a new chat with that drug and the driving question", async () => {
  localStorage.setItem("pillcare.chatSessionId", "9");
  fetch.mockImplementation((url) => {
    if (url.includes("/presets")) return json(PRESETS);
    if (url.includes("/sessions/9/messages")) return json({ messages: [], selected_drugs: [DRUG] });
    if (url.includes("/messages")) return json(ANSWER);
    return json({}, 404);
  });
  render(<ChatPage />);
  const examples = await screen.findByRole("region", { name: "운전주의 예시 약" });
  expect(within(examples).getAllByRole("button")).toHaveLength(5);

  fireEvent.click(within(examples).getByRole("button", { name: /키미테패취/ }));

  expect(await screen.findByText("이 약 먹고 운전해도 돼요?")).toBeInTheDocument();
  const call = fetch.mock.calls.find(([u, o]) => u.includes("/chatbot/messages") && o?.method === "POST");
  const body = JSON.parse(call[1].body);
  expect(body).toMatchObject({ question: "이 약 먹고 운전해도 돼요?", item_seqs: ["198501415"] });
  expect(body.chat_session_id).toBeUndefined();
});
