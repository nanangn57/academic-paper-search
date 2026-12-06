"""Class-based TF-IDF keywords and short subtopic names."""

from __future__ import annotations

import os
import re

import numpy as np
from sklearn.feature_extraction.text import CountVectorizer, ENGLISH_STOP_WORDS

ACADEMIC_STOPWORDS = {
    "paper",
    "papers",
    "propose",
    "proposed",
    "proposes",
    "proposing",
    "method",
    "methods",
    "approach",
    "approaches",
    "model",
    "models",
    "based",
    "using",
    "used",
    "use",
    "result",
    "results",
    "show",
    "shows",
    "shown",
    "novel",
    "new",
    "via",
    "toward",
    "towards",
    "also",
    "study",
    "studies",
    "work",
    "present",
    "presents",
    "presented",
    "framework",
    "performance",
}

ACRONYMS = {
    "3d": "3D",
    "ai": "AI",
    "cnn": "CNN",
    "gnn": "GNN",
    "gpu": "GPU",
    "iot": "IoT",
    "llm": "LLM",
    "llms": "LLMs",
    "mri": "MRI",
    "nlp": "NLP",
    "ood": "OOD",
    "qa": "QA",
    "rag": "RAG",
    "rl": "RL",
    "rnn": "RNN",
}

SMALL_WORDS = {"a", "an", "and", "for", "in", "of", "on", "the", "to", "with"}
GENERIC_NAME_TOKENS = {
    "algorithm",
    "algorithms",
    "data",
    "learning",
    "method",
    "methods",
    "model",
    "models",
    "paper",
    "problem",
    "problems",
    "system",
    "systems",
}
GENERIC_NAMES = {
    "deep learning",
    "language models",
    "large language",
    "large language models",
    "machine learning",
    "neural networks",
    "natural language models",
    "artificial intelligence",
}
TOKEN_RE = re.compile(r"[A-Za-z0-9]+")


def _stopwords() -> list[str]:
    return sorted(set(ENGLISH_STOP_WORDS) | ACADEMIC_STOPWORDS)


def _usable_term(term: str) -> bool:
    tokens = term.split()
    if not tokens:
        return False
    if len(tokens) != len(set(tokens)):
        return False
    if all(token in GENERIC_NAME_TOKENS for token in tokens):
        return False
    return True


def _normalize(text: str) -> str:
    return " ".join(TOKEN_RE.findall((text or "").lower().replace("-", " ")))


def _has_phrase(text: str, term: str) -> bool:
    hay = f" {_normalize(text)} "
    needle = f" {_normalize(term)} "
    return bool(needle.strip()) and needle in hay


def pretty_name(term: str) -> str:
    words = [tok for tok in TOKEN_RE.findall(term or "") if tok]
    pretty = []
    for idx, word in enumerate(words):
        lower = word.lower()
        if lower in ACRONYMS:
            pretty.append(ACRONYMS[lower])
        elif idx > 0 and lower in SMALL_WORDS:
            pretty.append(lower)
        else:
            pretty.append(lower.capitalize())
    return " ".join(pretty)[:80]


def ctfidf_keywords(texts: list[str], labels: np.ndarray, top_n: int = 8) -> dict[int, list[str]]:
    """Rank terms that are common in one cluster and uncommon in the others."""
    order = sorted({int(value) for value in labels})
    docs = []
    for lab in order:
        joined = " ".join(texts[i] for i, value in enumerate(labels) if int(value) == lab)
        docs.append(joined if joined.strip() else "paper")

    vectorizer = CountVectorizer(
        stop_words=_stopwords(),
        ngram_range=(1, 4),
        min_df=1,
        max_features=12000,
        token_pattern=r"(?u)\b\w\w+\b",
    )
    counts = vectorizer.fit_transform(docs).astype(np.float64)
    vocab = np.array(vectorizer.get_feature_names_out())
    class_totals = np.asarray(counts.sum(axis=1)).ravel()
    class_totals[class_totals == 0] = 1.0
    tf = counts.multiply(1.0 / class_totals[:, None])
    dfreq = np.asarray(counts.sum(axis=0)).ravel()
    dfreq[dfreq == 0] = 1.0
    avg_words = float(class_totals.mean())
    idf = np.log(1.0 + avg_words / dfreq)
    weights = tf.multiply(idf).tocsr()
    present = (counts > 0).astype(np.int32)
    cluster_df = np.asarray(present.sum(axis=0)).ravel()
    spread = cluster_df / max(len(order), 1)

    keywords: dict[int, list[str]] = {}
    for row, lab in enumerate(order):
        scores = weights[row].toarray().ravel()
        scores *= 1.0 - 0.7 * spread
        ranked = []
        for idx in np.argsort(scores)[::-1]:
            term = str(vocab[idx])
            if scores[idx] <= 0 or not _usable_term(term):
                continue
            n_words = term.count(" ") + 1
            boost = 1.0 if n_words == 1 else 1.55 if n_words == 2 else 1.85 if n_words == 3 else 2.0
            ranked.append((scores[idx] * boost, term))
        ranked.sort(reverse=True)

        cluster_texts = [_normalize(texts[i]) for i, value in enumerate(labels) if int(value) == lab]
        min_docs = max(12, int(0.004 * max(len(cluster_texts), 1)))
        picked: list[str] = []
        picked_tokens: set[str] = set()
        phrase_ranked = [item for item in ranked if " " in item[1]][:80]
        unigram_ranked = [item for item in ranked if " " not in item[1]][:40]
        for _, term in phrase_ranked + unigram_ranked:
            tokens = set(term.split())
            if any(term in existing for existing in picked):
                continue
            if picked and tokens <= picked_tokens and " " not in term:
                continue
            needle = f" {_normalize(term)} "
            hits = sum(1 for text in cluster_texts if needle in f" {text} ")
            needed = min_docs if " " in term else max(min_docs, int(0.02 * max(len(cluster_texts), 1)))
            if hits < needed:
                continue
            picked = [existing for existing in picked if existing not in term]
            picked.append(term)
            picked_tokens |= tokens
            if len(picked) >= top_n:
                break
        if len(picked) < top_n:
            for _, term in phrase_ranked + unigram_ranked:
                if term in picked or not _usable_term(term):
                    continue
                if any(term in existing for existing in picked):
                    continue
                needle = f" {_normalize(term)} "
                hits = sum(1 for text in cluster_texts if needle in f" {text} ")
                if hits < min_docs:
                    continue
                picked.append(term)
                if len(picked) >= top_n:
                    break
        if not picked:
            fallback = [str(vocab[idx]) for idx in np.argsort(weights[row].toarray().ravel())[::-1] if _usable_term(str(vocab[idx]))]
            picked = fallback[:top_n]
        keywords[int(lab)] = picked
    return keywords


def fallback_name(keywords: list[str], used: set[str] | None = None, titles: list[str] | None = None) -> str:
    used = used or set()
    phrases = [term for term in keywords if " " in term]
    candidates = phrases or list(keywords)
    title_text = " ".join(titles or [])
    matched = [term for term in candidates if titles and _has_phrase(title_text, term)]
    preferred = [term for term in candidates if 2 <= len(term.split()) <= 3]
    if matched:
        ordered = sorted(matched, key=lambda term: (-len(term.split()), candidates.index(term)))
    else:
        ordered = preferred or candidates
    specific = [term for term in ordered if _normalize(term) not in GENERIC_NAMES]
    if not specific:
        specific = [term for term in (preferred or candidates) if _normalize(term) not in GENERIC_NAMES]
    ordered = specific or ordered
    for term in ordered:
        completed = term
        for other in keywords:
            if other.startswith(term + " ") and len(other.split()) <= 5:
                completed = other
                break
        name = pretty_name(completed)
        if name.endswith(" Language"):
            name = f"{name} Models"
        if _normalize(name) in GENERIC_NAMES:
            continue
        if name and name.lower() not in used:
            return name
    if keywords:
        return pretty_name(keywords[0]) or "Subtopic"
    return "Subtopic"


def gemini_name(keywords: list[str], titles: list[str]) -> str | None:
    key = os.getenv("GEMINI_API_KEY", "")
    if not key:
        return None
    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    prompt = (
        "Give a specific 2-5 word academic subtopic name for these papers. "
        "Prefer the research problem or method family. "
        "Do not use generic words such as model, models, learning, data, method, or paper. "
        "Reply with the name only.\n"
        f"Keywords: {', '.join(keywords)}\n"
        f"Titles: {' | '.join(titles[:5])}"
    )
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    try:
        import httpx

        response = httpx.post(url, params={"key": key}, json={"contents": [{"parts": [{"text": prompt}]}]}, timeout=40.0)
        response.raise_for_status()
        text = response.json()["candidates"][0]["content"]["parts"][0]["text"]
        name = " ".join(text.split()).strip(" .")[:80]
        tokens = {tok.lower() for tok in TOKEN_RE.findall(name)}
        if not name or tokens <= GENERIC_NAME_TOKENS:
            return None
        return pretty_name(name) if name.islower() or name.isupper() else name
    except Exception:
        return None


def assign_names(keywords: dict[int, list[str]], representatives: dict[int, list[dict]]) -> dict[int, str]:
    names: dict[int, str] = {}
    used: set[str] = set()
    for lab in sorted(keywords):
        titles = [item.get("title") or "" for item in representatives.get(lab, [])]
        name = gemini_name(keywords.get(lab, []), titles) or fallback_name(keywords.get(lab, []), used, titles)
        if name.lower() in used:
            extra = fallback_name(keywords.get(lab, [])[1:], used | {name.lower()})
            name = extra if extra.lower() not in used else f"{name} {lab}"
        names[lab] = name
        used.add(name.lower())
    return names
