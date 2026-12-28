import { ApiError, NotReadyError, auth, listGuides, uploadOcr } from "../api.js";
import { MAX_FILES, manualOcr, ocrFromResponse, state } from "../state.js";
import { DISCLAIMER, h, icon, toast } from "../ui.js";
import { openProgress, settleRoute } from "../progress.js";
import { glideTo } from "../scroll.js";

const MAX_MB = 10;
const OK_TYPES = ["image/jpeg", "image/png", "image/webp", "application/pdf"];

export default function home() {
  const hasGuide = !!(state.guide && state.guide.guide_id);
  let files = [];
  const docType = "PRESCRIPTION"; // 문서 종류 선택은 없앴고, 서버가 요구하는 값이라 처방전으로 고정합니다
  const status = h("div", { "aria-live": "polite" });
  const thumbs = h("div", { class: "thumbs" });
  const next = h("button", { class: "btn lg block", type: "button" }, icon("upload"), "다음 · 인식 결과 확인");
  const camera = h("input", { type: "file", accept: "image/*", capture: "environment", class: "sr", id: "cam", tabindex: "-1" });
  const album = h("input", { type: "file", accept: OK_TYPES.join(","), multiple: true, class: "sr", id: "album", tabindex: "-1" });

  function paint() {
    thumbs.replaceChildren(...files.map((f, i) => {
      const isPdf = f.type === "application/pdf";
      const url = isPdf ? null : URL.createObjectURL(f);
      return h("div", { class: "thumb" },
        isPdf ? h("div", { class: "pdf" }, icon("doc"), h("span", { class: "small" }, "PDF")) : h("img", { decoding: "async", src: url, alt: `선택한 이미지 ${i + 1}`, onload: () => URL.revokeObjectURL(url) }),
        h("button", { type: "button", class: "thumb-x", "aria-label": `${i + 1}번째 파일 삭제`, title: "삭제", onclick: () => { files.splice(i, 1); paint(); } }, icon("x")));
    }), files.length < MAX_FILES ? h("button", { class: "thumb thumb-add", type: "button", "aria-label": "다른 사진 추가하기", onclick: () => album.click() }, h("span", { "aria-hidden": "true" }, "+"), h("span", { class: "small" }, "사진 추가")) : null);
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
  // 사진 촬영: 외부 카메라 앱을 열지 않고, 화면 안에서 카메라 미리보기를 띄워 바로 찍습니다.
  // 카메라를 쓸 수 없으면(없음·권한 거부·http 주소 등) 기존 파일 선택(촬영 입력)으로 대신합니다.
  async function takePhoto() {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) { camera.click(); return; }
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: "environment" }, width: { ideal: 1920 }, height: { ideal: 1440 } }, audio: false });
    } catch (e) {
      toast(e && e.name === "NotAllowedError" ? "카메라 권한이 없어요. 브라우저에서 카메라를 허용하거나, 앨범·파일 선택을 이용해 주세요." : "카메라를 켜지 못했어요. 앨범·파일 선택을 이용해 주세요.");
      return;
    }
    const video = h("video", { class: "cam-video", autoplay: true, playsinline: true, muted: true });
    video.srcObject = stream;
    const count = h("span", { class: "cam-count", "aria-live": "polite" });
    const shot = h("button", { class: "cam-shot", type: "button", "aria-label": "촬영" }, h("span"));
    const done = h("button", { class: "btn", type: "button" }, "완료");
    const cancel = h("button", { class: "btn ghost", type: "button" }, "닫기");
    const dlg = h("dialog", { class: "cam-dlg", "aria-label": "사진 촬영" },
      video,
      h("p", { class: "cam-tip" }, "글자가 선명하게 보이도록 밝은 곳에서, 똑바로 찍어 주세요."),
      h("div", { class: "cam-bar" }, cancel, shot, done), count);
    let taken = 0;
    const close = () => { stream.getTracks().forEach((t) => t.stop()); if (dlg.open) dlg.close(); dlg.remove(); };
    cancel.addEventListener("click", close);
    done.addEventListener("click", close);
    dlg.addEventListener("cancel", (e) => { e.preventDefault(); close(); });
    shot.addEventListener("click", () => {
      if (!video.videoWidth) return;
      if (files.length >= MAX_FILES) { toast(`최대 ${MAX_FILES}장까지 올릴 수 있어요.`); return; }
      const c = document.createElement("canvas");
      c.width = video.videoWidth; c.height = video.videoHeight;
      c.getContext("2d").drawImage(video, 0, 0);
      c.toBlob((b) => {
        if (!b) return;
        add([new File([b], `촬영_${Date.now()}.jpg`, { type: "image/jpeg" })]);
        taken += 1; count.textContent = `${taken}장 촬영했어요`;
      }, "image/jpeg", 0.92);
    });
    document.body.append(dlg);
    dlg.showModal();
  }

  for (const input of [camera, album]) input.addEventListener("change", () => { add([...input.files]); input.value = ""; });

  const drop = h("div", { class: "drop" },
    icon("camera"),
    h("strong", null, "처방전·약봉투 사진 올리기"),
    h("span", { class: "muted small" }, `사진은 최대 ${MAX_FILES}장, 파일당 ${MAX_MB}MB까지 올릴 수 있어요`),
    h("span", { class: "muted small" }, "의약품 상자는 제품명이 크게 보이는 면을 가까이에서 밝게, 글자가 똑바로 보이게 찍어 주세요"),
    h("div", { class: "row", style: "justify-content:center" },
      h("button", { class: "btn", type: "button", onclick: takePhoto }, icon("camera"), "사진 촬영"),
      h("label", { class: "btn secondary", for: "album" }, icon("upload"), "앨범·파일 선택")),
  );
  ["dragenter", "dragover"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.add("over"); }));
  ["dragleave", "drop"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
  drop.addEventListener("drop", (e) => add([...e.dataTransfer.files]));

  let busy = false;
  async function recognize() {
    if (busy) return; // 인식 중에는 다시 누를 수 없게
    busy = true;
    next.disabled = true;
    status.replaceChildren();
    // 단계 표시: 업로드 파일 검사는 이미 끝났고, OCR·약 매칭은 서버 한 번의 처리(진행률은 알 수 없음)라 한 단계로 보여 줍니다.
    const pg = openProgress({
      title: "처방전을 읽고 있어요",
      steps: [
        { label: "업로드 문서 확인", detail: "올린 사진을 확인했어요." },
        { label: "OCR 및 의약품 정보 매칭", detail: "사진 속 글자를 읽고 약 정보를 찾는 중이에요.",
          slow: [[12, "사진이 많거나 글자가 작으면 조금 더 걸려요. 계속 읽고 있어요."], [35, "평소보다 오래 걸리고 있어요. 창을 닫지 말고 조금만 더 기다려 주세요."]] },
        { label: "확인 화면 표시", detail: "인식 결과 확인 화면을 준비하는 중이에요." },
      ],
      onRetry: () => { busy = false; recognize(); },
      onClose: () => { busy = false; next.disabled = false; },
    });
    pg.set(1);
    const images = files.map((f) => ({ name: f.name, isPdf: f.type === "application/pdf", file: f, url: f.type === "application/pdf" ? null : URL.createObjectURL(f) })); // file: 1차 확인에서 다시 인식할 때 씁니다
    try {
      const r = await uploadOcr(files, docType);
      state.ocr = ocrFromResponse(r, images, docType);
      await pg.finish();
      location.hash = "#/scan";
      await settleRoute("scan");
      pg.close(); busy = false;
    } catch (e) {
      if (e instanceof NotReadyError) {
        // 인식 서버가 준비되지 않아도 사진을 보면서 직접 입력하는 1차 확인 화면으로 이어갑니다.
        state.ocr = manualOcr(images, docType, e);
        location.hash = "#/scan";
        await settleRoute("scan");
        pg.close(); busy = false;
      } else {
        images.forEach((im) => im.url && URL.revokeObjectURL(im.url));
        const guide = e instanceof ApiError && e.data && e.data.retake_guide;
        status.replaceChildren(h("div", { class: "notice err", role: "alert" }, icon("alert"),
          h("div", null, h("b", null, e.message || "업로드에 실패했어요."), guide ? h("span", null, guide) : null)));
        pg.fail({ message: [e.message || "업로드에 실패했어요.", guide].filter(Boolean).join(" ") }, "올린 사진은 그대로 남아 있어요. 다시 시도하거나, 사진을 더 선명하게 다시 찍어 올려 주세요.");
      }
    }
  }
  next.addEventListener("click", recognize);

  // 촬영하기 타일: 아래 업로드 카드로 부드럽게 내려가서 촬영 버튼을 강조합니다.
  function goShoot(target) {
    const box = document.getElementById("upload");
    glideTo(box, { block: "center" });
    const btn = target === "album" ? box.querySelector('label[for="album"]') : box.querySelector('label[for="cam"], .drop .btn');
    if (!btn) return;
    btn.classList.add("pulse");
    setTimeout(() => { btn.focus?.(); btn.classList.remove("pulse"); }, 1800);
  }

  paint();
  // 메뉴의 "처방 결과"(#/?shoot)로 들어오거나 이미 홈에서 다시 누르면 바로 촬영·앨범 선택 영역으로 내려갑니다.
  window.pcShoot = () => goShoot();
  if (location.hash.includes("?shoot")) setTimeout(goShoot, 500);
  // 1차 확인 화면의 "다시 촬영하기": 카메라 권한이 이미 있으면 바로 카메라를 켜고, 없거나 확인할 수 없으면 앨범·파일 선택 쪽으로 안내합니다.
  if (location.hash.includes("?retake")) {
    history.replaceState(null, "", "#/");
    setTimeout(async () => {
      let granted = false;
      try { granted = (await navigator.permissions.query({ name: "camera" })).state === "granted"; } catch { /* 권한 조회를 못 하는 브라우저 */ }
      if (granted && navigator.mediaDevices && navigator.mediaDevices.getUserMedia) { glideTo(document.getElementById("upload"), { block: "center" }); takePhoto(); }
      else goShoot("album");
    }, 400);
  }
  // 지난 처방 결과 바로가기: 저장된 결과가 있을 때만 보입니다. 첫 화면 위와 사진 올리기 칸("처방 결과" 탭이 내려오는 곳) 두 곳에 둡니다.
  const recent = [h("div", { class: "recent-result", hidden: true }), h("div", { class: "recent-result", hidden: true })];
  if (auth.entered) listGuides().then((list) => {
    const done = (list || []).find((g) => g.status === "DONE");
    if (!done) return;
    recent.forEach((box) => {
      box.replaceChildren(
        h("a", { class: "btn secondary", href: `#/guide/${encodeURIComponent(done.guide_id)}` }, icon("doc"), `최근 처방 결과 보기`),
        h("a", { class: "btn ghost", href: "#/mymeds" }, "지난 결과 전체"));
      box.hidden = false;
    });
  }).catch(() => { /* 못 불러오면 바로가기 없이 그대로 */ });
  const idx = (n, title, desc, href) => h("a", { class: "idx", href },
    h("span", { class: "idx-n" }, n), h("span", { class: "idx-t" }, h("b", null, title), h("small", null, desc)), icon("chevron"));
  return h("div", { class: "stack home" },
    h("header", { class: "mast" },
      h("p", { class: "eyebrow" }, "PILLCARE · 복약과 운전 안내"),
      h("h1", null, "복용 중인 약,", h("br"), "운전에 영향이 있을까요?"),
      h("p", { class: "lede" }, "처방전이나 약봉투를 올리면 공식 자료에서 운전 관련 주의사항을 찾아 드려요."),
      h("div", { class: "row mast-cta" },
        h("button", { class: "btn lg", type: "button", onclick: () => goShoot() }, icon("camera"), "처방전 촬영하기"),
        h("a", { class: "btn secondary lg", href: "#/search" }, icon("search"), "약 이름으로 찾기")),
      recent[0]),
    h("nav", { class: "index", "aria-label": "바로가기" },
      idx("01", "약 검색", "약 이름·성분으로 공식 정보를 바로 확인", "#/search"),
      idx("02", "AI 상담", hasGuide ? "확인한 약 정보를 바탕으로 답해 드려요" : "약을 골라 바로 물어볼 수 있어요", "#/chat"),
      idx("03", "진료 질문지", "진료 때 물어볼 내용을 미리 정리", "#/questions")),
    h("figure", { class: "photo" },
      h("img", { class: "photo-img", src: "img/photo-trust.webp", alt: "", width: "1600", height: "1067", loading: "lazy", decoding: "async" }),
      h("figcaption", null, h("b", null, "근거 없는 판단은 하지 않아요."), "공식 자료에 있는 운전 관련 주의사항만 원문과 함께 보여드려요.")),
    h("section", { class: "how", "aria-labelledby": "how-h" },
      h("h2", { id: "how-h" }, "이렇게 확인해요"),
      h("ol", { class: "steps" },
        h("li", null, "처방전·약봉투 사진을 올려요"),
        h("li", null, "인식된 약 이름과 복용법을 확인하고, 틀린 곳은 고쳐서 제출해요"),
        h("li", null, "공식 자료에서 찾은 운전 관련 주의사항을 원문과 함께 확인해요"))),
    h("section", { class: "card stack", id: "upload", "aria-labelledby": "up-h" },
      h("h2", { id: "up-h" }, "사진 올리기"),
      recent[1],
      camera, album, drop, thumbs, next, status),
    h("div", { class: "notice drive", role: "note" }, icon("car"),
      h("div", null, h("b", null, "운전 중에는 사용하지 마세요"), "안전한 곳에 정차한 뒤 사진을 올리고 결과를 확인해 주세요.")),
    h("p", { class: "disclaimer" }, DISCLAIMER),
  );
}
