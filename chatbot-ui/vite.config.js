import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5174, // 팀 프론트(frontend_v5/, :5178)와 동시에 띄울 수 있게 분리
    proxy: { "/api": process.env.API_TARGET || "http://127.0.0.1:8000" },
    // v5 디자인(../frontend_v5)의 CSS·창밖 풍경만 같이 씀. 저장소 전체(..)는 열지 않는다
    fs: { allow: [".", "../frontend_v5"] },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/__tests__/setup.js"],
  },
});
