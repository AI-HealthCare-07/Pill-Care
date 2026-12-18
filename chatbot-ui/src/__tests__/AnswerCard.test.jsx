import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, test, vi } from "vitest";

import AnswerCard from "../components/AnswerCard.jsx";

const CITE = [
  { item_name: "아모디핀정5밀리그램(암로디핀캄실산염)", source_name: "식약처 의약품개요정보(e약은요)", excerpt: "자몽주스와 함께…" },
];

test("AnswerCard renders summary, points and source like the mockup", () => {
  const { container } = render(
    <AnswerCard
      summary="자몽 주스는 피하는 편이 좋아요."
      points={["복용 중에는 자몽을 피하세요.", "이미 마셨다면 어지러운지 살펴보세요."]}
      citations={CITE}
      safetyFlag={null}
    />,
  );
  expect(screen.getByText("AI 안내")).toBeInTheDocument();
  expect(within(container.querySelector("ul")).getAllByRole("listitem")).toHaveLength(2);
  expect(screen.getByText(/출처 · 식약처 의약품개요정보\(e약은요\) · 아모디핀정/)).toBeInTheDocument();
  expect(screen.getByText("근거 원문 보기")).toBeInTheDocument();
});

test("AnswerCard marks escalated answers and warning summaries", () => {
  const { container } = render(
    <AnswerCard summary="⚠ A정: 졸음·운전 관련 주의사항이 있습니다." points={[]} citations={[]} safetyFlag="ESCALATED" />,
  );
  const card = container.querySelector(".msg.ai");
  expect(card).toHaveClass("escalated");
  expect(card).toHaveClass("danger");
  expect(screen.queryByText(/출처/)).not.toBeInTheDocument();
});

test("AnswerCard candidate buttons send the chosen number", () => {
  const onPick = vi.fn();
  render(
    <AnswerCard
      summary="비슷한 이름의 약이 여러 개 있어요. 번호로 골라 주세요."
      points={[]}
      citations={[]}
      candidates={[
        { number: 1, item_seq: "1", item_name: "가정", driving_class: "DW-04", driving_label: "주의 없음" },
        { number: 2, item_seq: "2", item_name: "나정", driving_class: "DW-02", driving_label: "졸음 주의" },
      ]}
      onPickCandidate={onPick}
    />,
  );
  fireEvent.click(screen.getByRole("button", { name: /2\. 나정/ }));
  expect(onPick).toHaveBeenCalledWith(2);
});

test("AnswerCard candidates show the driving caution label", () => {
  render(
    <AnswerCard
      summary="번호로 골라 주세요."
      points={[]}
      citations={[]}
      candidates={[
        { number: 1, item_seq: "2", item_name: "나정", driving_class: "DW-01", driving_label: "운전 삼가" },
        { number: 2, item_seq: "3", item_name: "다정", driving_class: "DW-03", driving_label: "집중 주의" },
        { number: 3, item_seq: "4", item_name: "라정", driving_class: "DW-04", driving_label: "주의 없음" },
        { number: 4, item_seq: "5", item_name: "마정", driving_class: "", driving_label: "분석 전" },
      ]}
    />,
  );
  // 계기판 4단계 색 (12/17 팀 확정): 운전 삼가 빨강, 졸음·집중 주의 노랑, 주의 없음 녹색
  expect(screen.getByText("운전 삼가")).toHaveClass("chip", "danger");
  expect(screen.getByText("집중 주의")).toHaveClass("chip", "warn");
  expect(screen.getByText("주의 없음")).toHaveClass("chip", "ok");
  // 분류 전 약은 '주의 없음'(녹색)과 섞지 않고 회색
  expect(screen.getByText("분석 전")).toHaveClass("chip", "mute");
});

test("AnswerCard highlights driving caution sentences above the summary", () => {
  const { container } = render(
    <AnswerCard
      summary="자몽 주스는 피하는 편이 좋아요."
      drivingCautions={[
        {
          item_seq: "1",
          item_name: "콘택골드캡슐",
          driving_class: "DW-02",
          driving_label: "졸음 주의",
          sentences: ["복용 후 졸음이 나타날 수 있으므로 운전 및 기계조작 시 주의하십시오."],
        },
      ]}
    />,
  );
  const box = screen.getByRole("region", { name: "운전주의" });
  expect(within(box).getByText(/운전 및 기계조작 시 주의하십시오/)).toBeInTheDocument();
  expect(within(box).getByText("졸음 주의")).toBeInTheDocument();
  // 요약보다 먼저 보인다
  expect(container.querySelector(".driving-caution").nextElementSibling).toHaveClass("summary");
});
