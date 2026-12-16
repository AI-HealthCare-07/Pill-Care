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
const DRUG = { item_seq: "1", item_name: "페니라민정", driving_class: "DW-03", driving_label: "운전 관련 증상 주의" };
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
