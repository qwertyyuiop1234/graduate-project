// 기호 사전 (설계 명세 D28): 기호 하나에 뜻 하나. 모두 선 SVG(currentColor)로 그리고 글자와 같은 색을 쓴다.
// 유니코드 기호(⚠ ⎘ ⊘ ✎)와 컬러 이모지는 쓰지 않는다 (기기마다 다르게 그려짐).
// 꾸밈 아이콘은 aria-hidden이고, 뜻은 옆 글자나 컨트롤 이름이 맡는다.
//
//   ai ◆ AI 제안·AI 추천 이유      check ✓ 인용 확인됨       weak ! 근거 부족
//   warn ⚠ 겹침·오류(글자와 함께)   na ⊘ 근거 자료 없음·자료 미공개·텍스트 추출 실패
//   star ★ 참석   starO ☆ 저장 안 함   saveonly ⎘ 자료만 저장   note ✎ 내 노트
//   send ↗ Google Gemini API로 보냄   dot ● 지금·진행 중   slide ▭ 사실의 근거 슬라이드 칩
//   info ⓘ 표시 설명   pin 위치(RoomBadge)   clock 시연 시각
//   내비: home 집 · grid 격자 · cal 달력 · user 사람
//   조작: chevD chevU chevR chevL x plus arrowD radioOn radioOff

const P16 = {
  ai: <path d="M8 1.6 14.4 8 8 14.4 1.6 8Z" fill="currentColor" stroke="none" />,
  check: <path d="M2.8 8.6l3.3 3.2 7.1-7.4" strokeWidth="2.2" />,
  weak: <><path d="M8 2.4v7.4" strokeWidth="2.4" /><circle cx="8" cy="13" r="1.4" fill="currentColor" stroke="none" /></>,
  warn: <><path d="M8 1.9 15 14.1H1Z" /><path d="M8 6.3v3.6" /><circle cx="8" cy="11.9" r=".95" fill="currentColor" stroke="none" /></>,
  na: <><circle cx="8" cy="8" r="6.1" /><path d="M3.7 12.3 12.3 3.7" /></>,
  star: <path d="M8 1.7l1.9 4 4.4.5-3.3 3 .9 4.4L8 11.4l-3.9 2.2.9-4.4-3.3-3 4.4-.5Z" fill="currentColor" strokeWidth="1.2" />,
  starO: <path d="M8 1.7l1.9 4 4.4.5-3.3 3 .9 4.4L8 11.4l-3.9 2.2.9-4.4-3.3-3 4.4-.5Z" strokeWidth="1.4" />,
  saveonly: <><rect x="5.2" y="1.8" width="8.6" height="10" rx="1.4" /><path d="M2.8 5v8.2c0 .6.5 1.1 1.1 1.1h6.6" /></>,
  note: <><path d="M10.9 2.4l2.7 2.7-7.7 7.7-3.4.7.7-3.4Z" /><path d="M9.4 3.9l2.7 2.7" /></>,
  send: <path d="M4.5 11.5 11.5 4.5M5.6 4.5h5.9v5.9" />,
  dot: <circle cx="8" cy="8" r="5" fill="currentColor" stroke="none" />,
  slide: <rect x="1.8" y="3.4" width="12.4" height="9.2" rx="1.4" />,
  info: <><circle cx="8" cy="8" r="6.1" /><path d="M8 7.2v4.1" /><circle cx="8" cy="4.9" r=".95" fill="currentColor" stroke="none" /></>,
  pin: <><path d="M8 14.6s4.6-4.3 4.6-8.1a4.6 4.6 0 0 0-9.2 0c0 3.8 4.6 8.1 4.6 8.1Z" /><circle cx="8" cy="6.5" r="1.6" /></>,
  clock: <><circle cx="8" cy="8" r="6.1" /><path d="M8 4.6V8l2.3 1.6" /></>,
  chevD: <path d="M4.5 6.3 8 9.8l3.5-3.5" />,
  chevU: <path d="M4.5 9.7 8 6.2l3.5 3.5" />,
  chevR: <path d="M6.3 4.5 9.8 8l-3.5 3.5" />,
  chevL: <path d="M9.7 4.5 6.2 8l3.5 3.5" />,
  x: <path d="M4 4l8 8M12 4l-8 8" />,
  plus: <path d="M8 3.5v9M3.5 8h9" />,
  arrowD: <path d="M8 3v9.5M4.5 9 8 12.5 11.5 9" />,
  radioOn: <><circle cx="8" cy="8" r="6" /><circle cx="8" cy="8" r="3" fill="currentColor" stroke="none" /></>,
  radioOff: <circle cx="8" cy="8" r="6" />,
};

// 하단 내비 (24px 격자)
const P24 = {
  home: <path d="M3.8 10.4 12 3.6l8.2 6.8V20a.6.6 0 0 1-.6.6h-4.9v-6.2H9.3v6.2H4.4a.6.6 0 0 1-.6-.6Z" />,
  grid: <><rect x="3.5" y="4" width="17" height="16.5" rx="2" /><path d="M3.5 9.5h17M9.2 9.5v11M14.8 9.5v11M3.5 15h17" /></>,
  cal: <><rect x="3.5" y="5" width="17" height="15.5" rx="2" /><path d="M3.5 10h17M8 3v4M16 3v4" /><path d="M8 14h3" /></>,
  user: <><circle cx="12" cy="8.2" r="4" /><path d="M4.6 20.4c.9-3.9 3.8-6 7.4-6s6.5 2.1 7.4 6" /></>,
  gear: <><circle cx="12" cy="12" r="3.2" /><path d="M12 2.8v2.6M12 18.6v2.6M2.8 12h2.6M18.6 12h2.6M5.5 5.5l1.8 1.8M16.7 16.7l1.8 1.8M5.5 18.5l1.8-1.8M16.7 7.3l1.8-1.8" /></>,
  present: <><rect x="3" y="4" width="18" height="12" rx="1.6" /><path d="M12 16v4.4M8.4 20.4h7.2M9.6 12.2V9.4M12 12.2V7.6M14.4 12.2v-1.8" /></>,
};

export const ICON_NAMES = [...Object.keys(P16), ...Object.keys(P24)];

/**
 * 선 아이콘. <Ico name="warn" /> · size 기본 16 (내비 아이콘은 24).
 * 늘 aria-hidden: 뜻은 옆 글자나 버튼 이름이 맡는다.
 */
export function Ico({ name, size, className = "", style }) {
  const big = P24[name];
  const px = size || (big ? 24 : 16);
  return (
    <svg className={`v4-ic ${className}`} width={px} height={px} viewBox={big ? "0 0 24 24" : "0 0 16 16"} fill="none"
      stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false"
      style={style}>
      {big || P16[name] || null}
    </svg>
  );
}

// Astryx 컴포넌트의 icon 자리(ComponentType<SVGProps>)에 넘길 때: <Icon icon={icon("star")} />
const cache = {};
export function icon(name) {
  if (!cache[name]) {
    const C = (props) => <Ico name={name} {...props} />;
    C.displayName = `Ico(${name})`;
    cache[name] = C;
  }
  return cache[name];
}
