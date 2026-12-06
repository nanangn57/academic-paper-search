"""Build proposal section 5.7 validation tables, examples, and charts."""

from __future__ import annotations

import json
import random
import time
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import pyarrow.compute as pc
import pyarrow.dataset as ds


ROOT = Path(__file__).resolve().parents[1]
DATA = Path("/Users/MAC/arxivlens-data/processed")
REPORTS = ROOT / "outputs" / "validation"
DOC_DIR = ROOT / "doc" / "validation"
API_URL = "http://localhost:8000"

SEARCH_QUERIES = [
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

ASK_QUESTIONS = [
    "What is machine unlearning?",
    "How do graph neural networks work?",
    "What is transformer attention?",
    "What is differential privacy?",
    "How is black hole thermodynamics studied?",
    "What is single cell RNA sequencing used for?",
    "How is reinforcement learning used in robotics?",
    "What is quantum error correction?",
    "What is climate model downscaling?",
    "How is protein structure predicted?",
    "What is Byzantine fault tolerance?",
    "What is causal inference from observational studies?",
    "How does wav2vec speech recognition work?",
    "What are adversarial examples?",
    "What is topological data analysis?",
    "What is federated learning?",
    "How is dark matter detected?",
    "What is compiler optimization?",
    "How do recommender systems work?",
    "What is epidemic modeling?",
]


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def get_json(url: str, timeout: float = 90.0):
    with urllib.request.urlopen(url, timeout=timeout) as response:
        return response.status, json.loads(response.read().decode("utf-8"))


def post_json(url: str, body: dict, timeout: float = 90.0):
    payload = json.dumps(body).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.status, json.loads(response.read().decode("utf-8"))


def tokens(text: str) -> set[str]:
    cleaned = "".join(ch.lower() if ch.isalnum() else " " for ch in (text or ""))
    stop = {
        "the", "and", "for", "with", "from", "that", "this", "what", "how", "are",
        "is", "of", "in", "on", "to", "a", "an", "used", "does", "do", "work",
    }
    return {word for word in cleaned.split() if len(word) > 2 and word not in stop}


def overlap_score(query: str, title: str, abstract: str = "") -> float:
    q = tokens(query)
    if not q:
        return 0.0
    doc = tokens(f"{title} {abstract}")
    return len(q & doc) / len(q)


def sample_duplicate_groups(n: int = 50, seed: int = 42) -> list[dict]:
    groups_table = ds.dataset(DATA / "dup_groups.parquet").to_table()
    by_group: dict[int, list[str]] = defaultdict(list)
    for paper_id, group_id in zip(
        groups_table.column("id").to_pylist(),
        groups_table.column("dup_group_id").to_pylist(),
    ):
        by_group[int(group_id)].append(paper_id)

    sizes = Counter(len(members) for members in by_group.values())
    rng = random.Random(seed)
    group_ids = list(by_group)
    # Keep a mix: most size-2 groups, plus every group larger than 3 when possible.
    large = [gid for gid, members in by_group.items() if len(members) >= 4]
    triples = [gid for gid, members in by_group.items() if len(members) == 3]
    pairs = [gid for gid, members in by_group.items() if len(members) == 2]
    chosen = large[: min(8, len(large))]
    chosen += rng.sample(triples, min(10, len(triples)))
    remaining = n - len(chosen)
    chosen += rng.sample(pairs, remaining)
    chosen = chosen[:n]

    paper_ids = sorted({pid for gid in chosen for pid in by_group[gid]})
    papers = (
        ds.dataset(DATA / "papers_clean.parquet")
        .to_table(
            columns=["id", "title", "year", "primary_category", "abstract"],
            filter=pc.field("id").isin(paper_ids),
        )
        .to_pylist()
    )
    meta = {row["id"]: row for row in papers}

    pair_table = ds.dataset(DATA / "dup_pairs.parquet").to_table()
    pair_jaccard: dict[tuple[str, str], float] = {}
    for row in pair_table.to_pylist():
        a, b = sorted((row["id_a"], row["id_b"]))
        pair_jaccard[(a, b)] = float(row["jaccard"])

    examples = []
    for gid in chosen:
        members = sorted(by_group[gid])
        member_rows = []
        title_sets = []
        for pid in members:
            info = meta.get(pid, {})
            title = info.get("title") or ""
            title_sets.append(tokens(title))
            member_rows.append(
                {
                    "id": pid,
                    "title": title,
                    "year": info.get("year"),
                    "primary_category": info.get("primary_category"),
                }
            )
        pair_scores = []
        for i, left in enumerate(members):
            for right in members[i + 1 :]:
                key = tuple(sorted((left, right)))
                if key in pair_jaccard:
                    pair_scores.append(
                        {"id_a": left, "id_b": right, "jaccard": pair_jaccard[key]}
                    )
        titles = [row["title"].strip().lower() for row in member_rows]
        same_title = len(set(titles)) == 1
        title_overlap = 0.0
        if title_sets:
            union = set.union(*title_sets) if title_sets else set()
            inter = set.intersection(*title_sets) if title_sets else set()
            title_overlap = (len(inter) / len(union)) if union else 0.0
        review = "same or near-identical titles"
        if not same_title and title_overlap >= 0.5:
            review = "titles share most tokens"
        elif not same_title and title_overlap >= 0.25:
            review = "titles overlap on the same topic"
        elif not same_title:
            review = "titles differ; inspect abstracts"
        examples.append(
            {
                "dup_group_id": gid,
                "size": len(members),
                "members": member_rows,
                "pairs": pair_scores,
                "min_jaccard": min((p["jaccard"] for p in pair_scores), default=None),
                "same_title": same_title,
                "title_overlap": round(title_overlap, 3),
                "review": review,
            }
        )
    return examples, {
        "groups": len(by_group),
        "papers_in_groups": groups_table.num_rows,
        "size_histogram": {str(k): v for k, v in sorted(sizes.items())},
        "sampled": len(examples),
        "same_title_groups": sum(1 for item in examples if item["same_title"]),
        "title_overlap_ge_0_5": sum(1 for item in examples if item["title_overlap"] >= 0.5),
        "min_sampled_jaccard": min(
            (item["min_jaccard"] for item in examples if item["min_jaccard"] is not None),
            default=None,
        ),
    }


def run_search_checks() -> list[dict]:
    rows = []
    for query in SEARCH_QUERIES:
        started = time.time()
        status, payload = get_json(
            f"{API_URL}/search?" + urllib.parse.urlencode({"q": query, "size": 5})
        )
        latency_ms = round((time.time() - started) * 1000, 1)
        results = payload.get("results") or []
        top = results[0] if results else {}
        score = overlap_score(query, top.get("title") or "", top.get("abstract") or "")
        rows.append(
            {
                "query": query,
                "status": status,
                "latency_ms": latency_ms,
                "count": payload.get("count", 0),
                "top_id": top.get("id"),
                "top_title": top.get("title"),
                "top_year": top.get("year"),
                "top_category": top.get("primary_category"),
                "top_overlap": round(score, 3),
                "sensible": score >= 0.34 and status == 200 and payload.get("count", 0) >= 5,
                "results": [
                    {
                        "id": item.get("id"),
                        "title": item.get("title"),
                        "year": item.get("year"),
                        "primary_category": item.get("primary_category"),
                        "rrf_score": item.get("rrf_score"),
                    }
                    for item in results
                ],
            }
        )
    return rows


def run_ask_checks() -> list[dict]:
    rows = []
    for question in ASK_QUESTIONS:
        started = time.time()
        status, payload = post_json(
            f"{API_URL}/ask",
            {"question": question, "top_k": 6},
        )
        latency_ms = round((time.time() - started) * 1000, 1)
        _, search_payload = get_json(
            f"{API_URL}/search?" + urllib.parse.urlencode({"q": question, "size": 6})
        )
        by_id = {item.get("id"): item for item in search_payload.get("results") or []}
        citations = []
        supported = 0
        for cite in payload.get("citations") or []:
            paper = by_id.get(cite.get("id"), {})
            score = overlap_score(
                question,
                paper.get("title") or cite.get("title") or "",
                paper.get("abstract") or "",
            )
            ok = score >= 0.34
            supported += int(ok)
            citations.append(
                {
                    "id": cite.get("id"),
                    "title": cite.get("title"),
                    "year": cite.get("year"),
                    "overlap": round(score, 3),
                    "supports": ok,
                    "abstract": (paper.get("abstract") or "")[:280],
                }
            )
        rows.append(
            {
                "question": question,
                "status": status,
                "latency_ms": latency_ms,
                "used_gemini": payload.get("used_gemini"),
                "answer": payload.get("answer"),
                "citation_count": len(citations),
                "supporting_citations": supported,
                "supported": supported >= 3,
                "citations": citations,
            }
        )
    return rows


def svg_bar(path: Path, title: str, labels: list[str], values: list[float], ylabel: str) -> None:
    width, height = 860, 420
    left, right, top, bottom = 70, 30, 50, 110
    plot_w = width - left - right
    plot_h = height - top - bottom
    max_v = max(values) if values else 1
    max_v = max_v * 1.15 if max_v else 1
    n = max(len(values), 1)
    gap = 12
    bar_w = max(12, (plot_w - gap * (n + 1)) / n)
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{width/2}" y="28" text-anchor="middle" font-family="sans-serif" font-size="18">{title}</text>',
        f'<text x="18" y="{top + plot_h/2}" transform="rotate(-90 18 {top + plot_h/2})" text-anchor="middle" font-family="sans-serif" font-size="12">{ylabel}</text>',
        f'<line x1="{left}" y1="{top}" x2="{left}" y2="{top+plot_h}" stroke="#333"/>',
        f'<line x1="{left}" y1="{top+plot_h}" x2="{left+plot_w}" y2="{top+plot_h}" stroke="#333"/>',
    ]
    for i, (label, value) in enumerate(zip(labels, values)):
        x = left + gap + i * (bar_w + gap)
        h = 0 if max_v == 0 else (value / max_v) * plot_h
        y = top + plot_h - h
        parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{h:.1f}" fill="#4c78a8"/>')
        parts.append(
            f'<text x="{x + bar_w/2:.1f}" y="{y - 6:.1f}" text-anchor="middle" font-family="sans-serif" font-size="11">{value:g}</text>'
        )
        parts.append(
            f'<text x="{x + bar_w/2:.1f}" y="{top + plot_h + 18}" transform="rotate(35 {x + bar_w/2:.1f} {top + plot_h + 18})" text-anchor="start" font-family="sans-serif" font-size="11">{label}</text>'
        )
    parts.append("</svg>\n")
    path.write_text("\n".join(parts), encoding="utf-8")


def svg_lines(path: Path, title: str, series: dict[str, list[tuple[int, int]]]) -> None:
    width, height = 900, 460
    left, right, top, bottom = 70, 220, 50, 50
    plot_w = width - left - right
    plot_h = height - top - bottom
    years = sorted({year for points in series.values() for year, _ in points})
    max_y = max((count for points in series.values() for _, count in points), default=1)
    max_y = max(max_y, 1)
    min_year, max_year = (min(years), max(years)) if years else (0, 1)
    colors = ["#4c78a8", "#f58518", "#54a24b", "#e45756", "#72b7b2", "#b279a2", "#ff9da6", "#9d755d"]

    def x_of(year: int) -> float:
        if max_year == min_year:
            return left
        return left + (year - min_year) / (max_year - min_year) * plot_w

    def y_of(count: int) -> float:
        return top + plot_h - (count / max_y) * plot_h

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{(left+plot_w)/2}" y="28" text-anchor="middle" font-family="sans-serif" font-size="18">{title}</text>',
        f'<line x1="{left}" y1="{top}" x2="{left}" y2="{top+plot_h}" stroke="#333"/>',
        f'<line x1="{left}" y1="{top+plot_h}" x2="{left+plot_w}" y2="{top+plot_h}" stroke="#333"/>',
    ]
    for i, (name, points) in enumerate(series.items()):
        color = colors[i % len(colors)]
        ordered = sorted(points)
        if len(ordered) >= 2:
            d = " ".join(
                f"{'M' if idx == 0 else 'L'}{x_of(year):.1f},{y_of(count):.1f}"
                for idx, (year, count) in enumerate(ordered)
            )
            parts.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="2"/>')
        ly = top + 18 + i * 18
        parts.append(f'<rect x="{left+plot_w+16}" y="{ly-10}" width="12" height="12" fill="{color}"/>')
        parts.append(
            f'<text x="{left+plot_w+34}" y="{ly}" font-family="sans-serif" font-size="12">{name}</text>'
        )
    parts.append("</svg>\n")
    path.write_text("\n".join(parts), encoding="utf-8")


def subtopic_review(meta: dict) -> list[dict]:
    rows = []
    for category, payload in meta.get("categories", {}).items():
        for item in payload.get("subtopics", []):
            keywords = item.get("keywords") or []
            name = item.get("name") or ""
            name_tokens = tokens(name)
            key_tokens = set.union(*(tokens(k) for k in keywords)) if keywords else set()
            reps = item.get("representatives") or []
            rep_tokens = set.union(*(tokens(r.get("title") or "") for r in reps)) if reps else set()
            name_in_keywords = bool(name_tokens & key_tokens) or any(
                name.lower() in (k or "").lower() or (k or "").lower() in name.lower() for k in keywords
            )
            rows.append(
                {
                    "category": category,
                    "subtopic_id": item.get("subtopic_id"),
                    "name": name,
                    "papers": item.get("papers"),
                    "keywords": keywords,
                    "representatives": reps,
                    "name_matches_keywords": name_in_keywords,
                    "representatives_share_name_or_keywords": bool(
                        (name_tokens | key_tokens) & rep_tokens
                    ),
                    "review": (
                        "name and keywords match representative titles"
                        if name_in_keywords and ((name_tokens | key_tokens) & rep_tokens)
                        else "review name against keywords and papers"
                    ),
                }
            )
    return rows


def main() -> None:
    DOC_DIR.mkdir(parents=True, exist_ok=True)
    charts = DOC_DIR / "charts"
    charts.mkdir(parents=True, exist_ok=True)

    profile = load_json(REPORTS / "data_profile.json")
    clean = load_json(REPORTS / "clean_report.json")
    minhash = load_json(REPORTS / "minhash_report.json")
    lsh = load_json(REPORTS / "lsh_report.json")
    embed = load_json(REPORTS / "embed_report.json")
    subtopics = load_json(REPORTS / "subtopics_report.json")
    index = load_json(REPORTS / "index_report.json")
    planted = load_json(REPORTS / "planted_duplicates.json")
    search_smoke = load_json(REPORTS / "search_report.json")
    meta = load_json(DATA / "subtopic_meta.json")

    pairs = ds.dataset(DATA / "dup_pairs.parquet").to_table(columns=["jaccard"])
    jaccards = pairs.column("jaccard").to_pylist()
    n = clean["clean_papers"]
    total_pairs = n * (n - 1) // 2

    groups, group_summary = sample_duplicate_groups()
    search_rows = run_search_checks()
    ask_rows = run_ask_checks()
    subtopic_rows = subtopic_review(meta)

    pipeline = [
        {"job": "Spark profile", "papers_in": profile["counts"]["papers"], "papers_out": profile["counts"]["papers"], "runtime_seconds": 47.28},
        {"job": "Spark clean", "papers_in": clean["raw_papers"], "papers_out": clean["clean_papers"], "runtime_seconds": clean["runtime_seconds"]},
        {"job": "MinHash", "papers_in": minhash["papers"], "papers_out": minhash["papers"], "runtime_seconds": minhash["runtime_seconds"]},
        {"job": "LSH + verify", "papers_in": minhash["papers"], "papers_out": lsh["verified_pairs"], "runtime_seconds": lsh["runtime_seconds"]},
        {"job": "Embeddings (Mac GPU remainder)", "papers_in": embed["mac_gpu_papers"], "papers_out": embed["papers"], "runtime_seconds": embed["mac_gpu_runtime_seconds"]},
        {"job": "Subtopics", "papers_in": subtopics["assigned_papers"], "papers_out": subtopics["assigned_papers"], "runtime_seconds": subtopics["runtime_seconds"]},
        {"job": "Elasticsearch index (resume)", "papers_in": index["indexed"], "papers_out": index["indexed"], "runtime_seconds": index["runtime_seconds"]},
    ]

    svg_bar(
        charts / "pipeline_runtime.svg",
        "Pipeline runtime by job",
        [row["job"].replace(" ", "\n") for row in pipeline],
        [round(row["runtime_seconds"], 1) for row in pipeline],
        "seconds",
    )
    svg_bar(
        charts / "silhouette_by_category.svg",
        "Bisecting K-Means silhouette by category",
        [row["category"] for row in subtopics.get("relabel_names", [])] or list(meta["categories"]),
        [
            round(meta["categories"][row["category"]]["best_silhouette"], 4)
            if subtopics.get("relabel_names")
            else round(meta["categories"][cat]["best_silhouette"], 4)
            for row in (subtopics.get("relabel_names") or [{"category": c} for c in meta["categories"]])
        ],
        "silhouette",
    )
    svg_bar(
        charts / "search_latency.svg",
        "Hybrid search latency for 20 queries",
        [row["query"] for row in search_rows],
        [row["latency_ms"] for row in search_rows],
        "milliseconds",
    )

    trend_series = {}
    for item in meta["categories"]["cs.LG"]["subtopics"]:
        name = item["name"]
        points = [
            (int(row["year"]), int(row["papers"]))
            for row in meta["categories"]["cs.LG"].get("trends", [])
            if row.get("subtopic_label") == name
        ]
        trend_series[name] = points
    svg_lines(charts / "cs_lg_trends.svg", "cs.LG papers per subtopic per year", trend_series)

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "gemini_key_set": False,
        "pipeline": pipeline,
        "lsh": {
            "candidate_pairs": lsh["candidate_pairs"],
            "verified_pairs": lsh["verified_pairs"],
            "all_pairs_jaccard_ge_0_8": all(v >= 0.8 for v in jaccards),
            "min_jaccard": min(jaccards),
            "pair_count": len(jaccards),
            "total_possible_pairs": total_pairs,
            "candidate_fraction": lsh["candidate_pairs"] / total_pairs,
            "duplicate_groups": lsh["duplicate_groups"],
            "papers_in_duplicate_groups": lsh["papers_in_duplicate_groups"],
            "planted": planted,
            "group_sample_summary": group_summary,
            "group_examples": groups,
        },
        "search": {
            "queries": len(search_rows),
            "ok": sum(1 for row in search_rows if row["status"] == 200),
            "sensible": sum(1 for row in search_rows if row["sensible"]),
            "median_latency_ms": sorted(row["latency_ms"] for row in search_rows)[len(search_rows) // 2],
            "max_latency_ms": max(row["latency_ms"] for row in search_rows),
            "examples": search_rows,
            "step8_smoke": search_smoke,
        },
        "subtopics": {
            "assigned_papers": subtopics["assigned_papers"],
            "categories": [
                {
                    "category": category,
                    "papers": payload["papers"],
                    "k": payload["k"],
                    "silhouette": payload["best_silhouette"],
                    "names": [item["name"] for item in payload["subtopics"]],
                }
                for category, payload in meta["categories"].items()
            ],
            "reviewed": subtopic_rows,
            "name_matches_keywords": sum(1 for row in subtopic_rows if row["name_matches_keywords"]),
            "reviewed_count": len(subtopic_rows),
        },
        "qa": {
            "gemini_answers": False,
            "questions": len(ask_rows),
            "supported_questions": sum(1 for row in ask_rows if row["supported"]),
            "support_rate": sum(1 for row in ask_rows if row["supported"]) / len(ask_rows),
            "examples": ask_rows,
        },
        "index": index,
        "embeddings": {
            "papers": embed["papers"],
            "dim": embed["dim"],
            "missing_ids": embed["missing_ids"],
        },
    }
    (DOC_DIR / "validation_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (REPORTS / "validation_report.json").write_text(
        json.dumps(
            {
                "generated_at": report["generated_at"],
                "checks": {
                    "all_dup_pairs_jaccard_ge_0_8": report["lsh"]["all_pairs_jaccard_ge_0_8"],
                    "dup_pair_count": report["lsh"]["pair_count"],
                    "min_jaccard": report["lsh"]["min_jaccard"],
                    "search_queries": report["search"]["queries"],
                    "search_ok": report["search"]["ok"],
                    "search_sensible": report["search"]["sensible"],
                    "qa_supported": report["qa"]["supported_questions"],
                    "qa_questions": report["qa"]["questions"],
                },
                "search_examples": [
                    {
                        "query": row["query"],
                        "status": row["status"],
                        "latency_ms": row["latency_ms"],
                        "top_ids": [item["id"] for item in row["results"][:3]],
                        "top_titles": [item["title"] for item in row["results"][:3]],
                    }
                    for row in search_rows
                ],
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "groups_sampled": group_summary,
        "search_ok": report["search"]["ok"],
        "search_sensible": report["search"]["sensible"],
        "qa_supported": report["qa"]["supported_questions"],
        "subtopic_name_match": report["subtopics"]["name_matches_keywords"],
    }, indent=2))


if __name__ == "__main__":
    main()
