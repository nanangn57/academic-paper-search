"""Display labels for the eight clustered arXiv categories."""

from __future__ import annotations

CATEGORY_NAMES = {
    "cs.CV": "Computer Vision and Pattern Recognition",
    "cs.LG": "Machine Learning",
    "cs.CL": "Computation and Language",
    "cs.AI": "Artificial Intelligence",
    "cs.CR": "Cryptography and Security",
    "stat.ME": "Statistics Methodology",
    "stat.ML": "Statistics Machine Learning",
    "cs.DS": "Data Structures and Algorithms",
}

FILTER_CATEGORIES = ["", *CATEGORY_NAMES]
SUBTOPIC_CATEGORIES = list(CATEGORY_NAMES)


def category_label(code: str | None, *, empty: str = "All clustered categories") -> str:
    if not code:
        return empty
    name = CATEGORY_NAMES.get(code)
    return f"{name} ({code})" if name else code
