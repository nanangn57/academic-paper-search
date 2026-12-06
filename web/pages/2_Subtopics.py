from __future__ import annotations

import os
import sys
from pathlib import Path

import httpx
import pandas as pd
import plotly.express as px
import streamlit as st

_APP_ROOT = Path(__file__).resolve().parents[2]
if str(_APP_ROOT) not in sys.path:
    sys.path.insert(0, str(_APP_ROOT))

from web.categories import SUBTOPIC_CATEGORIES, category_label
from web.layout import render_header

API_URL = os.getenv("API_URL", "http://localhost:8000")
CATEGORIES = SUBTOPIC_CATEGORIES

st.set_page_config(page_title="Subtopics · arXivLens", layout="wide")
render_header("Subtopics")
st.title("Subtopics")
st.caption("Bisecting K-Means subtopics for the eight clustered categories.")
category = st.selectbox("Category", CATEGORIES, format_func=lambda value: category_label(value, empty=""))

try:
    response = httpx.get(f"{API_URL}/subtopics/{category}", timeout=60.0)
    response.raise_for_status()
    payload = response.json()
except Exception as exc:  # noqa: BLE001
    st.error(f"Could not load subtopics: {exc}")
    st.stop()

st.caption(f"{payload.get('papers')} papers · k={payload.get('k')} · silhouette={payload.get('best_silhouette')}")

treemap_rows = []
total_papers = sum(int(item.get("papers") or 0) for item in payload.get("subtopics", [])) or 1
for item in payload.get("subtopics", []):
    papers = int(item.get("papers") or 0)
    pct = 100.0 * papers / total_papers
    name = item.get("name") or "Subtopic"
    treemap_rows.append(
        {
            "subtopic": name,
            "label": f"{name}, {pct:.2f}%",
            "papers": papers,
            "pct": pct,
        }
    )
if treemap_rows:
    treemap_df = pd.DataFrame(treemap_rows).sort_values("papers", ascending=False)
    fig = px.treemap(
        treemap_df,
        path=["label"],
        values="papers",
        color="subtopic",
        custom_data=["pct", "papers"],
        title=f"{category_label(category, empty='')} papers by subtopic",
    )
    fig.update_traces(
        textinfo="label",
        textfont_size=15,
        marker=dict(line=dict(width=2, color="white")),
        hovertemplate="%{label}<br>%{customdata[1]} papers<extra></extra>",
    )
    fig.update_layout(margin=dict(t=48, l=0, r=0, b=0), showlegend=False)
    st.plotly_chart(fig, use_container_width=True)

umap = pd.DataFrame(payload.get("umap") or [])
if not umap.empty:
    year_min = int(umap["year"].min())
    year_max = int(umap["year"].max())
    year_cut = st.slider("Show papers up to year", year_min, year_max, year_max)
    shown = umap[umap["year"] <= year_cut]
    scatter = px.scatter(
        shown,
        x="x",
        y="y",
        color="subtopic_label",
        hover_data=["id", "year"],
        title=f"{category_label(category, empty='')} subtopic map",
        opacity=0.78,
    )
    scatter.update_traces(marker=dict(size=6, line=dict(width=0)))
    scatter.update_layout(legend_title_text="Subtopic")
    st.caption("Each point is a paper. Nearby points have similar embeddings.")
    st.plotly_chart(scatter, use_container_width=True)

trends = pd.DataFrame(payload.get("trends") or [])
if not trends.empty:
    line = px.line(trends, x="year", y="papers", color="subtopic_label", title="Papers per subtopic per year")
    st.plotly_chart(line, use_container_width=True)

for item in payload.get("subtopics", []):
    with st.expander(f"{item.get('name')} · {item.get('papers')} papers"):
        st.write("Keywords: " + ", ".join(item.get("keywords") or []))
        for paper in item.get("representatives") or []:
            st.write(f"{paper.get('id')} · {paper.get('title')}")
