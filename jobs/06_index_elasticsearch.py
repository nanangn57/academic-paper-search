"""Step 8: index cleaned papers, embeddings, duplicates, and subtopics."""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone

import pyarrow.dataset as ds
import pyarrow.parquet as pq
from elasticsearch import Elasticsearch, helpers

from src.arxivlens.config import DUP_GROUPS, EMBEDDINGS, ELASTICSEARCH_URL, PAPERS_CLEAN, SUBTOPICS, VALIDATION_DIR
from src.arxivlens.search import INDEX_NAME

MAPPING = {
    "settings": {
        "number_of_shards": 1,
        "number_of_replicas": 0,
        "refresh_interval": "-1",
    },
    "mappings": {
        "properties": {
            "title": {"type": "text", "analyzer": "english"},
            "abstract": {"type": "text", "analyzer": "english"},
            "authors": {"type": "text"},
            "categories": {"type": "keyword"},
            "primary_category": {"type": "keyword"},
            "year": {"type": "integer"},
            "dup_group_id": {"type": "long"},
            "subtopic_id": {"type": "integer"},
            "subtopic_label": {"type": "text", "fields": {"keyword": {"type": "keyword", "ignore_above": 256}}},
            "comments": {"type": "text"},
            "doi": {"type": "keyword"},
            "submitter": {"type": "keyword"},
            "embedding": {
                "type": "dense_vector",
                "dims": 384,
                "index": True,
                "similarity": "cosine",
                "index_options": {"type": "int8_hnsw", "m": 16, "ef_construction": 100},
            },
        },
    },
}


def load_lookup(path, columns: list[str]) -> dict:
    if not path.exists():
        return {}
    table = ds.dataset(path, format="parquet").to_table(columns=columns)
    return {row["id"]: row for row in table.to_pylist()}


def existing_ids(client: Elasticsearch) -> set[str]:
    if not client.indices.exists(index=INDEX_NAME):
        return set()
    client.indices.refresh(index=INDEX_NAME)
    ids: set[str] = set()
    for hit in helpers.scan(
        client,
        index=INDEX_NAME,
        query={"query": {"match_all": {}}},
        _source=False,
        size=2000,
        request_timeout=180,
    ):
        ids.add(hit["_id"])
    return ids


def paper_batches(limit: int | None):
    papers = ds.dataset(PAPERS_CLEAN, format="parquet")
    embeddings = pq.ParquetFile(EMBEDDINGS)
    produced = 0
    paper_iter = papers.to_batches(
        columns=[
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
        ],
        batch_size=400,
    )
    embed_iter = embeddings.iter_batches(columns=["id", "embedding"], batch_size=400)
    paper_buf: list[dict] = []
    embed_buf: list[dict] = []

    def fill(buf, iterator) -> bool:
        try:
            batch = next(iterator)
        except StopIteration:
            return False
        buf.extend(batch.to_pylist())
        return True

    papers_done = False
    embeds_done = False
    while True:
        if not paper_buf and not papers_done:
            papers_done = not fill(paper_buf, paper_iter)
        if not embed_buf and not embeds_done:
            embeds_done = not fill(embed_buf, embed_iter)
        if not paper_buf or not embed_buf:
            if paper_buf or embed_buf or not papers_done or not embeds_done:
                raise RuntimeError("papers and embeddings ended at different lengths")
            break
        n = min(len(paper_buf), len(embed_buf))
        rows = []
        for i in range(n):
            paper = paper_buf[i]
            vector = embed_buf[i]
            if paper["id"] != vector["id"]:
                raise RuntimeError(f"id mismatch at row: {paper['id']} vs {vector['id']}")
            rows.append((paper, vector["embedding"]))
            produced += 1
            if limit is not None and produced >= limit:
                del paper_buf[: i + 1]
                del embed_buf[: i + 1]
                yield rows
                return
        del paper_buf[:n]
        del embed_buf[:n]
        yield rows


def actions(limit: int | None, skip_ids: set[str] | None = None):
    groups = load_lookup(DUP_GROUPS, ["id", "dup_group_id"])
    subtopics = load_lookup(SUBTOPICS, ["id", "subtopic_id", "subtopic_label"])
    skip_ids = skip_ids or set()
    for rows in paper_batches(limit):
        for paper, embedding in rows:
            paper_id = paper["id"]
            if paper_id in skip_ids:
                continue
            group = groups.get(paper_id, {})
            sub = subtopics.get(paper_id, {})
            yield {
                "_index": INDEX_NAME,
                "_id": paper_id,
                "_source": {
                    "title": paper.get("title"),
                    "abstract": paper.get("abstract"),
                    "authors": paper.get("authors"),
                    "categories": (paper.get("categories") or "").split(),
                    "primary_category": paper.get("primary_category"),
                    "year": paper.get("year"),
                    "comments": paper.get("comments"),
                    "doi": paper.get("doi"),
                    "submitter": paper.get("submitter"),
                    "dup_group_id": group.get("dup_group_id"),
                    "subtopic_id": sub.get("subtopic_id"),
                    "subtopic_label": sub.get("subtopic_label"),
                    "embedding": embedding,
                },
            }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()

    started = time.time()
    client = Elasticsearch(ELASTICSEARCH_URL, request_timeout=180)
    skip_ids: set[str] = set()
    if args.resume and client.indices.exists(index=INDEX_NAME):
        skip_ids = existing_ids(client)
        client.indices.put_settings(index=INDEX_NAME, settings={"refresh_interval": "-1"})
        print(json.dumps({"resume": True, "already_indexed": len(skip_ids)}), flush=True)
    else:
        if client.indices.exists(index=INDEX_NAME):
            client.indices.delete(index=INDEX_NAME)
        client.indices.create(index=INDEX_NAME, mappings=MAPPING["mappings"], settings=MAPPING["settings"])

    success = 0
    errors = []
    seen = 0
    for ok, item in helpers.streaming_bulk(
        client,
        actions(args.limit, skip_ids),
        chunk_size=400,
        request_timeout=180,
        raise_on_error=False,
        max_retries=3,
    ):
        seen += 1
        if ok:
            success += 1
        elif len(errors) < 20:
            errors.append(item)
        if seen % 20000 == 0:
            elapsed = time.time() - started
            print(
                json.dumps(
                    {
                        "indexed_so_far": len(skip_ids) + success,
                        "new_this_run": success,
                        "errors": len(errors),
                        "seconds": round(elapsed, 1),
                    }
                ),
                flush=True,
            )

    client.indices.put_settings(index=INDEX_NAME, settings={"refresh_interval": "1s"})
    client.indices.refresh(index=INDEX_NAME)
    count = client.count(index=INDEX_NAME)["count"]
    store = client.indices.stats(index=INDEX_NAME)["indices"][INDEX_NAME]["primaries"]["store"]["size_in_bytes"]
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "index": INDEX_NAME,
        "indexed": count,
        "bulk_success": success,
        "bulk_errors": len(errors),
        "error_samples": errors,
        "limit": args.limit,
        "resume": bool(args.resume),
        "already_indexed": len(skip_ids),
        "vector_index": "int8_hnsw",
        "store_bytes": store,
        "runtime_seconds": round(time.time() - started, 2),
    }
    VALIDATION_DIR.mkdir(parents=True, exist_ok=True)
    (VALIDATION_DIR / "index_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in report if k != "error_samples"}, indent=2))
    if errors:
        print(json.dumps({"error_samples": errors[:3]}, indent=2))


if __name__ == "__main__":
    main()
