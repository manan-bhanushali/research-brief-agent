# 03_research_brief — Live-Grounded Market Research Brief Agent

## Approach

1. **Live Web Snippet Retrieval (`DDGS().text`)**
   - Given only a user market topic string (e.g., `India EV Market 2026`), `fetch_web_snippets` queries `DDGS().text(topic, max_results=6)` to capture live web snippets and their exact `href` URLs.
   - Paid ad-click redirects (`bing.com/aclick`) are filtered out whenever organic search results are available, with a 1-retry fallback after a `2.5s` delay if DDGS raises `DDGSException` or returns 0 results.

2. **Strict Source Isolation & Structured Generation**
   - Only the retrieved snippets and exact `href` URLs are passed to `shared.llm_client.generate_structured` using the `MarketBrief` Pydantic schema (`headline`, `executive_summary`, `key_trends_and_metrics`, `drivers_and_risks`, `outlook`).
   - `shared/llm_client.py` uses exponential backoff (up to 4 attempts with `2s, 4s, 8s, 16s` delays) for transient `503 UNAVAILABLE`, `502/504`, and `429` rate-limit errors.
   - Every sentence containing any statistic, percentage, currency figure, or year must include an inline Markdown link `[Source](URL)` matching one of the fetched URLs verbatim.

3. **Post-Processing Citation Validator (`validate_brief`)**
   - Splits rendered Markdown into sentences while protecting URLs (including parentheses inside URLs), decimal numbers (e.g., `15.1%`, `$52.50 billion`), abbreviations (`U.S.`), and list prefixes (`1.`).
   - **Rule 1 (Numeric Grounding):** Blocks any sentence containing a digit outside Markdown links that lacks an inline `[Source](URL)` link.
   - **Rule 2 (URL Grounding):** Blocks any cited URL that does not exactly match one of the fetched DDGS `href` URLs.
   - If a draft fails validation, the pipeline retries once with the exact validator errors; persistent failures raise `BriefValidationError` and block output.

---

## What Failed (Observed in `eval_set.csv`: 18 / 20 Passed — 90.0%)

1. **Unlinked Year in Introductory Sentence (`id=12` — Documented Logic Failure):**
   - On *Global Lithium-Ion Battery Supply Chain 2026*, the model wrote an introductory sentence referencing `2026` without attaching `[Source](URL)`. Even after one repair retry, `validate_brief` intentionally blocked the draft to uphold zero-tolerance numeric grounding.
2. **Mangled / Hallucinated Citation URL (`id=13`):**
   - On *India Affordable Housing & Real Estate 2026*, the model altered a fetched URL slug (`...market-weed-india...`), which failed exact URL matching against the DDGS results and was blocked by `validate_brief`.
3. **Resolved Infrastructure Crashes (`id=9, 17, 19`):**
   - Earlier runs hit transient `503 UNAVAILABLE` / `502` responses and DDGS throttling; adding exponential backoff in `shared/llm_client.py` and the `2.5s` DDGS fallback retry in `03_research_brief/agent.py` resolved all three runs cleanly.
