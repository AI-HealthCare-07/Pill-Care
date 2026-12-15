import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

// vitest globals를 켜지 않았으므로 렌더 정리를 직접 등록
afterEach(() => cleanup());

// Node 26의 실험적 전역 localStorage가 jsdom 것을 가리는 경우를 대비한 메모리 구현
if (typeof globalThis.localStorage?.clear !== "function") {
  const store = new Map();
  const memory = {
    getItem: (k) => (store.has(k) ? store.get(k) : null),
    setItem: (k, v) => store.set(k, String(v)),
    removeItem: (k) => store.delete(k),
    clear: () => store.clear(),
  };
  Object.defineProperty(globalThis, "localStorage", { value: memory, configurable: true });
  Object.defineProperty(window, "localStorage", { value: memory, configurable: true });
}
