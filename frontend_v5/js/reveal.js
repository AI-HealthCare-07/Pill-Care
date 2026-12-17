// 스크롤에 따른 부드러운 콘텐츠 등장. 화면에 들어올 때 한 번만 나타나며, 기능에는 영향이 없습니다.
// IntersectionObserver를 못 쓰거나 "모션 줄이기"이면 아무것도 하지 않아 모든 내용이 처음부터 보입니다.
let io = null;
export function reveal(root) {
  try {
    if (!("IntersectionObserver" in window) || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    io?.disconnect();
    const items = [...root.querySelectorAll(":scope > * > *")];
    io = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); } }), { rootMargin: "0px 0px -8% 0px", threshold: 0.05 });
    items.forEach((el, i) => { el.classList.add("rv"); el.style.setProperty("--rv-d", `${Math.min(i, 4) * 60}ms`); io.observe(el); });
    setTimeout(() => items.forEach((el) => el.classList.add("in")), 2500); // 만일의 경우에도 내용이 숨어 있지 않게
  } catch { /* 연출 실패는 무시 */ }
}
