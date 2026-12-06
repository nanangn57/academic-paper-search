from __future__ import annotations

import os
import re
import sys
from pathlib import Path

import httpx
import streamlit as st

_APP_ROOT = Path(__file__).resolve().parents[2]
if str(_APP_ROOT) not in sys.path:
    sys.path.insert(0, str(_APP_ROOT))

from web.categories import FILTER_CATEGORIES, category_label
from web.layout import render_header

API_URL = os.getenv("API_URL", "http://localhost:8000")
CATEGORIES = FILTER_CATEGORIES
PAPER_ID = re.compile(r"\b(\d{4}\.\d{4,5}(?:v\d+)?|[a-z\-]+(?:\.[A-Za-z]{2})?/\d{7})\b")

st.set_page_config(page_title="Ask · arXivLens", layout="wide")
render_header("Ask")
st.markdown(
    """
    <style>
      .ask-panel-empty {
        color: #475569;
        border: 1px solid #e2e8f0;
        border-radius: 12px;
        padding: 1rem 1.1rem;
        background: #f8fafc;
      }
      div[data-testid="stColumn"]:has(.ask-detail-anchor) {
        position: sticky;
        top: 4.8rem;
        align-self: flex-start;
        max-height: calc(100vh - 5.5rem);
        overflow: auto;
      }
    </style>
    """,
    unsafe_allow_html=True,
)
st.title("Ask")
st.caption("Answers use papers from the clustered set only.")

if "ask_payload" not in st.session_state:
    st.session_state.ask_payload = None
if "ask_selected_id" not in st.session_state:
    st.session_state.ask_selected_id = None

question = st.text_area("Question", value="What is machine unlearning?")
category = st.selectbox(
    "Optional primary category",
    CATEGORIES,
    format_func=category_label,
)
if st.button("Ask"):
    body = {"question": question, "top_k": 6}
    if category:
        body["category"] = category
    try:
        response = httpx.post(f"{API_URL}/ask", json=body, timeout=90.0)
        response.raise_for_status()
        st.session_state.ask_payload = response.json()
        st.session_state.ask_selected_id = None
    except Exception as exc:  # noqa: BLE001
        st.error(f"Ask failed: {exc}")


def arxiv_url(paper_id: str) -> str:
    return f"https://arxiv.org/abs/{paper_id}"


def linkify_answer(text: str) -> str:
    def replace(match: re.Match[str]) -> str:
        paper_id = match.group(1)
        return f"[{paper_id}]({arxiv_url(paper_id)})"

    return PAPER_ID.sub(replace, text or "")


def render_paper_detail(paper_id: str) -> None:
    try:
        detail = httpx.get(f"{API_URL}/paper/{paper_id}", timeout=60.0)
        detail.raise_for_status()
        paper = detail.json()
    except Exception as exc:  # noqa: BLE001
        st.error(f"Could not load paper: {exc}")
        return

    if st.button("Close paper", key="ask-close-paper"):
        st.session_state.ask_selected_id = None
        st.rerun()
    st.subheader(paper.get("title") or paper_id)
    st.write(f"{paper.get('id')} · {paper.get('year')} · {category_label(paper.get('primary_category'), empty='')}")
    if paper.get("subtopic_label"):
        st.caption(f"Subtopic: {paper['subtopic_label']}")
    if paper.get("authors"):
        st.write(paper.get("authors"))
    st.write(paper.get("abstract") or "")
    st.markdown(f"[Open on arXiv]({arxiv_url(str(paper.get('id') or paper_id))})")

    st.markdown("**Possible duplicates**")
    dups = paper.get("duplicates") or []
    if not dups:
        st.info("No near-duplicate with Jaccard ≥ 0.8 inside the clustered set.")
    for dup in dups:
        st.markdown(f"[{dup['id']}]({arxiv_url(dup['id'])}) · Jaccard {dup['jaccard']:.3f}")
        if st.button("Open duplicate", key=f"ask-dup-{paper_id}-{dup['id']}"):
            st.session_state.ask_selected_id = dup["id"]
            st.rerun()

    st.markdown("**Related papers**")
    related = paper.get("related") or []
    if not related:
        st.info("No related papers returned.")
    for item in related:
        related_id = item.get("id")
        st.markdown(f"[{related_id}]({arxiv_url(related_id)}) · {item.get('title')}")
        if st.button("Open related", key=f"ask-rel-{paper_id}-{related_id}"):
            st.session_state.ask_selected_id = related_id
            st.rerun()


payload = st.session_state.get("ask_payload")
if payload:
    st.markdown("### Answer")
    st.markdown(linkify_answer(payload.get("answer") or ""))
    if not payload.get("used_gemini"):
        st.info("Gemini free-tier key is not configured, so only retrieved papers are shown.")

    citations_col, detail_col = st.columns([1, 1.15], gap="large")
    selected_id = st.session_state.get("ask_selected_id")

    with citations_col:
        st.markdown("### Citations")
        st.caption("Each reference links to the paper. Open it to see the local details.")
        for item in payload.get("citations") or []:
            paper_id = item.get("id")
            with st.container(border=True):
                if paper_id == selected_id:
                    st.caption("Now viewing")
                st.markdown(f"**{item.get('title') or paper_id}**")
                st.markdown(
                    f"[{paper_id}]({arxiv_url(paper_id)}) · {item.get('year')} · {category_label(item.get('primary_category'), empty='')}"
                )
                label = "Viewing" if paper_id == selected_id else "Open paper"
                if st.button(label, key=f"ask-open-{paper_id}", disabled=paper_id == selected_id):
                    st.session_state.ask_selected_id = paper_id
                    st.rerun()

    with detail_col:
        st.markdown('<div class="ask-detail-anchor"></div>', unsafe_allow_html=True)
        st.markdown("### Paper detail")
        with st.container(border=True):
            if selected_id:
                render_paper_detail(selected_id)
            else:
                st.markdown(
                    '<div class="ask-panel-empty">Open a citation to see the abstract, '
                    "duplicates, and related papers.</div>",
                    unsafe_allow_html=True,
                )
