import { useCallback, useEffect, useRef, useState } from "react";

import { SESSION_KEY, captureTokenFromUrl, getHistory, getPresets, loadValue, saveValue, sendMessage } from "./api.js";
import AnswerCard from "./components/AnswerCard.jsx";
import DrivingExamples, { DRIVING_QUESTION } from "./components/DrivingExamples.jsx";
import DrugPicker from "./components/DrugPicker.jsx";
import TabBar from "./components/TabBar.jsx";
import Icon from "./icons.jsx";

const ERROR_TEXT = "답변을 가져오지 못했어요. 잠시 후 다시 시도해 주세요.";
const LOGIN_TEXT = "로그인이 필요해요. 로그인 후 받은 토큰을 주소 끝에 ?token=... 으로 붙여 다시 열어 주세요.";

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
        setMessages((ms) => [...ms, { id: `e${Date.now()}`, role: "error", question: q, presetId, login }]);
      } finally {
        setLoading(false);
      }
    },
    [loading, selected, sessionId],
  );

  const chips = followups ?? presets.map((p) => p.question_text);
  const presetIdFor = (text) => presets.find((p) => p.question_text === text)?.preset_id;

  return (
    <div className="app">
      <main className="scroll">
        <header>
          <h1 className="title">복약 상담</h1>
          <p className="sub">선택한 약을 참고해 답해요.</p>
        </header>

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
              return (
                <div key={m.id} className="msg ai error">
                  <p className="summary">{m.login ? LOGIN_TEXT : ERROR_TEXT}</p>
                  <button
                    type="button"
                    className="retry"
                    onClick={() => {
                      setMessages((ms) => ms.filter((x) => x.id !== m.id && !(x.role === "user" && x.text === m.question)));
                      send(m.question, m.presetId);
                    }}
                  >
                    다시 보내기
                  </button>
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
          <div className="quick" aria-label="추천 질문">
            {chips.map((c) => (
              <button key={c} type="button" disabled={loading} onClick={() => send(c, presetIdFor(c))}>
                {c}
              </button>
            ))}
          </div>
        )}
        <p className="disclaimer">AI 안내는 참고용이에요. 정확한 판단은 의사·약사와 상담하세요.</p>
      </main>

      <form
        className="composer"
        onSubmit={(e) => {
          e.preventDefault();
          send(input);
        }}
      >
        <input
          type="text"
          placeholder="궁금한 점을 물어보세요"
          aria-label="질문 입력"
          maxLength={500}
          value={input}
          onChange={(e) => setInput(e.target.value)}
        />
        <button type="submit" aria-label="보내기" disabled={loading}>
          <Icon name="send" size={22} />
        </button>
      </form>
      <TabBar />
    </div>
  );
}
