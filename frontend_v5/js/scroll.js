// 화면 안에서 위치를 옮길 때 쓰는 부드러운 스크롤. 브라우저 기본 smooth보다 천천히 시작하고 천천히 멈춥니다.
// - 거리에 따라 시간이 늘어나고(0.6~1.2초), 사용자가 직접 스크롤(휠·터치·키)하면 바로 멈춥니다.
// - 모션 줄이기 설정에서는 즉시 이동합니다.
const reduce = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
const ease = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2); // easeInOutCubic
let raf = 0, stop = null;

export function stopGlide() { cancelAnimationFrame(raf); if (stop) stop(); }

export function glideTo(target, { block = "start", offset = 88 } = {}) {
  const max = document.documentElement.scrollHeight - innerHeight;
  let y = typeof target === "number" ? target : (() => {
    const r = target.getBoundingClientRect();
    return block === "center" ? scrollY + r.top - (innerHeight - r.height) / 2 : scrollY + r.top - offset;
  })();
  y = Math.max(0, Math.min(max, Math.round(y)));
  const from = scrollY, dist = y - from;
  cancelAnimationFrame(raf); if (stop) stop();
  if (reduce() || Math.abs(dist) < 4) { window.scrollTo(0, y); return; }
  const dur = Math.min(1200, 600 + Math.abs(dist) * 0.25);
  const t0 = performance.now();
  const cancel = () => { cancelAnimationFrame(raf); stop && stop(); };
  stop = () => { ["wheel", "touchstart", "keydown", "mousedown"].forEach((ev) => removeEventListener(ev, cancel)); stop = null; };
  ["wheel", "touchstart", "keydown", "mousedown"].forEach((ev) => addEventListener(ev, cancel, { passive: true, once: true }));
  (function step(now) {
    const k = Math.min(1, (now - t0) / dur);
    window.scrollTo(0, from + dist * ease(k));
    if (k < 1) raf = requestAnimationFrame(step); else if (stop) stop();
  })(t0);
}
