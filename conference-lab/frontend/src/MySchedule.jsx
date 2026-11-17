import { hhmm, minutes } from "./api.js";
import { AiMark, Speaker } from "./Timetable.jsx";

export default function MySchedule({ talks, saved, otherDays, conflictsOf, setSchedule, base }) {
  const mine = [...saved].map(([id, status]) => ({ ...talks[id], status })).filter((t) => t.id)
    .sort((a, b) => minutes(a.starts_at) - minutes(b.starts_at));
  return (
    <main>
      <h1>내 일정</h1>
      {mine.length === 0 && <div className="info">아직 저장한 발표가 없음. 시간표에서 ☆을 눌러 저장.</div>}
      {otherDays > 0 && <div className="info small">다른 날 저장한 발표 {otherDays}개는 이 화면(첫날)에 없음.</div>}
      {mine.map((t) => {
        const cf = conflictsOf(t.id);
        return (
          <div key={t.id} className="card">
            <div className="row">
              <span className="time">{hhmm(t.starts_at)}–{hhmm(t.ends_at)}</span>
              <a className="title" href={`${base}/talk/${t.id}`}>{t.title}</a>
            </div>
            <div className="meta">
              {t.roomName || `${t.room}호`} · <Speaker t={t} /> <AiMark t={t} />
              {cf.length > 0 && <span className="tag warn">{cf[0].room}호 저장 발표와 시간이 겹침</span>}
            </div>
            <div className="actions">
              <button className="btn ghost" onClick={() => setSchedule(t.id, t.status === "attend" ? "material_only" : "attend")}>
                {t.status === "attend" ? "자료만 저장으로 변경" : "참석으로 변경"}
              </button>
              <button className="btn ghost" onClick={() => setSchedule(t.id, null)}>내 일정에서 빼기</button>
            </div>
          </div>
        );
      })}
    </main>
  );
}
