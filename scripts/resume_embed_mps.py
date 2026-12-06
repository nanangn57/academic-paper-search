"""Resume MiniLM embeddings on the Mac GPU after the CPU checkpoint."""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.dataset as ds
import pyarrow.parquet as pq
from sentence_transformers import SentenceTransformer

from src.arxivlens.config import EMBEDDING_DIM, EMBEDDING_MODEL, PAPERS_CLEAN
from src.arxivlens.text import clean_for_embedding


def write_shard(path: Path, ids: list[str], vectors: np.ndarray) -> None:
    table = pa.table(
        {
            "id": pa.array(ids, type=pa.string()),
            "embedding": pa.array(vectors.astype(np.float32).tolist(), type=pa.list_(pa.float32())),
        }
    )
    pq.write_table(table, path, compression="zstd")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--checkpoint", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--batch-size", type=int, default=64)
    parser.add_argument("--shard-size", type=int, default=50000)
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    checkpoint = pq.read_table(args.checkpoint, columns=["id"])
    done_ids = checkpoint.column("id").to_pylist()
    skip = len(done_ids)
    print(f"checkpoint_rows {skip} last_id {done_ids[-1]}", flush=True)

    model = SentenceTransformer(EMBEDDING_MODEL, device="mps")
    papers = ds.dataset(PAPERS_CLEAN, format="parquet")
    started = time.time()
    seen = 0
    written = 0
    shard_ids: list[str] = []
    shard_vecs: list[np.ndarray] = []
    batch_ids: list[str] = []
    batch_texts: list[str] = []
    shard_index = 0

    def flush_batch() -> None:
        nonlocal batch_ids, batch_texts, shard_ids, shard_vecs, written
        if not batch_ids:
            return
        vectors = model.encode(
            batch_texts,
            batch_size=args.batch_size,
            show_progress_bar=False,
            convert_to_numpy=True,
            normalize_embeddings=True,
        )
        shard_ids.extend(batch_ids)
        shard_vecs.append(np.asarray(vectors, dtype=np.float32))
        written += len(batch_ids)
        batch_ids, batch_texts = [], []

    def flush_shard(force: bool = False) -> None:
        nonlocal shard_ids, shard_vecs, shard_index
        if not shard_ids:
            return
        if not force and len(shard_ids) < args.shard_size:
            return
        shard_index += 1
        path = out_dir / f"embeddings.gpu.shard{shard_index:04d}.parquet"
        write_shard(path, shard_ids, np.vstack(shard_vecs))
        print(f"wrote {path.name} rows {len(shard_ids)}", flush=True)
        shard_ids, shard_vecs = [], []

    for batch in papers.to_batches(batch_size=args.batch_size, columns=["id", "title", "abstract"]):
        ids = batch.column("id").to_pylist()
        titles = batch.column("title").to_pylist()
        abstracts = batch.column("abstract").to_pylist()
        for paper_id, title, abstract in zip(ids, titles, abstracts):
            if seen < skip:
                if paper_id != done_ids[seen]:
                    raise SystemExit(f"checkpoint id mismatch at {seen}: {paper_id} != {done_ids[seen]}")
                seen += 1
                continue
            if args.limit and written + len(batch_ids) >= args.limit:
                break
            batch_ids.append(paper_id)
            batch_texts.append(clean_for_embedding(title or "", abstract or ""))
            seen += 1
            if len(batch_ids) >= args.batch_size:
                flush_batch()
                if written % 5000 == 0:
                    elapsed = time.time() - started
                    rate = written / elapsed if elapsed else 0
                    print(f"embedded_new {written} rate {rate:.2f}/s elapsed {elapsed:.1f}s", flush=True)
                flush_shard()
        if args.limit and written + len(batch_ids) >= args.limit:
            break

    flush_batch()
    flush_shard(force=True)
    runtime = round(time.time() - started, 2)
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "device": "mps",
        "checkpoint_rows": skip,
        "new_papers": written,
        "dim": EMBEDDING_DIM,
        "batch_size": args.batch_size,
        "runtime_seconds": runtime,
        "papers_per_second": round(written / runtime, 3) if runtime else None,
        "out_dir": str(out_dir),
    }
    (out_dir / "embed_gpu_resume_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2), flush=True)


if __name__ == "__main__":
    main()
