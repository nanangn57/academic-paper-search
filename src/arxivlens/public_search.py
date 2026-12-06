"""In-memory clustered search for the serverless public demo."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np

from src.arxivlens.rrf import fuse_rankings
from src.arxivlens.text import clean_for_embedding

TOKEN = re.compile(r"[a-z0-9]+")
SOURCE_FIELDS = (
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
    "subtopic_id",
    "subtopic_label",
)


def public_dir() -> Path:
    env = os.getenv("ARXIVLENS_PUBLIC")
    if env:
        return Path(env)
    task = Path("/var/task/data")
    if task.exists():
        return task
    sibling = Path("/Users/MAC/arxivlens-data/public")
    if sibling.exists():
        return sibling
    return Path(__file__).resolve().parents[2] / "data" / "public"


def tokenize(text: str) -> list[str]:
    return TOKEN.findall((text or "").lower())


class PublicIndex:
    def __init__(self, root: Path | None = None) -> None:
        self.root = Path(root or public_dir())
        self.conn = sqlite3.connect(self.root / "papers.sqlite", check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.ids = [row["id"] for row in self.conn.execute("SELECT id FROM papers ORDER BY idx")]
        self.id_to_idx = {paper_id: idx for idx, paper_id in enumerate(self.ids)}
        self.embeddings = np.asarray(np.load(self.root / "embeddings.f16.npy"), dtype=np.float32)
        bm25 = np.load(self.root / "bm25.npz")
        self.offsets = bm25["offsets"]
        self.docs = bm25["docs"]
        self.tfs = bm25["tfs"]
        self.df = bm25["df"]
        self.doc_len = bm25["doc_len"]
        self.avgdl = float(bm25["avgdl"][0])
        self.vocab = json.loads((self.root / "bm25_vocab.json").read_text(encoding="utf-8"))
        self.term_index = {term: idx for idx, term in enumerate(self.vocab)}
        dup = json.loads((self.root / "duplicates.json").read_text(encoding="utf-8"))
        self.dup_pairs: dict[str, list[dict[str, Any]]] = {}
        for row in dup.get("pairs") or []:
            self.dup_pairs.setdefault(row["id_a"], []).append({"id": row["id_b"], "jaccard": row["jaccard"]})
            self.dup_pairs.setdefault(row["id_b"], []).append({"id": row["id_a"], "jaccard": row["jaccard"]})
        self.dup_groups = {row["id"]: row.get("dup_group_id") for row in dup.get("groups") or []}
        sub = json.loads((self.root / "subtopics.json").read_text(encoding="utf-8"))
        self.subtopic_meta = sub.get("meta") or {}
        self.umap = sub.get("umap") or []
        self.categories = np.array(
            [row["primary_category"] for row in self.conn.execute("SELECT primary_category FROM papers ORDER BY idx")]
        )
        self.years = np.array(
            [row["year"] for row in self.conn.execute("SELECT year FROM papers ORDER BY idx")],
            dtype=np.int32,
        )
        self.subtopic_labels = [
            row["subtopic_label"] for row in self.conn.execute("SELECT subtopic_label FROM papers ORDER BY idx")
        ]
        self.subtopic_ids = np.array(
            [row["subtopic_id"] for row in self.conn.execute("SELECT subtopic_id FROM papers ORDER BY idx")],
            dtype=np.int32,
        )
        self._encoder = None

    def encoder(self):
        if self._encoder is None:
            self._encoder = MiniLMEncoder(self.root / "minilm")
        return self._encoder

    def paper_row(self, paper_id: str) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT * FROM papers WHERE id = ?", (paper_id,)).fetchone()
        if row is None:
            return None
        return {field: row[field] for field in SOURCE_FIELDS}

    def stats(self) -> dict[str, Any]:
        categories = []
        for name, payload in (self.subtopic_meta.get("categories") or {}).items():
            categories.append(
                {
                    "category": name,
                    "papers": int(payload.get("papers") or 0),
                    "k": payload.get("k"),
                    "silhouette": payload.get("best_silhouette"),
                }
            )
        return {
            "scope": "clustered",
            "papers": len(self.ids),
            "categories": categories,
            "year_min": 1991,
            "year_max": 2026,
        }

    def _mask(
        self,
        category: str | None,
        subtopic: str | None,
        year: int | None,
        year_from: int | None,
        year_to: int | None,
    ) -> np.ndarray:
        mask = np.ones(len(self.ids), dtype=bool)
        if category:
            mask &= self.categories == category
        if subtopic:
            mask &= np.array([label == subtopic for label in self.subtopic_labels], dtype=bool)
        if year is not None:
            mask &= self.years == int(year)
        if year_from is not None:
            mask &= self.years >= int(year_from)
        if year_to is not None:
            mask &= self.years <= int(year_to)
        return mask

    def bm25_ranking(self, query: str, size: int, mask: np.ndarray) -> list[str]:
        scores = np.zeros(len(self.ids), dtype=np.float32)
        n_docs = len(self.ids)
        k1 = 1.2
        b = 0.75
        for term in tokenize(query):
            term_id = self.term_index.get(term)
            if term_id is None:
                continue
            start = int(self.offsets[term_id])
            end = int(self.offsets[term_id + 1])
            docs = self.docs[start:end]
            tfs = self.tfs[start:end].astype(np.float32)
            df = max(int(self.df[term_id]), 1)
            idf = np.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))
            denom = tfs + k1 * (1.0 - b + b * self.doc_len[docs] / max(self.avgdl, 1.0))
            scores[docs] += idf * (tfs * (k1 + 1.0) / denom)
        scores[~mask] = -1.0
        if size >= len(scores):
            order = np.argsort(-scores)
        else:
            partial = np.argpartition(-scores, size)[:size]
            order = partial[np.argsort(-scores[partial])]
        return [self.ids[int(idx)] for idx in order if scores[int(idx)] > 0]

    def vector_ranking(self, query: str, size: int, mask: np.ndarray) -> list[str]:
        vector = self.encoder().encode(clean_for_embedding(query, ""))
        scores = self.embeddings @ vector
        scores[~mask] = -1.0
        if size >= len(scores):
            order = np.argsort(-scores)
        else:
            partial = np.argpartition(-scores, size)[:size]
            order = partial[np.argsort(-scores[partial])]
        return [self.ids[int(idx)] for idx in order if scores[int(idx)] > -1.0]

    def hybrid_search(
        self,
        query: str,
        size: int = 10,
        category: str | None = None,
        subtopic: str | None = None,
        year: int | None = None,
        year_from: int | None = None,
        year_to: int | None = None,
    ) -> list[dict[str, Any]]:
        fetch = max(size * 3, 30)
        mask = self._mask(category, subtopic, year, year_from, year_to)
        bm25_ids = self.bm25_ranking(query, fetch, mask)
        knn_ids = self.vector_ranking(query, fetch, mask)
        fused = fuse_rankings([bm25_ids, knn_ids])
        results = []
        for doc_id, score in fused[:size]:
            paper = self.paper_row(doc_id)
            if paper is None:
                continue
            paper["rrf_score"] = score
            results.append(paper)
        return results

    def related_papers(self, paper_id: str, size: int = 8) -> list[dict[str, Any]]:
        idx = self.id_to_idx.get(paper_id)
        if idx is None:
            return []
        vector = self.embeddings[idx]
        mask = (self.categories == self.categories[idx]) & (self.subtopic_ids == self.subtopic_ids[idx])
        scores = self.embeddings @ vector
        scores[~mask] = -1.0
        scores[idx] = -1.0
        fetch = min(len(scores), size + 8)
        partial = np.argpartition(-scores, fetch - 1)[:fetch]
        order = partial[np.argsort(-scores[partial])]
        results = []
        for other in order:
            if scores[int(other)] < 0:
                continue
            paper = self.paper_row(self.ids[int(other)])
            if paper is None:
                continue
            paper["score"] = float(scores[int(other)])
            results.append(paper)
            if len(results) >= size:
                break
        return results

    def duplicates(self, paper_id: str) -> dict[str, Any]:
        found = sorted(self.dup_pairs.get(paper_id, []), key=lambda item: (-item["jaccard"], item["id"]))
        return {"id": paper_id, "dup_group_id": self.dup_groups.get(paper_id), "duplicates": found}

    def paper_detail(self, paper_id: str) -> dict[str, Any] | None:
        paper = self.paper_row(paper_id)
        if paper is None:
            return None
        paper["duplicates"] = self.duplicates(paper_id)["duplicates"]
        paper["related"] = self.related_papers(paper_id)
        return paper

    def subtopics(self, category: str) -> dict[str, Any] | None:
        payload = (self.subtopic_meta.get("categories") or {}).get(category)
        if not payload:
            return None
        points = [row for row in self.umap if row.get("primary_category") == category]
        return {"category": category, **payload, "umap": points}


class MiniLMEncoder:
    def __init__(self, model_dir: Path) -> None:
        os.environ.setdefault("OMP_NUM_THREADS", "1")
        os.environ.setdefault("OMP_WAIT_POLICY", "PASSIVE")
        import onnxruntime as ort
        from transformers import AutoTokenizer

        options = ort.SessionOptions()
        options.intra_op_num_threads = 1
        options.inter_op_num_threads = 1
        options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        self.tokenizer = AutoTokenizer.from_pretrained(model_dir)
        self.session = ort.InferenceSession(
            str(model_dir / "model.onnx"),
            sess_options=options,
            providers=["CPUExecutionProvider"],
        )

    def encode(self, text: str) -> np.ndarray:
        encoded = self.tokenizer(
            [text or ""],
            return_tensors="np",
            padding=True,
            truncation=True,
            max_length=256,
        )
        outputs = self.session.run(
            None,
            {
                "input_ids": encoded["input_ids"].astype(np.int64),
                "attention_mask": encoded["attention_mask"].astype(np.int64),
            },
        )
        vector = np.asarray(outputs[0][0], dtype=np.float32)
        norm = float(np.linalg.norm(vector))
        if norm > 0:
            vector = vector / norm
        return vector


_INDEX: PublicIndex | None = None
_INDEX_LOCK = threading.Lock()


def get_index() -> PublicIndex:
    global _INDEX
    if _INDEX is not None:
        return _INDEX
    with _INDEX_LOCK:
        if _INDEX is None:
            _INDEX = PublicIndex()
        return _INDEX
