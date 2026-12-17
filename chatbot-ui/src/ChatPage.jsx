import { useCallback, useEffect, useRef, useState } from "react";

import {
  SESSION_KEY,
  TOKEN_KEY,
  captureTokenFromUrl,
  demoLogin,
  getHistory,
  getPresets,
  loadValue,
  saveValue,
  sendMessage,
} from "./api.js";
import AnswerCard from "./components/AnswerCard.jsx";
import DrivingExamples, { DRIVING_QUESTION } from "./components/DrivingExamples.jsx";
import DrugPicker from "./components/DrugPicker.jsx";
import TabBar from "./components/TabBar.jsx";
import Icon from "./icons.jsx";

const ERROR_TEXT = "답변을 가져오지 못했어요. 잠시 후 다시 시도해 주세요.";
const LOGIN_TEXT = "로그인이 필요해요. 회원으로 로그인하거나, 데모 계정으로 바로 둘러볼 수 있어요.";
const DEMO_FAIL_TEXT = "데모 계정을 만들지 못했어요. 잠시 후 다시 시도해 주세요.";

captureTokenFromUrl();

function fromHistory(m) {
  if (m.role === "USER") return { id: m.message_id, role: "user", text: m.content };
  return {
    id: m.message_id,
    role: "ai",
    summary: m.summary || m.content,
    points: m.points || [],
    citations: m.citations || [],
    safetyFlag: m.safety_flag,
    candidates: [],
  };
}

export default function ChatPage() {
  const [presets, setPresets] = useState([]);
  const [followups, setFollowups] = useState(null);
  const [selected, setSelected] = useState([]);
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [sessionId, setSessionId] = useState(() => loadValue(SESSION_KEY));
  const endRef = useRef(null);

  useEffect(() => {
    getPresets()
      .then((d) => setPresets(d.presets || []))
      .catch(() => setPresets([]));
  }, []);

  useEffect(() => {
    if (!sessionId) return;
    getHistory(sessionId)
      .then((h) => {
        setMessages(h.messages.map(fromHistory));
        setSelected(h.selected_drugs || []);
      })
      .catch(() => {
        saveValue(SESSION_KEY, null);
        setSessionId(null);
      });
    // 첫 진입 때 한 번만 복원
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    endRef.current?.scrollIntoView?.({ block: "end" });
  }, [messages, loading]);

  const send = useCallback(
    // fresh: 예시 약처럼 지금 대화와 상관없이 새 상담으로 보낼 때 (itemSeqs로 약을 정해 줌)
    async (question, presetId, { itemSeqs, fresh = false } = {}) => {
      const q = question.trim();
      if (!q || loading) return;
      const userMsg = { id: `u${Date.now()}`, role: "user", text: q };
      setMessages((ms) => (fresh ? [userMsg] : [...ms.filter((m) => m.role !== "error"), userMsg]));
      if (fresh) setFollowups(null);
      setInput("");
      setLoading(true);
      try {
        const d = await sendMessage({
          question: q,
          chatSessionId: fresh ? null : sessionId,
          itemSeqs: itemSeqs ?? selected.map((s) => s.item_seq),
          presetId,
        });
        setSessionId(d.chat_session_id);
        setSelected(d.selected_drugs || []);
        setFollowups(d.suggested_followups || []);
        setMessages((ms) => [
          ...ms,
          {
            id: d.message_id,
            role: "ai",
            summary: d.summary,
            points: d.points,
            citations: d.citations,
            safetyFlag: d.safety_flag,
            candidates: d.drug_candidates,
            drivingCautions: d.driving_cautions,
          },
        ]);
      } catch (e) {
        const login = e?.status === 401 || e?.status === 403;
        if (login) saveValue(TOKEN_KEY, null); // 만료되거나 잘못된 토큰은 버린다
        // 다시 보낼 때 예시 약(itemSeqs)·새 상담(fresh)도 그대로 쓰도록 같이 남긴다
        setMessages((ms) => [
          ...ms,
          { id: `e${Date.now()}`, role: "error", question: q, presetId, itemSeqs, fresh, login },
        ]);
      } finally {
        setLoading(false);
      }
    },
    [loading, selected, sessionId],
  );

  const chips = followups ?? presets.map((p) => p.question_text);
  const presetIdFor = (text) => presets.find((p) => p.question_text === text)?.preset_id;

  return (
    <div className="app chatbot">
      <main id="view" className="scroll">
        <div className="stack">
        <header className="page-head">
          <div>
            <p className="eyebrow">AI Consult</p>
            <h1 className="title">AI 상담</h1>
            <p className="sub">공식 의약품 정보를 바탕으로, 선택한 약 기준으로 답해 드려요.</p>
          </div>
        </header>
        <div className="notice drive">
          <Icon name="car" size={20} className="ic" />
          <div>
            <b>운전 중에는 사용하지 마세요</b>
            주행 중 휴대전화 조작은 위험합니다. 안전한 곳에 정차한 뒤 이용해 주세요.
          </div>
        </div>

        <DrugPicker selected={selected} onChange={setSelected} />
        <DrivingExamples
          disabled={loading}
          onPick={(ex) => send(DRIVING_QUESTION, undefined, { itemSeqs: [ex.item_seq], fresh: true })}
        />

        <div className="chat" aria-live="polite">
          {messages.length === 0 && (
            <p className="empty">상담할 약을 추가하고 궁금한 점을 물어보세요. 예: “자몽 주스 마셔도 돼요?”</p>
          )}
          {messages.map((m) => {
            if (m.role === "user") {
              return (
                <div key={m.id} className="msg me">
                  {m.text}
                </div>
              );
            }
            if (m.role === "error") {
              const resend = () => {
                setMessages((ms) => ms.filter((x) => x.id !== m.id && !(x.role === "user" && x.text === m.question)));
                send(m.question, m.presetId, { itemSeqs: m.itemSeqs, fresh: m.fresh });
              };
              return (
                <div key={m.id} className="msg ai error">
                  <p className="summary">{m.demoFailed ? DEMO_FAIL_TEXT : m.login ? LOGIN_TEXT : ERROR_TEXT}</p>
                  {m.login ? (
                    <button
                      type="button"
                      className="retry primary"
                      disabled={loading}
                      onClick={async () => {
                        try {
                          await demoLogin();
                        } catch {
                          setMessages((ms) => ms.map((x) => (x.id === m.id ? { ...x, demoFailed: true } : x)));
                          return;
                        }
                        // 새 계정이므로 예전 대화 ID 없이 새 상담으로 보낸다
                        setSessionId(null);
                        setMessages((ms) => ms.filter((x) => x.id !== m.id && !(x.role === "user" && x.text === m.question)));
                        send(m.question, m.presetId, { itemSeqs: m.itemSeqs, fresh: true });
                      }}
                    >
                      데모 계정으로 시작
                    </button>
                  ) : (
                    <button type="button" className="retry" onClick={resend}>
                      다시 보내기
                    </button>
                  )}
                </div>
              );
            }
            return (
              <AnswerCard
                key={m.id}
                summary={m.summary}
                points={m.points}
                citations={m.citations}
                safetyFlag={m.safetyFlag}
                candidates={m.candidates}
                drivingCautions={m.drivingCautions}
                onPickCandidate={(n) => send(`${n}번`)}
              />
            );
          })}
          {loading && (
            <div className="msg ai pending">
              <div className="by">
                <Icon name="spark" size={14} />
                AI 안내
              </div>
              답변을 준비하고 있어요…
            </div>
          )}
          <div ref={endRef} />
        </div>

        {chips.length > 0 && (
          <div className="quick qbtns" aria-label="추천 질문">
            {chips.map((c, i) => (
              <button key={c} type="button" className="qbtn" disabled={loading} onClick={() => send(c, presetIdFor(c))}>
                <span className="no" aria-hidden="true">
                  {i + 1}
                </span>
                {c}
              </button>
            ))}
          </div>
        )}

      <form
        className="composer"
        onSubmit={(e) => {
          e.preventDefault();
          send(input);
        }}
      >
        <input
          type="text"
          className="input"
          placeholder="궁금한 점을 물어보세요"
          aria-label="질문 입력"
          maxLength={500}
          value={input}
          onChange={(e) => setInput(e.target.value)}
        />
        <button type="submit" className="btn" aria-label="보내기" disabled={loading}>
          <Icon name="send" size={20} />
        </button>
      </form>
        <p className="disclaimer">AI 안내는 참고용이에요. 정확한 판단은 의사·약사와 상담하세요.</p>
        </div>
      </main>
      <TabBar />
    </div>
  );
}
