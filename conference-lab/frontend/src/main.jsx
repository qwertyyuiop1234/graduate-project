import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { Theme } from "@astryxdesign/core/theme";
import { InternationalizationProvider } from "@astryxdesign/core/i18n";
import koKR from "@astryxdesign/core/locales/ko-KR.generated.js";
import { conflabTheme } from "./theme/conflab.js";
import "./index.css";
import App from "./App.jsx";

// Astryx 테마 (v4 토큰, src/theme/conflabTheme.mjs → 빌드 결과 conflab.js · conflab.css).
// 밝은 테마만 지원한다 (2026-11-19 사용자 결정). 기기가 어두운 모드여도 밝게.

// Astryx 컴포넌트 안의 문구(닫기·불러오는 중 등)는 한국어 카탈로그로
createRoot(document.getElementById("root")).render(
  <StrictMode>
    <InternationalizationProvider locale="ko-KR" messages={{ "ko-KR": koKR }}>
      <Theme theme={conflabTheme} mode="light">
        <App />
      </Theme>
    </InternationalizationProvider>
  </StrictMode>,
);
