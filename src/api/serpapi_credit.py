import sqlite3
from datetime import datetime, timezone
from pathlib import Path


class SearchCreditError(RuntimeError):
    pass


class SerpApiSearchBudget:
    def __init__(
        self,
        project_root: Path,
        monthly_limit: int = 250,
    ) -> None:
        if monthly_limit < 1:
            raise SearchCreditError("monthly SerpApi budget must be positive")
        self.project_root = Path(project_root)
        self.monthly_limit = monthly_limit
        self.db_path = (
            self.project_root / "data" / "serpapi" / "search_usage.sqlite"
        )
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.db_path) as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS usage (
                    month TEXT NOT NULL,
                    successful_searches INTEGER NOT NULL,
                    failed_searches INTEGER NOT NULL,
                    PRIMARY KEY (month)
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS requests (
                    request_id TEXT PRIMARY KEY,
                    month TEXT NOT NULL,
                    origin TEXT,
                    destination TEXT,
                    departure_date TEXT,
                    status TEXT NOT NULL,
                    cache_status TEXT NOT NULL,
                    requested_at TEXT NOT NULL
                )
                """
            )

    def month_key(self) -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m")

    def successful_searches(self) -> int:
        month = self.month_key()
        with sqlite3.connect(self.db_path) as connection:
            row = connection.execute(
                "SELECT successful_searches FROM usage WHERE month = ?",
                (month,),
            ).fetchone()
        return int(row[0]) if row else 0

    def preflight(self, uncached_request_count: int) -> int:
        used = self.successful_searches()
        remaining = self.monthly_limit - used
        if uncached_request_count > remaining:
            raise SearchCreditError(
                f"SerpApi preflight rejected: {uncached_request_count} uncached "
                f"searches requested, but only {remaining} of "
                f"{self.monthly_limit} monthly searches remain."
            )
        return remaining

    def record_request(
        self,
        request_id: str,
        status: str,
        cache_status: str,
        origin: str | None = None,
        destination: str | None = None,
        departure_date: str | None = None,
    ) -> None:
        month = self.month_key()
        now = datetime.now(timezone.utc).isoformat()
        with sqlite3.connect(self.db_path) as connection:
            connection.execute(
                """
                INSERT OR REPLACE INTO requests (
                    request_id, month, origin, destination, departure_date,
                    status, cache_status, requested_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    request_id,
                    month,
                    origin,
                    destination,
                    departure_date,
                    status,
                    cache_status,
                    now,
                ),
            )
            row = connection.execute(
                "SELECT successful_searches, failed_searches FROM usage WHERE month = ?",
                (month,),
            ).fetchone()
            successful = row[0] if row else 0
            failed = row[1] if row else 0
            if status == "success":
                successful += 1
            elif status == "failed":
                failed += 1
            connection.execute(
                """
                INSERT OR REPLACE INTO usage (
                    month, successful_searches, failed_searches
                ) VALUES (?, ?, ?)
                """,
                (month, successful, failed),
            )
