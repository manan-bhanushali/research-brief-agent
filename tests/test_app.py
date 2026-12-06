"""Tests for the clean executive Streamlit frontend app.py."""

from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
APP_PATH = PROJECT_ROOT / "app.py"

import app as frontend_app  # noqa: E402


class StreamlitAppTests(unittest.TestCase):
    def test_clean_ui_has_no_dev_controls_and_renders_verified_brief(self) -> None:
        fake_snippets = [
            {
                "title": "India EV Outlook",
                "href": "https://example.com/india-ev-2026",
                "body": "India EV sales rose 25% in 2026.",
            }
        ]
        fake_md = (
            "# India EV Market 2026\n\n"
            "## Executive Summary\n"
            "India EV sales rose 25% in 2026 [Source](https://example.com/india-ev-2026).\n"
        )
        fake_val = frontend_app.agent.ValidationResult(
            is_valid=True,
            errors=[],
            checked_sentences=1,
            cited_urls=["https://example.com/india-ev-2026"],
            filtered_brief=fake_md,
            dropped_sentences=[],
        )

        with patch.object(
            frontend_app.agent,
            "generate_research_brief",
            return_value=(fake_md, fake_snippets, fake_val),
        ):
            at = AppTest.from_file(str(APP_PATH)).run(timeout=15)
            self.assertFalse(at.exception)
            self.assertEqual(at.text_input[0].value, "India EV Market 2026")

            # Confirm zero developer checkboxes, tabs, dataframes, or file-path leaks.
            self.assertEqual(len(at.checkbox), 0)
            self.assertEqual(len(at.tabs), 0)
            self.assertEqual(len(at.dataframe), 0)

            # Click second quick-topic chip to populate input
            at.button[1].click().run(timeout=15)
            self.assertEqual(at.text_input[0].value, "AI & Data Science Hiring 2026")

            # Click primary Generate button
            generate_btn = next(b for b in at.button if b.label == "Generate 1-Page Market Brief")
            generate_btn.click().run(timeout=15)
            self.assertFalse(at.exception)
            self.assertIsNotNone(at.session_state["brief_result"])
            self.assertIn("India EV sales rose 25%", at.session_state["brief_result"]["brief_markdown"])
            self.assertEqual(len(at.error), 0)

    def test_app_source_contains_no_dev_artifacts_or_blocked_banner(self) -> None:
        source = APP_PATH.read_text(encoding="utf-8")
        self.assertNotIn("eval_set.csv", source)
        self.assertNotIn("README.md", source)
        self.assertNotIn("Show Developer", source)
        self.assertNotIn("Verification Blocked", source)


if __name__ == "__main__":
    unittest.main()
