import { useEffect, useState } from "react";

import { searchDrugs } from "../api.js";
import { drivingTone, shortName } from "../drugName.js";

export default function DrugPicker({ selected, onChange }) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [results, setResults] = useState([]);
  const [error, setError] = useState("");

  useEffect(() => {
    const term = q.trim();
    if (!open || !term) {
      setResults([]);
      return undefined;
    }
    let alive = true;
    const t = setTimeout(() => {
      searchDrugs(term)
        .then((d) => alive && (setResults(d.items || []), setError("")))
        .catch(() => alive && setError("검색하지 못했어요. 잠시 후 다시 시도해 주세요."));
    }, 300);
    return () => {
      alive = false;
      clearTimeout(t);
    };
  }, [q, open]);

  const add = (drug) => {
    if (!selected.some((d) => d.item_seq === drug.item_seq)) onChange([...selected, drug]);
    setOpen(false);
    setQ("");
    setResults([]);
  };

  return (
    <section className="picker" aria-label="상담할 약">
      <div className="picker-row">
        <span className="picker-label">상담할 약</span>
        {selected.map((d) => (
          <span key={d.item_seq} className={`chip ${drivingTone(d.driving_class) === "mute" ? "ok" : drivingTone(d.driving_class)}`}>
            {shortName(d.item_name)}
            {d.driving_label && ` · ${d.driving_label}`}
            <button
              type="button"
              className="chip-x"
              aria-label={`${shortName(d.item_name)} 빼기`}
              onClick={() => onChange(selected.filter((x) => x.item_seq !== d.item_seq))}
            >
              ×
            </button>
          </span>
        ))}
        {!open && (
          <button type="button" className="chip mute add" onClick={() => setOpen(true)}>
            + 약 추가
          </button>
        )}
      </div>
      {open && (
        <div className="picker-search">
          <input
            autoFocus
            type="search"
            aria-label="약 이름 검색"
            placeholder="약 이름을 입력하세요"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
          <button type="button" className="picker-close" onClick={() => setOpen(false)}>
            닫기
          </button>
          {error && <p className="picker-msg">{error}</p>}
          {results.length > 0 && (
            <ul role="listbox" aria-label="검색 결과">
              {results.map((d) => (
                <li key={d.item_seq}>
                  <button type="button" role="option" aria-selected="false" onClick={() => add(d)}>
                    {shortName(d.item_name)}
                    {d.driving_label && <span className={`chip ${drivingTone(d.driving_class)}`}>{d.driving_label}</span>}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  );
}
