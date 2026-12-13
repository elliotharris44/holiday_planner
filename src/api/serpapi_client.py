import hashlib
import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv


SERPAPI_BASE_URL = "https://serpapi.com/search.json"


class SerpApiConfigurationError(RuntimeError):
    pass


class SerpApiError(RuntimeError):
    pass


class SerpApiClient:
    def __init__(
        self,
        api_key: str | None = None,
        project_root: Path | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        root = project_root or Path(__file__).resolve().parents[2]
        load_dotenv(root / ".env")
        self.api_key = api_key if api_key is not None else os.getenv("SERPAPI_API_KEY")
        if not self.api_key or not self.api_key.strip():
            raise SerpApiConfigurationError(
                "SERPAPI_API_KEY is missing. Add it only to the local .env file."
            )
        self.project_root = Path(root)
        self._owns_client = http_client is None
        self.http_client = http_client or httpx.Client(
            timeout=30.0,
            follow_redirects=True,
        )
        self.cache_path = (
            self.project_root / "data" / "serpapi" / "search_cache.sqlite"
        )
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.cache_path) as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS searches (
                    request_hash TEXT PRIMARY KEY,
                    request_parameters TEXT NOT NULL,
                    response_json TEXT NOT NULL,
                    searched_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    cache_status TEXT NOT NULL
                )
                """
            )

    def close(self) -> None:
        if self._owns_client:
            self.http_client.close()

    def __enter__(self) -> "SerpApiClient":
        return self

    def __exit__(self, *args) -> None:
        self.close()

    def _request_hash(self, parameters: dict[str, Any]) -> str:
        stable = json.dumps(parameters, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(stable.encode("utf-8")).hexdigest()

    def has_fresh_cache(self, parameters: dict[str, Any]) -> bool:
        clean = dict(parameters)
        clean["engine"] = "google_flights"
        hash_value = self._request_hash(
            {key: value for key, value in clean.items() if key != "api_key"}
        )
        with sqlite3.connect(self.cache_path) as connection:
            row = connection.execute(
                "SELECT expires_at FROM searches WHERE request_hash = ?",
                (hash_value,),
            ).fetchone()
        return bool(
            row
            and datetime.fromisoformat(row[0]) > datetime.now(timezone.utc)
        )

    def search(
        self,
        parameters: dict[str, Any],
        cache_minutes: int = 60,
        allow_cached: bool = True,
    ) -> tuple[dict[str, Any], str]:
        if not isinstance(parameters, dict) or not parameters:
            raise SerpApiConfigurationError("SerpApi parameters cannot be empty")

        clean = dict(parameters)
        clean["engine"] = "google_flights"
        clean["api_key"] = self.api_key
        hash_value = self._request_hash(
            {key: value for key, value in clean.items() if key != "api_key"}
        )

        if allow_cached:
            with sqlite3.connect(self.cache_path) as connection:
                row = connection.execute(
                    """
                    SELECT response_json, expires_at
                    FROM searches
                    WHERE request_hash = ?
                    """,
                    (hash_value,),
                ).fetchone()
            if row is not None:
                response_json, expires_at = row
                if datetime.fromisoformat(expires_at) > datetime.now(timezone.utc):
                    return json.loads(response_json), "cache_hit"

        try:
            response = self.http_client.get(
                SERPAPI_BASE_URL,
                params=clean,
                headers={"Accept": "application/json"},
            )
            response.raise_for_status()
            payload = response.json()
        except httpx.HTTPStatusError as exc:
            raise SerpApiError(
                f"SerpApi returned HTTP {exc.response.status_code}"
            ) from exc
        except httpx.HTTPError as exc:
            raise SerpApiError("A network error occurred while contacting SerpApi.") from exc
        except ValueError as exc:
            raise SerpApiError("SerpApi returned invalid JSON.") from exc

        if not isinstance(payload, dict):
            raise SerpApiError("SerpApi returned an unexpected response.")

        now = datetime.now(timezone.utc)
        expires = now + timedelta(minutes=cache_minutes)
        with sqlite3.connect(self.cache_path) as connection:
            connection.execute(
                """
                INSERT OR REPLACE INTO searches (
                    request_hash, request_parameters, response_json,
                    searched_at, expires_at, cache_status
                ) VALUES (?, ?, ?, ?, ?, 'network')
                """,
                (
                    hash_value,
                    json.dumps(
                        {key: value for key, value in clean.items() if key != "api_key"},
                        sort_keys=True,
                    ),
                    json.dumps(payload),
                    now.isoformat(),
                    expires.isoformat(),
                ),
            )
        return payload, "network"
