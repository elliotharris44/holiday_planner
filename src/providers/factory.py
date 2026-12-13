from src.api.duffel_client import DuffelClient
from src.providers.base import (
    FlightProvider,
    FlightProviderConfigurationError,
    FlightProviderName,
)
from src.providers.duffel import DuffelFlightProvider
from src.providers.serpapi import SerpApiFlightProvider
from src.api.serpapi_client import SerpApiClient


def get_flight_provider(
    provider: str,
    duffel_client: DuffelClient | None = None,
    serpapi_client: SerpApiClient | None = None,
    serpapi_search_confirmed: bool = False,
) -> FlightProvider:
    try:
        name = FlightProviderName(provider.strip().lower())
    except (AttributeError, ValueError) as exc:
        raise FlightProviderConfigurationError(
            "provider must be 'duffel' or 'serpapi'"
        ) from exc

    if name == FlightProviderName.DUFFEL:
        if duffel_client is None:
            duffel_client = DuffelClient()
        return DuffelFlightProvider(duffel_client)
    if name == FlightProviderName.SERPAPI:
        if serpapi_client is None:
            serpapi_client = SerpApiClient()
        return SerpApiFlightProvider(
            serpapi_client,
            explicit_confirmation=serpapi_search_confirmed,
        )
    raise FlightProviderConfigurationError(f"unsupported provider: {provider}")
