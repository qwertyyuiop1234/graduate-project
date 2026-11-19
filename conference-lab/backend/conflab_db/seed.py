"""Load the fictional conference from mockups/index-v2.html into a database.

All data here is fictional (AGENTS.md §11): names end in "(가상)", emails use
example.com, and the conference has is_fictional=1.

    python -m conflab_db.seed data.nosync/conflab.db [--force]
"""
import argparse
import hashlib
import sqlite3
import sys
from pathlib import Path

from . import auth, conference, material, open_db, personal

DATE = "2026-10-15"
PASSWORD = "seed-password"
TALK_MINUTES = 20

SPEAKERS = ["김하늘", "박서준", "이도윤", "최지우", "정민재", "강예린", "조현우", "윤서아", "임재원", "한지민"]

COMMON = [
    ("개회", "09:30", "10:00", "그랜드볼룸"),
    ("점심 식사", "12:00", "13:00", "2층 연회장"),
    ("초청강연", "13:00", "14:00", "그랜드볼룸"),
    ("시상식 · 폐회", "16:30", "17:00", "그랜드볼룸"),
]

ROOMS = [
    ("101", "효율적 추론", [
        ("a", "KV cache · 서빙", "10:00", [
            ("Prefix 공유 에이전트를 위한 KV cache 재사용 스케줄링", "공유 prefix 적중률과 TTFT"),
            ("PagedAttention 이후: 단편화 없는 KV 메모리 관리", "블록 할당 정책 비교"),
            ("Speculative Decoding의 수락률 분석", "초안 모델 크기와 수락률"),
            ("긴 문맥에서 KV cache 압축과 정확도 손실", "토큰 축출 기준 비교"),
            ("다중 LoRA 서빙의 배치 전략", "어댑터 교체 비용"),
        ]),
        ("p", "경량화 · 커널", "14:20", [
            ("4-bit 양자화 LLM의 한국어 성능 저하 분석", "양자화 방식별 비교"),
            ("Attention 커널 융합으로 디코딩 지연 줄이기", "GPU 메모리 대역폭 병목"),
            ("온디바이스 소형 LM의 추론 최적화", "모바일 NPU 적용"),
            ("MoE 라우팅 불균형과 GPU 활용률", "전문가 배치 전략"),
            ("LLM 추론 비용 벤치마크 공개", "서빙 엔진별 측정"),
        ]),
    ]),
    ("102", "LLM 에이전트", [
        ("a", "도구 사용 에이전트", "10:00", [
            ("에이전트 프롬프트 구조가 캐시 적중률에 미치는 영향", "시스템 프롬프트 배치 실험"),
            ("도구 호출 오류 유형 분석", "실패 사례 분류"),
            ("웹 에이전트의 장기 과제 평가", "다단계 과제 벤치마크"),
            ("Skill 라이브러리 기반 에이전트 일반화", "skill 재사용과 조합"),
            ("멀티 에이전트 토론의 비용 대비 효과", "호출 수와 정확도"),
        ]),
        ("p", "계획 · 메모리", "14:20", [
            ("에이전트 장기 메모리 검색 전략", "메모리 요약과 검색"),
            ("계획 수정 능력 평가셋", "실패 후 재계획"),
            ("코드 에이전트의 테스트 기반 자기 수정", "반복 수정 횟수 분석"),
            ("에이전트 실행 로그 요약", "긴 trajectory 압축"),
            ("안전한 도구 권한 설계", "권한 범위와 오남용"),
        ]),
    ]),
    ("103", "다국어 · 평가", [
        ("a", "다국어", "10:00", [
            ("한국어 LLM 평가셋 구축", "문화 맥락 문항"),
            ("다국어 지시 따르기 편향", "언어별 순응도 차이"),
            ("LLM-as-judge 신뢰도 분석", "사람 평가와 일치도"),
            ("저자원 언어 번역 데이터 증강", "역번역 품질"),
            ("토크나이저가 다국어 성능에 미치는 영향", "어휘 크기 비교"),
        ]),
        ("p", "사실성 · 평가", "14:20", [
            ("환각 탐지 벤치마크", "문장 단위 라벨"),
            ("인용 기반 답변 평가", "출처 일치 측정"),
            ("긴 문서 요약 평가 지표", "사람 평가와의 상관"),
            ("사실성 검증 파이프라인", "검색 기반 검증"),
            ("평가 데이터 오염 탐지", "사전학습 중복 검사"),
        ]),
    ]),
    ("104", "대화 · 음성", [
        ("a", "대화 시스템", "10:00", [
            ("대화 상태 추적의 LLM 전환", "슬롯 기반 vs 생성 기반"),
            ("공감 응답 생성", "감정 인식 결합"),
            ("음성 대화 지연 줄이기", "스트리밍 응답 생성"),
            ("페르소나 일관성 평가", "장기 대화 일관성"),
            ("상담 대화 데이터 구축", "개인정보 처리"),
        ]),
        ("p", "음성 언어", "14:20", [
            ("실시간 음성 번역 파이프라인", "지연과 품질 균형"),
            ("대화 요약의 사실 오류", "오류 유형 분석"),
            ("음성 LLM의 턴 전환 예측", "끼어들기 처리"),
            ("다화자 회의 요약", "화자 귀속 정확도"),
            ("대화 시스템 사용자 평가 설계", "설문과 과제 기반 평가"),
        ]),
    ]),
]

MAIN_KEY = "101-a1"
MAIN_SPEAKER = "홍길동"
MAIN_ABSTRACT = (
    "LLM 에이전트는 호출마다 긴 시스템 프롬프트와 도구 설명을 반복해서 보낸다. 본 발표는 요청 간 공유 prefix를 "
    "트리로 관리하고, 같은 prefix를 가진 요청을 묶어 스케줄링하는 방법을 제안한다. vLLM 기반 구현에서 캐시 "
    "적중률과 TTFT를 측정했다. (가상 초록)"
)
MAIN_SLIDES = [
    "Prefix 공유 에이전트를 위한 KV cache 재사용 스케줄링 · 홍길동 (가상) · ACL 2026 (가상)",
    "배경 · 에이전트는 매 호출마다 긴 시스템 프롬프트·도구 설명을 반복 전송 / 반복되는 prefix의 prefill 비용이 TTFT의 대부분을 차지",
    "문제 · 요청마다 prefix 순서가 달라 캐시 적중에 실패 / LRU 축출로 자주 쓰는 prefix가 메모리에서 밀려남",
    "제안: Prefix 트리 스케줄링 · 요청 prefix를 트리로 관리 / 공유 prefix가 같은 요청을 묶어 배치 / 재사용 가능성 기반 축출 정책",
    "실험 설정 · vLLM 기반 구현, 단일 A100 80GB / 에이전트 트레이스 3종 (가상) / 지표: TTFT, 처리량, 캐시 적중률",
    "결과 1 · 공유 prefix 길이별 TTFT · 0: 820, 1K: 610, 4K: 370, 8K: 270 · TTFT (ms) · 가상 데이터",
    "결과 2 · 적중률과 처리량 · 캐시 적중률 38% → 71% (가상) / 처리량 1.6배 향상 (가상) / 짧은 prefix에서는 효과가 작음",
    "한계와 향후 과제 · 멀티 GPU 환경은 실험하지 않음 / 프롬프트 구조를 바꿀 수 없는 환경에서는 효과가 제한적 / 메모리 사용량 분석은 향후 과제",
]

# 화면 예시: AI 처리 비허용·자료 없음·추출 실패. 실제 프로그램(real_demo --program)이 101·102호를 실제 발표로 바꿔도
# 남도록 가상으로 남는 104호에 둔다
AI_NOT_ALLOWED = {"104-a2"}
NO_MATERIAL = {"104-p3"}
FAILED_PAGES = {"104-a1": {5}}
DEFAULT_SCHEDULE = ["101-a1", "102-a1", "101-p2"]
# 목업의 기본 노트 (참가자, 메인 발표)
MAIN_SLIDE_NOTES = {6: "4K부터 TTFT가 크게 줄어듦 → skill 공통 지시문 길이가 4K 이상인지 확인해 볼 것"}
MAIN_MEMO = "질문: 멀티 GPU에서도 prefix 트리를 공유하는지? 발표 후 확인"

# 테스트 프로필: prototype-spec.md §3.1 (사용자 본인의 연구, 원문 유지)
PROFILE = {
    "topic": "kv cache reuse / inference optimization",
    "problem": "skillagent에서 kv cache reuse에 최적화된 skill schema",
    "keywords": ["kv cache", "ai system", "inference optimization", "gpu programming", "llm"],
}


def _at(minutes: int) -> str:
    return f"{DATE}T{minutes // 60:02d}:{minutes % 60:02d}"


def _minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def _default_slides(title: str, desc: str, speaker: str) -> list[str]:
    return [
        f"{title} · {speaker} (가상) · ACL 2026 (가상)",
        f"문제 정의 · {desc}: 기존 접근의 한계 (가상) / 연구 질문과 범위",
        "제안 방법 · 방법 개요 (가상) / 기존 방법과의 차이",
        "실험 설정 · 데이터셋과 기준 모델 (가상) / 평가 지표",
        "주요 결과 · 기준: 60, 변형 1: 68, 제안: 77 · 가상 데이터",
        "결론 · 요약과 한계 / 향후 과제",
    ]


def seed(conn: sqlite3.Connection) -> dict:
    org = auth.register(conn, "organizer@example.com", "주최자 (가상)", PASSWORD)["id"]
    host = auth.register(conn, "host@example.com", "호스트 (가상)", PASSWORD)["id"]
    attendee = auth.register(conn, "attendee@example.com", "참가자 (가상)", PASSWORD)["id"]

    conf = conference.create_conference(
        conn, org, slug="acl2026-fictional", name="ACL 2026 (가상)", start_date="2026-10-15", end_date="2026-10-16",
        venue="A컨벤션센터", address="서울특별시 가상구 학회로 123 (가상 주소)", is_fictional=True)["id"]
    for name, start, end, place in COMMON:
        conference.add_common_event(conn, org, conf, name=name, starts_at=_at(_minutes(start)),
                                    ends_at=_at(_minutes(end)), place=place)

    talks: dict[str, int] = {}
    speaker_index = 0
    for code, track, sessions in ROOMS:
        room = conference.add_room(conn, org, conf, code=code, name=f"{code}호", floor="1층", track=track)["id"]
        for key, session_name, start, items in sessions:
            start_min = _minutes(start)
            session = conference.add_session(conn, org, room, name=session_name, starts_at=_at(start_min),
                                              ends_at=_at(start_min + TALK_MINUTES * len(items)))["id"]
            if (code, key) == ("101", "a"):
                conference.assign_host(conn, org, session, host)
            for i, (title, desc) in enumerate(items):
                talk_key = f"{code}-{key}{i + 1}"
                speaker = SPEAKERS[speaker_index % len(SPEAKERS)]
                speaker_index += 1
                is_main = talk_key == MAIN_KEY
                if is_main:
                    speaker = MAIN_SPEAKER
                abstract = MAIN_ABSTRACT if is_main else f"{title}에 관한 발표. {desc}를 중심으로 방법과 실험 결과를 소개한다. (가상 초록)"
                talk = conference.add_talk(
                    conn, org, session, title=title, subtitle=desc, abstract=abstract,
                    speaker_name=f"{speaker} (가상)",
                    starts_at=_at(start_min + TALK_MINUTES * i), ends_at=_at(start_min + TALK_MINUTES * (i + 1)))["id"]
                talks[talk_key] = talk
                if talk_key in NO_MATERIAL:
                    continue
                slides = MAIN_SLIDES if is_main else _default_slides(title, desc, speaker)
                m = material.add_material(
                    conn, org, talk, file_path=f"fictional/{talk_key}.pdf",
                    sha256=hashlib.sha256(talk_key.encode()).hexdigest(), mime="application/pdf",
                    visibility="attendees_only",
                    ai_processing="not_allowed" if talk_key in AI_NOT_ALLOWED else "allowed")["id"]
                failed = FAILED_PAGES.get(talk_key, set())
                slide_ids = {}
                for page_no, text in enumerate(slides, start=1):
                    slide = material.add_slide(conn, m, page_no, extraction_failed=page_no in failed)["id"]
                    slide_ids[page_no] = slide
                    if page_no not in failed:
                        material.add_slide_part(conn, slide, "text_layer", text)
                material.set_material_status(conn, m, "ready")
                if is_main:
                    main_slides = slide_ids

    auth.add_member(conn, attendee, conf, attendee, "attendee")
    personal.upsert_profile(conn, attendee, **PROFILE)
    for key in DEFAULT_SCHEDULE:
        personal.save_schedule(conn, attendee, talks[key], "attend")
    for page_no, body in MAIN_SLIDE_NOTES.items():
        personal.upsert_note(conn, attendee, talks[MAIN_KEY], body, slide_id=main_slides[page_no])
    personal.upsert_note(conn, attendee, talks[MAIN_KEY], MAIN_MEMO)

    return {"conference_id": conf, "users": {"organizer": org, "host": host, "attendee": attendee}, "talks": talks}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m conflab_db.seed",
                                     description="Load the fictional mockup conference into a SQLite file.")
    parser.add_argument("db_path", type=Path)
    parser.add_argument("--force", action="store_true", help="delete the existing database file first")
    args = parser.parse_args(argv)

    if args.db_path.exists():
        if not args.force:
            print(f"{args.db_path} already exists. Use --force to recreate it.", file=sys.stderr)
            return 1
        for suffix in ("", "-wal", "-shm"):
            Path(f"{args.db_path}{suffix}").unlink(missing_ok=True)
    args.db_path.parent.mkdir(parents=True, exist_ok=True)

    conn = open_db(args.db_path)
    try:
        with conn:
            result = seed(conn)
    finally:
        conn.close()
    print(f"seeded {len(result['talks'])} talks into {args.db_path} (all fictional)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
