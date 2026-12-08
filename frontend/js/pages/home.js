import { ApiError, NotReadyError, uploadOcr } from "../api.js";
import { DOC_TYPES, manualOcr, ocrFromResponse, state } from "../state.js";
import { DISCLAIMER, h, icon } from "../ui.js";

const MAX_FILES = 5;
const MAX_MB = 10;
const OK_TYPES = ["image/jpeg", "image/png", "image/webp", "application/pdf"];

export default function home() {
  const hasGuide = !!(state.guide && state.guide.guide_id);
  let files = [];
  let docType = "PRESCRIPTION";
  const status = h("div", { "aria-live": "polite" });
  const thumbs = h("div", { class: "thumbs" });
  const next = h("button", { class: "btn lg block", type: "button" }, icon("upload"), "다음 · 인식 결과 확인");
  const camera = h("input", { type: "file", accept: "image/*", capture: "environment", class: "sr", id: "cam", tabindex: "-1" });
  const album = h("input", { type: "file", accept: OK_TYPES.join(","), multiple: true, class: "sr", id: "album", tabindex: "-1" });

  const seg = h("div", { class: "seg", role: "group", "aria-label": "문서 종류" });
  const paintSeg = () => seg.replaceChildren(...DOC_TYPES.map(([v, l]) =>
    h("button", { type: "button", "aria-pressed": String(v === docType), onclick: () => { docType = v; paintSeg(); } }, l)));
  paintSeg();

  function paint() {
    thumbs.replaceChildren(...files.map((f, i) => {
      const isPdf = f.type === "application/pdf";
      const url = isPdf ? null : URL.createObjectURL(f);
      return h("div", { class: "thumb" },
        isPdf ? h("div", { class: "pdf" }, icon("doc"), h("span", { class: "small" }, "PDF")) : h("img", { src: url, alt: `선택한 이미지 ${i + 1}`, onload: () => URL.revokeObjectURL(url) }),
        h("button", { type: "button", "aria-label": `${i + 1}번째 파일 삭제`, onclick: () => { files.splice(i, 1); paint(); } }, icon("x")));
    }));
    thumbs.hidden = next.hidden = files.length === 0;
  }

  function add(list) {
    status.replaceChildren();
    const errors = [];
    for (const f of list) {
      if (!OK_TYPES.includes(f.type)) errors.push(`${f.name}: jpg, png, webp, pdf 파일만 올릴 수 있어요.`);
      else if (f.size > MAX_MB * 1024 * 1024) errors.push(`${f.name}: 파일당 ${MAX_MB}MB 이하만 올릴 수 있어요.`);
      else if (files.length >= MAX_FILES) { errors.push(`최대 ${MAX_FILES}장까지 올릴 수 있어요.`); break; }
      else files.push(f);
    }
    if (errors.length) status.replaceChildren(h("p", { class: "error-text", role: "alert" }, errors.join(" ")));
    paint();
  }
  for (const input of [camera, album]) input.addEventListener("change", () => { add([...input.files]); input.value = ""; });

  const drop = h("div", { class: "drop" },
    icon("camera"),
    h("strong", null, "처방전·약봉투 사진 올리기"),
    h("span", { class: "muted small" }, `사진은 최대 ${MAX_FILES}장, 파일당 ${MAX_MB}MB까지 올릴 수 있어요`),
    h("div", { class: "row", style: "justify-content:center" },
      h("label", { class: "btn", for: "cam" }, icon("camera"), "사진 촬영"),
      h("label", { class: "btn secondary", for: "album" }, icon("upload"), "앨범·파일 선택")),
  );
  ["dragenter", "dragover"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.add("over"); }));
  ["dragleave", "drop"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
  drop.addEventListener("drop", (e) => add([...e.dataTransfer.files]));

  next.addEventListener("click", async () => {
    next.disabled = true;
    status.replaceChildren(h("p", { class: "muted", role: "status" }, "이미지를 확인하는 중이에요…"));
    const images = files.map((f) => ({ name: f.name, isPdf: f.type === "application/pdf", url: f.type === "application/pdf" ? null : URL.createObjectURL(f) }));
    try {
      const r = await uploadOcr(files, docType);
      state.ocr = ocrFromResponse(r, images, docType);
      location.hash = "#/scan";
    } catch (e) {
      if (e instanceof NotReadyError) {
        // 인식 서버가 준비되지 않아도 사진을 보면서 직접 입력하는 1차 확인 화면으로 이어갑니다.
        state.ocr = manualOcr(images, docType, e);
        location.hash = "#/scan";
      } else {
        images.forEach((im) => im.url && URL.revokeObjectURL(im.url));
        const guide = e instanceof ApiError && e.data && e.data.retake_guide;
        status.replaceChildren(h("div", { class: "notice err", role: "alert" }, icon("alert"),
          h("div", null, h("b", null, e.message || "업로드에 실패했어요."), guide ? h("span", null, guide) : null)));
        next.disabled = false;
      }
    }
  });

  // 촬영하기 타일: 아래 업로드 카드로 부드럽게 내려가서 촬영 버튼을 강조합니다.
  function goShoot() {
    const box = document.getElementById("upload");
    box.scrollIntoView({ behavior: "smooth", block: "center" });
    const btn = box.querySelector('label[for="cam"]');
    btn.classList.add("pulse");
    setTimeout(() => { btn.focus?.(); btn.classList.remove("pulse"); }, 1800);
  }

  paint();
  return h("div", { class: "stack" },
    h("header", { class: "hero pills compact" },
      h("h1", null, "복용 중인 약, 운전에 영향이 있을까요?"),
      h("p", null, "처방전이나 약봉투를 올리면 공식 자료에서 운전 관련 주의사항을 찾아 드려요.")),
    h("nav", { class: "bento", "aria-label": "바로가기" },
      h("a", { class: "tile", style: "--img:url(../img/tile-search.jpg)", href: "#/search" }, "약 검색", icon("search")),
      h("a", { class: "tile", style: "--img:url(../img/tile-meds.jpg)", href: "#/meds" }, "내 약", icon("pill")),
      h("a", { class: "tile", style: "--img:url(../img/tile-questions.jpg)", href: "#/questions" }, "질문지", icon("doc")),
      h("a", { class: hasGuide ? "tile" : "tile locked", style: "--img:url(../img/tile-ai.jpg)", href: "#/chat" }, h("span", null, "AI에게 물어보기", hasGuide ? null : h("small", null, "처방전 확인 후")), icon("chat")),
      h("button", { class: "tile shoot", style: "--img:url(../img/tile-shoot.jpg)", type: "button", onclick: goShoot }, "촬영하기", icon("camera"))),
    h("section", { class: "card how", "aria-labelledby": "how-h" },
      h("h2", { id: "how-h" }, "이렇게 확인해요"),
      h("ol", { class: "steps" },
        h("li", null, "처방전·약봉투 사진을 올려요"),
        h("li", null, "인식된 약 이름과 복용법을 확인하고, 틀린 곳은 고쳐서 제출해요"),
        h("li", null, "공식 자료에서 찾은 운전 관련 주의사항을 원문과 함께 확인해요"))),
    h("section", { class: "card stack", id: "upload", "aria-labelledby": "up-h" },
      h("h2", { id: "up-h" }, "1. 문서 종류"), seg,
      h("h2", null, "2. 사진 올리기"),
      camera, album, drop, thumbs, next, status),
    h("div", { class: "notice drive", role: "note" }, icon("car"),
      h("div", null, h("b", null, "운전 중에는 사용하지 마세요"), "안전한 곳에 정차한 뒤 사진을 올리고 결과를 확인해 주세요.")),
    h("p", { class: "disclaimer" }, DISCLAIMER),
  );
}
