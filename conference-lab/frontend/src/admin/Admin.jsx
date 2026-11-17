// #/c/<slug>/admin/<tab> 주최자 관리 화면. 탭: 멤버 · 일정 · 학회 정보
// 탭을 숨기는 것은 편의일 뿐, 권한은 서버가 API마다 검사한다 (AGENTS.md §3)
import Members from "./Members.jsx";
import Schedule from "./Schedule.jsx";
import ConferenceInfo from "./ConferenceInfo.jsx";

const TABS = [["members", "멤버"], ["schedule", "일정"], ["info", "학회 정보"]];

export default function Admin({ slug, tab, isOrganizer, notify, onChanged, base }) {
  if (!isOrganizer) {
    return <main><div className="info warn">이 학회의 주최자만 관리 화면을 볼 수 있어요.</div></main>;
  }
  const Body = { members: Members, schedule: Schedule, info: ConferenceInfo }[tab] || Members;
  return (
    <main className="admin">
      <h1>학회 관리</h1>
      <nav className="tabs" aria-label="관리 메뉴">
        {TABS.map(([k, label]) => (
          <a key={k} className={tab === k ? "on" : ""} aria-current={tab === k ? "page" : undefined}
            href={`${base}/admin/${k}`}>{label}</a>
        ))}
      </nav>
      <Body key={`${slug}:${tab}`} slug={slug} notify={notify} onChanged={onChanged} />
    </main>
  );
}
