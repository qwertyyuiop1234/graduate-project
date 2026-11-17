export UV_PROJECT_ENVIRONMENT := .venv.nosync

.PHONY: setup run

setup:
	uv sync

run:
	uv run python image_search.py
