// 위치 안내: 호실 데이터로 그리는 간단한 평면도 (목업 mockups/index-v3.html의 평면도 모양).
// 실제 건물 모양이 아니라 층별 배치 예시다. 공통 일정이 가장 많이 열리는 장소를 큰 홀로 그린다.
import { roomColor } from "./Timetable.jsx";

const CELL_W = 74;
const CELL_H = 54;
const GAP = 10;
const PAD = 14;
const HALL_W = 140;

function hallOf(commons) {
  const count = {};
  commons.forEach((c) => { if (c.place) count[c.place] = (count[c.place] || 0) + 1; });
  const name = Object.keys(count).sort((a, b) => count[b] - count[a])[0];
  if (!name) return null;
  return { name, events: commons.filter((c) => c.place === name).map((c) => c.name).slice(0, 3).join(" · ") };
}

export default function FloorPlan({ conf, rooms, commons, picked, onPick }) {
  const hall = hallOf(commons);
  const floors = [...new Set(rooms.map((r) => r.floor || "층 정보 없음"))];
  const others = [...new Set(commons.map((c) => c.place).filter((p) => p && p !== hall?.name))];
  let y = PAD;
  const sections = floors.map((floor, fi) => {
    const list = rooms.filter((r) => (r.floor || "층 정보 없음") === floor);
    const withHall = fi === 0 && hall;
    const x0 = withHall ? PAD + HALL_W + GAP * 3 : PAD;
    const cols = withHall ? 2 : 4;
    const rows = Math.ceil(list.length / cols) || 1;
    const h = Math.max(rows * (CELL_H + GAP) - GAP, withHall ? 122 : 0) + 22;
    const top = y;
    y += h + GAP;
    return { floor, list, withHall, x0, cols, top, h };
  });
  const lobbyY = y;
  const height = lobbyY + 28 + PAD;
  const width = PAD * 2 + (hall ? HALL_W + GAP * 3 + CELL_W * 2 + GAP : CELL_W * 4 + GAP * 3);

  return (
    <details className="card loc" open>
      <summary>
        <span className="pin" aria-hidden="true">⌖</span>
        <div>
          <b>{conf.venue || "장소 미정"} · 위치 안내</b>
          <span>{floors.join(" · ")} · 호실 {rooms.length}개{others.length ? ` · ${others.join(", ")}` : ""}</span>
        </div>
        <span className="chev" aria-hidden="true">▾</span>
      </summary>
      {conf.address && <p className="loc-txt">{conf.address}</p>}
      <div className="floor">
        <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`${conf.venue || "학회장"} 평면도 (예시)`}>
          <rect x="1" y="1" width={width - 2} height={height - 2} rx="10" fill="#fafafa" stroke="#d4d4d8" />
          {sections.map((s) => (
            <g key={s.floor}>
              <text x={PAD} y={s.top + 12} fontSize="12" fontWeight="700" fill="#71717a">{s.floor}</text>
              {s.withHall && (
                <g>
                  <rect x={PAD} y={s.top + 20} width={HALL_W} height={s.h - 22} rx="8" fill="#f1f1f3" stroke="#a1a1aa" />
                  <text x={PAD + HALL_W / 2} y={s.top + 20 + (s.h - 22) / 2 - 4} textAnchor="middle" fontSize="14" fontWeight="700" fill="#3f3f46">{hall.name}</text>
                  <text x={PAD + HALL_W / 2} y={s.top + 20 + (s.h - 22) / 2 + 14} textAnchor="middle" fontSize="11" fill="#52525b">{hall.events}</text>
                </g>
              )}
              {s.list.map((r, i) => {
                const x = s.x0 + (i % s.cols) * (CELL_W + GAP);
                const ry = s.top + 20 + Math.floor(i / s.cols) * (CELL_H + GAP);
                const on = picked === r.code;
                const color = roomColor(rooms.indexOf(r));
                return (
                  <g key={r.id} className="room" role="button" tabIndex={0} aria-pressed={on}
                    aria-label={`${r.name || `${r.code}호`} 시간표만 보기`}
                    onClick={() => onPick(on ? null : r.code)}
                    onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && onPick(on ? null : r.code)}>
                    <rect x={x} y={ry} width={CELL_W} height={CELL_H} rx="6" fill={on ? "#eef2ff" : "#fff"}
                      stroke={on ? "#4f46e5" : "#d4d4d8"} strokeWidth={on ? 2.5 : 1.2} />
                    <rect x={x + 8} y={ry + 9} width="9" height="9" rx="2" fill={color} />
                    <text x={x + 22} y={ry + 18} fontSize="13" fontWeight="700" fill="#18181b">{(r.name || `${r.code}호`).slice(0, 7)}</text>
                    <text x={x + 8} y={ry + 40} fontSize="11" fill="#52525b">{(r.track || "").slice(0, 8)}</text>
                  </g>
                );
              })}
            </g>
          ))}
          <rect x={PAD} y={lobbyY} width={width - PAD * 2} height="28" rx="6" fill="#fff" stroke="#d4d4d8" />
          <text x={width / 2} y={lobbyY + 18} textAnchor="middle" fontSize="12" fill="#52525b">
            로비 · 등록 데스크{others.length ? ` · ${others.join(", ")}은(는) 안내 표지 참고` : ""}
          </text>
        </svg>
      </div>
      <p className="muted small">평면도는 호실 정보로 그린 예시 배치. 호실을 누르면 그 호실 시간표만 보여 준다.</p>
    </details>
  );
}
