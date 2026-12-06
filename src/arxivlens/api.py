"""FastAPI endpoints for search, duplicates, related papers, subtopics, and Ask."""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

import pyarrow.dataset as ds
import pyarrow.parquet as pq
from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field

from src.arxivlens.config import ELASTICSEARCH_URL
from src.arxivlens.rag import answer_question
from src.arxivlens.search import get_paper, hybrid_search, related_papers
from src.arxivlens.config import (
    CHOSEN_CATEGORIES,
    DUP_GROUPS,
    DUP_PAIRS,
    PAPERS_CLEAN,
    SUBTOPIC_META,
    SUBTOPICS,
    VALIDATION_DIR,
)

app = FastAPI(title="arXivLens", version="0.2.0")


class AskRequest(BaseModel):
    question: str = Field(min_length=3)
    category: str | None = None
    top_k: int = 6


def _read_json(path):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return None


@lru_cache(maxsize=1)
def _clustered_ids() -> set[str]:
    if not SUBTOPICS.exists():
        return set()
    return set(ds.dataset(SUBTOPICS).to_table(columns=["id"]).column("id").to_pylist())


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "arxivlens-api", "elasticsearch": ELASTICSEARCH_URL}


@app.get("/")
def root() -> dict[str, str]:
    return {"service": "arXivLens API", "docs": "/docs"}


@app.get("/stats")
def stats() -> dict[str, Any]:
    meta = _read_json(SUBTOPIC_META) or _read_json(VALIDATION_DIR / "subtopic_meta.json") or {}
    categories = []
    for name in CHOSEN_CATEGORIES:
        payload = (meta.get("categories") or {}).get(name) or {}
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
        "papers": len(_clustered_ids()),
        "categories": categories,
        "year_min": 1991,
        "year_max": 2026,
    }


@app.get("/search")
def search(
    q: str = Query(min_length=1),
    category: str | None = None,
    subtopic: str | None = None,
    year: int | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    size: int = 10,
) -> dict[str, Any]:
    results = hybrid_search(
        q,
        size=size,
        category=category,
        subtopic=subtopic,
        year=year,
        year_from=year_from,
        year_to=year_to,
    )
    return {"query": q, "count": len(results), "results": results}


@app.get("/paper/{paper_id:path}")
def paper(paper_id: str) -> dict[str, Any]:
    item = get_paper(paper_id)
    if item is None and PAPERS_CLEAN.exists() and paper_id in _clustered_ids():
        table = ds.dataset(PAPERS_CLEAN).to_table(filter=ds.field("id") == paper_id)
        rows = table.to_pylist()
        item = rows[0] if rows else None
        if item and item.get("primary_category") not in CHOSEN_CATEGORIES:
            item = None
    if item is None:
        raise HTTPException(status_code=404, detail="paper not found")
    item["duplicates"] = duplicates(paper_id)["duplicates"]
    item["related"] = related_papers(paper_id)
    return item


@lru_cache(maxsize=1)
def _duplicate_index() -> tuple[dict[str, list[dict[str, Any]]], dict[str, int]]:
    pairs: dict[str, list[dict[str, Any]]] = {}
    groups: dict[str, int] = {}
    if DUP_PAIRS.exists():
        for row in pq.read_table(DUP_PAIRS).to_pylist():
            pairs.setdefault(row["id_a"], []).append({"id": row["id_b"], "jaccard": row["jaccard"]})
            pairs.setdefault(row["id_b"], []).append({"id": row["id_a"], "jaccard": row["jaccard"]})
    if DUP_GROUPS.exists():
        for row in ds.dataset(DUP_GROUPS).to_table(columns=["id", "dup_group_id"]).to_pylist():
            groups[row["id"]] = row["dup_group_id"]
    return pairs, groups


@app.get("/duplicates/{paper_id:path}")
def duplicates(paper_id: str) -> dict[str, Any]:
    if paper_id not in _clustered_ids() and get_paper(paper_id) is None:
        raise HTTPException(status_code=404, detail="paper not found")
    pairs, groups = _duplicate_index()
    clustered = _clustered_ids()
    found = sorted(
        [item for item in pairs.get(paper_id, []) if item["id"] in clustered],
        key=lambda item: (-item["jaccard"], item["id"]),
    )
    return {"id": paper_id, "dup_group_id": groups.get(paper_id), "duplicates": found}


@app.get("/related/{paper_id:path}")
def related(paper_id: str, size: int = 8) -> dict[str, Any]:
    if get_paper(paper_id) is None:
        raise HTTPException(status_code=404, detail="paper not found")
    return {"id": paper_id, "related": related_papers(paper_id, size=size)}


@app.get("/subtopics/{category}")
def subtopics(category: str) -> dict[str, Any]:
    meta = _read_json(SUBTOPIC_META) or _read_json(VALIDATION_DIR / "subtopic_meta.json")
    if not meta or category not in meta.get("categories", {}):
        raise HTTPException(status_code=404, detail="category not found")
    payload = meta["categories"][category]
    umap_path = SUBTOPIC_META.parent / "umap_sample.parquet"
    points = []
    if umap_path.exists():
        rows = ds.dataset(umap_path).to_table(filter=ds.field("primary_category") == category).to_pylist()
        points = rows
    return {"category": category, **payload, "umap": points}


@app.post("/ask")
def ask(body: AskRequest) -> dict[str, Any]:
    return answer_question(body.question, category=body.category, top_k=body.top_k)
