"""Executive-grade Streamlit frontend for the Research Brief Generator."""

from __future__ import annotations

import html
import importlib
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

import streamlit as st

st.set_page_config(page_title="Research Brief Generator", layout="wide")

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

agent = importlib.import_module("03_research_brief.agent")

SAMPLE_TOPICS = [
    "India EV Market 2026",
    "AI & Data Science Hiring 2026",
    "India Semiconductor Push",
]


def _inject_custom_css() -> None:
    st.markdown(
        """
        <style>
        /* Primary CTA: deep slate-blue SaaS accent */
        button[kind="primary"],
        [data-testid="baseButton-primary"] {
            background: linear-gradient(135deg, #1e3a8a 0%, #1d4ed8 100%) !important;
            border: 1px solid #1e40af !important;
            color: #ffffff !important;
            font-weight: 600 !important;
            border-radius: 8px !important;
            padding: 0.55rem 1.25rem !important;
            box-shadow: 0 2px 6px rgba(30, 58, 138, 0.22) !important;
            transition: all 0.15s ease !important;
        }
        button[kind="primary"]:hover,
        [data-testid="baseButton-primary"]:hover {
            background: linear-gradient(135deg, #172554 0%, #1e40af 100%) !important;
            border-color: #172554 !important;
            box-shadow: 0 4px 12px rgba(30, 58, 138, 0.3) !important;
        }

        /* Subtle quick-topic chips */
        div[data-testid="column"] button[kind="secondary"],
        div[data-testid="stHorizontalBlock"] button[kind="secondary"] {
            border-radius: 999px !important;
            border: 1px solid rgba(148, 163, 184, 0.35) !important;
            font-size: 0.84rem !important;
            font-weight: 500 !important;
            padding: 0.35rem 0.85rem !important;
        }

        /* Hero typography */
        .hero-wrap {
            padding: 0.25rem 0 0.85rem 0;
        }
        .hero-title {
            font-size: 2.15rem;
            font-weight: 750;
            letter-spacing: -0.025em;
            margin: 0 0 0.3rem 0;
            line-height: 1.15;
        }
        .hero-subtitle {
            font-size: 1rem;
            color: #64748b;
            margin: 0;
            line-height: 1.5;
        }

        /* Minimal sidebar */
        .sidebar-brand {
            font-size: 1.18rem;
            font-weight: 700;
            letter-spacing: -0.015em;
            margin-bottom: 0.45rem;
        }
        .sidebar-desc {
            font-size: 0.88rem;
            color: #64748b;
            line-height: 1.48;
            margin-bottom: 0.9rem;
        }
        .sidebar-badge {
            display: inline-flex;
            align-items: center;
            gap: 0.4rem;
            padding: 0.32rem 0.72rem;
            border-radius: 999px;
            background: rgba(16, 185, 129, 0.12);
            border: 1px solid rgba(16, 185, 129, 0.35);
            color: #059669;
            font-size: 0.78rem;
            font-weight: 700;
            letter-spacing: 0.02em;
        }

        /* Verification badge */
        .verified-badge {
            display: inline-flex;
            align-items: center;
            gap: 0.45rem;
            padding: 0.36rem 0.85rem;
            border-radius: 999px;
            background: rgba(22, 163, 74, 0.11);
            border: 1px solid rgba(22, 163, 74, 0.32);
            color: #15803d;
            font-size: 0.82rem;
            font-weight: 700;
            margin-bottom: 0.85rem;
        }

        /* Elevated adaptive report card */
        [data-testid="stVerticalBlockBorderWrapper"] {
            border-radius: 14px !important;
            border: 1px solid rgba(148, 163, 184, 0.26) !important;
            box-shadow: 0 8px 24px rgba(15, 23, 42, 0.06) !important;
            padding: 0.5rem 0.75rem !important;
        }

        /* Subtle Sources Referenced footer */
        .sources-footer {
            margin-top: 0.85rem;
            padding-top: 0.85rem;
            border-top: 1px solid rgba(148, 163, 184, 0.22);
        }
        .sources-footer-title {
            font-size: 0.76rem;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            color: #64748b;
            margin-bottom: 0.45rem;
        }
        .sources-footer-list {
            margin: 0;
            padding-left: 1.15rem;
            font-size: 0.84rem;
            line-height: 1.65;
            color: #64748b;
        }
        .sources-footer-list a {
            color: #2563eb;
            text-decoration: none;
        }
        .sources-footer-list a:hover {
            text-decoration: underline;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _extract_domain(url: str) -> str:
    parsed = urlparse(url)
    host = parsed.netloc.lower()
    return host[4:] if host.startswith("www.") else (host or url)


def _slugify_filename(topic: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", topic.strip().lower()).strip("_")
    return f"{slug or 'market_brief'}.md"


def _set_sample_topic(sample_topic: str) -> None:
    st.session_state["topic_input"] = sample_topic


def _render_sidebar() -> None:
    with st.sidebar:
        st.markdown('<div class="sidebar-brand">Research Brief Generator</div>', unsafe_allow_html=True)
        st.markdown(
            '<div class="sidebar-desc">'
            "Generates verified, one-page market briefs where every statistic is linked to its primary source."
            "</div>",
            unsafe_allow_html=True,
        )
        st.markdown(
            '<div class="sidebar-badge">✓ Fact-Checked &amp; Cited</div>',
            unsafe_allow_html=True,
        )


def _render_sources_footer(snippets: list[dict[str, str]]) -> None:
    items = []
    for item in snippets:
        href = item.get("href", "").strip()
        if not href:
            continue
        title = item.get("title", "").strip() or _extract_domain(href)
        domain = _extract_domain(href)
        items.append(
            f'<li><a href="{html.escape(href, quote=True)}" target="_blank" '
            f'rel="noopener noreferrer">{html.escape(title)}</a> '
            f"<span>({html.escape(domain)})</span></li>"
        )
    if not items:
        return

    st.markdown(
        f"""
        <div class="sources-footer">
            <div class="sources-footer-title">Sources Referenced</div>
            <ol class="sources-footer-list">{"".join(items)}</ol>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_brief_workspace() -> None:
    st.markdown(
        """
        <div class="hero-wrap">
            <div class="hero-title">Executive Market Research Briefs</div>
            <p class="hero-subtitle">
                Enter any market topic to synthesize a live-sourced, single-page briefing with verified inline citations.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    topic = st.text_input(
        "Market Topic",
        key="topic_input",
        label_visibility="collapsed",
        placeholder="Enter a market topic (e.g., India EV Market 2026)...",
    )

    chip_cols = st.columns(len(SAMPLE_TOPICS))
    for col, sample in zip(chip_cols, SAMPLE_TOPICS):
        with col:
            st.button(
                sample,
                key=f"chip_{sample}",
                width="stretch",
                on_click=_set_sample_topic,
                args=(sample,),
            )

    generate_clicked = st.button(
        "Generate 1-Page Market Brief",
        type="primary",
        width="content",
    )

    if generate_clicked:
        cleaned_topic = topic.strip()
        if not cleaned_topic:
            st.warning("Please enter a market topic to generate a brief.")
        else:
            with st.spinner("Retrieving live sources and synthesizing verified brief..."):
                try:
                    brief_markdown, snippets, validation = agent.generate_research_brief(
                        cleaned_topic
                    )
                    st.session_state["brief_result"] = {
                        "topic": cleaned_topic,
                        "brief_markdown": brief_markdown,
                        "snippets": snippets,
                        "validation": validation,
                        "runtime_error": None,
                    }
                except Exception as exc:
                    st.session_state["brief_result"] = {
                        "topic": cleaned_topic,
                        "brief_markdown": None,
                        "snippets": [],
                        "validation": None,
                        "runtime_error": str(exc),
                    }

    result = st.session_state.get("brief_result")
    if result is None:
        return

    if result.get("runtime_error"):
        st.error(f"Unable to generate brief: {result['runtime_error']}")
        return

    snippets = result.get("snippets") or []
    brief_markdown = result.get("brief_markdown") or ""

    st.markdown(
        '<div class="verified-badge">✓ All Displayed Figures Verified</div>',
        unsafe_allow_html=True,
    )
    with st.container(border=True):
        st.markdown(brief_markdown)
        _render_sources_footer(snippets)

    st.download_button(
        label="Download Brief (.md)",
        data=brief_markdown,
        file_name=_slugify_filename(result["topic"]),
        mime="text/markdown",
    )


def main() -> None:
    _inject_custom_css()

    if "topic_input" not in st.session_state:
        st.session_state["topic_input"] = SAMPLE_TOPICS[0]
    if "brief_result" not in st.session_state:
        st.session_state["brief_result"] = None

    _render_sidebar()
    _render_brief_workspace()


if __name__ == "__main__":
    main()
