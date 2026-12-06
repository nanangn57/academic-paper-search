"""Shared page chrome for the local Streamlit demo."""

from __future__ import annotations

import streamlit as st

NAV_ITEMS = (
    ("About", "Home.py"),
    ("Search", "pages/1_Search.py"),
    ("Subtopics", "pages/2_Subtopics.py"),
    ("Ask", "pages/3_Ask.py"),
)


def render_header(active: str) -> None:
    st.markdown(
        """
        <style>
          [data-testid="stSidebar"],
          [data-testid="stSidebarCollapsedControl"],
          [data-testid="collapsedControl"],
          [data-testid="stSidebarNav"],
          [data-testid="stHeader"],
          header.stAppHeader {
            display: none !important;
          }
          [data-testid="stAppViewContainer"] > .main {
            margin-left: 0 !important;
          }
          .block-container {
            padding-top: 1.1rem !important;
            max-width: 1200px;
          }
          .arxivlens-brand {
            display: flex;
            align-items: center;
            min-height: 2.4rem;
            font-size: 1.2rem;
            font-weight: 700;
            color: #0b4f8a;
            letter-spacing: 0.01em;
          }
          div[data-testid="stHorizontalBlock"]:has(.arxivlens-nav-links) {
            position: sticky;
            top: 0;
            z-index: 1000;
            align-items: center;
            flex-wrap: nowrap !important;
            padding: 0.45rem 0 0.55rem;
            margin-bottom: 0.35rem;
            border-bottom: 1px solid #e2e8f0;
            background: #ffffff;
          }
          div[data-testid="stHorizontalBlock"]:has(.arxivlens-nav-links) > [data-testid="stColumn"] {
            min-width: 0 !important;
          }
          @media (max-width: 520px) {
            .arxivlens-brand {
              font-size: 1rem;
            }
            div[data-testid="stHorizontalBlock"]:has(.arxivlens-nav-links) {
              flex-wrap: wrap !important;
              row-gap: 0.45rem;
            }
            div[data-testid="stHorizontalBlock"]:has(.arxivlens-nav-links) > [data-testid="stColumn"]:first-child {
              flex: 1 1 100% !important;
              width: 100% !important;
              min-width: 100% !important;
            }
            div[data-testid="stHorizontalBlock"]:has(.arxivlens-nav-links) > [data-testid="stColumn"]:not(:first-child) {
              flex: 1 1 0 !important;
              width: auto !important;
              min-width: 0 !important;
            }
            div[data-testid="stHorizontalBlock"]:has(.arxivlens-nav-links) a[data-testid="stPageLink-NavLink"],
            div[data-testid="stHorizontalBlock"]:has(.arxivlens-nav-links) a[data-testid="stPageLink-NavLink"] p {
              min-height: 2rem;
              padding: 0.2rem 0.1rem;
              font-size: 0.74rem;
              white-space: nowrap;
              overflow: visible;
            }
          }
          div[data-testid="stHorizontalBlock"]:has(.arxivlens-nav-links) [data-testid="stPageLink"],
          div[data-testid="stHorizontalBlock"]:has(.arxivlens-nav-links) [data-testid="stPageLink"] a {
            width: 100% !important;
          }
          div[data-testid="stHorizontalBlock"]:has(.arxivlens-nav-links) a[data-testid="stPageLink-NavLink"] {
            display: flex !important;
            align-items: center;
            justify-content: center;
            min-height: 2.3rem;
            padding: 0.3rem 0.7rem;
            border-radius: 999px;
            text-decoration: none !important;
            font-weight: 600;
            background: #f1f5f9;
            color: #0f172a !important;
          }
          div[data-testid="stHorizontalBlock"]:has(.arxivlens-nav-links) a[data-testid="stPageLink-NavLink"] p {
            color: inherit !important;
          }
          div[data-testid="stHorizontalBlock"]:has(.arxivlens-nav-links) a[data-testid="stPageLink-NavLink"]:hover {
            background: #dbeafe;
          }
          div[data-testid="stHorizontalBlock"]:has(.arxivlens-nav-links) a[data-testid="stPageLink-NavLink"][disabled],
          div[data-testid="stHorizontalBlock"]:has(.arxivlens-nav-links) a[data-testid="stPageLink-NavLink"][disabled] * {
            background: #0b4f8a !important;
            color: #ffffff !important;
            opacity: 1 !important;
            pointer-events: none;
          }
        </style>
        """,
        unsafe_allow_html=True,
    )

    brand, *links = st.columns([2.2, 1, 1, 1, 1], gap="small")
    brand.markdown('<div class="arxivlens-brand">arXivLens</div>', unsafe_allow_html=True)
    for column, (label, path) in zip(links, NAV_ITEMS):
        with column:
            st.markdown('<div class="arxivlens-nav-links"></div>', unsafe_allow_html=True)
            st.page_link(path, label=label, disabled=label == active, use_container_width=True)
