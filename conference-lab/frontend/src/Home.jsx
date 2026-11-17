// 홈 (#/c/<slug>/) — 자리 표시. 홈 화면 담당이 v4 명세 §3.2대로 다시 그린다 (스타일은 home.css, 클래스 접두사 home-).
//
// 받는 props = App의 ctx 전부 (shared_api 참고). 홈에서 주로 쓰는 것:
//   clock {day, min, hhmm, abs, demo} · phase {phase: before|during|after, dDay, dayNo, days}
//   myDay {live, next: {start, end, items, conflict} | null, ended: talk[], attendToday: talk[]}
//   talks · talkList · rooms · commons · saved · conflictsOf(id) · recOf(id) · mine (recommendations, live_ai, jobs)
//   setSchedule(id, status) · attendOnly(id) · dismissRec(id) · notify(msg, tone, opts) · refreshMine() · openProfile() · openLocation(code)
import { Button } from "@astryxdesign/core/Button";
import { fmtDay, fmtRange, hhmm } from "./now.js";
import { RoomBadge, StarButton, TalkMarks } from "./ui/index.js";

export default function Home(ctx) {
  const { conf, clock, phase, myDay, base, attendOnly } = ctx;
  const next = myDay.next;
  return (
    <main className="v4-main">
      <div className="v4-stack">
        <h1 className="v4-t-title">{conf.conference.name}</h1>
        <p className="v4-t-meta v4-ink2">
          {fmtDay(clock.day)} · {phase.phase === "during" ? `${phase.dayNo}일차` : phase.phase === "before" ? `학회 전 · D-${phase.dDay}` : "학회 끝남"}
          {" · "}지금 {clock.hhmm}{clock.demo ? " (시연 시각)" : ""}
        </p>
        <section className="v4-placeholder" aria-labelledby="home-next-h">
          <h2 id="home-next-h" className="v4-t-section">다음 내 발표</h2>
          {!next && <p>오늘 남은 내 발표 없음</p>}
          {next && <p className="v4-t-row">{fmtRange(next.start, next.end)}{next.conflict ? " · 겹침 · 하나만 참석 · 나머지는 자료만 저장" : ""}</p>}
          {next?.items.map((t) => (
            <div key={t.id} style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
              <RoomBadge room={t} />
              <a href={`${base}/talk/${t.id}`}>{t.title}</a>
              <TalkMarks talk={t} />
              {next.conflict && <Button size="sm" label="이것만 참석" onClick={() => attendOnly(t.id)} />}
              <StarButton talk={t} />
            </div>
          ))}
          <p className="v4-t-meta v4-ink2">끝난 내 발표 {myDay.ended.length} · 시작 {hhmm(conf.timetable.common_events[0]?.starts_at)}</p>
        </section>
        <p className="v4-t-meta v4-ink2">홈 화면은 v4 설계로 다시 그리는 중임</p>
      </div>
    </main>
  );
}
