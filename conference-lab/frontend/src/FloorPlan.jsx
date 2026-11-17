// 위치 안내: 호실 데이터로 그리는 층별 예시 배치 (실제 건물 모양이 아님 · '예시 배치 · 실제 배치와 다를 수 있음').
// - 호실 색은 쓰지 않는다 (D13). 고른 호실은 굵은 테두리 + '여기' 글자로 표시한다 (색에만 기대지 않음).
// - 층 정보가 없는 장소(그랜드볼룸 등)는 그리지 않고 '층 정보 없음 · 현장 안내판 확인'으로 글자 안내만 한다 (D14).
// - SVG 대신 글자 칸(목록)으로 그려 휴대폰 폭에서도 글자가 13px 아래로 줄지 않는다.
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

/** 층 정보 없는 장소 이름 (중복 없이) */
export function placesWithoutFloor(rooms = [], commons = []) {
  const out = new Set();
  rooms.forEach((r) => !r.floor && out.add(r.name || `${r.code}호`));
  commons.forEach((c) => c.place && !placeFloor(c.place) && out.add(c.place));
  return [...out];
}

/**
 * 한 층의 배치. 칸 = 호실 또는 층이 적힌 공통 장소 (예: '2층 연회장').
 * @param {object} props
 * @param {object[]} props.rooms conf.timetable.rooms
 * @param {object[]} [props.commons] conf.timetable.common_events
 * @param {string} props.floor '1층'
 * @param {string|null} [props.highlight] 강조할 호실 코드('101') 또는 장소 이름('2층 연회장')
 * @param {(code: string|null) => void} [props.onPick] 주면 호실 칸이 버튼이 된다 (다시 누르면 null)
 * @param {string} [props.label] 목록 이름 (기본 '{층} 예시 배치')
 */
export function FloorMap({ rooms, commons = [], floor, highlight = null, onPick, label }) {
  const cells = [
    ...rooms.filter((r) => r.floor === floor).map((r) => ({ key: `r${r.id}`, code: r.code, name: r.name || `${r.code}호`, sub: r.track || "", pick: true })),
    ...[...new Set(commons.map((c) => c.place).filter((p) => placeFloor(p) === floor))]
      .map((p) => ({ key: `p${p}`, code: p, name: p.replace(/^\S*층\s+/, ""), sub: commons.filter((c) => c.place === p).map((c) => c.name).join(" · "), pick: false })),
  ];
  return (
    <div className="v4-floor">
      <p className="v4-floor-h">{floor}</p>
      <ul className="v4-floor-grid" aria-label={label || `${floor} 예시 배치`}>
        {cells.map((c) => {
          const here = highlight != null && (c.code === highlight);
          const body = (
            <>
              <span className="v4-floor-name">{c.name}</span>
              {c.sub && <span className="v4-floor-sub">{c.sub}</span>}
              {here && <span className="v4-floor-here">여기</span>}
            </>
          );
          return (
            <li key={c.key} className={`v4-floor-cell ${here ? "is-here" : ""}`} aria-current={here ? "location" : undefined}>
              {onPick && c.pick ? (
                <button type="button" className="v4-floor-btn" aria-pressed={here}
                  aria-label={`${floor} ${c.name}${here ? ", 여기" : ""} 시간표만 보기`} onClick={() => onPick(here ? null : c.code)}>{body}</button>
              ) : body}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

/**
 * 예전 시간표 위의 접히는 위치 안내 (기존 Timetable.jsx 호환).
 * conf = conf.conference, rooms = conf.timetable.rooms, commons = conf.timetable.common_events
 * picked = 고른 호실 코드, onPick(code|null)
 */
export default function FloorPlan({ conf, rooms, commons = [], picked, onPick }) {
  const floors = floorsOf(rooms, commons);
  const noFloor = placesWithoutFloor(rooms, commons);
  return (
    <details className="v4-floorcard">
      <summary>
        <span className="v4-floorcard-t">{conf?.venue || "장소 미정"} · 위치 안내</span>
        <span className="v4-floorcard-s">{floors.join(" · ")} · 호실 {rooms.length}개</span>
      </summary>
      {conf?.address && <p className="v4-floor-note">{conf.address}</p>}
      {floors.map((f) => <FloorMap key={f} rooms={rooms} commons={commons} floor={f} highlight={picked} onPick={onPick} />)}
      {noFloor.map((p) => <p key={p} className="v4-floor-note">{p} · 층 정보 없음 · 현장 안내판 확인</p>)}
      <p className="v4-floor-note">예시 배치 · 실제 배치와 다를 수 있음</p>
    </details>
  );
}

