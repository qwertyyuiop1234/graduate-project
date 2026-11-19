-- 006: 학회 주소를 서버가 발급하는 12자리 숫자로 (사용자가 정하던 영문 주소는 쓰지 않음, 2026-11-19 사용자 결정).
-- 가상 학회(seed)는 고정 주소 224479240295(conflab_db.conference.DEMO_SLUG), 그 밖의 학회는 새 랜덤 주소. 옛 주소는 없는 주소가 된다.
UPDATE conference SET slug = '224479240295' WHERE slug = 'acl2026-fictional';
UPDATE conference SET slug = printf('%d', 100000000000 + abs(random() % 900000000000))
 WHERE NOT (length(slug) = 12 AND slug NOT GLOB '*[^0-9]*' AND substr(slug, 1, 1) != '0');

-- 참가 코드 실패 기록: 사용자별 한 시간 실패 횟수를 세어 무차별 대입을 막는다
CREATE TABLE join_attempt (
  id         INTEGER PRIMARY KEY,
  user_id    INTEGER NOT NULL REFERENCES user(id) ON DELETE CASCADE,
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now'))
);
CREATE INDEX join_attempt_user_time ON join_attempt(user_id, created_at);
