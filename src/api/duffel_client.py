import os
from pathlib import Path

import httpx
from dotenv import load_dotenv


DUFFEL_API_BASE_URL = "https://api.duffel.com"
DUFFEL_API_VERSION = "v2"


class DuffelConfigurationError(RuntimeError):
    pass


class DuffelAPIError(RuntimeError):
    pass


class DuffelClient:
    """Small authenticated Duffel API client for read-only test-mode requests."""

    def __init__(
        self,
        access_token: str | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        project_root = Path(__file__).resolve().parents[2]
        load_dotenv(project_root / ".env", override=True)

        self.access_token = (
            access_token if access_token is not None else os.getenv("DUFFEL_ACCESS_TOKEN")
        )
        if not self.access_token:
            raise DuffelConfigurationError(
                "DUFFEL_ACCESS_TOKEN is missing. Copy .env.example to .env "
                "and add your Duffel test token."
            )

        if not self.access_token.startswith("duffel_test_"):
            raise DuffelConfigurationError(
                "Only Duffel test tokens are permitted during Phases 1–3. "
                "Use a token beginning with 'duffel_test_'."
            )

        self._owns_client = http_client is None
        self.http_client = http_client or httpx.Client(
            base_url=DUFFEL_API_BASE_URL,
            timeout=30.0,
        )

    def close(self) -> None:
        if self._owns_client:
            self.http_client.close()

    def __enter__(self) -> "DuffelClient":
        return self

    def __exit__(self, *args) -> None:
        self.close()

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.access_token}",
            "Duffel-Version": DUFFEL_API_VERSION,
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

    def get_airports(self, limit: int = 1) -> list[dict]:
        """Verify authentication by retrieving a small page of airports."""
        if not 1 <= limit <= 200:
            raise ValueError("limit must be between 1 and 200")

        try:
            response = self.http_client.get(
                "/air/airports",
                params={"limit": limit},
                headers=self._headers(),
            )
        except httpx.TimeoutException as exc:
            raise DuffelAPIError("Duffel timed out. Please retry the request.") from exc
        except httpx.HTTPError as exc:
            raise DuffelAPIError("A network error occurred while contacting Duffel.") from exc

        if response.status_code == 401:
            raise DuffelAPIError(
                "Duffel authentication failed. Check that DUFFEL_ACCESS_TOKEN "
                "contains a valid test token."
            )
        if response.status_code == 429:
            raise DuffelAPIError("Duffel rate limit reached. Please wait before retrying.")
        if not response.is_success:
            raise DuffelAPIError(
                f"Duffel returned HTTP {response.status_code} while retrieving an airport."
            )

        payload = response.json()
        data = payload.get("data", [])
        if not isinstance(data, list):
            raise DuffelAPIError("Duffel returned an unexpected airport response.")
        if not data:
            raise DuffelAPIError("Duffel returned no airports.")
        return data

    def create_offer_request(
        self,
        data: dict,
        return_offers: bool = True,
    ) -> dict:
        """Create a flight offer request using Duffel's documented v2 endpoint."""
        try:
            response = self.http_client.post(
                "/air/offer_requests",
                params={"return_offers": str(return_offers).lower()},
                headers=self._headers(),
                json={"data": data},
            )
        except httpx.TimeoutException as exc:
            raise DuffelAPIError("Duffel timed out while searching. Please retry.") from exc
        except httpx.HTTPError as exc:
            raise DuffelAPIError("A network error occurred while searching with Duffel.") from exc

        if response.status_code == 401:
            raise DuffelAPIError(
                "Duffel authentication failed. Check that DUFFEL_ACCESS_TOKEN "
                "contains a valid test token."
            )
        if response.status_code == 429:
            raise DuffelAPIError("Duffel rate limit reached. Please wait before retrying.")
        if not response.is_success:
            raise DuffelAPIError(
                f"Duffel returned HTTP {response.status_code} while searching for flights."
            )

        try:
            payload = response.json()
        except ValueError as exc:
            raise DuffelAPIError("Duffel returned a response that was not valid JSON.") from exc
        if not isinstance(payload, dict):
            raise DuffelAPIError("Duffel returned an unexpected offer-request response.")
        return payload
