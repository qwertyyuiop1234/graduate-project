import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// 개발: npm run dev → http://localhost:5173/app/
//   API 프록시 대상은 CONFLAB_API (기본 http://127.0.0.1:8000). 여러 개발 서버를 서로 다른 API에 붙일 때:
//   CONFLAB_API=http://127.0.0.1:8801 npx vite --port 5281 --strictPort
// 배포: npm run build → dist/ 를 FastAPI가 /app/ 에서 내보낸다 (backend/conflab_api/app.py)
const API = process.env.CONFLAB_API || "http://127.0.0.1:8000";

export default defineConfig({
  base: "/app/",
  plugins: [react()],
  server: { proxy: { "/api": API } },
  preview: { proxy: { "/api": API } },
  // Astryx 컴포넌트를 한 묶음으로 내보낸다 (FastAPI가 같은 서버에서 정적 파일로 제공)
  build: { chunkSizeWarningLimit: 1800 },
});
