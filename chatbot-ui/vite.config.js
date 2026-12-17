import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5174, // 팀 프론트(frontend_v5/, :5178)와 동시에 띄울 수 있게 분리
    proxy: { "/api": "http://127.0.0.1:8000" },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/__tests__/setup.js"],
  },
});
