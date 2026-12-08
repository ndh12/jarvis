import { defineConfig } from "vite";

// 개발 중 /api 요청은 로컬 자비스 서버(FastAPI)로 넘긴다.
const api = process.env.JARVIS_API || "http://127.0.0.1:8080";

export default defineConfig({
  server: { port: 5180, proxy: { "/api": { target: api, changeOrigin: true } } },
});
