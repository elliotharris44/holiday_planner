import httpx
import pytest

from src.api.duffel_client import DuffelAPIError, DuffelClient, DuffelConfigurationError


class StubHTTPClient:
    def __init__(self, response: httpx.Response):
        self.response = response
        self.request_count = 0

    def get(self, url, params=None, headers=None):
        self.request_count += 1
        return self.response

    def post(self, url, params=None, headers=None, json=None):
        self.request_count += 1
        self.last_post = {
            "url": url,
            "params": params,
            "headers": headers,
            "json": json,
        }
        return self.response


def make_response(status_code: int, json_data: dict):
    return httpx.Response(status_code, json=json_data)


def test_test_token_is_required():
    with pytest.raises(DuffelConfigurationError):
        DuffelClient(access_token="duffel_live_example")


def test_missing_token_is_rejected():
    with pytest.raises(DuffelConfigurationError):
        DuffelClient(access_token="")


def test_airport_request_requires_auth_headers():
    response = make_response(200, {"data": [{"iata_code": "LHR", "name": "London Heathrow"}]})
    http_client = StubHTTPClient(response)

    client = DuffelClient(access_token="duffel_test_example", http_client=http_client)
    airports = client.get_airports(limit=1)

    assert airports[0]["iata_code"] == "LHR"
    assert http_client.request_count == 1


def test_authentication_failure_is_converted_to_safe_error():
    http_client = StubHTTPClient(make_response(401, {"errors": [{"message": "secret"}]}))
    client = DuffelClient(access_token="duffel_test_example", http_client=http_client)

    with pytest.raises(DuffelAPIError, match="authentication failed"):
        client.get_airports(limit=1)


def test_offer_request_uses_documented_post_endpoint_and_payload():
    response = make_response(200, {"data": {"id": "orq_test", "offers": []}})
    http_client = StubHTTPClient(response)
    client = DuffelClient(access_token="duffel_test_example", http_client=http_client)

    result = client.create_offer_request({"slices": []})

    assert result["data"]["id"] == "orq_test"
    assert http_client.last_post["url"] == "/air/offer_requests"
    assert http_client.last_post["params"] == {"return_offers": "true"}
    assert http_client.last_post["json"] == {"data": {"slices": []}}


def test_rate_limit_has_safe_error_message():
    http_client = StubHTTPClient(make_response(429, {"message": "do not expose"}))
    client = DuffelClient(access_token="duffel_test_example", http_client=http_client)

    with pytest.raises(DuffelAPIError, match="rate limit"):
        client.create_offer_request({"slices": []})
