// 제출 후 처리(저장 → 분석 → AI 가이드 생성)를 기다리는 동안 보여 주는 전용 로딩 화면.
// - 단계는 실제로 호출한 API가 끝날 때마다 바뀝니다. 진행률(%)은 서버가 알려 주지 않으므로 표시하지 않습니다.
// - 오래 걸리면 경과 시간과 안내 문구가 바뀌어 "아직 처리 중"임을 알려 줍니다.
// - 처리 중에는 뒤 화면이 눌리지 않고(중복 제출 방지), 실패하면 원인과 다시 시도 방법을 보여 줍니다.
// - 기존 API·응답 처리는 건드리지 않습니다. 이 파일은 화면 표시만 맡습니다.
import { h, icon } from "./ui.js";

const reduce = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
const wait = (ms) => new Promise((r) => setTimeout(r, reduce() ? 0 : ms));

// 화면이 바뀌는 동안(배경 높이 변화·스크롤 맨 위로·콘텐츠 교체)의 움직임이 보이지 않도록,
// 새 화면이 그려지고 전환이 끝난 뒤에 로딩 화면을 닫을 수 있게 기다립니다.
export async function settleRoute(page) {
  for (let i = 0; i < 40 && document.body.dataset.page !== page; i++) await new Promise((r) => setTimeout(r, 50));
  await new Promise((r) => setTimeout(r, reduce() ? 50 : 900)); // 배경 높이 전환(.7s) + 콘텐츠 교체가 끝날 시간
}

// steps: [{ label, detail, slow: [[초, 문구], ...] }]
export function openProgress({ title = "처방 내용을 분석하고 있어요", steps, onRetry, onClose }) {
  const opener = document.activeElement;
  const inertTargets = [...document.querySelectorAll(".app, .skip")];
  const state = steps.map(() => "pending"); // pending | active | done | error
  let cur = -1, startedAt = 0, timer = 0, closed = false, failed = false;

  const mark = (i) => h("span", { class: "pg-mark", "aria-hidden": "true" }, icon("check"), icon("alert"));
  const rows = steps.map((s, i) => h("li", { class: "pg-step", "data-s": "pending" },
    mark(i), h("div", { class: "pg-txt" }, h("b", null, s.label), h("small", { class: "pg-detail" }))));
  const elapsed = h("span", { class: "pg-elapsed", "aria-hidden": "true" });
  const status = h("p", { class: "pg-status", role: "status", "aria-live": "polite" });
  const body = h("div", { class: "pg-body" });
  const actions = h("div", { class: "pg-actions", hidden: true });

  const doc = h("div", { class: "pg-doc", "aria-hidden": "true" },
    h("i", { class: "pg-grid" }), h("i", { class: "pg-l l1" }), h("i", { class: "pg-l l2" }), h("i", { class: "pg-l l3" }), h("i", { class: "pg-l l4" }),
    h("span", { class: "pg-capsule" }), h("i", { class: "pg-beam" }),
    h("span", { class: "pg-ticks" }, h("i"), h("i"), h("i"), h("i"), h("i")));

  const panel = h("div", { class: "pg-panel", tabindex: "-1" },
    h("div", { class: "pg-head" }, doc,
      h("div", null, h("p", { class: "pg-eyebrow" }, "PILLCARE ANALYSIS"), h("h2", { id: "pg-title" }, title), elapsed)),
    h("ol", { class: "pg-steps" }, rows), status, body, actions);
  const root = h("div", { class: "pg", role: "dialog", "aria-modal": "true", "aria-labelledby": "pg-title" }, panel);
  root.addEventListener("keydown", (e) => { if (e.key === "Escape") e.preventDefault(); }); // 처리 중에는 닫히지 않게
  document.body.append(root);
  inertTargets.forEach((el) => { el.inert = true; });
  document.documentElement.classList.add("pg-lock"); // 로딩 중에는 뒤 화면이 스크롤되지 않게
  requestAnimationFrame(() => { root.classList.add("on"); panel.focus({ preventScroll: true }); });

  function paint() {
    rows.forEach((r, i) => { r.dataset.s = state[i]; });
    const s = steps[cur];
    if (!s) return;
    const sec = Math.floor((Date.now() - startedAt) / 1000);
    const slow = (s.slow || []).filter(([t]) => sec >= t).pop();
    const detail = slow ? slow[1] : s.detail;
    rows.forEach((r, i) => { r.querySelector(".pg-detail").textContent = i === cur && !failed ? detail || "" : ""; });
    elapsed.textContent = sec >= 5 ? `${sec}초 경과` : "";
    const line = failed ? "" : `${cur + 1}/${steps.length} ${s.label} · ${detail || ""}`;
    if (status.dataset.k !== `${cur}|${detail}|${failed}`) { status.dataset.k = `${cur}|${detail}|${failed}`; status.textContent = line; }
  }
  function tick() { if (!closed) paint(); }

  const api = {
    // i번째 단계를 시작합니다(그 앞 단계는 끝난 것으로 표시).
    set(i) {
      if (closed || failed) return;
      for (let k = 0; k < i; k++) state[k] = "done";
      state[i] = "active"; cur = i; startedAt = Date.now();
      clearInterval(timer); timer = setInterval(tick, 1000);
      paint();
    },
    // 성공: 마지막 단계까지 끝내고 잠깐 보여 준 뒤 resolve (그 사이 화면 전환을 시작하세요)
    async finish() {
      if (closed) return;
      api.set(steps.length - 1);
      await wait(650);
      state.fill("done"); clearInterval(timer); elapsed.textContent = ""; paint();
      status.textContent = "완료했어요. 결과 화면으로 이동해요.";
      await wait(450);
    },
    fail(err, hint) {
      if (closed) return;
      failed = true; clearInterval(timer);
      if (cur >= 0) state[cur] = "error";
      paint();
      const reason = err && (err.reason || err.message) ? String(err.reason || err.message) : "알 수 없는 오류가 났어요.";
      root.classList.add("err");
      panel.querySelector("h2").textContent = "처리하지 못했어요";
      elapsed.textContent = "";
      status.textContent = "";
      body.replaceChildren(h("div", { class: "pg-err", role: "alert" },
        h("b", null, cur >= 0 ? `${steps[cur].label} 단계에서 멈췄어요` : "처리가 멈췄어요"), h("p", null, reason),
        h("p", { class: "pg-hint" }, hint || "입력하신 내용은 그대로 남아 있어요. 잠시 뒤 다시 시도하거나, 확인 화면으로 돌아가 내용을 고친 뒤 다시 제출해 주세요.")));
      actions.hidden = false;
      actions.replaceChildren(
        h("button", { class: "btn", type: "button", onclick: () => { api.close(true); onRetry && onRetry(); } }, "다시 시도"),
        h("button", { class: "btn secondary", type: "button", onclick: () => { api.close(true); onClose && onClose(); } }, "확인 화면으로 돌아가기"));
      actions.firstChild.focus({ preventScroll: true });
    },
    close(restoreFocus = false) {
      if (closed) return;
      closed = true; clearInterval(timer);
      inertTargets.forEach((el) => { el.inert = false; });
      document.documentElement.classList.remove("pg-lock");
      root.classList.remove("on");
      setTimeout(() => root.remove(), reduce() ? 0 : 420);
      if (restoreFocus && opener && opener.isConnected) opener.focus?.({ preventScroll: true });
    },
  };
  return api;
}
