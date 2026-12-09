import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// 개발 중에는 /api 요청을 FastAPI(8000)로 넘긴다 → API Key는 브라우저에 노출되지 않음
// GitHub Pages 빌드: PAGES_BASE=/kotoba-note/ (저장소 이름 경로). 로컬 개발은 "/"
export default defineConfig({
  base: process.env.PAGES_BASE || "/",
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: { "/api": { target: "http://127.0.0.1:8000", changeOrigin: true } },
  },
  // 로컬에서만 쓰는 앱. 차트 화면은 지연 로딩으로 분리했고, 나머지 본체(약 510kB)는 경고 기준만 조금 올린다
  build: { chunkSizeWarningLimit: 600 },
});
