"""Plant edited abstracts for LSH validation."""

from __future__ import annotations

import json
import random
from datetime import datetime, timezone

import pyarrow.dataset as ds

from src.arxivlens.lsh import BANDS, ROWS, band_bucket
from src.arxivlens.minhash import jaccard, minhash_signature
from src.arxivlens.config import PAPERS_CLEAN, VALIDATION_DIR
from src.arxivlens.text import hashed_shingles


def edit_abstract(text: str, rng: random.Random) -> str:
    tokens = (text or "").split()
    if len(tokens) < 12:
        return (text or "") + " edited copy"
    idx = rng.randrange(0, len(tokens) - 1)
    tokens[idx] = tokens[idx] + "x"
    if len(tokens) > 20:
        del tokens[rng.randrange(len(tokens))]
    tokens.append("appendix")
    return " ".join(tokens)


def candidate_hit(sig_a: list[int], sig_b: list[int]) -> bool:
    for band_id in range(BANDS):
        if band_bucket(sig_a, band_id, rows=ROWS) == band_bucket(sig_b, band_id, rows=ROWS):
            return True
    return False


def main() -> None:
    VALIDATION_DIR.mkdir(parents=True, exist_ok=True)
    table = ds.dataset(PAPERS_CLEAN, format="parquet").head(4000, columns=["id", "abstract"])
    rows = table.to_pylist()
    rng = random.Random(42)
    sample = rng.sample(rows, 100)
    found = 0
    verified = 0
    examples = []
    for row in sample:
        original = row["abstract"] or ""
        edited = edit_abstract(original, rng)
        sh_a = hashed_shingles(original)
        sh_b = hashed_shingles(edited)
        sig_a = minhash_signature(sh_a)
        sig_b = minhash_signature(sh_b)
        jac = jaccard(sh_a, sh_b)
        hit = candidate_hit(sig_a, sig_b)
        found += int(hit)
        verified += int(hit and jac >= 0.8)
        if len(examples) < 8:
            examples.append({"id": row["id"], "jaccard": jac, "lsh_candidate": hit, "verified": jac >= 0.8})
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "planted": 100,
        "lsh_candidates": found,
        "verified_jaccard_ge_0_8": verified,
        "candidate_recall": found / 100,
        "verified_recall": verified / 100,
        "examples": examples,
    }
    (VALIDATION_DIR / "planted_duplicates.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
