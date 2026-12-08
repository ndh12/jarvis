import { defineConfig } from "vite";

// 서버 컴퓨터용 HUD 화면. 자비스 서버가 /pc/ 주소로 같이 서빙한다(폰 앱은 /).
// API 호출·음성 입력 코드는 폰 앱(design/app/src)과 같은 파일을 쓴다.
const api = process.env.JARVIS_API || "http://127.0.0.1:8080";

export default defineConfig({
  base: "/pc/",
  resolve: { dedupe: ["react", "react-dom"] },
  server: {
    port: 5181,
    host: "127.0.0.1",
    fs: { allow: [".."] },
    proxy: { "/api": { target: api, changeOrigin: true } },
  },
});
