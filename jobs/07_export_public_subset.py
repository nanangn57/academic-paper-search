"""Export the clustered website set for the serverless public demo."""

from __future__ import annotations

import json
import os
import re
import sqlite3
from array import array
from collections import defaultdict
from pathlib import Path

import numpy as np
import pyarrow.dataset as ds
import pyarrow.parquet as pq

TOKEN = re.compile(r"[a-z0-9]+")


def processed_dir() -> Path:
    env = os.getenv("ARXIVLENS_PROCESSED")
    if env:
        return Path(env)
    docker = Path("/app/data/processed")
    if docker.exists():
        return docker
    return Path(__file__).resolve().parents[1] / "data" / "processed"


def public_dir() -> Path:
    env = os.getenv("ARXIVLENS_PUBLIC")
    if env:
        return Path(env)
    sibling = Path("/Users/MAC/arxivlens-data/public")
    if sibling.parent.exists():
        return sibling
    return Path(__file__).resolve().parents[1] / "data" / "public"


def tokens(text: str) -> list[str]:
    return TOKEN.findall((text or "").lower())


def load_subtopics(path: Path) -> dict[str, dict]:
    rows = pq.read_table(path).to_pylist()
    return {row["id"]: row for row in rows}


def write_papers(processed: Path, out: Path, subtopics: dict[str, dict]) -> list[str]:
    """Write clustered papers and return ids in sqlite row order."""
    dataset = ds.dataset(processed / "papers_clean.parquet")
    columns = [
        "id",
        "title",
        "abstract",
        "authors",
        "categories",
        "primary_category",
        "year",
        "comments",
        "doi",
        "submitter",
    ]
    wanted = set(subtopics)
    rows = []
    for batch in dataset.to_batches(columns=columns, batch_size=20_000):
        for row in batch.to_pylist():
            paper_id = row.get("id")
            if paper_id not in wanted:
                continue
            meta = subtopics[paper_id]
            rows.append(
                {
                    "id": paper_id,
                    "title": row.get("title") or "",
                    "abstract": row.get("abstract") or "",
                    "authors": row.get("authors") or "",
                    "categories": row.get("categories") or "",
                    "primary_category": row.get("primary_category") or meta.get("primary_category") or "",
                    "year": int(row.get("year") or meta.get("year") or 0),
                    "comments": row.get("comments") or "",
                    "doi": row.get("doi") or "",
                    "submitter": row.get("submitter") or "",
                    "subtopic_id": int(meta.get("subtopic_id")),
                    "subtopic_label": meta.get("subtopic_label") or "",
                }
            )
    rows.sort(key=lambda item: item["id"])
    db_path = out / "papers.sqlite"
    if db_path.exists():
        db_path.unlink()
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE papers (
            idx INTEGER PRIMARY KEY,
            id TEXT UNIQUE NOT NULL,
            title TEXT,
            abstract TEXT,
            authors TEXT,
            categories TEXT,
            primary_category TEXT,
            year INTEGER,
            comments TEXT,
            doi TEXT,
            submitter TEXT,
            subtopic_id INTEGER,
            subtopic_label TEXT
        )
        """
    )
    conn.executemany(
        """
        INSERT INTO papers (
            idx, id, title, abstract, authors, categories, primary_category,
            year, comments, doi, submitter, subtopic_id, subtopic_label
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                idx,
                row["id"],
                row["title"],
                row["abstract"],
                row["authors"],
                row["categories"],
                row["primary_category"],
                row["year"],
                row["comments"],
                row["doi"],
                row["submitter"],
                row["subtopic_id"],
                row["subtopic_label"],
            )
            for idx, row in enumerate(rows)
        ],
    )
    conn.execute("CREATE INDEX papers_category ON papers(primary_category)")
    conn.execute("CREATE INDEX papers_year ON papers(year)")
    conn.commit()
    conn.close()
    return [row["id"] for row in rows]


def write_embeddings(processed: Path, out: Path, ids: list[str]) -> None:
    index = {paper_id: idx for idx, paper_id in enumerate(ids)}
    matrix = np.zeros((len(ids), 384), dtype=np.float16)
    seen = np.zeros(len(ids), dtype=bool)
    parquet = pq.ParquetFile(processed / "embeddings.parquet")
    for batch in parquet.iter_batches(batch_size=8_192, columns=["id", "embedding"]):
        payload = batch.to_pylist()
        for row in payload:
            paper_id = row.get("id")
            idx = index.get(paper_id)
            if idx is None:
                continue
            vector = np.asarray(row.get("embedding") or [], dtype=np.float32)
            if vector.shape != (384,):
                continue
            norm = float(np.linalg.norm(vector))
            if norm > 0:
                vector = vector / norm
            matrix[idx] = vector.astype(np.float16)
            seen[idx] = True
    missing = int((~seen).sum())
    if missing:
        raise SystemExit(f"missing embeddings for {missing} clustered papers")
    np.save(out / "embeddings.f16.npy", matrix)


def write_bm25(out: Path) -> None:
    conn = sqlite3.connect(out / "papers.sqlite")
    n_docs = conn.execute("SELECT COUNT(*) FROM papers").fetchone()[0]
    postings: dict[str, tuple[array, array]] = {}
    doc_len = np.zeros(n_docs, dtype=np.int32)
    for idx, title, abstract, authors in conn.execute(
        "SELECT idx, title, abstract, authors FROM papers ORDER BY idx"
    ):
        counts: dict[str, int] = defaultdict(int)
        for token in tokens(title):
            counts[token] += 3
        for token in tokens(abstract):
            counts[token] += 1
        for token in tokens(authors):
            counts[token] += 1
        doc_len[idx] = max(sum(counts.values()), 1)
        for token, tf in counts.items():
            bucket = postings.get(token)
            if bucket is None:
                bucket = (array("I"), array("H"))
                postings[token] = bucket
            bucket[0].append(idx)
            bucket[1].append(min(tf, 65535))
    conn.close()

    vocab = sorted(postings)
    offsets = np.zeros(len(vocab) + 1, dtype=np.int64)
    total = sum(len(postings[token][0]) for token in vocab)
    docs = np.empty(total, dtype=np.int32)
    tfs = np.empty(total, dtype=np.uint16)
    df = np.zeros(len(vocab), dtype=np.int32)
    cursor = 0
    for i, token in enumerate(vocab):
        doc_ids, term_tfs = postings.pop(token)
        df[i] = len(doc_ids)
        offsets[i] = cursor
        next_cursor = cursor + len(doc_ids)
        docs[cursor:next_cursor] = np.frombuffer(doc_ids, dtype=np.uint32).astype(np.int32)
        tfs[cursor:next_cursor] = np.frombuffer(term_tfs, dtype=np.uint16)
        cursor = next_cursor
    offsets[len(vocab)] = cursor
    np.savez_compressed(
        out / "bm25.npz",
        offsets=offsets,
        docs=docs,
        tfs=tfs,
        df=df,
        doc_len=doc_len,
        avgdl=np.asarray([float(doc_len.mean())], dtype=np.float32),
    )
    (out / "bm25_vocab.json").write_text(json.dumps(vocab, ensure_ascii=False), encoding="utf-8")


def write_duplicates(processed: Path, out: Path, ids: set[str]) -> None:
    pairs = []
    pairs_path = processed / "dup_pairs.parquet"
    if pairs_path.exists():
        for row in pq.read_table(pairs_path).to_pylist():
            a, b = row.get("id_a"), row.get("id_b")
            if a in ids and b in ids:
                pairs.append({"id_a": a, "id_b": b, "jaccard": float(row.get("jaccard") or 0)})
    groups = []
    groups_path = processed / "dup_groups.parquet"
    if groups_path.exists():
        for row in ds.dataset(groups_path).to_table(columns=["id", "dup_group_id"]).to_pylist():
            if row.get("id") in ids:
                groups.append({"id": row["id"], "dup_group_id": row.get("dup_group_id")})
    (out / "duplicates.json").write_text(
        json.dumps({"pairs": pairs, "groups": groups}, ensure_ascii=False),
        encoding="utf-8",
    )


def write_subtopics(processed: Path, out: Path) -> None:
    meta = json.loads((processed / "subtopic_meta.json").read_text(encoding="utf-8"))
    umap_rows = []
    umap_path = processed / "umap_sample.parquet"
    if umap_path.exists():
        umap_rows = ds.dataset(umap_path).to_table().to_pylist()
    payload = {"meta": meta, "umap": umap_rows}
    (out / "subtopics.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def export_onnx(out: Path) -> None:
    import torch
    from transformers import AutoModel, AutoTokenizer

    model_name = "sentence-transformers/all-MiniLM-L6-v2"
    tokenizer = AutoTokenizer.from_pretrained(model_name)
    model = AutoModel.from_pretrained(model_name)
    model.eval()

    class Encoder(torch.nn.Module):
        def __init__(self, inner):
            super().__init__()
            self.inner = inner

        def forward(self, input_ids, attention_mask):
            hidden = self.inner(input_ids=input_ids, attention_mask=attention_mask).last_hidden_state
            mask = attention_mask.unsqueeze(-1).expand(hidden.size()).float()
            summed = (hidden * mask).sum(1)
            counts = mask.sum(1).clamp(min=1e-9)
            pooled = summed / counts
            return torch.nn.functional.normalize(pooled, p=2, dim=1)

    encoder = Encoder(model)
    dummy = tokenizer(["machine unlearning"], return_tensors="pt", padding=True, truncation=True, max_length=256)
    model_dir = out / "minilm"
    model_dir.mkdir(parents=True, exist_ok=True)
    tokenizer.save_pretrained(model_dir)
    torch.onnx.export(
        encoder,
        (dummy["input_ids"], dummy["attention_mask"]),
        str(model_dir / "model.onnx"),
        input_names=["input_ids", "attention_mask"],
        output_names=["embedding"],
        dynamic_axes={
            "input_ids": {0: "batch", 1: "seq"},
            "attention_mask": {0: "batch", 1: "seq"},
            "embedding": {0: "batch"},
        },
        opset_version=17,
    )


def main() -> None:
    processed = processed_dir()
    out = public_dir()
    if out.is_symlink() and not out.exists():
        raise SystemExit(f"public export path is a broken symlink: {out}")
    out.mkdir(parents=True, exist_ok=True)
    print(f"processed={processed}")
    print(f"public={out}")
    subtopics = load_subtopics(processed / "subtopics.parquet")
    papers_db = out / "papers.sqlite"
    embeddings_path = out / "embeddings.f16.npy"
    if papers_db.exists() and embeddings_path.exists():
        conn = sqlite3.connect(papers_db)
        ids = [row[0] for row in conn.execute("SELECT id FROM papers ORDER BY idx")]
        conn.close()
        print(f"papers={len(ids)} reused")
        print("embeddings reused")
    else:
        ids = write_papers(processed, out, subtopics)
        print(f"papers={len(ids)}")
        write_embeddings(processed, out, ids)
        print("embeddings written")
    if not (out / "bm25.npz").exists():
        write_bm25(out)
    print("bm25 written")
    if not (out / "duplicates.json").exists():
        write_duplicates(processed, out, set(ids))
    if not (out / "subtopics.json").exists():
        write_subtopics(processed, out)
    if not (out / "minilm" / "model.onnx").exists():
        export_onnx(out)
    manifest = {
        "papers": len(ids),
        "scope": "clustered",
        "year_min": 1991,
        "year_max": 2026,
        "files": sorted(path.name for path in out.iterdir()),
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
