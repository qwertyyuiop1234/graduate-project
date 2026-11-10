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

# 커밋하는 것: 덱 목록, 매니페스트, 라벨 (덱 내용은 넣지 않는다).
EVAL_DIR = LAB_DIR / "eval"
DECKS_TSV = EVAL_DIR / "decks.tsv"
MANIFEST = EVAL_DIR / "manifest.jsonl"
LABELS_DIR = EVAL_DIR / "labels"
EXTRACTION_SAMPLE = LABELS_DIR / "extraction_sample.tsv"
