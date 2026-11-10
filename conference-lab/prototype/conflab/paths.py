"""저장소 안 기본 경로. 함수들은 경로를 인자로 받고, CLI만 이 기본값을 쓴다."""

from __future__ import annotations

import os
from pathlib import Path

PROTO_DIR = Path(__file__).resolve().parent.parent  # conference-lab/prototype
LAB_DIR = PROTO_DIR.parent  # conference-lab

# 덱 원본과 추출 결과는 iCloud·git 모두에서 뺀다 (*.nosync, AGENTS.md §7·§11).
DATA_DIR = Path(os.environ.get("CONFLAB_DATA", PROTO_DIR / "data.nosync"))
RAW_DIR = DATA_DIR / "raw"
ABSTRACT_DIR = DATA_DIR / "abstracts"
EXTRACTED_DIR = DATA_DIR / "extracted"
REPORT_DIR = DATA_DIR / "reports"
INDEX_DIR = DATA_DIR / "index"  # 임베딩 캐시 (슬라이드 텍스트에서 만든 값이라 커밋하지 않는다)
# LLM 관련 (덱 인용·프로필에서 나온 텍스트라 모두 로컬에만)
QUERIES_DIR = DATA_DIR / "queries"  # LLM이 정리한 영어 질의 (프로필별)
LLM_CACHE = DATA_DIR / "llm_cache"  # 요청 해시 → 응답
LLM_LOG = DATA_DIR / "llm_log.jsonl"  # 호출 기록 (메타데이터만)
ANALYSES_DIR = DATA_DIR / "analyses"  # 생성 결과 <profile>/<deck>/<condition>/s<k>.json
VERIFIED_DIR = DATA_DIR / "verified"  # 검증을 붙인 결과 (같은 구조)
VLM_FILE = "vlm.jsonl"  # extracted/<deck>/vlm.jsonl: 그림 설명 (T3)

# 커밋하는 것: 덱 목록, 매니페스트, 라벨, 검색 실행 결과 (ID·점수만, 덱 내용은 넣지 않는다).
EVAL_DIR = LAB_DIR / "eval"
DECKS_TSV = EVAL_DIR / "decks.tsv"
MANIFEST = EVAL_DIR / "manifest.jsonl"
LABELS_DIR = EVAL_DIR / "labels"
EXTRACTION_SAMPLE = LABELS_DIR / "extraction_sample.tsv"
RELEVANCE_POOL = LABELS_DIR / "relevance_pool.tsv"
RUNS_DIR = EVAL_DIR / "runs"
RETRIEVAL_RUNS = RUNS_DIR / "retrieval_runs.tsv"
# 커밋 동의(consent.commit_labels)가 없는 프로필의 순위·풀·라벨은 로컬에만 둔다.
LOCAL_RUNS = DATA_DIR / "runs" / "retrieval_runs.local.tsv"
# 선택 실험: 이미지 기반 검색 (prototype/image_search, system=image_colsmol). 있으면 풀·지표에 함께 넣는다
IMAGE_RUNS = RUNS_DIR / "retrieval_runs_image.tsv"
LOCAL_IMAGE_RUNS = DATA_DIR / "runs" / "retrieval_runs_image.local.tsv"


def default_run_files() -> list[Path]:
    return [RETRIEVAL_RUNS, LOCAL_RUNS, IMAGE_RUNS, LOCAL_IMAGE_RUNS]
LOCAL_POOL = DATA_DIR / "labels" / "relevance_pool.local.tsv"

# 연구 프로필: 테스트 프로필(팀원 본인, prototype-spec §3.1에 이미 공개)만 커밋한다.
# 다른 사람 프로필은 eval/profiles/ (git 제외, docs/profile-consent.md).
TEST_PROFILE = EVAL_DIR / "test_profile.json"
PROFILE_DIR = EVAL_DIR / "profiles"


def default_profile_paths() -> list[Path]:
    found = [TEST_PROFILE] if TEST_PROFILE.exists() else []
    if PROFILE_DIR.is_dir():
        found += sorted(PROFILE_DIR.glob("*.json"))
    return found
