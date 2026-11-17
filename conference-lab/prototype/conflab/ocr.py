"""Tesseract OCR (근거 등급 T2). 글자가 적은 슬라이드에만 쓴다 (prototype-spec §2)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from .textutil import word_count

LOW_CONF = 50.0  # 이 값보다 낮은 단어 수를 따로 센다. 텍스트에서는 지우지 않는다.


class OcrUnavailable(RuntimeError):
    pass


def tesseract_version() -> str | None:
    exe = shutil.which("tesseract")
    if not exe:
        return None
    out = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=30)
    first = (out.stdout or out.stderr).splitlines()
    return first[0].strip() if first else "tesseract"


def tesseract_langs() -> set[str]:
    exe = shutil.which("tesseract")
    if not exe:
        return set()
    out = subprocess.run([exe, "--list-langs"], capture_output=True, text=True, timeout=30)
    lines = (out.stdout or out.stderr).splitlines()
    return {line.strip() for line in lines[1:] if line.strip()}


def parse_tsv(tsv: str) -> dict:
    """`tesseract ... tsv` 출력을 줄 단위 텍스트와 신뢰도로 바꾼다."""
    rows = tsv.splitlines()
    if not rows:
        return {"text": "", "words": 0, "mean_conf": None, "low_conf_words": 0}
    header = rows[0].split("\t")
    col = {name: i for i, name in enumerate(header)}
    lines: dict[tuple[str, str, str, str], list[str]] = {}
    confs: list[float] = []
    for row in rows[1:]:
        cells = row.split("\t")
        if len(cells) < len(header) or cells[col["level"]] != "5":
            continue
        text = cells[col["text"]].strip()
        conf = float(cells[col["conf"]])
        if not text or conf < 0:
            continue
        key = (cells[col["page_num"]], cells[col["block_num"]], cells[col["par_num"]], cells[col["line_num"]])
        lines.setdefault(key, []).append(text)
        confs.append(conf)
    text = "\n".join(" ".join(words) for words in lines.values())
    return {
        "text": text,
        "words": word_count(text),
        "mean_conf": round(sum(confs) / len(confs), 1) if confs else None,
        "low_conf_words": sum(1 for c in confs if c < LOW_CONF),
    }


def ocr_png(png: Path, lang: str = "eng", psm: int = 3, timeout: float = 180.0) -> dict:
    exe = shutil.which("tesseract")
    if not exe:
        raise OcrUnavailable("tesseract not found (brew install tesseract), or run with --ocr none")
    out = subprocess.run(
        [exe, str(png), "stdout", "-l", lang, "--psm", str(psm), "tsv"],
        capture_output=True, text=True, timeout=timeout,
    )
    if out.returncode != 0:
        raise RuntimeError(f"tesseract failed ({out.returncode}): {out.stderr.strip()[:300]}")
    result = parse_tsv(out.stdout)
    result.update(lang=lang, psm=psm)
    return result
