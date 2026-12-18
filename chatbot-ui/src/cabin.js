// v5의 창밖 풍경(자동차 안에서 보는 도시)을 챗봇 화면 위쪽에도 띄웁니다. (frontend_v5/js/world.js 그대로 사용)
// 기기 다크/라이트에 맞춰 밤/낮을 바꾸고, 실패하면 풍경 없이 일반 화면으로 둡니다. 날씨 조회(외부 API)는 쓰지 않습니다.
import gsapUrl from "../../frontend_v5/vendor/gsap.min.js?url";

function loadScript(src) {
  if (window.gsap) return Promise.resolve();
  return new Promise((resolve, reject) => {
    const s = document.createElement("script");
    s.src = src;
    s.onload = resolve;
    s.onerror = reject;
    document.head.append(s);
  });
}

export async function bootCabin() {
  const el = document.getElementById("cabin");
  const mq = window.matchMedia?.("(prefers-color-scheme: dark)");
  const applyTime = (world) => {
    const night = !!mq?.matches;
    document.documentElement.dataset.time = night ? "night" : "day";
    world?.setNight(night);
  };
  applyTime(null);
  if (!el) return;
  try {
    await loadScript(gsapUrl); // v5와 같이 일반 스크립트로 불러 window.gsap을 만든다 (모듈로 불러오면 전역이 안 생김)
    const { world } = await import("../../frontend_v5/js/world.js");
    applyTime(world);
    mq?.addEventListener?.("change", () => applyTime(world));
    await world.init(el);
    world.setSection("chat");
  } catch {
    document.body.classList.add("no-3d");
  }
}
