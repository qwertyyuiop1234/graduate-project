// 위치: RoomBadge('1층 101호' 핀 버튼) → 위치 시트 (D14, §3.7)
// RoomBadge는 줄 자체가 링크가 아닌 곳에만 둔다 (링크 안에 버튼을 넣지 않음). 목록 줄 안의 호실은 그냥 글자로 쓴다.
import { useEffect, useState } from "react";
import { Button } from "@astryxdesign/core/Button";
import { SegmentedControl, SegmentedControlItem } from "@astryxdesign/core/SegmentedControl";
import { FloorMap, floorsOf } from "../FloorPlan.jsx";
import { fmtHM, hhmm, isLive, tsAbs, tsMin, sameDay } from "../now.js";
import { Ico } from "./icons.jsx";
import { useShell } from "./shell.js";
import { Sheet } from "./Sheet.jsx";
import { placeFloor, roomLabel } from "./talk.js";

/**
 * '⌖ 1층 101호' 파랑 글자 버튼. 누르면 위치 시트가 열린다.
 * @param {object} props
 * @param {object|string} props.room 발표(ctx.talks 항목) · 호실(rooms 항목) · 호실 코드('101') · 장소 이름('2층 연회장')
 */
export function RoomBadge({ room, className = "" }) {
  const ctx = useShell();
  if (!ctx || room == null) return null;
  const target = typeof room === "string" ? room : room.starts_at ? room.room : room.code;
  const r = ctx.rooms?.find((x) => x.code === target);
  const text = r ? roomLabel(r) : typeof room === "string" ? room : roomLabel(room);
  return (
    <button type="button" className={`v4-roombadge ${className}`} aria-label={`${text} 위치 보기`}
      onClick={(e) => { e.preventDefault(); e.stopPropagation(); ctx.openLocation(target); }}>
      <Ico name="pin" />
      <span>{text}</span>
    </button>
  );
}

/**
 * 위치 시트 (휴대폰 하단 시트 · 데스크톱 대화 상자). App이 ctx.openLocation(target)으로 연다.
 * 내용: 제목 → 진행 중·다음 발표 → 층 전환 → 예시 배치('여기') → 안내 → 닫기
 */
export function LocationSheet({ target, onClose, ctx }) {
  const rooms = ctx?.rooms || [];
  const commons = ctx?.commons || [];
  const room = rooms.find((r) => r.code === target) || null;
  const floors = floorsOf(rooms, commons);
  const myFloor = room ? room.floor : placeFloor(target);
  const [floor, setFloor] = useState(myFloor || floors[0] || null);
  useEffect(() => { setFloor(myFloor || floors[0] || null); }, [target]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!target) return <Sheet isOpen={false} onClose={onClose} title="위치">{null}</Sheet>;

  const title = room ? [roomLabel(room), room.track].filter(Boolean).join(" · ")
    : myFloor ? target : `${target} · 층 정보 없음`;

  // 그 호실의 진행 중·다음 발표 (오늘, 학회 현지 시각 기준)
  let status = null;
  if (room && ctx.clock) {
    const list = Object.values(ctx.talks || {}).filter((t) => t.room === room.code && sameDay(t.starts_at, ctx.clock))
      .sort((a, b) => tsAbs(a.starts_at) - tsAbs(b.starts_at));
    const live = list.find((t) => isLive(t, ctx.clock));
    const next = list.find((t) => tsAbs(t.starts_at) > ctx.clock.abs);
    const parts = [];
    if (live) parts.push(`진행 중: ${live.title}`);
    if (next) parts.push(`다음 ${hhmm(next.starts_at)} ${next.title}`);
    status = parts.join(" · ") || null;
  }
  const events = !room ? commons.filter((c) => c.place === target)
    .map((c) => `${fmtHM(tsMin(c.starts_at))} ${c.name}`).join(" · ") : null;

  return (
    <Sheet isOpen onClose={onClose} title={title} height="hug"
      footer={<Button label="닫기" variant="secondary" onClick={onClose} width="100%" />}>
      <div className="v4-loc">
        {status && <p className="v4-loc-status">{status}</p>}
        {events && <p className="v4-loc-status">{events}</p>}
        {!myFloor && <p className="v4-loc-status">층 정보 없음 · 현장 안내판 확인</p>}
        {floors.length > 1 && floor && (
          <SegmentedControl label="층" value={floor} onChange={setFloor} layout="fill">
            {floors.map((f) => <SegmentedControlItem key={f} value={f} label={f} />)}
          </SegmentedControl>
        )}
        {floor && <FloorMap rooms={rooms} commons={commons} floor={floor} highlight={floor === myFloor ? target : null} />}
        <p className="v4-loc-note">예시 배치 · 실제 배치와 다를 수 있음</p>
      </div>
    </Sheet>
  );
}
