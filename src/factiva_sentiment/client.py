"""Async HTTP client for the Dow Jones Factiva Sentiment Signals API."""

import asyncio
import json
import urllib.parse

import httpx

BASE_URL = "https://api.dowjones.com"
AUTH_URL = "https://accounts.dowjones.com/oauth2/v1/token"
POLL_INTERVAL = 5
MAX_POLLS = 120


class SentimentClient:
    """Async client for Factiva Sentiment Signals. Use as an async context manager."""

    def __init__(
        self,
        api_key: str,
        *,
        username: str | None = None,
        client_id: str | None = None,
        password: str | None = None,
        base_url: str = BASE_URL,
        timeout: float = 60,
    ):
        self.api_key = api_key
        self.username = username
        self.client_id = client_id
        self.password = password
        self.base_url = base_url
        self.timeout = timeout
        self._http: httpx.AsyncClient | None = None
        self._bearer_token: str | None = None

    async def __aenter__(self):
        self._http = httpx.AsyncClient(timeout=self.timeout)
        return self

    async def __aexit__(self, *_exc):
        if self._http:
            await self._http.aclose()
            self._http = None

    def _headers(self, *, content_type: bool = False) -> dict:
        h = {"user-key": self.api_key}
        if content_type:
            h["Content-Type"] = "application/json"
        return h

    @property
    def http(self) -> httpx.AsyncClient:
        if self._http is None:
            raise RuntimeError("Use SentimentClient as an async context manager")
        return self._http

    # ─── OAuth Token Flow (for Article Fetch) ─────────────────────────────

    async def authenticate(self) -> str:
        """Two-step OAuth flow to obtain a Bearer token for Article Fetch.

        Requires username, client_id, and password to be set.
        Returns and caches the Bearer token.
        """
        if not all([self.username, self.client_id, self.password]):
            raise RuntimeError(
                "Article Fetch requires OAuth credentials: username, client_id, password"
            )

        # Step 1: Get AuthN tokens
        authn_data = {
            "username": self.username,
            "client_id": self.client_id,
            "password": self.password,
            "connection": "service-account",
            "grant_type": "password",
            "scope": "openid service_account_id",
        }
        resp = await self.http.post(
            AUTH_URL,
            data=authn_data,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        resp.raise_for_status()
        authn = resp.json()

        # Step 2: Exchange for AuthZ token
        authz_data = {
            "assertion": authn["id_token"],
            "access_token": authn["access_token"],
            "client_id": self.client_id,
            "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
            "scope": "openid pib",
        }
        resp = await self.http.post(
            AUTH_URL,
            data=authz_data,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        resp.raise_for_status()
        authz = resp.json()

        self._bearer_token = authz["access_token"]
        return self._bearer_token

    async def _get_bearer_token(self) -> str:
        """Return cached Bearer token, or authenticate first."""
        if self._bearer_token is None:
            await self.authenticate()
        return self._bearer_token

    # ─── Article Fetch ────────────────────────────────────────────────────

    async def fetch_article(
        self, accession_number: str, *, article_format: str = "FullArticle"
    ) -> dict:
        """Fetch a single article by accession number."""
        token = await self._get_bearer_token()
        article_ref = f"drn:archive.newsarticle.{accession_number}"
        url = f"{self.base_url}/content/refs/{article_ref}"
        resp = await self.http.get(
            url,
            params={"article_format": article_format},
            headers={"Authorization": f"Bearer {token}"},
        )
        resp.raise_for_status()
        return resp.json()

    async def fetch_articles(
        self, accession_numbers: list[str], *, article_format: str = "FullArticle"
    ) -> list[dict]:
        """Fetch multiple articles by accession number."""
        token = await self._get_bearer_token()
        refs = [f"drn:archive.newsarticle.{an}" for an in accession_numbers]
        params = [("filter.ref", ref) for ref in refs]
        params.append(("article_format", article_format))
        url = f"{self.base_url}/content/refs"
        resp = await self.http.get(
            url,
            params=params,
            headers={"Authorization": f"Bearer {token}"},
        )
        resp.raise_for_status()
        data = resp.json()
        articles = data.get("data", [])
        if isinstance(articles, dict):
            articles = [articles]
        return articles

    @staticmethod
    def article_url(accession_number: str, *, style: str = "new") -> str:
        """Generate a Direct URL to view an article on Factiva.com.

        Styles:
            "new"     — New Factiva UI (dj.factiva.com)
            "classic" — Classic viewer with full navigation
            "minimal" — Classic viewer, article only (no nav)
        """
        if style == "new":
            return f"https://dj.factiva.com/article?id=drn:archive.newsarticle.{accession_number}"
        elif style == "minimal":
            return f"https://global.factiva.com/redir/default.aspx?P=sa&NS=18&nav=false&an={accession_number}"
        else:
            return f"https://global.factiva.com/redir/default.aspx?P=sa&NS=18&nav=true&an={accession_number}"

    @staticmethod
    def extract_text(body: list) -> str:
        """Flatten nested article body content tree into plain text."""
        parts = []

        def _walk(node):
            if isinstance(node, dict):
                if "text" in node:
                    parts.append(node["text"])
                for key in ("content",):
                    if key in node:
                        _walk(node[key])
            elif isinstance(node, list):
                for item in node:
                    _walk(item)

        _walk(body)
        return " ".join(parts)

    # ─── FSS Snapshots ────────────────────────────────────────────────────

    async def create_snapshot(
        self,
        companies: list[str],
        start: str,
        end: str,
        *,
        articles: bool = True,
        format: str = "json",
    ) -> str:
        """Create an FSS Snapshot extraction job.

        Returns the extraction_id to use for polling.
        """
        url = f"{self.base_url}/fss/extractions"
        body = {
            "query": {
                "companies": companies,
                "start": start,
                "end": end,
                "articles": articles,
                "format": format,
            }
        }
        resp = await self.http.post(url, headers=self._headers(content_type=True), json=body)
        resp.raise_for_status()
        return resp.json()["extraction_id"]

    async def poll_job(self, job_id: str) -> dict:
        """Poll an extraction job until completion. Returns the final response."""
        url = f"{self.base_url}/fss/extractions/{job_id}"
        for _ in range(MAX_POLLS):
            resp = await self.http.get(url, headers=self._headers())
            resp.raise_for_status()
            data = resp.json()
            state = data.get("state", "")

            if state == "JOB_STATE_DONE":
                return data
            if "FAIL" in state or "ERROR" in state:
                raise RuntimeError(f"FSS job failed: {data}")

            await asyncio.sleep(POLL_INTERVAL)

        raise RuntimeError(f"FSS job timed out after {MAX_POLLS * POLL_INTERVAL}s")

    async def download_file(self, url: str) -> list[dict]:
        """Download a single JSONL result file and parse it."""
        resp = await self.http.get(url, headers=self._headers(), follow_redirects=True)
        resp.raise_for_status()
        if not resp.content:
            return []
        records = []
        for line in resp.text.strip().split("\n"):
            if line.strip():
                records.append(json.loads(line))
        return records

    async def extract(
        self,
        companies: list[str],
        start: str,
        end: str,
        *,
        articles: bool = True,
        format: str = "json",
    ) -> list[dict]:
        """Full workflow: create snapshot, poll, download all files."""
        job_id = await self.create_snapshot(
            companies, start, end, articles=articles, format=format
        )
        result = await self.poll_job(job_id)
        destinations = result.get("destination", [])

        all_records = []
        for url in destinations:
            records = await self.download_file(url)
            all_records.extend(records)
        return all_records

    async def update_snapshot(self, job_id: str) -> str:
        """Create an update on a previously extracted snapshot. Returns new extraction_id."""
        url = f"{self.base_url}/fss/extractions/update/{job_id}"
        resp = await self.http.post(url, headers=self._headers(content_type=True))
        resp.raise_for_status()
        return resp.json()["extraction_id"]

    async def get_companies(self) -> list[dict]:
        """Download all company codes available in FSS."""
        url = f"{self.base_url}/fss/taxonomies/companies"
        resp = await self.http.get(url, params={"format": "json"}, headers=self._headers())
        resp.raise_for_status()
        data = resp.json()
        download_urls = data.get("download_urls", [])
        if not download_urls:
            return []
        return await self.download_file(download_urls[0])
