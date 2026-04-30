# Factiva Sentiment Signals Client

An async Python client for the Dow Jones Factiva Sentiment Signals (FSS) API. Provides daily credit-risk scores, sentiment indicators, and article access for 156K+ companies worldwide.

## Installation

```bash
# From within the factiva_analytics repo:
pip install -e ./factiva_sentiment

# From git:
pip install "factiva-sentiment @ git+https://github.com/leckieje/factiva_sentiment.git"
```

**Requirements:** Python 3.11+, httpx

## Quick Start

```python
import asyncio
import os
from factiva_sentiment import SentimentClient

async def main():
    api_key = os.environ["FACTIVA_SENTIMENT_API_KEY"]

    async with SentimentClient(api_key=api_key) as client:
        # Get sentiment scores for Microsoft, March 2025
        records = await client.extract(
            companies=["MCROST"],
            start="2025-03-01",
            end="2025-03-31",
        )

        for r in records:
            print(f"{r['score_date']} | {r['company_name']} | "
                  f"Score: {r['score']:.3f} | Signal: {r['signal']}")

asyncio.run(main())
```

**Output:**
```
2025-03-22 | Microsoft Corporation | Score: 0.204 | Signal: Low
2025-03-21 | Microsoft Corporation | Score: 0.211 | Signal: Low
...
```

## API Reference

### `SentimentClient(api_key, *, username, client_id, password, base_url, timeout)`

Async context manager wrapping the FSS API.

| Parameter | Default | Description |
|-----------|---------|-------------|
| `api_key` | required | Factiva Sentiment Signals user-key |
| `username` | None | OAuth service account (for Article Fetch) |
| `client_id` | None | OAuth client ID (for Article Fetch) |
| `password` | None | OAuth password (for Article Fetch) |
| `base_url` | `https://api.dowjones.com` | API base URL |
| `timeout` | 60 | HTTP request timeout in seconds |

### `client.extract(companies, start, end, *, articles=True, format="json")`

Extract sentiment scores for companies over a date range. This is the main method — it creates a snapshot, polls until complete, and downloads all result files.

| Parameter | Type | Description |
|-----------|------|-------------|
| `companies` | list[str] | Factiva company codes (max 1,000) |
| `start` | str | Start date (`YYYY-MM-DD`) |
| `end` | str | End date (`YYYY-MM-DD`) |
| `articles` | bool | Include article accession numbers |
| `format` | str | `"json"`, `"csv"`, or `"avro"` |

**Returns:** `list[dict]` — one record per company per day, containing:

| Field | Type | Description |
|-------|------|-------------|
| `_company_code` | str | Factiva company code |
| `company_name` | str | Company name |
| `score` | float | Risk score (0–1). Higher = more risk. 0 = undefined. |
| `signal` | str | "Very low" / "Low" / "Moderate" / "High" / "Very high" |
| `confidence` | str | "0" (low, <25 articles) or "1" (normal) |
| `score_date` | str | Date the score was generated |
| `daily_percentage_change` | float | Score change vs. previous day |
| `weekly_percentage_change` | float | Score change over the week |
| `total_article_count` | str | Articles used (past 6 months) |
| `negative_article_count` | str | Negative articles in window |
| `positive_article_count` | str | Positive articles in window |
| `_an` | str | Article accession number (if `articles=True`) |
| `theme` | str | Article topic classification |

### `client.update_snapshot(job_id)`

Get new data since a previous extraction. Useful for daily updates without re-extracting everything.

```python
# Original extraction
job_id = await client.create_snapshot(["MCROST"], "2025-03-01", "2025-03-31")
result = await client.poll_job(job_id)

# Next day — get only new data
update_id = await client.update_snapshot(result["extraction_id"])
update_result = await client.poll_job(update_id)
```

### `client.get_companies()`

Download all 156K+ company codes available in FSS.

```python
companies = await client.get_companies()
# [{"_CompanyCode": "MCROST", "CompanyName": "Microsoft Corporation", ...}, ...]
```

### `SentimentClient.article_url(accession_number, *, style="new")`

Generate a clickable URL to view an article on Factiva.com.

```python
url = SentimentClient.article_url("DJDN000020251022elam001f8")
# https://dj.factiva.com/article?id=drn:archive.newsarticle.DJDN000020251022elam001f8
```

Styles: `"new"` (default), `"classic"` (full nav), `"minimal"` (article only).

### Article Fetch (requires Content API entitlement)

```python
client = SentimentClient(
    api_key=os.environ["FACTIVA_SENTIMENT_API_KEY"],
    username=os.environ["DJ_USERNAME"],
    client_id=os.environ["DJ_CLIENT_ID"],
    password=os.environ["DJ_PASSWORD"],
)

async with client:
    article = await client.fetch_article("DJDN000020251022elam001f8")
    text = SentimentClient.extract_text(article["data"]["attributes"]["body"])
    print(text)
```

## Signal Interpretation

| Score Range | Signal | Meaning |
|-------------|--------|---------|
| 0 to < 17 | Very low | Very low chance of upcoming risk events |
| 17 to < 25 | Low | Low chance of upcoming risk events |
| 25 to < 31 | Moderate | Moderate chance of upcoming risk events |
| 31 to < 40 | High | High chance of upcoming risk events |
| 40 to 100 | Very high | Very high chance of upcoming risk events |

A score of exactly **0** means undefined (insufficient data).

## Important Notes

- **One snapshot at a time** per account. Wait for completion before starting another.
- **Max 1,000 company codes** per request.
- **Data updates daily ~7:00 AM UTC.** Multiple updates in 24 hours return the same content.
- **Large extractions** can produce many files (e.g., 3 companies over 4 months = 33 files, ~73MB each).
- **Company codes** can be found via `client.get_companies()` or look up by ticker/name.

## Environment Variables

```bash
# Required for sentiment scores
export FACTIVA_SENTIMENT_API_KEY="your-key-here"

# Required only for Article Fetch (optional)
export DJ_USERNAME="your-svcaccount@dowjones.com"
export DJ_CLIENT_ID="your-client-id"
export DJ_PASSWORD="your-password"
```

## Project Structure

```
factiva_sentiment/
├── pyproject.toml           # Package config (hatchling build)
├── CLAUDE.md                # Agent/LLM instructions
├── README.md                # This file
└── src/factiva_sentiment/
    ├── __init__.py          # Public exports: SentimentClient
    └── client.py            # SentimentClient class
```
