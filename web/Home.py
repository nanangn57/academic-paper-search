"""Streamlit about page for the local clustered demo."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import httpx
import streamlit as st

_APP_ROOT = Path(__file__).resolve().parents[1]
if str(_APP_ROOT) not in sys.path:
    sys.path.insert(0, str(_APP_ROOT))

from web.categories import category_label
from web.layout import render_header

API_URL = os.getenv("API_URL", "http://localhost:8000")

st.set_page_config(page_title="About · arXivLens", layout="wide")
render_header("About")
st.title("About")
st.write(
    "Local demo over the clustered arXiv set: 560,865 papers in eight categories "
    "that already have Bisecting K-Means subtopics."
)
st.markdown(
    "- **Search:** hybrid BM25 + vector ranking, filters, paper detail, near-duplicates, and related papers\n"
    "- **Subtopics:** category explorer with treemap, UMAP map, yearly trends, keywords, and representative papers\n"
    "- **Ask:** retrieval plus Gemini free-tier answers with citations"
)
st.caption("Cloud hosting is deferred. This site runs on this machine at http://localhost:8501.")

try:
    health = httpx.get(f"{API_URL}/health", timeout=5.0)
    health.raise_for_status()
    stats = httpx.get(f"{API_URL}/stats", timeout=10.0)
    stats.raise_for_status()
    payload = stats.json()
    st.success(f"API status: {health.json().get('status', 'unknown')}")
    cols = st.columns(3)
    cols[0].metric("Clustered papers", f"{payload.get('papers', 0):,}")
    cols[1].metric("Categories", len(payload.get("categories") or []))
    cols[2].metric("Years", f"{payload.get('year_min')}–{payload.get('year_max')}")
    rows = payload.get("categories") or []
    if rows:
        display_rows = [
            {
                "category": category_label(row.get("category"), empty=""),
                "papers": row.get("papers"),
                "k": row.get("k"),
                "silhouette": row.get("silhouette"),
            }
            for row in rows
        ]
        st.dataframe(display_rows, hide_index=True, use_container_width=True)
except Exception as exc:  # noqa: BLE001
    st.error(f"API is not reachable at {API_URL}: {exc}")
