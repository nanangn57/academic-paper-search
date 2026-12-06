"""Elasticsearch BM25 and HNSW query helpers."""

from __future__ import annotations

from typing import Any

from elasticsearch import Elasticsearch

from src.arxivlens.config import ELASTICSEARCH_URL
from src.arxivlens.embeddings import encode_texts
from src.arxivlens.rrf import fuse_rankings
from src.arxivlens.text import clean_for_embedding

INDEX_NAME = "arxivlens-papers"
CLUSTERED_FILTER = {"exists": {"field": "subtopic_id"}}


SOURCE_FIELDS = [
    "title",
    "abstract",
    "authors",
    "categories",
    "primary_category",
    "year",
    "dup_group_id",
    "subtopic_id",
    "subtopic_label",
    "comments",
    "doi",
    "submitter",
]


def es_client() -> Elasticsearch:
    return Elasticsearch(ELASTICSEARCH_URL, request_timeout=60)


def _source(hit: dict) -> dict:
    source = dict(hit.get("_source") or {})
    source.pop("embedding", None)
    return source


def paper_vector(client: Elasticsearch, paper_id: str) -> list[float] | None:
    response = client.search(
        index=INDEX_NAME,
        size=1,
        query={"ids": {"values": [paper_id]}},
        fields=["embedding"],
        _source=["primary_category", "subtopic_id"],
    )
    hits = response["hits"]["hits"]
    if not hits:
        return None
    values = hits[0].get("fields", {}).get("embedding")
    if not values:
        return None
    vector = values[0] if isinstance(values[0], list) else values
    return [float(x) for x in vector]


def _filters(category: str | None, subtopic: str | None, year: int | None, year_from: int | None, year_to: int | None) -> list[dict]:
    clauses: list[dict] = [CLUSTERED_FILTER]
    if category:
        clauses.append({"term": {"primary_category": category}})
    if subtopic:
        clauses.append({"term": {"subtopic_label.keyword": subtopic}})
    if year is not None:
        clauses.append({"term": {"year": year}})
    range_body: dict[str, int] = {}
    if year_from is not None:
        range_body["gte"] = year_from
    if year_to is not None:
        range_body["lte"] = year_to
    if range_body:
        clauses.append({"range": {"year": range_body}})
    return clauses


def bm25_search(client: Elasticsearch, query: str, size: int, filters: list[dict]) -> list[dict[str, Any]]:
    body: dict[str, Any] = {
        "size": size,
        "query": {
            "bool": {
                "must": [
                    {
                        "multi_match": {
                            "query": query,
                            "fields": ["title^3", "abstract", "authors"],
                            "type": "best_fields",
                        }
                    }
                ],
                "filter": filters,
            }
        },
    }
    hits = client.search(index=INDEX_NAME, body=body, _source=SOURCE_FIELDS)["hits"]["hits"]
    return hits


def knn_search(client: Elasticsearch, query: str, size: int, filters: list[dict]) -> list[dict[str, Any]]:
    vector = encode_texts([clean_for_embedding(query, "")])[0].tolist()
    knn: dict[str, Any] = {
        "field": "embedding",
        "query_vector": vector,
        "k": size,
        "num_candidates": max(100, size * 5),
    }
    if filters:
        knn["filter"] = {"bool": {"filter": filters}}
    hits = client.search(index=INDEX_NAME, knn=knn, size=size, _source=SOURCE_FIELDS)["hits"]["hits"]
    return hits


def hybrid_search(
    query: str,
    size: int = 10,
    category: str | None = None,
    subtopic: str | None = None,
    year: int | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
) -> list[dict[str, Any]]:
    client = es_client()
    filters = _filters(category, subtopic, year, year_from, year_to)
    fetch = max(size * 3, 30)
    bm25_hits = bm25_search(client, query, fetch, filters)
    knn_hits = knn_search(client, query, fetch, filters)
    fused = fuse_rankings([[hit["_id"] for hit in bm25_hits], [hit["_id"] for hit in knn_hits]])
    by_id = {hit["_id"]: hit for hit in bm25_hits + knn_hits}
    results = []
    for doc_id, score in fused[:size]:
        hit = by_id[doc_id]
        results.append({"id": doc_id, "rrf_score": score, **_source(hit)})
    return results


def get_paper(paper_id: str) -> dict[str, Any] | None:
    client = es_client()
    if not client.exists(index=INDEX_NAME, id=paper_id):
        return None
    source = client.get(index=INDEX_NAME, id=paper_id, _source=SOURCE_FIELDS)["_source"]
    if source.get("subtopic_id") is None:
        return None
    source["id"] = paper_id
    return source


def related_papers(paper_id: str, size: int = 8) -> list[dict[str, Any]]:
    client = es_client()
    if not client.exists(index=INDEX_NAME, id=paper_id):
        return []
    source = client.get(index=INDEX_NAME, id=paper_id, _source=["primary_category", "subtopic_id", "embedding"])["_source"]
    if source.get("subtopic_id") is None:
        return []
    vector = source.get("embedding") or paper_vector(client, paper_id)
    if not vector:
        return []
    filters = [CLUSTERED_FILTER]
    if source.get("subtopic_id") is not None and source.get("primary_category"):
        filters = [
            CLUSTERED_FILTER,
            {"term": {"primary_category": source["primary_category"]}},
            {"term": {"subtopic_id": source["subtopic_id"]}},
        ]
    knn: dict[str, Any] = {
        "field": "embedding",
        "query_vector": vector,
        "k": size + 1,
        "num_candidates": 80,
    }
    if filters:
        knn["filter"] = {"bool": {"filter": filters}}
    hits = client.search(index=INDEX_NAME, knn=knn, size=size + 1, _source=SOURCE_FIELDS)["hits"]["hits"]
    results = []
    for hit in hits:
        if hit["_id"] == paper_id:
            continue
        results.append({"id": hit["_id"], "score": hit.get("_score"), **_source(hit)})
        if len(results) >= size:
            break
    return results
