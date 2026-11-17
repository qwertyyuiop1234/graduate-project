// 내 연구 (#/c/<slug>/research) — 자리 표시. 내 연구 담당이 v4 명세 §3.6대로 다시 그린다 (스타일은 research.css, 클래스 접두사 res-).
//
// 받는 props = App의 ctx 전부 (shared_api 참고). 내 연구에서 주로 쓰는 것:
//   me {id, email, name} · profile (mine.profile | null) · openProfile() · logout() · isOrganizer · base · slug
//   talks · talkList · saved · notify · refreshMine
//   휴대폰에서는 계정 메뉴가 머리줄에 없으므로 계정(학회 바꾸기 '#/', 참가 코드로 입장 '#/?join=1', 관리, 로그아웃)을 이 화면에 둔다.
import { Button } from "@astryxdesign/core/Button";
import { HStack } from "@astryxdesign/core/HStack";

export default function Research({ me, profile, openProfile, logout, isOrganizer, base }) {
  return (
    <main className="v4-main">
      <div className="v4-stack">
        <h1 className="v4-t-title">내 연구</h1>
        <section className="v4-placeholder" aria-labelledby="res-profile-h">
          <h2 id="res-profile-h" className="v4-t-section">연구 프로필</h2>
          {profile ? (
            <p>{profile.topic} · {profile.problem} · {(profile.keywords || []).join(", ")}</p>
          ) : <p>연구 프로필 없음 · 추천과 내 연구 연결에 씀</p>}
          <Button size="sm" label={profile ? "수정" : "프로필 입력"} onClick={openProfile} />
        </section>
        <section className="v4-placeholder" aria-labelledby="res-acct-h">
          <h2 id="res-acct-h" className="v4-t-section">계정</h2>
          <p>{me.name} · {me.email}</p>
          <HStack gap={2} wrap="wrap">
            <Button size="sm" variant="ghost" label="학회 바꾸기" href="#/" />
            <Button size="sm" variant="ghost" label="참가 코드로 입장" href="#/?join=1" />
            {isOrganizer && <Button size="sm" variant="ghost" label="관리" href={`${base}/admin/members`} />}
            <Button size="sm" variant="ghost" label="로그아웃" onClick={logout} />
          </HStack>
        </section>
        <p className="v4-t-meta v4-ink2">내 연구 화면은 v4 설계로 다시 그리는 중임</p>
      </div>
    </main>
  );
}
