// 운전주의 예시 약: 누르면 그 약 하나로 새 상담을 시작해 운전 질문을 바로 보냅니다.
// 모두 식약처 주의사항 원문에 운전·기계조작 문장이 있는 일반의약품이에요. (용도가 겹치지 않게 5개)
export const DRIVING_QUESTION = "이 약 먹고 운전해도 돼요?";

export const DRIVING_EXAMPLES = [
  { item_seq: "196800036", name: "판콜에이내복액", use: "종합감기" },
  { item_seq: "201101292", name: "테라플루 나이트타임", use: "감기(야간용)" },
  { item_seq: "198501415", name: "키미테패취", use: "멀미" },
  { item_seq: "200903737", name: "쿨드림연질캡슐", use: "수면보조" },
  { item_seq: "200906877", name: "스트렙실 허니앤레몬", use: "인후통" },
];

export default function DrivingExamples({ disabled, onPick }) {
  return (
    <section className="examples" aria-label="운전주의 예시 약">
      <p className="examples-title">운전주의 예시 약으로 바로 물어보기</p>
      <div className="examples-list">
        {DRIVING_EXAMPLES.map((ex) => (
          <button key={ex.item_seq} type="button" disabled={disabled} onClick={() => onPick(ex)}>
            <span className="examples-name">{ex.name}</span>
            <span className="examples-use">{ex.use}</span>
          </button>
        ))}
      </div>
    </section>
  );
}
