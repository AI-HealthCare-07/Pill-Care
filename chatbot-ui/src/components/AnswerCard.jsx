import { drivingTone, shortName } from "../drugName.js";
import Icon from "../icons.jsx";

export default function AnswerCard({
  summary,
  points = [],
  citations = [],
  safetyFlag,
  candidates = [],
  drivingCautions = [],
  onPickCandidate,
}) {
  const classes = ["msg", "ai"];
  if (safetyFlag === "ESCALATED") classes.push("escalated");
  if (summary?.startsWith("⚠")) classes.push("danger");
  const first = citations[0];
  return (
    <div className={classes.join(" ")}>
      <div className="by">
        <Icon name="spark" size={14} />
        AI 안내
      </div>
      {drivingCautions.length > 0 && (
        <section className="driving-caution" aria-label="운전주의">
          <div className="dc-title">운전주의 (공식 원문)</div>
          {drivingCautions.map((c) => (
            <p key={c.item_seq}>
              <b>{shortName(c.item_name)}</b>
              <span className={`chip ${drivingTone(c.driving_class)}`}>{c.driving_label}</span>{" "}
              {c.sentences.length ? c.sentences.join(" ") : "운전 관련 주의 분류가 있어요. 의사·약사와 확인하세요."}
            </p>
          ))}
        </section>
      )}
      <p className="summary">{summary}</p>
      {points.length > 0 && (
        <ul>
          {points.map((p) => (
            <li key={p}>{p}</li>
          ))}
        </ul>
      )}
      {candidates.length > 0 && (
        <div className="candidates">
          {candidates.map((c) => (
            <button key={c.item_seq} type="button" onClick={() => onPickCandidate?.(c.number)}>
              {c.number}. {shortName(c.item_name)}
              {c.driving_label && <span className={`chip ${drivingTone(c.driving_class)}`}>{c.driving_label}</span>}
            </button>
          ))}
        </div>
      )}
      {first && (
        <div className="src">
          출처 · {first.source_name} · {shortName(first.item_name)}
          <details>
            <summary>근거 원문 보기</summary>
            <ol>
              {citations.map((c, i) => (
                <li key={i}>
                  <b>{shortName(c.item_name)}</b> {c.excerpt}
                </li>
              ))}
            </ol>
          </details>
        </div>
      )}
    </div>
  );
}
