# Factiva Sentiment Package — Agent Instructions

## What This Is

A pip-installable async Python client for the Dow Jones Factiva Sentiment Signals (FSS) API. It wraps four capabilities:

1. **FSS Snapshots** — extract daily credit-risk sentiment scores for companies over a date range
2. **Snapshot Updates** — get delta data since a previous extraction
3. **Company Taxonomy** — download all 156K+ company codes available in FSS
4. **Article Fetch** — retrieve full article text by accession number (requires separate OAuth entitlement)

## Installation

```bash
pip install -e /path/to/factiva_sentiment
```

Only runtime dependency is `httpx`.

## Authentication

Two auth methods coexist in this client:

1. **FSS API** (snapshots, taxonomy): Uses `user-key` header. Pass the API key to the constructor.
2. **Article Fetch**: Uses Bearer token via two-step OAuth. Pass `username`, `client_id`, `password` to the constructor.

Never hardcode credentials. Load from environment:

```python
import os
from factiva_sentiment import SentimentClient

client = SentimentClient(
    api_key=os.environ["FACTIVA_SENTIMENT_API_KEY"],
    username=os.environ.get("DJ_USERNAME"),
    client_id=os.environ.get("DJ_CLIENT_ID"),
    password=os.environ.get("DJ_PASSWORD"),
)
```

## Usage Pattern

`SentimentClient` is an async context manager. Always use `async with`:

```python
async with SentimentClient(api_key=key) as client:
    records = await client.extract(["MCROST"], "2025-03-01", "2025-03-31")
```

Do NOT instantiate without `async with` — the underlying `httpx.AsyncClient` won't be created.

## Methods

### `client.extract(companies, start, end, *, articles=True, format="json") -> list[dict]`

Full convenience workflow: create snapshot → poll → download all files.

- `companies`: list of Factiva company codes (e.g., `["MCROST", "TSLMI"]`)
- `start` / `end`: date strings in `YYYY-MM-DD` format
- `articles`: if True, includes accession numbers used to calculate scores
- `format`: `"json"`, `"csv"`, or `"avro"`

Returns a list of score records. Each dict contains:
- `_company_code`, `company_name`
- `score` (float 0–1, higher = more risk)
- `signal` ("Very low", "Low", "Moderate", "High", "Very high")
- `confidence` ("0" = low, "1" = normal)
- `score_date` (str, YYYY-MM-DD)
- `daily_percentage_change`, `weekly_percentage_change`
- `total_article_count`, `negative_article_count`, `positive_article_count`
- `_an` (accession number, if `articles=True`)
- `theme` (article topic classification)
- `sentiment_flag` ("Positive" or "Negative", if `articles=True`)
- `article_rank`, `theme_rank`, `theme_relevancy` (doubles, if `articles=True`)

### `client.create_snapshot(companies, start, end, ...) -> str`

Lower-level: creates extraction job, returns `extraction_id`.

### `client.poll_job(job_id) -> dict`

Polls until `JOB_STATE_DONE`. Returns full response with `destination` URLs.

### `client.download_file(url) -> list[dict]`

Downloads and parses a single JSONL result file.

### `client.update_snapshot(job_id) -> str`

Creates an update on a previously extracted snapshot. Returns new `extraction_id`. Updates provide delta data since the original extraction date.

### `client.get_companies() -> list[dict]`

Downloads all company codes. Returns ~156K records with fields:
- `_CompanyCode`, `CompanyName`, `Region`, `RegionDescriptor`
- `Industry`, `IndustryDescriptor`, `ListStatus`, `Status`
- `ExchangeTicker`, `RegistrationID`, `URL`

### `client.authenticate() -> str`

Two-step OAuth: AuthN → AuthZ. Returns and caches Bearer token. Requires `username`, `client_id`, `password`.

### `client.fetch_article(accession_number, *, article_format="FullArticle") -> dict`

Fetch a single article. Requires Bearer token (auto-authenticates if credentials are set).

### `client.fetch_articles(accession_numbers, ...) -> list[dict]`

Fetch multiple articles in one request.

### `SentimentClient.article_url(accession_number, *, style="new") -> str`

Static method. Generates a Direct URL to view an article on Factiva.com in a browser.
- `style="new"`: `https://dj.factiva.com/article?id=drn:archive.newsarticle.{AN}`
- `style="classic"`: Classic Factiva with navigation
- `style="minimal"`: Classic Factiva, article only

### `SentimentClient.extract_text(body) -> str`

Static method. Flattens the nested article body content tree (from Article Fetch response) into plain text.

## Constraints and Gotchas

1. **One snapshot at a time per account.** Wait for current job to finish before starting another.
2. **Jobs can be large.** 3 companies over 4 months = 33 files, ~73MB each. Consider narrow date ranges.
3. **Max 1,000 company codes per request.**
4. **Data updates daily around 7:00 AM UTC.** Multiple update requests in 24 hours return the same content.
5. **Score of exactly 0 means undefined** (not enough data), not zero risk.
6. **Confidence "0" means < 25 articles in 6 months** — treat these scores with caution.
7. **Article Fetch requires separate entitlement.** If you get 403 after successful OAuth, the account lacks Content API access. Use `article_url()` as a workaround.
8. **`_an` field** in FSS records maps to article accession numbers. Prefix with `drn:archive.newsarticle.` for Article Fetch API calls. The `article_url()` and `fetch_article()` methods handle this automatically.

## File Structure

```
factiva_sentiment/
├── pyproject.toml
├── CLAUDE.md              # This file (agent instructions)
├── README.md              # Human-readable documentation
└── src/factiva_sentiment/
    ├── __init__.py        # exports SentimentClient
    └── client.py          # SentimentClient class
```

## Environment Variables

| Variable | Required For | Description |
|----------|-------------|-------------|
| `FACTIVA_SENTIMENT_API_KEY` | All FSS methods | Dow Jones user-key for Sentiment Signals |
| `DJ_USERNAME` | Article Fetch | Service account email (e.g., `*-svcaccount@dowjones.com`) |
| `DJ_CLIENT_ID` | Article Fetch | OAuth client identifier |
| `DJ_PASSWORD` | Article Fetch | Service account password |
