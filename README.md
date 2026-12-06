# Research Brief Generator

Live-grounded 1-page market research brief generator with strict sentence-level citation verification, a Streamlit web interface, and automated retries.

## Features

- **Live Web Grounding (`DDGS`)**: Fetches top live search snippets and exact `href` URLs for any market topic using `ddgs` (`DDGS().text(topic, max_results=6)`), filtering out paid ad redirects and retrying after `2.5s` on transient search errors.
- **Source-Isolated Structured Synthesis**: Passes only retrieved snippets and exact URLs to `shared.llm_client.generate_structured` (Gemini `gemini-3.5-flash-lite` via `google-genai`) with exponential backoff (`2s, 4s, 8s, 16s`) on `503` / rate-limit errors.
- **Sentence-Level Citation Filter**: Automatically removes any sentence containing an uncited digit/statistic or an unverified URL so every figure shown in the final brief links directly to a retrieved primary source (`[Source](URL)`).
- **Executive Streamlit UI**: Clean search workspace with quick-topic chips, elevated brief card, clickable inline citations, `Sources Referenced` footer, and `.md` export.

## Project Structure

```text
├── app.py                     # Streamlit web application
├── requirements.txt           # Python dependencies
├── research_brief/
│   ├── agent.py               # Live DDGS retrieval, structured generation, citation filter & CLI
│   └── eval_set.csv           # 20-topic benchmark evaluation log
├── shared/
│   └── llm_client.py          # Structured Gemini client with exponential backoff retries
└── tests/
    ├── test_app.py            # Streamlit UI AppTest suite
    └── test_research_brief.py # Validator, retry, and pipeline unit tests
```

## Quickstart

1. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

2. **Configure your API key** in `.env` at the repository root:
   ```env
   GEMINI_API_KEY=your_api_key_here
   ```

3. **Run the Streamlit app**
   ```bash
   streamlit run app.py
   ```

4. **Or run via CLI**
   ```bash
   python research_brief/agent.py "India EV Market 2026"
   ```

## Approach

1. **Live Web Snippet Retrieval (`DDGS().text`)**
   - Given only a market topic string, `fetch_web_snippets` queries `DDGS().text(topic, max_results=6)` to capture live snippets and exact `href` URLs.
   - Paid ad-click redirects (`bing.com/aclick`) are filtered out whenever organic search results are available, with a 1-retry fallback after a `2.5s` delay if DDGS raises `DDGSException` or returns 0 results.
2. **Strict Source Isolation & Structured Generation**
   - Only retrieved snippets and exact `href` URLs are passed to `shared.llm_client.generate_structured` using the `MarketBrief` Pydantic schema.
   - `shared/llm_client.py` applies exponential backoff (up to 4 attempts with `2s, 4s, 8s, 16s` delays) for transient `503`, `502/504`, and `429` errors.
3. **Post-Processing Citation Filter (`validate_brief`)**
   - Splits Markdown into sentences while protecting URLs, decimal numbers (`15.1%`, `$52.50 billion`), abbreviations (`U.S.`), and list prefixes (`1.`).
   - Any sentence containing a digit outside Markdown links without an inline `[Source](URL)` link, or citing a URL not present in the fetched DDGS results, is cleanly stripped along with any resulting empty subheadings.

## Evaluation Summary & What Failed (`research_brief/eval_set.csv`: 18 / 20 Passed — 90.0%)

1. **Unlinked Year in Introductory Sentence (`id=12`):**
   - On *Global Lithium-Ion Battery Supply Chain 2026*, the model wrote an introductory sentence referencing `2026` without attaching `[Source](URL)`, caught by the strict digit check.
2. **Mangled / Hallucinated Citation URL (`id=13`):**
   - On *India Affordable Housing & Real Estate 2026*, the model altered a fetched URL slug, caught by exact URL verification against the DDGS results.
3. **Resolved Infrastructure Failures (`id=9, 17, 19`):**
   - Earlier runs hit transient `503 UNAVAILABLE` / `502` responses and DDGS throttling; adding exponential backoff in `shared/llm_client.py` and the `2.5s` DDGS retry fallback resolved all three runs.

## Running Tests

```bash
python -m unittest discover -s tests -v
```
