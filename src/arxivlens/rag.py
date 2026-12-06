"""Retrieval-augmented answering with Gemini free tier."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import httpx

from src.arxivlens.config import GEMINI_API_KEY, GEMINI_MODEL, OUTPUTS_DIR
from src.arxivlens.search import hybrid_search

CACHE_PATH = OUTPUTS_DIR / "rag_cache.json"


def _cache() -> dict:
    if CACHE_PATH.exists():
        return json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    return {}


def _save_cache(cache: dict) -> None:
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    CACHE_PATH.write_text(json.dumps(cache, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _cache_key(question: str, category: str | None) -> str:
    payload = json.dumps({"q": question, "category": category, "model": GEMINI_MODEL}, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def answer_question(question: str, category: str | None = None, top_k: int = 6) -> dict:
    papers = hybrid_search(question, size=top_k, category=category)
    citations = [
        {"id": paper["id"], "title": paper.get("title"), "year": paper.get("year"), "primary_category": paper.get("primary_category")}
        for paper in papers
    ]
    if not GEMINI_API_KEY:
        return {
            "question": question,
            "answer": "Gemini free-tier key is not set. Retrieved papers are listed as citations.",
            "citations": citations,
            "used_gemini": False,
            "cached": False,
        }

    cache = _cache()
    key = _cache_key(question, category)
    if key in cache:
        cached = cache[key]
        cached["cached"] = True
        return cached

    context = "\n\n".join(
        f"ID: {paper['id']}\nTitle: {paper.get('title')}\nAbstract: {paper.get('abstract')}" for paper in papers
    )
    prompt = (
        "Answer the question using only the papers below. "
        "Cite paper IDs in square brackets. If the papers do not support an answer, say so.\n\n"
        f"Question: {question}\n\nPapers:\n{context}"
    )
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
    response = httpx.post(
        url,
        params={"key": GEMINI_API_KEY},
        json={"contents": [{"parts": [{"text": prompt}]}]},
        timeout=60.0,
    )
    response.raise_for_status()
    text = response.json()["candidates"][0]["content"]["parts"][0]["text"]
    result = {
        "question": question,
        "answer": text,
        "citations": citations,
        "used_gemini": True,
        "cached": False,
    }
    cache[key] = result
    _save_cache(cache)
    return result
