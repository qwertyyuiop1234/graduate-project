// 연구 프로필 입력 화면 (처음 1회, 명세 §2.2 3단계 · §3.1). 로그인 뒤 프로필이 비어 있으면 홈 전에 이 화면을 보여 준다.
// - '저장하고 시작' → PUT /api/profile → 토스트 '프로필 저장함' → 홈.
// - '나중에 입력' → 이 탭에서는 다시 묻지 않음 (sessionStorage 'conflab:profile-later:<user id>', App의 대화 상자와 같은 열쇠) → 홈.
// 받는 props = App의 ctx 전부 (me · conf · profile · base · refreshMine · notify). 주소 연결은 App이 한다.
import "./profile.css";
import { useEffect, useRef } from "react";
import { ProfileForm } from "./ProfileDialog.jsx";

/** App과 같은 '나중에 입력' 열쇠 */
export const laterKey = (userId) => `conflab:profile-later:${userId}`;

export default function ProfileSetup({ me, conf, profile, base, refreshMine, notify }) {
  const heading = useRef(null);
  useEffect(() => { heading.current?.focus(); }, []);
  const home = () => window.location.replace(`${base}/`);
  const later = () => {
    try { window.sessionStorage.setItem(laterKey(me.id), "1"); } catch { /* 저장소를 못 쓰면 이번만 넘어감 */ }
    home();
  };
  const saved = async () => {
    await refreshMine?.();
    notify?.("프로필 저장함");
    home();
  };
  return (
    <main className="v4-main pf-page">
      <div className="pf-card">
        {conf?.conference?.name && <p className="pf-eyebrow">{conf.conference.name}</p>}
        <h1 ref={heading} tabIndex={-1} className="v4-t-title">연구 프로필 입력</h1>
        <p className="v4-t-meta v4-ink2">추천과 내 연구 연결에 씀 · 30초</p>
        <ProfileForm profile={profile} mode="setup" idPrefix="pfs" onSaved={saved} onLater={later} />
      </div>
    </main>
  );
}
