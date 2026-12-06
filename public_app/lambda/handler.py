"""API Gateway HTTP API handler for the clustered public demo."""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from src.arxivlens.public_search import get_index

def _response(status: int, payload: Any) -> dict[str, Any]:
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(payload, ensure_ascii=False),
    }


def _query(event: dict[str, Any]) -> dict[str, str]:
    params = event.get("queryStringParameters") or {}
    return {str(key): str(value) for key, value in params.items() if value is not None}


def _path(event: dict[str, Any]) -> str:
    raw = event.get("rawPath") or event.get("path") or "/"
    stage = ((event.get("requestContext") or {}).get("stage") or "").strip("/")
    if stage and raw.startswith(f"/{stage}/"):
        raw = raw[len(stage) + 1 :]
    elif stage and raw == f"/{stage}":
        raw = "/"
    return raw or "/"


def _method(event: dict[str, Any]) -> str:
    return (
        ((event.get("requestContext") or {}).get("http") or {}).get("method")
        or event.get("httpMethod")
        or "GET"
    ).upper()


def _int(value: str | None) -> int | None:
    if value is None or value == "":
        return None
    return int(value)


def _ask(body: dict[str, Any]) -> dict[str, Any]:
    question = str(body.get("question") or "").strip()
    category = body.get("category") or None
    top_k = int(body.get("top_k") or 6)
    papers = get_index().hybrid_search(question, size=top_k, category=category)
    citations = [
        {
            "id": paper["id"],
            "title": paper.get("title"),
            "year": paper.get("year"),
            "primary_category": paper.get("primary_category"),
        }
        for paper in papers
    ]
    api_key = os.getenv("GEMINI_API_KEY", "")
    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    if not api_key:
        return {
            "question": question,
            "answer": "Gemini free-tier key is not set. Retrieved papers are listed as citations.",
            "citations": citations,
            "used_gemini": False,
            "cached": False,
        }
    context = "\n\n".join(
        f"ID: {paper['id']}\nTitle: {paper.get('title')}\nAbstract: {paper.get('abstract')}" for paper in papers
    )
    prompt = (
        "Answer the question using only the papers below. "
        "Write 3 to 6 short bullet points. Start each bullet with '- '. "
        "Cite paper IDs in square brackets on the relevant bullets. "
        "If the papers do not support an answer, say so in one bullet.\n\n"
        f"Question: {question}\n\nPapers:\n{context}"
    )
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        + urllib.parse.quote(model)
        + ":generateContent?key="
        + urllib.parse.quote(api_key)
    )
    request = urllib.request.Request(
        url,
        data=json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=25) as response:
            payload = json.loads(response.read().decode("utf-8"))
        text = payload["candidates"][0]["content"]["parts"][0]["text"]
    except (urllib.error.URLError, KeyError, IndexError, TimeoutError) as exc:
        return {
            "question": question,
            "answer": f"Gemini request failed: {exc}",
            "citations": citations,
            "used_gemini": False,
            "cached": False,
        }
    return {
        "question": question,
        "answer": text,
        "citations": citations,
        "used_gemini": True,
        "cached": False,
    }


def handler(event: dict[str, Any], _context: Any = None) -> dict[str, Any]:
    method = _method(event)
    path = _path(event)
    if method == "OPTIONS":
        return _response(204, {})
    try:
        started = time.time()
        index = get_index()
        print(f"index_ready_s={time.time() - started:.2f}")
        if path in {"/", "/health"}:
            return _response(200, {"status": "ok", "service": "arxivlens-public", "papers": len(index.ids)})
        if path == "/stats":
            return _response(200, index.stats())
        if path == "/search":
            params = _query(event)
            query = (params.get("q") or "").strip()
            if not query:
                return _response(400, {"detail": "q is required"})
            results = index.hybrid_search(
                query,
                size=int(params.get("size") or 10),
                category=params.get("category") or None,
                subtopic=params.get("subtopic") or None,
                year=_int(params.get("year")),
                year_from=_int(params.get("year_from")),
                year_to=_int(params.get("year_to")),
            )
            return _response(200, {"query": query, "count": len(results), "results": results})
        if path.startswith("/paper/"):
            paper_id = urllib.parse.unquote(path[len("/paper/") :])
            paper = index.paper_detail(paper_id)
            if paper is None:
                return _response(404, {"detail": "paper not found"})
            return _response(200, paper)
        if path.startswith("/subtopics/"):
            category = urllib.parse.unquote(path[len("/subtopics/") :])
            payload = index.subtopics(category)
            if payload is None:
                return _response(404, {"detail": "category not found"})
            return _response(200, payload)
        if path == "/ask" and method == "POST":
            raw = event.get("body") or "{}"
            if event.get("isBase64Encoded"):
                import base64

                raw = base64.b64decode(raw).decode("utf-8")
            body = json.loads(raw)
            question = str(body.get("question") or "").strip()
            if len(question) < 3:
                return _response(400, {"detail": "question is required"})
            return _response(200, _ask(body))
        return _response(404, {"detail": "not found"})
    except Exception as exc:  # noqa: BLE001
        return _response(500, {"detail": str(exc)})
