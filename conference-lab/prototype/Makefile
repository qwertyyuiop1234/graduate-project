# 가상환경은 iCloud 동기화에서 빼기 위해 .venv.nosync에 둔다 (AGENTS.md §7).
export UV_PROJECT_ENVIRONMENT := .venv.nosync

PY := uv run python -m conflab

.PHONY: setup test collect collect-dry extract sample review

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
