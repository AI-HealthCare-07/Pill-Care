import { useState } from "react";

import { demoLogin } from "../api.js";

// 서버(app/models/users.py REQUIRED_CONSENTS)가 요구하는 필수 동의. 문구는 팀 프론트(frontend_v5/js/api.js)와 같게 둡니다.
// 생활정보 활용 동의는 이 화면에서 생활정보를 쓰지 않아 묻지 않습니다.
const REQUIRED_CONSENTS = [
  ["TERMS", "이용약관에 동의해요"],
  ["PRIVACY", "개인정보 수집·이용에 동의해요"],
  ["SENSITIVE_HEALTH_INFO", "민감정보(복약·건강 정보) 처리에 동의해요"],
  ["AI_NOTICE", "AI가 만든 안내는 참고용이며 의료진 판단을 대신하지 않는다는 점을 확인했어요"],
  ["AGE_14_PLUS", "만 14세 이상이에요"],
];
const FAIL_TEXT = "데모 계정을 만들지 못했어요. 잠시 후 다시 시도해 주세요.";

// '데모 계정으로 시작' → 필수 동의 → 데모 계정 만들기. 모두 체크해야 시작할 수 있습니다.
export default function DemoStart({ disabled, onStarted }) {
  const [open, setOpen] = useState(false);
  const [agreed, setAgreed] = useState([]);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const all = REQUIRED_CONSENTS.every(([type]) => agreed.includes(type));

  if (!open) {
    return (
      <button type="button" className="retry primary" disabled={disabled} onClick={() => setOpen(true)}>
        데모 계정으로 시작
      </button>
    );
  }

  const toggle = (type) => setAgreed((a) => (a.includes(type) ? a.filter((t) => t !== type) : [...a, type]));
  const start = async (e) => {
    e.preventDefault();
    if (!all || busy) return;
    setBusy(true);
    setFailed(false);
    try {
      await demoLogin(agreed.map((type) => ({ consent_type: type, agreed: true })));
    } catch {
      setFailed(true);
      setBusy(false);
      return;
    }
    onStarted();
  };

  return (
    <form className="demo-consent" onSubmit={start}>
      <fieldset>
        <legend>시작하기 전에 동의해 주세요</legend>
        <label className="all">
          <input
            type="checkbox"
            checked={all}
            onChange={() => setAgreed(all ? [] : REQUIRED_CONSENTS.map(([type]) => type))}
          />
          <b>모두 동의해요</b>
        </label>
        {REQUIRED_CONSENTS.map(([type, label]) => (
          <label key={type}>
            <input type="checkbox" checked={agreed.includes(type)} onChange={() => toggle(type)} />
            <span>{label} (필수)</span>
          </label>
        ))}
      </fieldset>
      {failed && (
        <p className="demo-fail" role="alert">
          {FAIL_TEXT}
        </p>
      )}
      <button type="submit" className="retry primary" disabled={disabled || busy || !all}>
        동의하고 시작
      </button>
    </form>
  );
}
