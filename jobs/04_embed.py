"""Step 6: MiniLM embeddings on the processing VM."""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone

import numpy as np
import pyarrow as pa
import pyarrow.dataset as ds
import pyarrow.parquet as pq

from src.arxivlens.config import EMBEDDING_DIM
from src.arxivlens.embeddings import encode_papers
from src.arxivlens.config import EMBEDDINGS, PAPERS_CLEAN, VALIDATION_DIR


def write_batch(writer: pq.ParquetWriter | None, ids: list[str], vectors: np.ndarray, path) -> pq.ParquetWriter:
    table = pa.table(
        {
            "id": pa.array(ids, type=pa.string()),
            "embedding": pa.array(vectors.astype(np.float32).tolist(), type=pa.list_(pa.float32())),
        }
    )
    if writer is None:
        writer = pq.ParquetWriter(path, table.schema, compression="zstd")
    writer.write_table(table)
    return writer


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=0, help="0 means all cleaned papers")
    parser.add_argument("--batch-size", type=int, default=64)
    parser.add_argument("--sample-out", default="")
    args = parser.parse_args()

    VALIDATION_DIR.mkdir(parents=True, exist_ok=True)
    EMBEDDINGS.parent.mkdir(parents=True, exist_ok=True)
    limit = args.limit if args.limit > 0 else None
    out_path = EMBEDDINGS if not args.sample_out else type(EMBEDDINGS)(args.sample_out)

    started = time.time()
    parquet = ds.dataset(PAPERS_CLEAN, format="parquet")
    writer = None
    n = 0
    dim = 0
    batch_ids: list[str] = []
    batch_titles: list[str] = []
    batch_abstracts: list[str] = []

    def flush() -> None:
        nonlocal writer, dim, batch_ids, batch_titles, batch_abstracts
        if not batch_ids:
            return
        vectors = encode_papers(batch_titles, batch_abstracts, batch_size=args.batch_size)
        dim = int(vectors.shape[1]) if vectors.size else dim
        writer = write_batch(writer, batch_ids, vectors, out_path)
        batch_ids, batch_titles, batch_abstracts = [], [], []

    stop = False
    for batch in parquet.to_batches(batch_size=args.batch_size, columns=["id", "title", "abstract"]):
        ids = batch.column("id").to_pylist()
        titles = batch.column("title").to_pylist()
        abstracts = batch.column("abstract").to_pylist()
        for paper_id, title, abstract in zip(ids, titles, abstracts):
            if limit is not None and n >= limit:
                stop = True
                break
            batch_ids.append(paper_id)
            batch_titles.append(title or "")
            batch_abstracts.append(abstract or "")
            n += 1
            if len(batch_ids) >= args.batch_size:
                flush()
                if n % 5000 == 0:
                    print(f"embedded {n}", flush=True)
        if stop:
            break
    flush()
    if writer is not None:
        writer.close()

    runtime = round(time.time() - started, 2)
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "papers": n,
        "dim": dim,
        "expected_dim": EMBEDDING_DIM,
        "batch_size": args.batch_size,
        "runtime_seconds": runtime,
        "papers_per_second": round(n / runtime, 3) if runtime else None,
        "output": str(out_path),
        "limit": limit,
    }
    name = "embed_sample_report.json" if limit else "embed_report.json"
    (VALIDATION_DIR / name).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
