import { ApiError, NotReadyError, auth, getProfile, putProfile, searchChatDrugs } from "../api.js";
import { errorNotice, field, h, icon, prepNotice, selectField, toast } from "../ui.js";

export const DRIVING_FREQ = [["RARELY", "거의 안 해요"], ["SOMETIMES", "가끔"], ["WEEKLY_3_PLUS", "주 3회 이상"], ["DAILY", "매일"]];
export const ALCOHOL_FREQ = [["NONE", "마시지 않아요"], ["MONTHLY_1_2", "월 1~2회"], ["WEEKLY_1_2", "주 1~2회"], ["WEEKLY_3_PLUS", "주 3회 이상"]];

// 생활정보를 확인한 지 이만큼 지나면 "지금도 그대로인가요?"를 물어봅니다 (함께 먹는 약·건강기능식품은 자주 바뀌어서)
export const STALE_DAYS = 30;
const DAY = 24 * 60 * 60 * 1000;
export const daysSince = (iso) => {
  const t = Date.parse(iso || "");
  return Number.isNaN(t) ? null : Math.max(0, Math.floor((Date.now() - t) / DAY));
};
export const fmtDate = (iso) => {
  const t = Date.parse(iso || "");
  return Number.isNaN(t) ? "" : new Date(t).toLocaleDateString("ko-KR", { month: "long", day: "numeric" });
};
/* '마지막 확인' 날짜는 내 정보에서 저장(또는 '그대로예요')한 때입니다.
   서버 updated_at은 진료 질문지가 알러지·증상을 내 정보에 더할 때도 바뀌어서, 그때는 이전 확인 날짜를
   이 브라우저에 { u: 그때의 updated_at, c: 이전 확인 날짜 }로 남겨 둡니다. u가 지금 updated_at과 같을 때만 c를 씁니다. */
const CHECKED_KEY = "pc-life-checked";
const readChecked = () => { try { return JSON.parse(localStorage.getItem(CHECKED_KEY) || "null"); } catch { return null; } };
export const lifeCheckedAt = (profile) => {
  const u = profile && profile.updated_at;
  const kept = readChecked();
  return kept && u && kept.u === u ? kept.c : u;
};
export const keepLifeChecked = (before, saved) => {
  try { if (saved && saved.updated_at) localStorage.setItem(CHECKED_KEY, JSON.stringify({ u: saved.updated_at, c: lifeCheckedAt(before) || saved.updated_at })); } catch { /* 저장소를 못 쓰면 서버 날짜를 그대로 씀 */ }
};
const clearLifeChecked = () => { try { localStorage.removeItem(CHECKED_KEY); } catch { /* 무시 */ } };
const shortName = (name = "") => String(name).replace(/\s*\(.*$/, "").trim() || String(name);

/* 하나씩 넣고 빼는 칩 입력. 쉼표로 이어 쓰던 칸을 대신합니다.
   - Enter·쉼표·"추가"로 넣고 ✕로 뺍니다. 쉼표로 여러 개를 붙여 넣어도 나눠서 넣어요.
   - suggest가 있으면 입력하는 동안 약 이름 후보를 보여 줍니다. */
function chipField({ id, label, values, placeholder, hint, max, maxLen, warn = false, suggest = false, onChange }) {
  let list = [...(values || [])];
  // 저장돼 있던 항목과 이번에 새로 추가한 항목을 다른 색으로 구분합니다
  const saved = new Set(list.map((x) => x.toLowerCase()));
  const chips = h("div", { class: "qchips", "aria-live": "polite" });
  const input = h("input", { id, class: "input", placeholder, maxlength: String(maxLen), autocomplete: "off", enterkeyhint: "done" });
  const addBtn = h("button", { class: "btn secondary", type: "button" }, "추가");
  const limitMsg = h("span", { class: "hint me-chip-limit" });
  const sugg = suggest ? h("ul", { class: "me-sugg", role: "listbox", "aria-label": `${label} 후보`, hidden: true }) : null;

  const paint = () => {
    chips.replaceChildren(...list.map((t, i) => h("span", { class: "qchip " + (saved.has(t.toLowerCase()) ? "saved" : "new"), title: saved.has(t.toLowerCase()) ? "저장됨" : "새로 추가 (저장 전)" },
      saved.has(t.toLowerCase()) ? h("span", { class: "qmark" }, icon("check")) : h("span", { class: "qmark", "aria-hidden": "true" }, "+"), t,
      h("button", { type: "button", "aria-label": `${t} 빼기`, title: "빼기", onclick: () => { list.splice(i, 1); paint(); onChange?.(); input.focus(); } }, icon("x")))));
    const full = list.length >= max;
    input.disabled = full; addBtn.disabled = full;
    input.placeholder = full ? `최대 ${max}개까지 적을 수 있어요` : placeholder;
    limitMsg.textContent = list.length ? `${list.length}/${max}개` : "";
  };
  // 넣기: 쉼표·줄바꿈으로 나눠 앞뒤 공백을 지우고, 이미 있는 항목(대소문자 무시)은 건너뜁니다
  const addText = (text) => {
    let added = 0;
    for (const raw of String(text).split(/[,，、\n]/)) {
      const t = raw.trim().slice(0, maxLen);
      if (!t || list.length >= max || list.some((x) => x.toLowerCase() === t.toLowerCase())) continue;
      list.push(t); added += 1;
    }
    if (added) { paint(); onChange?.(); }
    return added;
  };
  const commit = () => { if (input.value.trim()) addText(input.value); input.value = ""; hideSugg(); };

  let timer = 0, seq = 0;
  function hideSugg() { if (sugg) { sugg.hidden = true; sugg.replaceChildren(); } clearTimeout(timer); seq += 1; }
  input.addEventListener("keydown", (e) => {
    if (e.isComposing) return; // 한글 조합 중 Enter는 글자 확정용
    if (e.key === "Enter" || e.key === ",") { e.preventDefault(); commit(); }
    else if (e.key === "Escape") hideSugg();
  });
  input.addEventListener("paste", (e) => {
    const text = e.clipboardData?.getData("text") || "";
    if (/[,，、\n]/.test(text)) { e.preventDefault(); addText(text); }
  });
  addBtn.addEventListener("click", () => { commit(); input.focus(); });
  if (sugg) {
    input.addEventListener("input", () => {
      const term = input.value.trim();
      clearTimeout(timer);
      const my = ++seq;
      if (term.length < 2) { sugg.hidden = true; sugg.replaceChildren(); return; }
      timer = setTimeout(async () => {
        try {
          const r = await searchChatDrugs(term);
          if (my !== seq) return; // 더 최근 입력이 있으면 버림
          const names = [...new Set(((r && r.items) || []).map((d) => shortName(d.item_name)))]
            .filter((n) => !list.some((x) => x.toLowerCase() === n.toLowerCase())).slice(0, 5);
          sugg.replaceChildren(...names.map((n) => h("li", null, h("button", { type: "button", role: "option", "aria-selected": "false",
            onclick: () => { addText(n); input.value = ""; hideSugg(); input.focus(); } }, icon("pill"), n))));
          sugg.hidden = names.length === 0;
        } catch { if (my === seq) hideSugg(); }
      }, 300);
    });
  }
  paint();
  const el = h("div", { class: "field me-chipfield" },
    h("label", { for: id }, label),
    chips,
    h("div", { class: "qadd" }, input, addBtn),
    sugg,
    h("div", { class: "me-chip-foot" }, hint ? h("span", { class: "hint" }, hint) : null, limitMsg));
  return {
    el,
    // 저장할 때: 아직 "추가"를 누르지 않고 칸에 남아 있는 글자도 함께 넣습니다
    values: () => { commit(); return [...list]; },
    set: (next) => { list = [...(next || [])]; paint(); },
    focus: () => { input.focus(); input.scrollIntoView({ block: "center", behavior: "smooth" }); },
  };
}

// 내 정보: 계정 상태 + 생활정보(직업·운전 습관 등) 등록·수정. 로그인 또는 비회원(로그인 없이 시작)으로 사용.
export default async function me() {
  const head = h("header", { class: "page-head" }, h("div", null, h("h1", null, "내 정보")));

  const editBtn = h("button", { class: "btn secondary", type: "button" }, "수정하기");
  const account = h("section", { class: "card stack", "aria-labelledby": "acc-h" },
    h("h2", { id: "acc-h" }, "계정"),
    auth.loggedIn && !auth.guest ? h("div", { class: "welcome" }, h("p", { style: "font-weight:700;font-size:1.1rem;margin:0" }, `${auth.displayName || "회원"}님, 환영합니다.`), h("p", { class: "muted", style: "margin:4px 0 0" }, "오늘도 건강한 하루를 시작해 보세요."))
      : h("p", { class: "muted" }, auth.guest ? "로그인 없이 이용 중이에요. 로그인하면 기록을 계정에 보관할 수 있어요." : "로그인하지 않았어요."),
    h("div", { class: "row" },
      h("a", { class: "btn secondary", href: "#/mymeds" }, icon("pill"), "내 약 보기"),
      editBtn,
      auth.loggedIn && !auth.guest ? null : h("a", { class: "btn", href: "#/login" }, "로그인"),
      auth.loggedIn && !auth.guest ? null : h("a", { class: "btn secondary", href: "#/signup" }, "회원가입"),
      auth.entered ? h("button", { class: "btn ghost", type: "button", onclick: async () => { await auth.logout(); location.hash = "#/"; location.reload(); } }, auth.loggedIn ? "로그아웃" : "처음 화면으로") : null));

  let profile = null, note = null;
  try { profile = await getProfile(); }
  catch (e) {
    if (e instanceof NotReadyError) note = prepNotice(e);
    else if (!(e instanceof ApiError && e.status === 404)) note = errorNotice(e.message);
  }
  const p = profile || {};

  let cur = { ...p };
  let editing = false;
  const lifeBox = h("div", { class: "stack" });
  const savedBox = h("div", { "aria-live": "polite" }); // 저장 완료 안내(조회 화면 맨 위)

  /* 마지막으로 확인(저장)한 날과 "지금도 그대로인가요?" 다시 묻기 */
  const checked = h("div", { class: "me-checked", "aria-live": "polite" });
  function paintChecked(iso) {
    const days = daysSince(iso);
    if (days === null) { checked.replaceChildren(); return; }
    const when = days === 0 ? "오늘" : `${days}일 전`;
    const line = h("p", { class: "muted small me-checked-line" }, icon("check"), `마지막 확인: ${fmtDate(iso)} (${when})`);
    if (days < STALE_DAYS) { checked.replaceChildren(line); return; }
    const keepBtn = h("button", { class: "btn", type: "button" }, "그대로예요");
    keepBtn.addEventListener("click", async () => {
      keepBtn.disabled = true;
      try { await persist(payloadOf(cur)); showView(true); }
      catch (err) { toast(err instanceof ApiError ? err.message : "저장하지 못했어요."); }
      finally { keepBtn.disabled = false; }
    });
    checked.replaceChildren(h("div", { class: "notice drive me-stale", role: "status" }, icon("alert"),
      h("div", null,
        h("b", null, `생활정보를 확인한 지 ${days}일 지났어요. 지금도 그대로인가요?`),
        h("span", { class: "small" }, "특히 함께 먹는 약·건강기능식품이 바뀌었으면 고쳐 주세요. 진료 질문지에 그대로 담겨요."),
        h("div", { class: "row me-stale-actions" },
          keepBtn,
          h("button", { class: "btn secondary", type: "button", onclick: () => showEdit("supplements") }, "고칠게요")))));
  }
  paintChecked(lifeCheckedAt(p));

  const payloadOf = (c) => ({
    occupation: c.occupation || null, driving_hours_per_day: c.driving_hours_per_day ?? null, driving_frequency: c.driving_frequency || null, alcohol_frequency: c.alcohol_frequency || null,
    allergies: c.allergies || [], supplements: c.supplements || [], discomfort_symptoms: c.discomfort_symptoms || [],
    consent_to_use: true, // 생활정보 활용 동의는 가입·비회원 시작 때 이미 받았습니다
  });
  // 저장 → 서버가 정리한 값으로 cur 갱신
  async function persist(payload) {
    const saved = await putProfile(payload);
    cur = saved && typeof saved === "object" ? { ...payload, ...saved } : { ...cur, ...payload };
    clearLifeChecked(); // 내 정보에서 직접 저장했으니 확인 날짜 = 서버 저장 시각
    paintChecked((saved && saved.updated_at) || new Date().toISOString());
    return saved;
  }

  /* ---- 조회 화면(저장된 내용, 수정 불가) ---- */
  const label = (list, v) => (list.find(([k]) => k === v) || [])[1];
  const row = (k, v) => h("div", { class: "me-row" }, h("dt", null, k), h("dd", null, v || h("span", { class: "muted" }, "입력 안 함")));
  const chipRow = (k, arr, warn) => row(k, arr && arr.length ? h("span", { class: "qchips" }, arr.map((t) => h("span", { class: "qchip ro", title: "저장됨" }, h("span", { class: "qmark" }, icon("check")), t))) : null);
  function showView(justSaved = false) {
    editing = false;
    editBtn.hidden = false;
    savedBox.replaceChildren(justSaved ? h("div", { class: "notice ok", role: "status" }, icon("check"),
      h("div", null, h("b", null, `저장했어요 (${new Date().toLocaleTimeString("ko-KR", { hour: "numeric", minute: "2-digit" })})`),
        h("span", { class: "small" }, "진료 질문지에 바로 반영돼요. "), h("a", { href: "#/questions" }, "진료 질문지 보기"))) : null);
    if (justSaved) { toast("저장했어요"); }
    lifeBox.replaceChildren(
      savedBox,
      h("dl", { class: "me-view" },
        row("직업·운전 형태", cur.occupation),
        row("운전 빈도", label(DRIVING_FREQ, cur.driving_frequency)),
        row("평균 운전 시간", cur.driving_hours_per_day != null && cur.driving_hours_per_day !== "" ? `하루 ${cur.driving_hours_per_day}시간` : null),
        row("음주 빈도", label(ALCOHOL_FREQ, cur.alcohol_frequency)),
        chipRow("함께 먹는 약·건강기능식품", cur.supplements),
        chipRow("알러지", cur.allergies, true),
        chipRow("불편한 증상", cur.discomfort_symptoms)),
      h("p", { class: "muted small" }, "여기에 적은 알러지·약·증상은 진료 질문지와 의료진 상담 질문지에 자동으로 담겨요. 고치려면 위의 ‘수정하기’를 눌러 주세요."));
  }

  /* ---- 수정 화면 ---- */
  function showEdit(focusId) {
    editing = true;
    editBtn.hidden = true;
    const msg = h("div", { "aria-live": "polite" });
    const btn = h("button", { class: "btn lg block", type: "submit" }, "저장");
    const cancel = h("button", { class: "btn ghost lg block", type: "button", onclick: () => showView() }, "취소");
    const allergies = chipField({ id: "allergies", label: "알러지 (선택)", values: cur.allergies, placeholder: "예: 페니실린", max: 20, maxLen: 60, warn: true });
    const supplements = chipField({ id: "supplements", label: "함께 먹는 약·건강기능식품 (선택)", values: cur.supplements, placeholder: "예: 오메가3 (두 글자부터 약 후보가 나와요)", max: 10, maxLen: 100, suggest: true,
      hint: "새로 먹기 시작하면 추가, 끊었으면 ✕로 빼 주세요." });
    const discomfort = chipField({ id: "discomfort", label: "불편한 증상 (선택)", values: cur.discomfort_symptoms, placeholder: "예: 낮에 졸려요", max: 10, maxLen: 100 });
    const form = h("form", { class: "stack" },
      h("p", { class: "muted small" }, "상담 질문지를 만들 때만 사용해요. 입력은 모두 선택이고, 입력하지 않은 내용은 사용하지 않아요. 새로 추가한 항목은 다른 색으로 보여요."),
      h("div", { class: "form-grid two" },
        field({ id: "occupation", label: "직업·운전 형태", value: cur.occupation || "", placeholder: "예: 야간 택시 운전기사" }),
        selectField({ id: "driving_frequency", label: "운전 빈도", options: DRIVING_FREQ, value: cur.driving_frequency, placeholder: "선택 안 함" }),
        field({ id: "daily_driving_hours", label: "평균 운전 시간", type: "number", min: "0", max: "24", step: "0.5", value: cur.driving_hours_per_day ?? "", hint: "하루 평균, 시간 단위" }),
        selectField({ id: "alcohol_frequency", label: "음주 빈도", options: ALCOHOL_FREQ, value: cur.alcohol_frequency, placeholder: "선택 안 함" })),
      h("div", { class: "form-grid" }, supplements.el, allergies.el, discomfort.el),
      msg, btn, cancel);
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (btn.disabled) return;
      msg.replaceChildren();
      const fd = new FormData(form);
      const s = (k) => String(fd.get(k) || "").trim();
      const hours = s("daily_driving_hours");
      btn.disabled = true; btn.textContent = "저장 중…";
      try {
        await persist({
          occupation: s("occupation") || null, driving_hours_per_day: hours === "" ? null : Number(hours), driving_frequency: s("driving_frequency") || null, alcohol_frequency: s("alcohol_frequency") || null,
          allergies: allergies.values(), supplements: supplements.values(), discomfort_symptoms: discomfort.values(),
          consent_to_use: true,
        });
        showView(true); // 저장된 화면으로 넘어가며 저장 메시지를 보여 줍니다
        window.scrollTo({ top: 0, behavior: "smooth" });
      } catch (err) {
        btn.textContent = "저장";
        msg.replaceChildren(err instanceof NotReadyError ? prepNotice(err) : errorNotice(err instanceof ApiError ? err.message : "저장하지 못했어요."));
      } finally { btn.disabled = false; }
    });
    lifeBox.replaceChildren(form);
    if (focusId === "supplements") supplements.focus();
  }
  editBtn.addEventListener("click", () => showEdit());
  showView();

  return h("div", { class: "stack me-page", style: "max-width:720px" }, head, account,
    h("section", { class: "card stack", "aria-labelledby": "life-h" }, h("h2", { id: "life-h" }, "생활정보"), note, checked, lifeBox));
}
