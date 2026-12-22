import { NotReadyError, getDrug } from "../api.js";
import { cancelChip, errorNotice, h, highlight, prepNotice } from "../ui.js";

// 공식 원문을 읽기 쉽게 줄 단위로 나눠 보여 줍니다. 글자는 바꾸지 않고 모양만 구분해요.
// - 제목 줄("1. 다음 환자에는 투여하지 말 것", "…할 것", "…경우:")은 굵게, 위에 간격
// - 항목 줄("1)", "(1)", "①")은 번호 뒤로 내어쓰기, 그 아래 단계("가.", "가)", "-", "·")는 한 번 더 들여쓰기
// 줄 바꿈 없이 한 줄로 들어온 긴 원문은 항목 번호 앞에서 줄을 나눕니다.
const ITEM1 = /^(\d{1,2}\)|\(\d{1,2}\)|[①-⑳])/;
const ITEM2 = /^([가-하][.)]|[-·•○▪]\s)/;
const HEAD_NUM = /^\d{1,2}\.\s*\S/;
const HEAD_END = /(것|것\.|경우|경우:|:|사항)$/;

function rawLines(text) {
  let t = String(text || "").replace(/\r\n?/g, "\n");
  if (!t.includes("\n") && t.length > 200) {
    t = t.replace(/\s+(?=(?:\d{1,2}\)|\(\d{1,2}\)|[①-⑳]))/g, "\n").replace(/\s+(?=\d{1,2}\.\s)/g, "\n");
  }
  return t.split("\n").map((l) => l.trim()).filter(Boolean);
}

function lineKind(line) {
  if (ITEM1.test(line) || (HEAD_NUM.test(line) && line.length > 80)) return "li";
  if (ITEM2.test(line)) return "li li2";
  if ((HEAD_NUM.test(line) && line.length <= 80) || (line.length <= 60 && HEAD_END.test(line)) || /^\[[^\]]{1,30}\]$/.test(line)) return "h";
  return "";
}

export function rawText(text, keywords = []) {
  return h("div", { class: "raw-text" }, rawLines(text).map((line) => {
    const kind = lineKind(line);
    return h(kind === "h" ? "p" : "div", { class: kind || null }, highlight(line, keywords));
  }));
}

// 약의 공식 원문(주의문구·허가 용법·이상반응)을 서랍(details)으로 보여 줍니다.
// 다른 페이지로 넘어가지 않고, 서랍을 처음 열 때 불러와서 그 자리에서 아래로 펼칩니다.
const drawer = (title, text) => h("details", { class: "orig" }, h("summary", null, title), h("blockquote", null, rawText(text)));

// 약품 정보의 주의사항을 종류(알러지·영양제·음식·음주·함께 먹는 약)별로 묶습니다. 같은 종류는 태그를 하나만 답니다.
export function groupCautions(cautions) {
  const groups = [];
  for (const c of cautions || []) {
    let g = groups.find((x) => x.kind === c.kind);
    if (!g) groups.push((g = { kind: c.kind, label: c.label, items: [] }));
    g.items.push(c.text);
  }
  return groups;
}
export const cautionGroupNodes = (groups) => groups.map((g) => h("div", { class: "caution-group" },
  h("span", { class: "chip check" }, g.label), h("ul", { class: "caution-list" }, g.items.map((t) => h("li", null, t)))));

// host: 펼쳐지는 <details> (처음 열릴 때 한 번만 불러옴). body: 내용이 들어갈 요소.
export function lazyRawDrawers(host, body, itemSeq, { caution = true, ordered = false } = {}) {
  let loaded = false;
  host.addEventListener("toggle", async () => {
    if (!host.open || loaded) return;
    loaded = true;
    body.replaceChildren(h("p", { class: "muted small", role: "status" }, "원문을 불러오는 중이에요…"));
    try {
      const info = await getDrug(itemSeq);
      const notice = cancelChip(info.permit_status || info.cancel_status)
        ? h("div", null, cancelChip(info.permit_status || info.cancel_status), h("span", { class: "small muted", style: "margin-left:8px" }, "허가가 끝난 약이에요. 예전 처방전에는 나올 수 있어요."))
        : null;
      const efficacy = info.efficacy ? drawer("효능·효과", info.efficacy) : null;
      const warning = info.official_warning_raw ? drawer("경고 원문", info.official_warning_raw) : null;
      const cautionD = caution && info.official_caution_raw ? drawer("공식 주의문구 원문", info.official_caution_raw) : null;
      const dosage = info.official_dosage_raw ? drawer(ordered ? "제품 허가 용법·용량 원문" : "제품 허가 용법 원문", info.official_dosage_raw) : null;
      const interaction = info.official_interaction_raw ? drawer("상호작용 원문", info.official_interaction_raw) : null;
      const side = info.official_side_effects_raw ? drawer("이상반응 원문", info.official_side_effects_raw) : null;
      // ordered: 복약 안내 화면용 순서 (공식 주의문구 → 효능·효과 → 허가 용법·용량 → 상호작용 → 이상반응)
      const parts = (ordered ? [warning, cautionD, efficacy, dosage, interaction, side] : [efficacy, warning, cautionD, dosage, interaction, side]).filter(Boolean);
      // 주의사항: 원문 서랍들 맨 아래에, 접어 둔 채로 붙입니다 (펼치면 알러지·영양제·음식·음주·함께 먹는 약 순)
      const groups = groupCautions((info.form_hints || {}).cautions);
      if (groups.length) {
        parts.push(h("details", { class: "orig caution-fold-g" },
          h("summary", null, "주의사항 ", h("span", { class: "chip", style: "margin-left:4px" }, "약품 정보"), h("span", { class: "muted small", style: "margin-left:8px" }, groups.map((g) => g.label).join(" · "))),
          h("div", { class: "stack", style: "gap:6px;padding-top:4px" }, ...cautionGroupNodes(groups),
            h("p", { class: "muted small" }, "식약처 공식 자료의 문장을 그대로 보여 드려요."))));
      }
      const empty = h("p", { class: "muted small" }, "이 약은 공식 허가사항 원문이 아직 등록되어 있지 않아요. 약봉투의 복약 안내를 보거나 의사·약사에게 확인해 주세요.");
      body.replaceChildren(...[notice, ...(parts.length ? parts : [empty])].filter(Boolean));
    } catch (e) {
      loaded = false; // 실패하면 다음에 열 때 다시 시도
      body.replaceChildren(e instanceof NotReadyError ? prepNotice(e) : errorNotice(e.message || "원문을 불러오지 못했어요."));
    }
  });
}
