# DB ER 다이어그램 (SQLite)

기준: `backend/conflab_db/migrations/001`–`005` (2026-11-24 현재 브랜치). 마이그레이션이 정본이다. 새 마이그레이션이 생기면 이 그림도 고친다.

- 실선: FK. 점선: FK 없는 논리 참조 (`embedding.target_id`, `ai_job.result_id`, `ai_job.worker`)
- 컬럼은 핵심만 표시. `created_at`·`updated_at` 등 시각 컬럼은 대부분 생략
- `origin/feature/db`의 `006_random_slug.sql`은 아직 이 브랜치에 없음

```mermaid
erDiagram
    %% ── 계정·학회 구조 ──
    user {
        int id PK
        text email UK
        text name
        text password_hash
    }
    conference {
        int id PK
        text slug UK
        text name
        text start_date
        text end_date
        text join_code UK "003"
        int is_fictional
        int created_by FK
    }
    conference_member {
        int conference_id PK,FK
        int user_id PK,FK
        text role PK "organizer|host|speaker|attendee"
    }
    invited_account {
        int user_id PK,FK
        int conference_id FK
    }
    room {
        int id PK
        int conference_id FK
        text code "UK(conference_id, code)"
        text floor
    }
    session {
        int id PK
        int room_id FK
        text name
        text starts_at
        text ends_at
    }
    session_host {
        int session_id PK,FK
        int user_id PK,FK
    }
    common_event {
        int id PK
        int conference_id FK
        text name
        text starts_at
        text ends_at
    }
    talk {
        int id PK
        int session_id FK
        text title
        text abstract
        text speaker_name
        text starts_at
        text ends_at
        text demo_label "002"
    }
    talk_speaker {
        int talk_id PK,FK
        int user_id PK,FK
    }

    %% ── 자료·슬라이드 ──
    material {
        int id PK
        int talk_id FK
        text file_path
        text sha256
        text visibility "public|attendees_only|private"
        text ai_processing "allowed|not_allowed"
        text status "uploaded|extracting|ready|failed"
        int uploaded_by FK
    }
    slide {
        int id PK
        int material_id FK
        int page_no "UK(material_id, page_no)"
        text image_path
        int extraction_failed
    }
    slide_part {
        int id PK
        int slide_id FK
        text source "text_layer|pptx|notes|ocr|vlm"
        text tier "T1|T2|T3"
        text text
    }
    embedding {
        int id PK
        text target_type "slide|abstract|profile"
        int target_id "논리 참조"
        text model
        int dim
        blob vector "float32"
    }

    %% ── 개인 기록 ──
    research_profile {
        int user_id PK,FK
        text topic
        text problem
        text keywords "JSON array"
    }
    schedule_item {
        int user_id PK,FK
        int talk_id PK,FK
        text status "attend|material_only"
    }
    note {
        int id PK
        int user_id FK
        int talk_id FK
        int slide_id FK "NULL이면 발표 전체 메모"
        text body
    }

    %% ── 분석·피드백 ──
    analysis {
        int id PK
        int user_id FK
        int talk_id FK
        text gen_mode "a|b"
        text model_id
        int included_notes
        text profile "004, 생성 시점 프로필 JSON"
    }
    analysis_item {
        int id PK
        int analysis_id FK
        int position
        text kind "fact|idea|condition|follow_up"
        text text
        text evidence_status "verified|insufficient|unverified"
        int saved_to_note
        text check_note "004"
    }
    analysis_evidence {
        int id PK
        int item_id FK
        int slide_id FK
        text quote
    }
    feedback {
        int id PK
        int user_id FK
        int analysis_item_id FK "둘 중 하나만"
        int recommended_talk_id FK "둘 중 하나만"
        text label "useful|wrong_evidence|irrelevant"
    }
    prepared_analysis {
        int talk_id PK,FK
        text model_id
        text gen_mode
        text payload "JSON"
    }
    event_log {
        int id PK
        int user_id FK
        text event
        text payload "JSON"
    }

    %% ── 실시간 AI (004) ──
    ai_job {
        int id PK
        int user_id FK
        text kind "analysis|summary|recommend"
        int talk_id FK
        int conference_id FK
        text status "queued|running|done|failed"
        text step
        int result_id "논리 참조"
        text worker "논리 참조"
        text params "JSON"
    }
    talk_summary {
        int talk_id PK,FK
        text model_id
        text payload "JSON"
    }
    recommendation_run {
        int id PK
        int user_id FK
        int conference_id FK
        text model_id
        text profile "JSON"
        text payload "JSON"
    }
    worker_heartbeat {
        text name PK
        text seen_at
        text info "JSON"
    }

    %% 학회 구조
    user |o--o{ conference : "created_by"
    conference ||--o{ conference_member : ""
    user ||--o{ conference_member : ""
    user ||--o| invited_account : ""
    conference ||--o{ invited_account : ""
    conference ||--o{ room : ""
    conference ||--o{ common_event : ""
    room ||--o{ session : ""
    session ||--o{ session_host : ""
    user ||--o{ session_host : ""
    session ||--o{ talk : ""
    talk ||--o{ talk_speaker : ""
    user ||--o{ talk_speaker : ""

    %% 자료
    talk ||--o{ material : ""
    user |o--o{ material : "uploaded_by"
    material ||--o{ slide : ""
    slide ||--o{ slide_part : ""
    slide ||..o{ embedding : "slide"
    talk ||..o{ embedding : "abstract"
    user ||..o{ embedding : "profile"

    %% 개인 기록
    user ||--o| research_profile : ""
    user ||--o{ schedule_item : ""
    talk ||--o{ schedule_item : ""
    user ||--o{ note : ""
    talk ||--o{ note : ""
    slide |o--o{ note : ""

    %% 분석
    user ||--o{ analysis : ""
    talk ||--o{ analysis : ""
    analysis ||--o{ analysis_item : ""
    analysis_item ||--o{ analysis_evidence : ""
    slide ||--o{ analysis_evidence : ""
    user ||--o{ feedback : ""
    analysis_item |o--o{ feedback : ""
    talk |o--o{ feedback : "recommended"
    talk ||--o| prepared_analysis : ""
    user |o--o{ event_log : ""

    %% 실시간 AI
    user ||--o{ ai_job : ""
    talk |o--o{ ai_job : ""
    conference |o--o{ ai_job : ""
    ai_job }o..o| analysis : "result_id"
    ai_job }o..o| recommendation_run : "result_id"
    ai_job }o..o| worker_heartbeat : "worker"
    talk ||--o| talk_summary : ""
    user ||--o{ recommendation_run : ""
    conference ||--o{ recommendation_run : ""
```

## 읽는 법

| 영역 | 테이블 | 요점 |
|---|---|---|
| 학회 구조 | conference → room → session → talk, common_event | Room과 Session 분리. 공통 일정은 학회 단위 |
| 권한 | conference_member(role), session_host, talk_speaker, invited_account | 역할은 (학회, 사용자, 역할) 복합 PK라 한 사람이 여러 역할 가능 |
| 자료 | material → slide → slide_part | 공개 범위·AI 허용은 material에 독립 컬럼. 근거 등급은 slide_part.tier, source↔tier 조합을 CHECK로 강제 |
| 개인 기록 | research_profile(1:1), schedule_item, note | note는 slide_id 유무로 슬라이드 노트/발표 메모 구분 (부분 UNIQUE 인덱스 2개) |
| 분석 | analysis → analysis_item → analysis_evidence(slide) | fact의 근거는 evidence 행. 담기 = saved_to_note |
| 피드백·로그 | feedback, event_log | feedback은 분석 항목 또는 추천 발표 중 정확히 하나 (CHECK) |
| 실시간 AI | ai_job, talk_summary, recommendation_run, worker_heartbeat, prepared_analysis | API가 ai_job에 넣고 작업자가 꺼냄. 요약은 발표당 1개 공유 |
| 검색 | embedding | FK 없음. 대상 삭제 시 트리거 3개로 정리 |

삭제 규칙: 대부분 `ON DELETE CASCADE`. 예외로 `conference.created_by`, `material.uploaded_by`, `event_log.user_id`는 `SET NULL`.
