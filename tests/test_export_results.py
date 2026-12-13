import json
from datetime import date
from decimal import Decimal

from src.models.flight import FlightOffer, FlightJourneySlice, FlightSegment
from src.output.export_results import save_search_results
from src.search.flight_search import FlightSearchQuery, FlightSearchResult


def test_saves_test_mode_metadata_and_normalized_flight_offers(tmp_path):
    offer = FlightOffer(
        offer_id="off_test",
        total_amount=Decimal("1000.00"),
        currency="GBP",
        expires_at="2027-01-01T00:00:00Z",
        passenger_count=5,
        journey_slices=(
            FlightJourneySlice(
                origin="LHR",
                destination="SFO",
                segments=(
                    FlightSegment(
                        origin="LHR",
                        destination="SFO",
                        departure="2027-07-05T10:00:00",
                        arrival="2027-07-05T14:00:00",
                        marketing_carrier="Example Airways",
                        operating_carrier="Example Airways",
                        flight_number="123",
                    ),
                ),
            ),
        ),
    )
    result = FlightSearchResult(
        query=FlightSearchQuery("LHR", "SFO", date(2027, 7, 5)),
        offer_request_id="orq_test",
        offers=(offer,),
    )

    path = save_search_results(
        [result],
        tmp_path,
        passengers=5,
        cabin="economy",
        maximum_connections=2,
    )
    payload = json.loads(path.read_text(encoding="utf-8"))

    assert payload["mode"] == "test"
    assert payload["prices_are_live_fares"] is False
    assert payload["search_parameters"]["passengers"] == 5
    saved_offer = payload["searches"][0]["offers"][0]
    assert saved_offer["total_amount"] == "1000.00"
    assert saved_offer["price_per_passenger"] == "200.00"
    assert saved_offer["segments"][0]["origin"] == "LHR"
    assert saved_offer["journey_slices"][0]["destination"] == "SFO"
    assert saved_offer["connection_count"] == 0
    assert saved_offer["intentional_stopovers"] == []
