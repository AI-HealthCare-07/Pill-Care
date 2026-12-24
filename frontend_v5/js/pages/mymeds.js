import { ApiError, NotReadyError, deleteMyMedication, getProfile, listMyMedications, putProfile } from "../api.js";
import { addToCard, cardChanged, cardText, forgetMed, removeMed, state } from "../state.js";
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

export default async function mymeds() {
  const head = h("header", { class: "page-head" },
    h("div", null, h("h1", null, "내 약"), h("p", { class: "sub" }, "내 정보에 등록된 약을 한곳에서 볼 수 있어요.")));
  const back = h("a", { href: "#/me", class: "small" }, "← 내 정보");

  const [medsRes, profRes] = await Promise.allSettled([listMyMedications(), getProfile()]);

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
      : h("p", { class: "muted" }, "내 정보에 등록된 함께 먹는 약이 없어요."),
    h("a", { class: "btn ghost", href: "#/me" }, "내 정보에서 확인하기"));

  return h("div", { class: "stack", style: "max-width:720px" }, back, head, medsSection, suppSection,
    h("div", { class: "row" }, h("a", { class: "btn", href: "#/questions" }, icon("doc"), "진료 질문지 보기")),
    h("p", { class: "disclaimer" }, DISCLAIMER));
}
