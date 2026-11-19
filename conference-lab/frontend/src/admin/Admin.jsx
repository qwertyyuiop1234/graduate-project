// #/c/<slug>/admin/<tab> 주최자 관리 화면. 탭: 멤버 · 일정 · 학회 정보
// 탭을 숨기는 것은 편의일 뿐, 권한은 서버가 API마다 검사한다 (AGENTS.md §3)
import "./admin.css";
import { Heading } from "@astryxdesign/core/Heading";
import { Banner } from "@astryxdesign/core/Banner";
import { TabList, Tab } from "@astryxdesign/core/TabList";
import Members from "./Members.jsx";
import Schedule from "./Schedule.jsx";
import ConferenceInfo from "./ConferenceInfo.jsx";

const TABS = [["members", "멤버"], ["schedule", "일정"], ["info", "학회 정보"]];

export default function Admin({ slug, tab, isOrganizer, notify, onChanged, base }) {
  if (!isOrganizer) {
    return <main className="v4-main"><Banner status="warning" title="이 학회의 주최자만 관리 화면을 볼 수 있어요." /></main>;
  }
  const Body = { members: Members, schedule: Schedule, info: ConferenceInfo }[tab] || Members;
  // 탭은 주소 링크라 누르면 주소가 바뀌고 앱이 다시 그린다 (onChange로 따로 할 일 없음)
  return (
    <main className="v4-main">
      <div className="v4-stack">
        <Heading level={1}>학회 관리</Heading>
        <TabList aria-label="관리 메뉴" value={TABS.some(([k]) => k === tab) ? tab : "members"} onChange={() => {}} hasDivider>
          {TABS.map(([k, label]) => <Tab key={k} value={k} label={label} href={`${base}/admin/${k}`} />)}
        </TabList>
        <Body key={`${slug}:${tab}`} slug={slug} notify={notify} onChanged={onChanged} />
      </div>
    </main>
  );
}
