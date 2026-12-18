import { lazyRawDrawers } from "./raw-drawer.js";
import { NotReadyError, searchDrugs } from "../api.js";
import { cancelChip, dwBadge, errorNotice, h, icon, prepNotice } from "../ui.js";
import { glideTo } from "../scroll.js";

const SIZE = 10;

// 약 이름·성분명 직접 검색 (OCR이 실패해도 쓸 수 있어요)
export default async function search({ args }) {
  let q = (args[0] || "").trim();
  // 검색은 화면을 다시 그리지 않고 그 자리에서 결과만 바꿉니다 (화면이 위로 올라가거나 깜빡이지 않게).
  // 주소는 pushState로 바꿔서 뒤로 가기·새로고침·공유 링크는 그대로 동작합니다.
  const form = h("form", { class: "row", role: "search", onsubmit: (e) => {
    e.preventDefault();
    const v = e.target.q.value.trim();
    if (v.length === 1) { list.replaceChildren(); foot.replaceChildren(errorNotice("검색어는 2글자 이상 입력해 주세요.")); return; }
    history.pushState(null, "", v ? `#/search/${encodeURIComponent(v)}` : "#/search");
    q = v; pageNo = 0; shown = 0; list.replaceChildren();
    if (!v) { foot.replaceChildren(); return; }
    document.activeElement && document.activeElement.blur && document.activeElement.blur(); // 모바일 키보드 닫기
    load();
  } },
    h("div", { class: "field", style: "flex:1;min-width:200px" },
      h("label", { class: "sr", for: "q" }, "약 이름 또는 성분명"),
      h("input", { id: "q", name: "q", class: "input", type: "search", value: q, placeholder: "약 이름이나 성분명을 입력하세요", autocomplete: "off" })),
    h("button", { class: "btn", type: "submit" }, icon("search"), "검색"));

  const head = h("header", { class: "page-head" },
    h("div", null, h("h1", null, "약 이름으로 찾기"), h("p", { class: "sub" }, "사진 인식이 어려울 때 약 이름으로 바로 확인해요.")));
  let pageNo = 0, shown = 0;
  const list = h("ul", { class: "list", "aria-label": "검색 결과" });
  const foot = h("div", { class: "stack", "aria-live": "polite" });
  const page = h("div", { class: "stack" }, head, form, list, foot);
  if (q.length === 1) { foot.replaceChildren(errorNotice("검색어는 2글자 이상 입력해 주세요.")); return page; }

  // 운전 분류 이름표: 약 상세와 같은 기준(백엔드 DRIVING_CODE_BASIS = broad, 없으면 strict).
  // 원문 분석 전인 약은 '주의 없음'으로 보이지 않게 '분석 전'으로 둡니다.
  const driveTag = (d) => {
    if (d.driving_check_status === "NOT_ANALYZED") return h("span", { class: "chip" }, "운전 분석 전");
    const code = d.dw_code_broad || d.dw_code_strict;
    return code ? dwBadge(code) : null;
  };

  // 검색 결과도 다른 페이지로 넘어가지 않고, 누르면 아래로 펼쳐져 원문 서랍을 보여 줍니다.
  // 운전 주의 근거와 복용법은 '약 상세 보기'로 이동해서 봅니다.
  const row = (d) => {
    const body = h("div", { class: "stack", style: "gap:8px" });
    const tags = [driveTag(d), cancelChip(d.permit_status || d.cancel_status)].filter(Boolean);
    const host = h("details", { class: "med-more" },
      h("summary", { class: "item" },
        h("div", { class: "grow" }, h("div", { class: "name" }, d.item_name),
          h("div", { class: "meta" }, [d.entp_name, d.main_ingredient, d.strength, d.dosage_form].filter(Boolean).join(" · ")),
          tags.length ? h("div", { class: "row", style: "margin-top:6px;gap:6px" }, ...tags) : null),
        icon("chevron", "go")),
      h("div", { class: "stack med-body" },
        h("a", { class: "btn secondary", href: `#/drug/${encodeURIComponent(d.item_seq)}` }, "약 상세 보기 (운전 주의 근거, 복용법)"),
        body));
    lazyRawDrawers(host, body, d.item_seq);
    // 약을 누르면 그 약이 화면 위쪽에 오도록 부드럽게 이동합니다 (펼친 내용이 아래로 길어지므로)
    host.addEventListener("toggle", () => {
      if (!host.open) return;
      requestAnimationFrame(() => glideTo(host, { offset: 92 }));
    });
    return h("li", null, host);
  };

  async function load() {
    foot.replaceChildren(h("p", { class: "muted", role: "status" }, "찾는 중이에요…"));
    try {
      const r = await searchDrugs(q, pageNo + 1, SIZE);
      pageNo += 1;
      list.append(...(r.items || []).map(row));
      shown += (r.items || []).length;
      if (!shown) {
        foot.replaceChildren(h("div", { class: "card empty" }, icon("help"), h("h2", null, "확인 불가"),
          h("p", { class: "muted" }, `‘${q}’에 맞는 약을 찾지 못했어요. 철자를 확인하거나 약봉투에 적힌 이름을 입력해 보세요.`)));
      } else if (shown < r.total_count) {
        foot.replaceChildren(h("button", { class: "btn secondary", type: "button", onclick: load }, `더 보기 (${shown}/${r.total_count})`));
      } else foot.replaceChildren(h("p", { class: "muted small" }, `총 ${r.total_count}건`));
    } catch (e) {
      foot.replaceChildren(e instanceof NotReadyError ? prepNotice(e) : errorNotice(e.message));
    }
  }
  if (q) await load();
  return page;
}
