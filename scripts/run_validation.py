"""Run proposal section 5.7 validation checks."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pyarrow.parquet as pq

from src.arxivlens.config import API_URL
from src.arxivlens.config import DUP_PAIRS, EMBEDDINGS, VALIDATION_DIR

QUERIES = [
    "machine unlearning",
    "graph neural networks",
    "transformer attention",
    "differential privacy",
    "black hole thermodynamics",
    "single cell RNA sequencing",
    "reinforcement learning robotics",
    "quantum error correction",
    "climate model downscaling",
    "protein structure prediction",
    "Byzantine fault tolerance",
    "causal inference observational studies",
    "speech recognition wav2vec",
    "adversarial examples",
    "topological data analysis",
    "federated learning",
    "dark matter detection",
    "compiler optimization",
    "recommender systems",
    "epidemic modeling",
]


def load_json(path: Path):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return None


def main() -> None:
    VALIDATION_DIR.mkdir(parents=True, exist_ok=True)
    pairs_ok = None
    pair_count = 0
    min_jaccard = None
    if DUP_PAIRS.exists():
        table = pq.read_table(DUP_PAIRS, columns=["jaccard"])
        values = table.column("jaccard").to_pylist()
        pair_count = len(values)
        min_jaccard = min(values) if values else None
        pairs_ok = all(v >= 0.8 for v in values)

    dim_ok = None
    embed_rows = None
    if EMBEDDINGS.exists():
        table = pq.read_table(EMBEDDINGS, columns=["embedding"])
        embed_rows = table.num_rows
        first = table.column("embedding")[0].as_py()
        dim_ok = len(first) == 384

    search_rows = []
    for query in QUERIES:
        started = time.time()
        try:
            response = httpx.get(f"{API_URL}/search", params={"q": query, "size": 5}, timeout=60.0)
            latency = round((time.time() - started) * 1000, 1)
            payload = response.json() if response.status_code == 200 else {}
            search_rows.append(
                {
                    "query": query,
                    "status": response.status_code,
                    "latency_ms": latency,
                    "top_ids": [item.get("id") for item in payload.get("results", [])[:3]],
                    "top_titles": [item.get("title") for item in payload.get("results", [])[:3]],
                }
            )
        except Exception as exc:  # noqa: BLE001
            search_rows.append({"query": query, "error": str(exc)})

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "clean": load_json(VALIDATION_DIR / "clean_report.json"),
        "minhash": load_json(VALIDATION_DIR / "minhash_report.json"),
        "lsh": load_json(VALIDATION_DIR / "lsh_report.json"),
        "embeddings": load_json(VALIDATION_DIR / "embed_report.json"),
        "subtopics": load_json(VALIDATION_DIR / "subtopics_report.json"),
        "index": load_json(VALIDATION_DIR / "index_report.json"),
        "planted_duplicates": load_json(VALIDATION_DIR / "planted_duplicates.json"),
        "checks": {
            "all_dup_pairs_jaccard_ge_0_8": pairs_ok,
            "dup_pair_count": pair_count,
            "min_jaccard": min_jaccard,
            "embedding_rows": embed_rows,
            "embedding_dim_384": dim_ok,
            "search_queries": len(search_rows),
            "search_ok": sum(1 for row in search_rows if row.get("status") == 200),
        },
        "search_examples": search_rows,
    }
    out = VALIDATION_DIR / "validation_report.json"
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report["checks"], indent=2))


if __name__ == "__main__":
    main()
