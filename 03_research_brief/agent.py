"""Live-grounded 1-page market research brief generator with strict citation validation."""

from __future__ import annotations

import argparse
import re
import sys
import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from ddgs import DDGS
from ddgs.exceptions import DDGSException
from pydantic import BaseModel, Field

# Ensure project root is importable when executed directly as `python 03_research_brief/agent.py`.
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from shared.llm_client import generate_structured  # noqa: E402

_LINK_RE = re.compile(r"\[([^\]]*)\]\(((?:[^()\s]+|\([^()\s]*\))*)\)")
_ATX_HEADING_RE = re.compile(r"^\s*#{1,6}\s+(.*)$")
_LIST_PREFIX_RE = re.compile(r"^\s*(?:[-*•]|\d+\.)\s+")
_STAT_HINT_RE = re.compile(
    r"(?:%|[$€£¥₹]|\b(?:USD|INR|EUR|GBP|Rs\.?|billion|million|trillion|crore|lakh)\b)",
    re.IGNORECASE,
)
_ABBREV_RE = re.compile(
    r"\b(?:U\.S|U\.K|e\.g|i\.e|vs|Rs|No|approx|est|Inc|Ltd|Corp|Co|Dr|Mr|Ms)\.",
    re.IGNORECASE,
)


class BriefValidationError(ValueError):
    """Raised when a generated market brief fails citation or URL grounding checks."""

    def __init__(
        self,
        errors: list[str],
        *,
        brief_markdown: str | None = None,
        snippets: list[dict[str, str]] | None = None,
    ) -> None:
        self.errors = errors
        self.brief_markdown = brief_markdown
        self.snippets = snippets or []
        message = "Market brief blocked by citation validator:\n- " + "\n- ".join(errors)
        super().__init__(message)


@dataclass(frozen=True)
class ValidationResult:
    """Result of filtering and verifying citations in a generated market brief."""

    is_valid: bool
    errors: list[str]
    checked_sentences: int
    cited_urls: list[str]
    filtered_brief: str = ""
    dropped_sentences: list[str] = field(default_factory=list)


class MarketBrief(BaseModel):
    """Structured schema for a concise 1-page market research brief."""

    headline: str = Field(
        description="Concise brief title summarizing the market topic."
    )
    executive_summary: str = Field(
        description="2-3 sentence executive summary grounded strictly in the provided snippets."
    )
    key_trends_and_metrics: list[str] = Field(
        min_length=3,
        max_length=5,
        description=(
            "3-5 concise bullet sentences covering key statistics, percentages, "
            "or currency figures, each with an inline [Source](URL) link."
        ),
    )
    drivers_and_risks: str = Field(
        description="2-3 sentences on growth drivers, policy factors, and market challenges."
    )
    outlook: str = Field(
        description="1-2 sentence market outlook grounded strictly in the provided snippets."
    )


def fetch_web_snippets(
    topic: str,
    max_results: int = 6,
    attempts: int = 2,
    retry_delay: float = 2.5,
) -> list[dict[str, str]]:
    """Fetch live web snippets and exact href URLs for the topic using DDGS."""
    cleaned_topic = topic.strip()
    if not cleaned_topic:
        raise ValueError("Market topic cannot be empty.")

    raw_results: list[dict[str, str]] = []
    last_error: Exception | None = None
    for attempt in range(attempts):
        try:
            if attempt == 0:
                raw_results = DDGS().text(cleaned_topic, max_results=max_results)
            else:
                raw_results = DDGS(timeout=15).text(cleaned_topic, max_results=max_results)
            if raw_results:
                break
        except DDGSException as exc:
            last_error = exc
        if attempt < attempts - 1:
            time.sleep(retry_delay)

    if not raw_results and last_error is not None:
        raise last_error

    snippets: list[dict[str, str]] = []
    organic_snippets: list[dict[str, str]] = []
    for item in raw_results or []:
        href = str(item.get("href") or "").strip()
        body = str(item.get("body") or "").strip()
        title = str(item.get("title") or "").strip()
        if href and body:
            entry = {"title": title, "href": href, "body": body}
            snippets.append(entry)
            if "bing.com/aclick" not in href.lower():
                organic_snippets.append(entry)

    selected = organic_snippets or snippets
    if not selected:
        raise RuntimeError(f"No live web snippets returned by DDGS for topic: {cleaned_topic!r}")
    return selected


def _build_prompt(snippets: list[dict[str, str]], validation_errors: list[str] | None = None) -> str:
    """Build the LLM prompt containing only the retrieved DDGS snippets and exact URLs."""
    source_blocks = []
    for idx, item in enumerate(snippets, start=1):
        source_blocks.append(
            f"[Snippet {idx}]\n"
            f"Title: {item['title']}\n"
            f"URL: {item['href']}\n"
            f"Snippet: {item['body']}"
        )
    sources_text = "\n\n".join(source_blocks)

    prompt = (
        "Using ONLY the retrieved web snippets and exact URLs below, generate a concise 1-page market brief.\n\n"
        "STRICT RULES:\n"
        "1. Rely exclusively on the facts, figures, and URLs provided below. Do not invent any statistics or URLs.\n"
        "2. Every sentence containing ANY number, digit, statistic, percentage, currency figure, or year "
        "MUST include at least one inline Markdown link formatted exactly as [Source](URL) using an exact URL from below.\n"
        "3. Every cited URL must match one of the exact URL strings listed below character-for-character.\n"
        "4. If a sentence does not have a verifiable source URL below, do not include any numbers in that sentence.\n"
        "5. Keep the brief crisp and 1-page in length (~200-350 words total).\n\n"
        f"RETRIEVED SOURCES:\n{sources_text}"
    )

    if validation_errors:
        error_text = "\n".join(f"- {err}" for err in validation_errors)
        prompt += (
            "\n\nPREVIOUS OUTPUT FAILED VALIDATION. FIX EVERY ISSUE BELOW:\n"
            f"{error_text}"
        )

    return prompt


def render_brief_markdown(brief: MarketBrief) -> str:
    """Render a structured MarketBrief into clean 1-page Markdown."""
    bullets = "\n".join(f"- {item.strip()}" for item in brief.key_trends_and_metrics if item.strip())
    sections = [
        f"# {brief.headline.strip()}",
        "",
        "## Executive Summary",
        brief.executive_summary.strip(),
        "",
        "## Key Metrics & Market Trends",
        bullets,
        "",
        "## Growth Drivers & Challenges",
        brief.drivers_and_risks.strip(),
        "",
        "## Market Outlook",
        brief.outlook.strip(),
    ]
    return "\n".join(sections).strip() + "\n"


def _split_line_into_sentences(line: str) -> list[str]:
    """Split a paragraph or bullet line into sentences without breaking URLs or decimals."""
    placeholders: dict[str, str] = {}

    def _replace_link(match: re.Match[str]) -> str:
        token = f"__MDLINK_{len(placeholders)}__"
        placeholders[token] = match.group(0)
        return token

    protected = _LINK_RE.sub(_replace_link, line)
    protected = _ABBREV_RE.sub(lambda m: m.group(0).replace(".", "__DOT__"), protected)
    protected = re.sub(r"(?<=\d)\.(?=\d)", "__DEC__", protected)

    raw_parts = re.split(r"(?<=[.!?])\s+", protected)
    sentences: list[str] = []
    for part in raw_parts:
        restored = part.replace("__DEC__", ".").replace("__DOT__", ".")
        for token, original_link in placeholders.items():
            restored = restored.replace(token, original_link)
        cleaned = restored.strip()
        if cleaned:
            sentences.append(cleaned)
    return sentences


def _sentence_passes_citation_check(
    sentence: str,
    valid_url_set: set[str],
) -> tuple[bool, str | None]:
    """Return (True, None) if sentence passes URL and numeric citation rules."""
    links_in_sentence = _LINK_RE.findall(sentence)
    for _, raw_url in links_in_sentence:
        url = raw_url.strip()
        if not url or url not in valid_url_set:
            return False, f"Dropped sentence with unverified URL {url!r}: {sentence!r}"

    text_without_links = _LINK_RE.sub("", sentence)
    has_number = bool(re.search(r"\d", text_without_links))
    if has_number and not links_in_sentence:
        return False, f"Dropped sentence with uncited number: {sentence!r}"

    return True, None


def _drop_empty_sections(lines: list[str]) -> str:
    """Remove orphaned subheadings (## ...) whose content was entirely filtered out."""
    cleaned: list[str] = []
    idx = 0
    while idx < len(lines):
        line = lines[idx]
        heading_match = _ATX_HEADING_RE.match(line.strip())
        if heading_match and line.lstrip().startswith("##"):
            lookahead = idx + 1
            while lookahead < len(lines) and not lines[lookahead].strip():
                lookahead += 1
            if lookahead >= len(lines) or lines[lookahead].lstrip().startswith("#"):
                idx += 1
                continue
        cleaned.append(line)
        idx += 1

    text = "\n".join(cleaned)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return f"{text}\n" if text else ""


def validate_brief(
    brief_markdown: str,
    allowed_urls: Iterable[str],
) -> ValidationResult:
    """Filter out any sentence with an uncited number or unverified URL and return clean Markdown."""
    valid_url_set = {url.strip() for url in allowed_urls if url and url.strip()}
    dropped: list[str] = []
    checked_sentences = 0
    kept_lines: list[str] = []

    for raw_line in brief_markdown.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            kept_lines.append("")
            continue
        if re.fullmatch(r"[-*_]{3,}", stripped):
            kept_lines.append(stripped)
            continue

        heading_match = _ATX_HEADING_RE.match(stripped)
        if heading_match:
            heading_text = heading_match.group(1).strip()
            has_links = bool(_LINK_RE.findall(heading_text))
            has_stat = bool(_STAT_HINT_RE.search(_LINK_RE.sub("", heading_text)))
            if has_links or has_stat:
                checked_sentences += 1
                passed, reason = _sentence_passes_citation_check(heading_text, valid_url_set)
                if not passed:
                    if reason:
                        dropped.append(reason)
                    continue
            kept_lines.append(stripped)
            continue

        list_match = _LIST_PREFIX_RE.match(stripped)
        prefix = list_match.group(0) if list_match else ""
        body = stripped[len(prefix) :] if list_match else stripped

        kept_sentences: list[str] = []
        for sentence in _split_line_into_sentences(body):
            checked_sentences += 1
            passed, reason = _sentence_passes_citation_check(sentence, valid_url_set)
            if passed:
                kept_sentences.append(sentence)
            elif reason:
                dropped.append(reason)

        if kept_sentences:
            kept_lines.append(f"{prefix}{' '.join(kept_sentences)}")

    filtered_brief = _drop_empty_sections(kept_lines)
    cited_urls = [raw_url.strip() for _, raw_url in _LINK_RE.findall(filtered_brief) if raw_url.strip()]

    return ValidationResult(
        is_valid=True,
        errors=dropped,
        checked_sentences=checked_sentences,
        cited_urls=cited_urls,
        filtered_brief=filtered_brief,
        dropped_sentences=dropped,
    )


def generate_research_brief(
    topic: str,
    *,
    max_results: int = 6,
    max_retries: int = 1,
) -> tuple[str, list[dict[str, str]], ValidationResult]:
    """Fetch DDGS snippets, generate a 1-page brief, and strip any unverified sentences."""
    snippets = fetch_web_snippets(topic, max_results=max_results)
    allowed_urls = [item["href"] for item in snippets]

    system_instruction = (
        "You are a factual market research analyst. You write concise 1-page market briefs "
        "using ONLY the provided web snippets and URLs. Every sentence containing any number, "
        "statistic, percentage, or currency figure MUST include an inline Markdown link [Source](URL) "
        "matching one of the exact provided URLs."
    )

    last_errors: list[str] | None = None
    best_brief = ""
    best_validation: ValidationResult | None = None

    for attempt in range(max_retries + 1):
        prompt = _build_prompt(snippets, validation_errors=last_errors)
        brief_model = generate_structured(
            prompt=prompt,
            schema=MarketBrief,
            system_instruction=system_instruction,
        )
        brief_markdown = render_brief_markdown(brief_model)
        validation = validate_brief(brief_markdown, allowed_urls)
        best_brief = validation.filtered_brief or brief_markdown
        best_validation = validation

        if validation.filtered_brief.strip() and not validation.dropped_sentences:
            return validation.filtered_brief, snippets, validation

        # If every body sentence was stripped, retry once with feedback; otherwise return clean filtered brief.
        has_body_content = any(
            line.strip() and not line.lstrip().startswith("#")
            for line in validation.filtered_brief.splitlines()
        )
        if has_body_content or attempt >= max_retries:
            return validation.filtered_brief, snippets, validation
        last_errors = validation.dropped_sentences

    assert best_validation is not None
    return best_brief, snippets, best_validation


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate a citation-verified 1-page market brief from live DDGS snippets."
    )
    parser.add_argument(
        "topic",
        nargs="?",
        help="Market topic string (e.g., 'India EV Market 2026').",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint accepting only a market topic string."""
    args = _parse_args(argv)
    topic = (args.topic or "").strip()
    if not topic:
        topic = input("Enter market topic: ").strip()

    brief_markdown, _, validation = generate_research_brief(topic)
    print(brief_markdown)
    print(
        f"[Validated: {validation.checked_sentences} sentences checked, "
        f"{len(validation.cited_urls)} citations verified]"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
