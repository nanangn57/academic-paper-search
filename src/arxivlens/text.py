"""Text helpers for cleaning, shingling, and year extraction."""

from __future__ import annotations

import re
import zlib

LATEX_MATH = re.compile(r"\$\$[^$]*\$\$|\$[^$]*\$")
LATEX_CITE = re.compile(r"\\cite[a-zA-Z]*\{[^}]*\}")
LATEX_CMD = re.compile(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?(?:\{[^}]*\})?")
NON_WORD = re.compile(r"[^a-z0-9\s]+")
WHITESPACE = re.compile(r"\s+")
YEAR_RE = re.compile(r"\b(\d{4})\b")


def collapse_ws(text: str) -> str:
    return WHITESPACE.sub(" ", (text or "").replace("\n", " ")).strip()


def strip_latex(text: str) -> str:
    value = text or ""
    value = LATEX_MATH.sub(" ", value)
    value = LATEX_CITE.sub(" ", value)
    value = LATEX_CMD.sub(" ", value)
    return collapse_ws(value)


def clean_for_embedding(title: str, abstract: str) -> str:
    return collapse_ws(f"{strip_latex(title)} {strip_latex(abstract)}")


def clean_for_shingles(abstract: str) -> str:
    value = strip_latex(abstract).lower()
    value = NON_WORD.sub(" ", value)
    return collapse_ws(value)


def word_shingles(text: str, k: int = 3) -> list[str]:
    tokens = [tok for tok in (text or "").split(" ") if tok]
    if len(tokens) < k:
        return [" ".join(tokens)] if tokens else []
    return [" ".join(tokens[i : i + k]) for i in range(len(tokens) - k + 1)]


def hash_shingle(shingle: str) -> int:
    return zlib.crc32(shingle.encode("utf-8")) & 0xFFFFFFFF


def hashed_shingles(abstract: str, k: int = 3) -> list[int]:
    cleaned = clean_for_shingles(abstract)
    return sorted({hash_shingle(s) for s in word_shingles(cleaned, k=k)})


def year_from_created(created: str | None) -> int | None:
    if not created:
        return None
    match = YEAR_RE.search(created)
    return int(match.group(1)) if match else None


def primary_category(categories: str | None) -> str | None:
    parts = (categories or "").split()
    return parts[0] if parts else None
