from __future__ import annotations

import os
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

st.set_page_config(page_title="Search · arXivLens", layout="wide")
render_header("Search")
st.markdown(
    """
    <style>
      .search-panel {
        border: 1px solid #e2e8f0;
        border-radius: 12px;
        padding: 1rem 1.1rem 0.85rem;
        background: #f8fafc;
      }
      .search-panel-empty {
        color: #475569;
      }
      div[data-testid="stVerticalBlockBorderWrapper"]:has(.result-selected) {
        border-color: #0b4f8a !important;
        box-shadow: 0 0 0 1px #0b4f8a inset;
      }
      div[data-testid="stColumn"]:has(.search-detail-anchor) {
        position: sticky;
        top: 4.8rem;
        align-self: flex-start;
        max-height: calc(100vh - 5.5rem);
        overflow: auto;
      }
      div[data-testid="stColumn"]:has(.search-detail-anchor) button {
        white-space: nowrap;
      }
    </style>
    """,
    unsafe_allow_html=True,
)
st.title("Search")
st.caption("Results stay inside the 560,865 clustered papers. Near-duplicates remain visible.")

with st.form("search"):
    query = st.text_input("Query", value="machine unlearning")
    category = st.selectbox("Primary category", CATEGORIES, format_func=category_label)
    cols = st.columns(3)
    subtopic = cols[0].text_input("Subtopic label", value="")
    year_from = cols[1].number_input("Year from", min_value=1991, max_value=2026, value=1991)
    year_to = cols[2].number_input("Year to", min_value=1991, max_value=2026, value=2026)
    size = st.slider("Results", 5, 20, 10)
    submitted = st.form_submit_button("Search")

if "selected_id" not in st.session_state:
    st.session_state.selected_id = None

if submitted:
    params = {"q": query, "size": size, "year_from": int(year_from), "year_to": int(year_to)}
    if category:
        params["category"] = category
    if subtopic.strip():
        params["subtopic"] = subtopic.strip()
    try:
        response = httpx.get(f"{API_URL}/search", params=params, timeout=60.0)
        response.raise_for_status()
        st.session_state.search_payload = response.json()
        st.session_state.selected_id = None
    except Exception as exc:  # noqa: BLE001
        st.error(f"Search failed: {exc}")


def render_paper_detail(paper_id: str) -> None:
    try:
        detail = httpx.get(f"{API_URL}/paper/{paper_id}", timeout=60.0)
        detail.raise_for_status()
        paper = detail.json()
    except Exception as exc:  # noqa: BLE001
        st.error(f"Could not load paper: {exc}")
        return

    if st.button("Close paper", key="close-paper-detail"):
        st.session_state.selected_id = None
        st.rerun()
    st.subheader(paper.get("title") or paper_id)
    st.write(f"{paper.get('id')} · {paper.get('year')} · {category_label(paper.get('primary_category'), empty='')}")
    if paper.get("subtopic_label"):
        st.caption(f"Subtopic: {paper['subtopic_label']}")
    if paper.get("authors"):
        st.write(paper.get("authors"))
    st.write(paper.get("abstract") or "")
    st.markdown(f"[Open on arXiv](https://arxiv.org/abs/{paper.get('id')})")

    st.markdown("**Possible duplicates**")
    dups = paper.get("duplicates") or []
    if not dups:
        st.info("No near-duplicate with Jaccard ≥ 0.8 inside the clustered set.")
    for dup in dups:
        st.write(f"{dup['id']} · Jaccard {dup['jaccard']:.3f}")
        if st.button("Open duplicate", key=f"dup-{paper_id}-{dup['id']}"):
            st.session_state.selected_id = dup["id"]
            st.rerun()

    st.markdown("**Related papers**")
    related = paper.get("related") or []
    if not related:
        st.info("No related papers returned.")
    for item in related:
        st.write(f"{item.get('id')} · {item.get('title')}")
        if st.button("Open related", key=f"rel-{paper_id}-{item.get('id')}"):
            st.session_state.selected_id = item["id"]
            st.rerun()


payload = st.session_state.get("search_payload")
if payload:
    st.caption(f"{payload.get('count', 0)} results. Open a paper to inspect it beside the list.")
    results_col, detail_col = st.columns([1, 1.15], gap="large")

    with results_col:
        st.subheader("Results")
        selected_id = st.session_state.get("selected_id")
        for item in payload.get("results", []):
            paper_id = item["id"]
            with st.container(border=True):
                if paper_id == selected_id:
                    st.markdown('<div class="result-selected"></div>', unsafe_allow_html=True)
                    st.caption("Now viewing")
                st.markdown(f"**{item.get('title') or paper_id}**")
                st.write(
                    f"{paper_id} · {item.get('year')} · {category_label(item.get('primary_category'), empty='')} · "
                    f"RRF {item.get('rrf_score', 0):.4f}"
                )
                if item.get("subtopic_label"):
                    st.caption(f"Subtopic: {item['subtopic_label']}")
                abstract = item.get("abstract") or ""
                st.write((abstract[:280] + "...") if len(abstract) > 280 else abstract)
                label = "Viewing" if paper_id == selected_id else "Open paper"
                if st.button(label, key=f"open-{paper_id}", disabled=paper_id == selected_id):
                    st.session_state.selected_id = paper_id
                    st.rerun()

    with detail_col:
        st.markdown('<div class="search-detail-anchor"></div>', unsafe_allow_html=True)
        st.subheader("Paper detail")
        selected = st.session_state.get("selected_id")
        with st.container(border=True):
            if selected:
                render_paper_detail(selected)
            else:
                st.markdown(
                    '<div class="search-panel search-panel-empty">Open a paper from the results. '
                    "The abstract, duplicates, and related papers appear here.</div>",
                    unsafe_allow_html=True,
                )
