"""Unit tests for the research brief agent and sentence-filtering validator."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
AGENT_PATH = PROJECT_ROOT / "03_research_brief" / "agent.py"

spec = importlib.util.spec_from_file_location("research_brief_agent", AGENT_PATH)
assert spec and spec.loader
agent = importlib.util.module_from_spec(spec)
sys.modules["research_brief_agent"] = agent
spec.loader.exec_module(agent)


class ValidatorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.allowed_urls = [
            "https://example.com/ev-report-2026.html",
            "https://example.org/india-ev-sales",
        ]

    def test_valid_brief_with_decimals_and_abbreviations_passes(self) -> None:
        brief = (
            "# India EV Market 2026\n\n"
            "## Executive Summary\n"
            "Electric vehicle adoption in India accelerated rapidly across urban hubs. "
            "EV penetration reached 7.6% in FY25 [Source](https://example.com/ev-report-2026.html).\n\n"
            "## Key Metrics & Market Trends\n"
            "- Passenger EV sales grew 42% compared to U.S. benchmarks [Source](https://example.org/india-ev-sales).\n"
            "- Market revenue hit $12.4 billion in 2026 [Source](https://example.com/ev-report-2026.html).\n"
        )
        result = agent.validate_brief(brief, self.allowed_urls)
        self.assertTrue(result.is_valid)
        self.assertEqual(len(result.dropped_sentences), 0)
        self.assertEqual(len(result.cited_urls), 3)
        self.assertIn("EV penetration reached 7.6% in FY25", result.filtered_brief)

    def test_strips_numeric_sentence_without_link_and_keeps_verified(self) -> None:
        brief = (
            "# India EV Market 2026\n\n"
            "## Executive Summary\n"
            "EV penetration reached 7.6% in FY25 [Source](https://example.com/ev-report-2026.html). "
            "Charging stations are projected to hit 50,000 units.\n"
        )
        result = agent.validate_brief(brief, self.allowed_urls)
        self.assertTrue(result.is_valid)
        self.assertEqual(len(result.dropped_sentences), 1)
        self.assertIn("EV penetration reached 7.6% in FY25", result.filtered_brief)
        self.assertNotIn("50,000 units", result.filtered_brief)

    def test_strips_sentence_with_unverified_cited_url_and_empty_section(self) -> None:
        brief = (
            "# India EV Market 2026\n\n"
            "## Executive Summary\n"
            "EV adoption is accelerating across major cities.\n\n"
            "## Key Metrics & Market Trends\n"
            "- EV sales grew 30% last year [Source](https://hallucinated.example.net/report).\n"
        )
        result = agent.validate_brief(brief, self.allowed_urls)
        self.assertTrue(result.is_valid)
        self.assertEqual(len(result.dropped_sentences), 1)
        self.assertIn("EV adoption is accelerating", result.filtered_brief)
        self.assertNotIn("hallucinated.example.net", result.filtered_brief)
        self.assertNotIn("## Key Metrics & Market Trends", result.filtered_brief)

    def test_strips_stat_in_heading_without_link(self) -> None:
        brief = (
            "# India EV Market 2026\n\n"
            "## Market Grew 25%\n"
            "Strong demand continues.\n"
        )
        result = agent.validate_brief(brief, self.allowed_urls)
        self.assertEqual(len(result.dropped_sentences), 1)
        self.assertNotIn("Market Grew 25%", result.filtered_brief)
        self.assertIn("Strong demand continues.", result.filtered_brief)

    def test_numbered_list_prefix_does_not_trigger_false_positive(self) -> None:
        brief = (
            "# Market Brief\n\n"
            "1. Policy incentives continue to drive adoption across segments.\n"
            "2. Battery localization improved margins by 15% [Source](https://example.org/india-ev-sales).\n"
        )
        result = agent.validate_brief(brief, self.allowed_urls)
        self.assertEqual(len(result.dropped_sentences), 0)
        self.assertIn("1. Policy incentives", result.filtered_brief)

    def test_validates_url_with_parentheses(self) -> None:
        url = "https://example.com/ev_market_(2026)"
        brief = f"EV sales grew 22% in 2026 [Source]({url}).\n"
        result = agent.validate_brief(brief, [url])
        self.assertEqual(len(result.dropped_sentences), 0)
        self.assertEqual(result.cited_urls, [url])


class RetryTests(unittest.TestCase):
    def test_fetch_web_snippets_retries_once_after_2_5s_on_ddgs_exception(self) -> None:
        mock_ddgs = MagicMock()
        mock_ddgs.text.side_effect = [
            agent.DDGSException("temporary failure"),
            [{"title": "EV", "href": "https://example.com/ev", "body": "Sales grew 15%."}],
        ]
        with (
            patch.object(agent, "DDGS", return_value=mock_ddgs),
            patch.object(agent.time, "sleep") as mock_sleep,
        ):
            snippets = agent.fetch_web_snippets("India EV Market 2026")
            self.assertEqual(len(snippets), 1)
            self.assertEqual(mock_ddgs.text.call_count, 2)
            mock_sleep.assert_called_once_with(2.5)

    def test_llm_client_exponential_backoff_on_503(self) -> None:
        import shared.llm_client as llm_client

        class Fake503Error(Exception):
            code = 503

        fake_response = MagicMock()
        fake_response.parsed = agent.MarketBrief(
            headline="EV Brief",
            executive_summary="Summary text.",
            key_trends_and_metrics=["A", "B", "C"],
            drivers_and_risks="Drivers text.",
            outlook="Outlook text.",
        )

        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = [
            Fake503Error("503 UNAVAILABLE"),
            Fake503Error("503 UNAVAILABLE"),
            Fake503Error("503 UNAVAILABLE"),
            fake_response,
        ]

        with (
            patch.object(llm_client, "_load_api_key", return_value="fake-key"),
            patch.object(llm_client, "_create_client", return_value=mock_client),
            patch.object(llm_client.time, "sleep") as mock_sleep,
        ):
            res = llm_client.generate_structured("prompt", agent.MarketBrief)
            self.assertEqual(res.headline, "EV Brief")
            self.assertEqual(mock_client.models.generate_content.call_count, 4)
            self.assertEqual([c.args[0] for c in mock_sleep.call_args_list], [2, 4, 8])


class PipelineTests(unittest.TestCase):
    def test_generate_research_brief_filters_bad_sentence_without_blocking(self) -> None:
        fake_results = [
            {
                "title": "India EV Report",
                "href": "https://example.com/india-ev",
                "body": "India EV sales grew 35% in 2026 reaching $8 billion.",
            }
        ]
        partially_uncited_brief = agent.MarketBrief(
            headline="India EV Market Brief",
            executive_summary="Sales grew 35% without a citation. Consumer demand is rising.",
            key_trends_and_metrics=[
                "Market size hit $8 billion [Source](https://example.com/india-ev).",
                "Adoption is accelerating across urban centers.",
                "Charging infrastructure is expanding steadily.",
            ],
            drivers_and_risks="Policy support helps growth.",
            outlook="Positive trajectory expected.",
        )

        mock_ddgs_instance = MagicMock()
        mock_ddgs_instance.text.return_value = fake_results

        with (
            patch.object(agent, "DDGS", return_value=mock_ddgs_instance),
            patch.object(agent, "generate_structured", return_value=partially_uncited_brief) as mock_gen,
        ):
            brief_md, snippets, validation = agent.generate_research_brief("India EV Market 2026")
            self.assertEqual(len(snippets), 1)
            self.assertEqual(mock_gen.call_count, 1)
            self.assertNotIn("Sales grew 35% without a citation", brief_md)
            self.assertIn("Consumer demand is rising.", brief_md)
            self.assertIn("$8 billion [Source](https://example.com/india-ev)", brief_md)
            self.assertEqual(len(validation.dropped_sentences), 1)


if __name__ == "__main__":
    unittest.main()
