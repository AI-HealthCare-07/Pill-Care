import { ApiError, NotReadyError, deleteMyMedication, discardGuide, getGuide, getProfile, listGuides, listMyMedications, putProfile } from "../api.js";
import { addToCard, cardChanged, cardText, forgetGuide, forgetMed, removeMed, state } from "../state.js";
import { DISCLAIMER, errorNotice, fmtDate, h, icon, prepNotice, toast } from "../ui.js";

// 내 약: 내 정보에 등록된 약을 한곳에서 봅니다.
//  1) 처방 결과에서 확인을 마친 복용 중인 약 (서버 복약 목록)
//  2) 내 정보에 적어 둔 함께 먹는 약·건강기능식품
// 질문지에 담긴 약은 표시되고, 아직 안 담긴 약은 "질문지에 담기"로 바로 넣을 수 있어요.
const inCard = (name) => state.card.meds.some((x) => x.text === cardText(name));

function doseText(m) {
  const per = m.dose_per_time != null ? `1회 ${Number(m.dose_per_time)}${m.dose_unit || ""}` : "";
  const day = m.times_per_day != null ? `하루 ${m.times_per_day}번` : "";
  const days = m.total_days ? `${m.total_days}일분` : "";
  return [per, day, days].filter(Boolean).join(" · ");
}

// 같은 버튼으로 넣기·빼기: 담겨 있으면 '질문지에 담겨 있어요'(누르면 뺌), 아니면 '질문지에 담기'(누르면 넣음)
function cardButton(name, from) {
  const btn = h("button", { class: "btn secondary", type: "button" });
  const paint = () => {
    const has = inCard(name);
    btn.classList.toggle("is-in-card", has);
    btn.setAttribute("aria-pressed", String(has));
    btn.title = has ? "누르면 질문지에서 빼요" : "";
    btn.replaceChildren(icon(has ? "check" : "doc"), has ? "질문지에 담겨 있어요" : "질문지에 담기");
  };
  btn.addEventListener("click", () => {
    if (inCard(name)) {
      removeMed(state.card.meds.findIndex((x) => x.text === cardText(name)));
      toast("질문지에서 뺐어요");
    } else if (addToCard("meds", name, from)) { toast("질문지에 담았어요"); cardChanged(); }
    paint();
  });
  paint();
  return btn;
}

// 삭제 버튼: 한 번 더 확인한 뒤 지우고, 성공하면 그 줄을 목록에서 뺍니다. 실패하면 이유를 알려 줍니다.
function deleteButton(name, doDelete, li) {
  const btn = h("button", { class: "btn ghost danger-ghost", type: "button", "aria-label": `${name} 삭제` }, icon("x"), "삭제");
  btn.addEventListener("click", async () => {
    if (!confirm(`'${name}'을(를) 내 약 목록에서 삭제할까요?`)) return;
    btn.disabled = true;
    try {
      await doDelete();
      forgetMed(name); // 진료 질문지에서도 뺍니다
      const ul = li.parentElement;
      li.remove();
      toast("삭제했어요");
      if (ul && !ul.children.length) ul.replaceWith(h("p", { class: "muted" }, "목록이 비었어요."));
    } catch (e) {
      btn.disabled = false;
      toast(e instanceof NotReadyError ? "서버에 연결하지 못했어요. 잠시 뒤 다시 시도해 주세요." : (e instanceof ApiError ? e.message : "삭제하지 못했어요."));
    }
  });
  return btn;
}

// 처방 결과 한 건: 누르면 서랍이 열려 들어 있는 약이 보입니다. 약 목록은 처음 열 때 불러옵니다.
function guideRow(g) {
  const date = fmtDate(g.created_at);
  const body = h("div", { class: "stack med-body", "aria-live": "polite" });
  const li = h("li");
  const del = h("button", { class: "btn ghost danger-ghost", type: "button" }, "결과 삭제");
  del.addEventListener("click", async () => {
    if (!confirm(`${date} 처방 결과를 서버에서 삭제할까요? 이 결과로 추가된 복용 중인 약도 함께 지워지고, 되돌릴 수 없어요.`)) return;
    del.disabled = true;
    try {
      // 함께 지워진 약은 진료 질문지에서도 빼야 해서, 삭제 전후의 복용 목록을 비교합니다 (조회에 실패해도 삭제는 진행)
      const names = () => listMyMedications().then((r) => (r || []).map((m) => (m.drug && m.drug.item_name) || m.raw_name)).catch(() => null);
      const before = await names();
      await discardGuide(g.guide_id);
      forgetGuide(g.guide_id);
      const after = await names();
      if (before && after) before.filter((n) => !after.includes(n)).forEach(forgetMed);
      toast("처방 결과를 삭제했어요");
      window.dispatchEvent(new HashChangeEvent("hashchange")); // 복용 중인 약 목록까지 다시 그립니다
    } catch (e) {
      del.disabled = false;
      toast(e instanceof NotReadyError ? "서버에 연결하지 못했어요. 잠시 뒤 다시 시도해 주세요." : (e instanceof ApiError ? e.message : "삭제하지 못했어요."));
    }
  });

  // 서랍 아래 한 줄: 결과 보기(완성된 결과만) - 결과 삭제
  const view = g.status === "DONE" ? h("a", { class: "btn secondary", href: `#/guide/${encodeURIComponent(g.guide_id)}` }, "결과 보기") : null;

  let loaded = false, loading = false;
  async function load() {
    if (loaded || loading) return;
    loading = true;
    body.replaceChildren(h("p", { class: "muted small" }, "약 목록을 불러오는 중이에요…"));
    let content;
    try {
      // 만들지 못한 결과는 약 목록이 없어서 삭제만 할 수 있어요.
      if (g.status !== "DONE") content = h("p", { class: "muted small" }, "완성되지 않은 결과라 약 목록이 없어요.");
      else {
        const names = ((await getGuide(g.guide_id)).medication_guides || []).map((m) => m.item_name);
        content = names.length
          ? h("ul", { "aria-label": "처방 결과의 약", style: "margin:0;padding-left:20px" }, names.map((n) => h("li", null, n)))
          : h("p", { class: "muted small" }, "약 정보가 없어요.");
      }
      loaded = true;
    } catch (e) {
      content = errorNotice(e instanceof ApiError ? e.message : "약 목록을 불러오지 못했어요. 닫았다가 다시 열어 주세요.");
    }
    loading = false;
    body.replaceChildren(content, h("div", { class: "row guide-actions" }, view, del));
  }

  li.append(h("details", { class: "med-more", ontoggle: (e) => { if (e.target.open) load(); } },
    h("summary", { class: "item" },
      h("div", { class: "grow" },
        h("div", { class: "name" }, `${date} 처방 결과`),
        g.status === "DONE" ? null : h("div", { class: "meta" }, g.status === "FAILED" ? "만들지 못했어요" : "만드는 중이에요")),
      icon("chevron", "go")),
    body));
  return li;
}

export default async function mymeds() {
  const head = h("header", { class: "page-head" },
    h("div", null, h("h1", null, "내 약"), h("p", { class: "sub" }, "내 정보에 등록된 약을 한곳에서 볼 수 있어요.")));
  const back = h("a", { href: "#/me", class: "small" }, "← 내 정보");

  const [medsRes, profRes, guidesRes] = await Promise.allSettled([listMyMedications(), getProfile(), listGuides()]);

  // 1) 처방으로 확인한 약
  let medsSection;
  if (medsRes.status === "rejected") {
    const e = medsRes.reason;
    medsSection = h("section", { class: "card stack" }, h("h2", null, "복용 중인 약"),
      e instanceof NotReadyError ? prepNotice(e) : errorNotice(e instanceof ApiError ? e.message : "약 목록을 불러오지 못했어요."));
  } else {
    const list = (medsRes.value || []).filter((m) => m.is_active !== false);
    medsSection = h("section", { class: "card stack", "aria-labelledby": "mm-h" },
      h("h2", { id: "mm-h" }, "복용 중인 약 ", h("span", { class: "muted small" }, "(처방 확인 완료)")),
      list.length
        ? h("ul", { class: "list", "aria-label": "복용 중인 약" }, list.map((m) => {
          const name = (m.drug && m.drug.item_name) || m.raw_name;
          const meta = [doseText(m), m.end_date ? `~ ${fmtDate(m.end_date)}` : ""].filter(Boolean).join(" · ");
          const li = h("li");
          li.append(h("div", { class: "item med-row" },
            h("div", { class: "grow" },
              m.drug && m.drug.item_seq ? h("a", { class: "name", href: `#/drug/${encodeURIComponent(m.drug.item_seq)}`, style: "color:inherit" }, name) : h("div", { class: "name" }, name),
              meta ? h("div", { class: "meta" }, meta) : null),
            h("div", { class: "row med-actions" }, cardButton(name, "guide"), deleteButton(name, () => deleteMyMedication(m.id), li))));
          return li;
        }))
        : h("div", { class: "empty" }, icon("pill"), h("p", { class: "muted" }, "아직 확인을 마친 약이 없어요. 처방전을 올려 확인하면 여기에 모여요."), h("a", { class: "btn", href: "#/" }, "처방전 올리기")));
  }

  // 저장된 처방 결과
  const guides = guidesRes.status === "fulfilled" ? (guidesRes.value || []) : [];
  const guideSection = h("section", { class: "card stack", "aria-labelledby": "mg-h" },
    h("h2", { id: "mg-h" }, "처방 결과"),
    guidesRes.status === "rejected"
      ? errorNotice(guidesRes.reason instanceof ApiError ? guidesRes.reason.message : "처방 결과를 불러오지 못했어요.")
      : guides.length
        ? h("ul", { class: "list", "aria-label": "처방 결과" }, guides.map(guideRow))
        : h("p", { class: "muted" }, "저장된 처방 결과가 없어요."));

  // 2) 내 정보의 함께 먹는 약
  const supp = profRes.status === "fulfilled" && profRes.value ? (profRes.value.supplements || []) : [];
  const suppSection = h("section", { class: "card stack", "aria-labelledby": "ms-h" },
    h("h2", { id: "ms-h" }, "함께 먹는 약·건강기능식품 ", h("span", { class: "muted small" }, "(내 정보)")),
    supp.length
      ? h("ul", { class: "list", "aria-label": "함께 먹는 약" }, supp.map((t) => {
        const li = h("li");
        // 내 정보의 함께 먹는 약 목록에서 이 항목만 빼고 저장합니다 (나머지 생활정보는 그대로)
        const remove = async () => {
          const p = (await getProfile()) || {};
          await putProfile({
            occupation: p.occupation || null, driving_hours_per_day: p.driving_hours_per_day ?? null, driving_frequency: p.driving_frequency || null, alcohol_frequency: p.alcohol_frequency || null,
            allergies: p.allergies || [], supplements: (p.supplements || []).filter((x) => x !== t), discomfort_symptoms: p.discomfort_symptoms || [], consent_to_use: true,
          });
        };
        li.append(h("div", { class: "item med-row" }, h("div", { class: "grow" }, h("div", { class: "name" }, t)),
          h("div", { class: "row med-actions" }, cardButton(t, "me"), deleteButton(t, remove, li))));
        return li;
      }))
      : h("p", { class: "muted" }, "내 정보에 등록된 함께 먹는 약이 없어요."));

  return h("div", { class: "stack", style: "max-width:720px" }, back, head, medsSection, guideSection, suppSection,
    h("div", { class: "mm-links" },
      h("a", { class: "btn ghost", href: "#/me" }, "내 정보에서 확인하기"),
      h("a", { class: "btn", href: "#/questions" }, icon("doc"), "진료 질문지 보기")),
    h("p", { class: "disclaimer" }, DISCLAIMER));
}
