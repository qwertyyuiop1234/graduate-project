import { hhmm, minutes } from "./api.js";
import { AiMark, Speaker, StarButton } from "./Timetable.jsx";

// 목업 "내 일정": 공통 일정과 저장한 발표를 시간순으로. 시간이 겹치는 "참석" 발표는 빨간 묶음으로 보여 준다
export default function MySchedule({ conf, talks, saved, otherDays, conflictsOf, setSchedule, base }) {
  const mine = [...saved].map(([id, status]) => ({ ...talks[id], status })).filter((t) => t.id)
    .sort((a, b) => minutes(a.starts_at) - minutes(b.starts_at));
  const groupOf = {};
  const groups = [];
  mine.forEach((t) => {
    const ids = [t.id, ...conflictsOf(t.id).map((c) => c.id)];
    if (ids.length < 2) return;
    let g = ids.map((i) => groupOf[i]).find(Boolean);
    if (!g) {
      g = new Set();
      groups.push(g);
    }
    ids.forEach((i) => { g.add(i); groupOf[i] = g; });
  });
  const nMat = mine.filter((t) => t.status === "material_only").length;

  const row = (t) => {
    const cf = conflictsOf(t.id);
    return (
      <div key={t.id} className="card">
        <div className="t">{hhmm(t.starts_at)}</div>
        <div className="main">
          <a className="title" href={`${base}/talk/${t.id}`}>{t.title}</a>
          <div className="desc">
            {t.roomName || `${t.room}호`} · {t.session} · <Speaker t={t} /> <AiMark t={t} />
            {cf.length > 0 && <span className="pill conflict">겹침 · {cf[0].room}호</span>}
            {t.status === "material_only" && <span className="pill mat">자료만 저장</span>}
          </div>
        </div>
        <div className="acts">
          <button className="btn sm" onClick={() => setSchedule(t.id, t.status === "attend" ? "material_only" : "attend")}>
            {t.status === "attend" ? "자료만 저장으로 변경" : "참석으로 변경"}
          </button>
          <StarButton id={t.id} title={t.title} saved={saved} setSchedule={setSchedule} />
        </div>
      </div>
    );
  };

  const items = [
    ...(conf?.timetable.common_events || []).map((c) => ({ at: minutes(c.starts_at), el: (
      <div key={`c${c.id ?? c.name}`} className="card common">
        <div className="t">{hhmm(c.starts_at)}</div>
        <div className="main"><b>{c.name}</b>{c.place ? ` · ${c.place}` : ""}</div>
      </div>
    ) })),
    ...mine.filter((t) => !groupOf[t.id]).map((t) => ({ at: minutes(t.starts_at), el: row(t) })),
    ...groups.map((g, i) => {
      const ts = [...g].map((id) => mine.find((t) => t.id === id)).filter(Boolean)
        .sort((a, b) => minutes(a.starts_at) - minutes(b.starts_at));
      return { at: minutes(ts[0].starts_at), el: (
        <div key={`g${i}`} className="cf-group">
          <div className="cf-h">⚠ 시간이 겹침 · 하나만 참석하고 나머지는 ‘자료만 저장’</div>
          {ts.map(row)}
        </div>
      ) };
    }),
  ].sort((a, b) => a.at - b.at);

  // v4로 다시 그리기 전까지 예전 스타일(.legacy) 안에서 그린다
  return (
    <div className="legacy"><main>
      <div className="page-h">
        <div>
          <h1>내 일정</h1>
          <p>{conf?.conference.start_date} · 저장 {mine.length}개 · 참석 {mine.length - nMat} · 자료만 {nMat}</p>
        </div>
      </div>
      {otherDays > 0 && <div className="info">다른 날 저장한 발표 {otherDays}개는 이 화면(첫날)에 없음</div>}
      {mine.length === 0 && <div className="info">아직 저장한 발표 없음 · 시간표에서 ☆을 눌러 저장</div>}
      <section className="sched">{items.map((x) => x.el)}</section>
    </main></div>
  );
}
