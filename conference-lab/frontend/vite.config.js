import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// 개발: npm run dev → http://localhost:5173/app/ (API는 FastAPI :8000으로 프록시)
// 배포: npm run build → dist/ 를 FastAPI가 /app/ 에서 내보낸다 (backend/conflab_api/app.py)
export default defineConfig({
  base: "/app/",
  plugins: [react()],
  server: { proxy: { "/api": "http://127.0.0.1:8000" } },
});
