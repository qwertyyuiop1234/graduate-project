// Conference Lab v4 테마: Astryx neutral 테마를 바탕으로 v4 설계 명세 §4 토큰을 얹는다.
// 고친 뒤에는 반드시 다시 빌드한다 (빌드 결과 conflab.css · conflab.js를 앱이 읽는다):
//   cd frontend && npx astryx theme build src/theme/conflabTheme.mjs --out src/theme/conflab.css
//
// 값은 [밝은 테마, 어두운 테마] 쌍이다. 지금은 밝은 테마만 쓴다 (main.jsx mode="light", 2026-11-19 사용자 결정).
// - Astryx 토큰(--color-*, --font-size-*, --radius-* …)은 Astryx 컴포넌트가 읽는다.
// - --v4-* 토큰은 화면 CSS가 읽는 안정된 이름이다 (명세 §4.2 색 역할, §4.3 크기). 화면 CSS는 색 값을 직접 쓰지 않는다.
import { defineTheme } from "@astryxdesign/core/theme";
import { neutralTheme } from "@astryxdesign/theme-neutral/built";

// ---------------------------------------------------------------- v4 색 역할 (§4.2)
const C = {
  bg: ["#f4f4f5", "#0f0f12"],
  surface: ["#ffffff", "#18181b"],
  ink: ["#18181b", "#f4f4f5"],
  ink2: ["#52525b", "#a1a1aa"],
  ink3: ["#66666e", "#8e8e98"],
  line: ["#e4e4e7", "#2e2e35"],
  lineStrong: ["#8b8b94", "#71717a"],
  accent: ["#0f4c81", "#60a5fa"],
  accentBg: ["#f0f9ff", "#0c2a43"],
  onAccent: ["#ffffff", "#18181b"],
  fact: ["#166534", "#4ade80"],
  factBar: ["#16a34a", "#22c55e"],
  factBg: ["#f0fdf4", "#052e16"],
  weak: ["#92400e", "#fbbf24"],
  weakBar: ["#d97706", "#f59e0b"],
  weakBg: ["#fffbeb", "#2a1d05"],
  ai: ["#6d28d9", "#c4b5fd"],
  aiLine: ["#7c3aed", "#a78bfa"],
  aiBg: ["#f5f3ff", "#1e1533"],
  danger: ["#b91c1c", "#f87171"],
  dangerBg: ["#fef2f2", "#2a0f0f"],
  hl: ["#fef08a", "#713f12"],
  hlInk: ["#18181b", "#fef9c3"],
  hlLine: ["#a16207", "#facc15"],
  chipBg: ["#f4f4f5", "#27272a"],
  chipInk: ["#52525b", "#a1a1aa"],
  band: ["#e9e9ec", "#232328"],
  nowBg: ["#18181b", "#f4f4f5"],
  nowInk: ["#ffffff", "#18181b"],
  popover: ["#ffffff", "#202024"],
  scrim: ["rgba(24,24,27,.45)", "rgba(0,0,0,.6)"],
};

// 글자 크기 (§4.1: 13 / 15 / 17 / 20 / 28, 데스크톱 제목 26). 13px 미만은 없다:
// Astryx의 xs·sm 이하(원래 10·12px)도 13px로 올린다. rem은 기본 16px 기준.
const TYPE = {
  "--font-size-4xs": "0.8125rem",
  "--font-size-3xs": "0.8125rem",
  "--font-size-2xs": "0.8125rem",
  "--font-size-xs": "0.8125rem",
  "--font-size-sm": "0.8125rem",
  "--font-size-base": "0.9375rem",
  "--font-size-lg": "1.0625rem",
  "--font-size-xl": "1.25rem",
  "--font-size-2xl": "1.625rem",
  "--font-size-3xl": "1.75rem",
  "--font-size-4xl": "2.1875rem",
  "--font-size-5xl": "2.625rem",
  "--text-body-leading": "1.4667",
  "--text-label-leading": "1.4667",
  "--text-supporting-leading": "1.3846",
  "--text-heading-1-leading": "1.3077",
  "--text-heading-2-leading": "1.4",
  "--text-heading-3-leading": "1.4118",
  "--text-heading-4-leading": "1.4667",
  "--text-heading-5-leading": "1.3846",
  "--text-heading-6-leading": "1.3846",
};

// 컨트롤 높이: 데스크톱 터치 영역 36 이상, 휴대폰은 44 이상 (§4.3 크기)
const SIZE_DESK = { "--size-element-sm": "36px", "--size-element-md": "40px", "--size-element-lg": "44px" };
const SIZE_PHONE = { "--size-element-sm": "44px", "--size-element-md": "44px", "--size-element-lg": "48px" };

export const conflabTheme = defineTheme({
  name: "conflab",
  extends: neutralTheme,
  tokens: {
    // 글꼴: 한글은 Pretendard (index.html에서 불러옴), 없으면 기기 글꼴
    "--font-family-body": 'Pretendard, "Apple SD Gothic Neo", "Noto Sans KR", system-ui, -apple-system, sans-serif',
    "--font-family-heading": 'Pretendard, "Apple SD Gothic Neo", "Noto Sans KR", system-ui, -apple-system, sans-serif',
    ...TYPE,
    ...SIZE_DESK,

    // 바탕·글자·선
    "--color-background-body": C.bg,
    "--color-background-surface": C.surface,
    "--color-background-card": C.surface,
    "--color-background-popover": C.popover,
    "--color-background-muted": C.chipBg,
    "--color-background-inverted": C.nowBg,
    "--color-text-primary": C.ink,
    "--color-text-secondary": C.ink2,
    "--color-text-disabled": C.ink3,
    "--color-icon-primary": C.ink,
    "--color-icon-secondary": C.ink2,
    "--color-icon-disabled": C.ink3,
    "--color-border": C.line,
    "--color-border-emphasized": C.lineStrong,
    "--color-overlay": C.scrim,

    // 파랑 #0f4c81: 누를 수 있는 것·선택·내 것·주 버튼·포커스 (D26)
    "--color-accent": C.accent,
    "--color-accent-muted": C.accentBg,
    "--color-on-accent": C.onAccent,
    "--color-text-accent": C.accent,
    "--color-icon-accent": C.accent,
    "--color-info": C.accent,
    "--color-info-muted": C.accentBg,
    "--color-on-info": C.onAccent,
    "--color-text-info": C.accent,
    "--color-on-info-muted": C.accent,
    "--color-background-blue": C.accentBg,
    "--color-border-blue": C.accent,
    "--color-icon-blue": C.accent,
    "--color-text-blue": C.accent,

    // 초록: 인용 확인된 사실
    "--color-success": C.factBar,
    "--color-success-muted": C.factBg,
    "--color-on-success": ["#ffffff", "#18181b"],
    "--color-text-success": C.fact,
    "--color-on-success-muted": C.fact,
    "--color-background-green": C.factBg,
    "--color-border-green": C.factBar,
    "--color-icon-green": C.fact,
    "--color-text-green": C.fact,

    // 앰버: 근거 부족 (노랑은 인용 강조 전용이라 Astryx yellow도 앰버로 맞춘다)
    "--color-warning": C.weakBar,
    "--color-warning-muted": C.weakBg,
    "--color-on-warning": ["#18181b", "#18181b"],
    "--color-text-warning": C.weak,
    "--color-on-warning-muted": C.weak,
    "--color-background-yellow": C.weakBg,
    "--color-border-yellow": C.weakBar,
    "--color-icon-yellow": C.weak,
    "--color-text-yellow": C.weak,
    "--color-background-orange": C.weakBg,
    "--color-border-orange": C.weakBar,
    "--color-icon-orange": C.weak,
    "--color-text-orange": C.weak,

    // 보라: AI 제안·AI 이유
    "--color-background-purple": C.aiBg,
    "--color-border-purple": C.aiLine,
    "--color-icon-purple": C.ai,
    "--color-text-purple": C.ai,

    // 빨강: 겹침·오류
    "--color-error": C.danger,
    "--color-error-muted": C.dangerBg,
    "--color-on-error": ["#ffffff", "#18181b"],
    "--color-text-error": C.danger,
    "--color-on-error-muted": C.danger,
    "--color-background-red": C.dangerBg,
    "--color-border-red": C.danger,
    "--color-icon-red": C.danger,
    "--color-text-red": C.danger,
    "--color-background-error-inverted": C.danger,

    // 회색 칩 (출처·시간대·OCR)
    "--color-background-gray": C.chipBg,
    "--color-border-gray": C.lineStrong,
    "--color-icon-gray": C.chipInk,
    "--color-text-gray": C.chipInk,

    // 모양 (§4.3): 배지 6, 버튼 10, 카드 12, 시트 16
    "--radius-inner": "6px",
    "--radius-element": "10px",
    "--radius-container": "12px",
    "--radius-page": "16px",

    // 포커스: 2px 파랑 + 2px 간격, 포커스만 뜻함
    "--focus-outline-width": "2px",
    "--focus-outline-offset": "2px",
  },

  // 화면 CSS가 쓰는 v4 이름 (Astryx 컴포넌트는 읽지 않는다)
  localTokens: {
    "--v4-bg": C.bg,
    "--v4-surface": C.surface,
    "--v4-ink": C.ink,
    "--v4-ink-2": C.ink2,
    "--v4-ink-3": C.ink3,
    "--v4-line": C.line,
    "--v4-line-strong": C.lineStrong,
    "--v4-accent": C.accent,
    "--v4-accent-bg": C.accentBg,
    "--v4-on-accent": C.onAccent,
    "--v4-ok": C.fact,
    "--v4-ok-bar": C.factBar,
    "--v4-ok-bg": C.factBg,
    "--v4-weak": C.weak,
    "--v4-weak-bar": C.weakBar,
    "--v4-weak-bg": C.weakBg,
    "--v4-ai": C.ai,
    "--v4-ai-line": C.aiLine,
    "--v4-ai-bg": C.aiBg,
    "--v4-conflict": C.danger,
    "--v4-conflict-bg": C.dangerBg,
    "--v4-hl": C.hl,
    "--v4-hl-ink": C.hlInk,
    "--v4-hl-line": C.hlLine,
    "--v4-chip-bg": C.chipBg,
    "--v4-chip-ink": C.chipInk,
    "--v4-band": C.band,
    "--v4-now-bg": C.nowBg,
    "--v4-now-ink": C.nowInk,
    "--v4-real-line": C.ink,
    "--v4-scrim": C.scrim,
    "--v4-sh-sticky": ["0 1px 0 #e4e4e7, 0 2px 8px rgba(24,24,27,.06)", "0 1px 0 #2e2e35, 0 2px 8px rgba(0,0,0,.4)"],
    "--v4-sh-sheet": ["0 -8px 24px rgba(24,24,27,.16)", "0 -8px 24px rgba(0,0,0,.5)"],
    "--v4-sh-pop": ["0 8px 24px rgba(24,24,27,.16)", "0 8px 24px rgba(0,0,0,.5)"],
    // 크기 (§4.3)
    "--v4-row": "56px",
    "--v4-row-2": "64px",
    "--v4-row-dense": "44px",
    "--v4-touch": "44px",
    "--v4-appbar": "48px",
    "--v4-tabbar": "44px",
    "--v4-bottom-nav": "60px",
    "--v4-tray": "64px",
    "--v4-header-desk": "56px",
    "--v4-gutter": "16px",
    "--v4-max": "1200px",
    "--v4-r-badge": "6px",
    "--v4-r-btn": "10px",
    "--v4-r-card": "12px",
    "--v4-r-sheet": "16px",
  },

  // 누를 수 있는 것은 파랑 (D26), 테두리 없는 회색은 누를 수 없는 칩 (D28).
  // neutral 테마의 보조 버튼(회색 바탕 + 검정 글자)은 회색 칩과 같아 보이므로 목업의 .btn-s처럼 흰 바탕 · 파랑 글자 · 1px 테두리로,
  // 고스트 버튼은 파랑 글자로 바꾼다. 색은 Astryx 토큰을 가리켜 어두운 테마·뒤집힌 바탕(토스트)에서도 따라 바뀐다.
  // 누름·비활성 상태 모양은 index.css (테마 components는 상태를 받지 않는다)
  components: {
    button: {
      "variant:secondary": {
        backgroundColor: "var(--color-background-surface)",
        color: "var(--color-accent)",
        boxShadow: "inset 0 0 0 1px var(--color-border-emphasized)",
      },
      "variant:ghost": {
        color: "var(--color-accent)",
      },
    },
  },

  adaptations: {
    rules: [
      // 휴대폰 폭: 터치 영역 44 이상
      { when: { width: { below: "md" } }, value: { tokens: SIZE_PHONE } },
      // 손가락 기기: neutral 테마가 글자를 키우는 규칙을 v4 크기로 되돌리고 터치 영역을 44로
      { when: { pointer: "coarse" }, value: { tokens: { ...TYPE, ...SIZE_PHONE } } },
    ],
  },
});
