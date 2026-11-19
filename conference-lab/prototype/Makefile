# 가상환경은 iCloud 동기화에서 빼기 위해 .venv.nosync에 둔다 (AGENTS.md §7).
export UV_PROJECT_ENVIRONMENT := .venv.nosync

PY := python3 ../run.py prototype

.PHONY: setup test collect collect-dry extract sample review search pool queries analyze verify facts prefs report vlm demo summarize recommend experiment

setup:
	uv sync

test:
	uv run pytest -q

collect-dry:
	$(PY) collect --dry-run

collect:
	$(PY) collect

extract:
	$(PY) extract

sample:
	$(PY) sample

review:
	$(PY) review

search:
	$(PY) search

pool:
	$(PY) pool

# ---- AI 단계 (GEMINI_API_KEY 필요, 환경 변수로만) ----
queries:
	$(PY) llm-queries

analyze:
	$(PY) analyze

verify:
	$(PY) verify

facts:
	$(PY) fact-pool

prefs:
	$(PY) prefs

report:
	$(PY) report
	$(PY) worked-example

vlm:
	$(PY) vlm

summarize:
	$(PY) summarize

recommend:
	$(PY) recommend

demo:
	$(PY) export-demo

# 실험 전체: 질의 정리 → 검색(llm 질의 포함) → 풀 → 생성 → 검증 → 라벨 묶음·비교 카드·리포트 → 요약·추천 → 데모 묶음
experiment: queries search pool analyze verify facts prefs report summarize recommend demo
