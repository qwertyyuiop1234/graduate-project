// 위치 안내: 호실 데이터로 그리는 층별 예시 배치 (실제 건물 모양이 아님 · '예시 배치 · 실제 배치와 다를 수 있음').
// - 호실 색은 쓰지 않는다 (D13). 고른 호실은 굵은 테두리 + '여기' 글자로 표시한다 (색에만 기대지 않음).
// - 층 정보가 없는 장소(그랜드볼룸 등)는 그리지 않고 '층 정보 없음 · 현장 안내판 확인'으로 글자 안내만 한다 (D14).
// - SVG 대신 글자 칸(목록)으로 그려 휴대폰 폭에서도 글자가 13px 아래로 줄지 않는다.
import { VisuallyHidden } from "@astryxdesign/core/VisuallyHidden";
import { placeFloor } from "./ui/talk.js";

const floorNum = (f) => {
  const m = String(f || "").match(/(B)?(\d+)/i);
  if (!m) return 999;
  return m[1] ? -Number(m[2]) : Number(m[2]);
};

/** 층 목록 (호실의 층 + 공통 일정 장소 이름의 층). 층 정보 없는 것은 빼고 낮은 층부터 */
export function floorsOf(rooms = [], commons = []) {
  const fs = new Set();
  rooms.forEach((r) => r.floor && fs.add(r.floor));
  commons.forEach((c) => placeFloor(c.place) && fs.add(placeFloor(c.place)));
  return [...fs].sort((a, b) => floorNum(a) - floorNum(b) || a.localeCompare(b));
}

/**
 * 한 층의 배치. 칸 = 호실 또는 층이 적힌 공통 장소 (예: '2층 연회장').
 * @param {object} props
 * @param {object[]} props.rooms conf.timetable.rooms
 * @param {object[]} [props.commons] conf.timetable.common_events
 * @param {string} props.floor '1층'
 * @param {string|null} [props.highlight] 강조할 호실 코드('101') 또는 장소 이름('2층 연회장'): 굵은 테두리 + '여기' (위치 시트)
 * @param {Record<string, number[]>} [props.marks] 칸마다 붙일 번호 {호실 코드·장소 이름: [1, 3]} (내 일정의 이동 순서).
 *   번호는 화면 낭독기에도 ', 이동 순서 1, 3'으로 읽힌다
 * @param {string} [props.label] 목록 이름 (기본 '{층} 예시 배치')
 */
export function FloorMap({ rooms, commons = [], floor, highlight = null, marks = null, label }) {
  const cells = [
    ...rooms.filter((r) => r.floor === floor).map((r) => ({ key: `r${r.id}`, code: r.code, name: r.name || `${r.code}호`, sub: r.track || "" })),
    ...[...new Set(commons.map((c) => c.place).filter((p) => placeFloor(p) === floor))]
      .map((p) => ({ key: `p${p}`, code: p, name: p.replace(/^\S*층\s+/, ""), sub: commons.filter((c) => c.place === p).map((c) => c.name).join(" · ") })),
  ];
  return (
    <div className="v4-floor">
      <p className="v4-floor-h">{floor}</p>
      <ul className={`v4-floor-grid ${marks ? "v4-floor-grid--marks" : ""}`} aria-label={label || `${floor} 예시 배치`}>
        {cells.map((c) => {
          const here = highlight != null && (c.code === highlight);
          const ns = marks?.[c.code] || [];
          return (
            <li key={c.key} className={`v4-floor-cell ${here ? "is-here" : ""} ${ns.length ? "is-marked" : ""}`}
              aria-current={here ? "location" : undefined}>
              {ns.length > 0 && (
                <span className="v4-floor-mks" aria-hidden="true">{ns.map((n) => <span key={n} className="v4-floor-mk">{n}</span>)}</span>
              )}
              <span className="v4-floor-name">{c.name}</span>
              {c.sub && <span className="v4-floor-sub">{c.sub}</span>}
              {here && <span className="v4-floor-here">여기</span>}
              {ns.length > 0 && <VisuallyHidden>, 이동 순서 {ns.join(", ")}</VisuallyHidden>}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
