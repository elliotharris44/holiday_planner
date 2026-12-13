import httpx
import pytest

from src.api.serpapi_client import SerpApiClient, SerpApiConfigurationError
from src.api.serpapi_credit import SearchCreditError, SerpApiSearchBudget
from src.api.serpapi_parser import parse_serpapi_itineraries


class StubSerpApiHTTPClient:
    def __init__(self, payload):
        self.payload = payload
        self.request_count = 0

    def get(self, url, params=None, headers=None):
        self.request_count += 1
        self.params = params
        return httpx.Response(
            200,
            json=self.payload,
            request=httpx.Request("GET", url, params=params),
        )

    def close(self):
        pass


def test_missing_api_key_is_rejected(tmp_path):
    with pytest.raises(SerpApiConfigurationError, match="SERPAPI_API_KEY"):
        SerpApiClient(api_key="", project_root=tmp_path)


def test_exact_search_is_cached_and_does_not_repeat_network(tmp_path):
    http_client = StubSerpApiHTTPClient(
        {"best_flights": [], "search_metadata": {"status": "Success"}}
    )
    client = SerpApiClient(
        api_key="test-key",
        project_root=tmp_path,
        http_client=http_client,
    )
    parameters = {
        "departure_id": "LHR",
        "arrival_id": "SFO",
        "outbound_date": "2027-07-05",
    }

    first_payload, first_status = client.search(parameters)
    second_payload, second_status = client.search(parameters)

    assert first_status == "network"
    assert second_status == "cache_hit"
    assert first_payload == second_payload
    assert http_client.request_count == 1
    assert http_client.params["api_key"] == "test-key"


def test_search_budget_rejects_before_overflow(tmp_path):
    budget = SerpApiSearchBudget(tmp_path, monthly_limit=250)
    budget.record_request("one", "success", "network")

    with pytest.raises(SearchCreditError, match="249"):
        budget.preflight(250)

    assert budget.successful_searches() == 1


def test_cached_request_does_not_consume_successful_credit(tmp_path):
    budget = SerpApiSearchBudget(tmp_path, monthly_limit=250)
    budget.record_request("cached", "cache_hit", "cache_hit")

    assert budget.successful_searches() == 0


def test_parser_converts_google_flights_itinerary():
    payload = {
        "best_flights": [
            {
                "price": "1250",
                "total_duration": 900,
                "booking_token": "token-1",
                "booking_url": "https://example.com/verify",
                "layovers": [
                    {
                        "id": "MAD",
                        "duration": 70,
                        "overnight": True,
                    }
                ],
                "flights": [
                    {
                        "departure_airport": {"id": "LHR", "time": "2027-07-05 10:00"},
                        "arrival_airport": {"id": "SFO", "time": "2027-07-05 20:00"},
                        "airline": "Example Air",
                        "flight_number": "EA123",
                        "departure_time": "2027-07-05 10:00",
                        "arrival_time": "2027-07-05 20:00",
                    }
                ],
            }
        ]
    }

    offers = parse_serpapi_itineraries(
        payload,
        passenger_count=5,
        cache_status="network",
        searched_at="2026-12-13T12:00:00Z",
    )

    assert len(offers) == 1
    assert offers[0].provider == "SerpApi"
    assert offers[0].provider_mode == "live_comparison"
    assert str(offers[0].total_amount) == "1250"
    assert offers[0].booking_url == "https://example.com/verify"
    assert offers[0].total_duration_minutes == 900
    assert offers[0].layovers[0].airport == "MAD"
    assert offers[0].layovers[0].duration_minutes == 70
    assert offers[0].layovers[0].overnight is True
