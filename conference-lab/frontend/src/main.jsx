import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { Theme } from "@astryxdesign/core/theme";
import { InternationalizationProvider } from "@astryxdesign/core/i18n";
import koKR from "@astryxdesign/core/locales/ko-KR.generated.js";
import { conflabTheme } from "./theme/conflab.js";
import { useThemeMode } from "./ui/themeMode.js";
import "./index.css";
import App from "./App.jsx";

// Astryx 테마 (v4 토큰, src/theme/conflabTheme.mjs → 빌드 결과 conflab.js · conflab.css).
// 밝게/어둡게/기기 설정은 사용자가 고른다 (기본 밝게, src/ui/themeMode.js · 계정 메뉴 · 내 연구의 계정 카드).
function Root() {
  const mode = useThemeMode();
  return (
    <Theme theme={conflabTheme} mode={mode}>
      <App />
    </Theme>
  );
}

// Astryx 컴포넌트 안의 문구(닫기·불러오는 중 등)는 한국어 카탈로그로
createRoot(document.getElementById("root")).render(
  <StrictMode>
    <InternationalizationProvider locale="ko-KR" messages={{ "ko-KR": koKR }}>
      <Root />
    </InternationalizationProvider>
  </StrictMode>,
);
