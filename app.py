import json
from decimal import Decimal
from pathlib import Path

import pandas as pd
import streamlit as st

from config.trip_config import TRIP_CONFIG, validate_trip_config
from src.api.duffel_client import (
    DuffelAPIError,
    DuffelClient,
    DuffelConfigurationError,
)
from src.api.serpapi_client import (
    SerpApiClient,
    SerpApiConfigurationError,
    SerpApiError,
)
from src.api.serpapi_parser import parse_serpapi_itineraries
from src.search.flight_search import search_one_way
from src.ui.quick_comparison import (
    build_route_comparison_queries,
    parse_iata_codes,
)
from src.ui.session import (
    initialize_request_usage,
    record_app_request,
    record_duffel_test_request,
)
from src.ui.session import initialize_holiday_draft
from src.ui.draft import suggested_next_destination, validate_holiday_draft
from src.ui.first_leg import (
    build_first_leg_search,
    compact_offer_rows,
    rank_offers,
)
from src.ui.next_leg import build_next_leg_search, build_return_leg_search
from src.ui.transfers import (
    get_transfer_decision,
    set_transfer_decision,
    transfer_summary,
)
from src.airports.nearby import find_nearby_airports
from src.airports.picker import (
    airport_options,
    country_name,
    option_to_location,
    expand_location_id,
)
from src.surface.osrm import OSRMError, get_surface_route
from src.ui.trip_summary import (
    build_trip_summary,
    export_trip_summary_csv,
    export_trip_summary_json,
)
from src.ui.quick_comparison import build_flexible_date_queries
from src.ui.flexible_dates import rank_flexible_date_results
from src.ui.persistence import (
    list_saved_holiday_drafts,
    load_holiday_draft,
    save_holiday_draft,
)


PROJECT_ROOT = Path(__file__).resolve().parent
config = validate_trip_config(TRIP_CONFIG)


def _short_airport_option(option: str) -> str:
    code = option_to_location(option)
    if " - " not in option:
        return code
    rest = option.split(" - ", 1)[1]
    country = ""
    if " - " in rest:
        rest, country = rest.rsplit(" - ", 1)
    airport_name = rest.split(", ", 1)[0] if ", " in rest else rest
    parts = [code]
    if airport_name:
        parts.append(airport_name)
    if country:
        parts.append(country)
    return " - ".join(parts)


def airport_selectbox(
    label: str,
    value: str,
    key: str,
    country_code: str | None = None,
):
    options = airport_options(
        PROJECT_ROOT,
        include_aggregates=False,
        country_code=country_code,
        large_airports_only=st.session_state.get(
            "large_airports_only",
            False,
        ),
    )
    matching = next(
        (
            option
            for option in options
            if option_to_location(option) == value.strip().upper()
        ),
        options[0] if options else "",
    )
    if not options:
        return value
    selected = st.selectbox(
        label,
        options,
        index=max(0, options.index(matching)),
        key=key,
        format_func=lambda option: _short_airport_option(option),
    )
    return option_to_location(selected)


st.set_page_config(
    page_title="America Holiday Optimiser",
    page_icon="✈",
    layout="wide",
)
initialize_request_usage(st.session_state)
initialize_holiday_draft(
    st.session_state,
    config.date_window.earliest_departure,
)
if "first_leg_offers" not in st.session_state:
    st.session_state["first_leg_offers"] = []

st.title("America Holiday Optimiser")
st.caption("Exact-date flight and airport-comparison planner.")

planner_tab = st.pills(
    "Planner type",
    ("Holiday Trip", "Single Flight", "Flexible Flights", "Saved Holidays", "How to Use"),
    default="Holiday Trip",
    label_visibility="collapsed",
    key="planner_type",
)

with st.sidebar:
    st.subheader("Airport search")
    st.toggle(
        "Large airports only",
        value=True,
        key="large_airports_only",
        help="Reduce airport dropdowns to large international airports.",
    )

    st.subheader("My SerpApi key")
    key = st.text_input(
        "SerpApi API key",
        value=st.session_state["serpapi_api_key"],
        type="password",
        help="Used only in this browser session and sent only to SerpApi.",
    )
    st.session_state["serpapi_api_key"] = key.strip()

    st.divider()
    st.subheader("Request usage")
    st.metric("SerpApi session requests", st.session_state["serpapi_session_requests"])
    st.metric("SerpApi cache hits", st.session_state["serpapi_cache_hits"])
    st.metric("Failed network requests", st.session_state["serpapi_failed_requests"])
    st.metric("Duffel test requests", st.session_state["duffel_test_requests"])

    request_limit = st.number_input(
        "My SerpApi session limit",
        min_value=1,
        max_value=100000,
        value=int(st.session_state["request_limit"]),
        step=1,
    )
    st.session_state["request_limit"] = int(request_limit)

if planner_tab == "Single Flight":
    st.header("Single Flight Search")
    st.caption(
        "Search one exact route/date. Choose live SerpApi comparison data "
        "or clearly labelled Duffel test-only synthetic data."
    )
    if "single_flight_offers" not in st.session_state:
        st.session_state["single_flight_offers"] = []

    single_provider = st.pills(
        "Flight provider",
        ("SerpApi", "Duffel test only"),
        default="SerpApi",
        key="single_flight_provider",
    )
    single_col1, single_col2, single_col3 = st.columns(3)
    with single_col1:
        single_origin = airport_selectbox(
            "From",
            "LHR",
            "single_flight_origin",
            None,
        )
    with single_col2:
        single_destination = airport_selectbox(
            "To",
            "ZAG",
            "single_flight_destination",
            None,
        )
    with single_col3:
        single_date = st.date_input(
            "Departure date",
            value=config.date_window.earliest_departure,
            min_value=config.date_window.earliest_departure,
            max_value=config.date_window.latest_return,
            key="single_flight_date",
        )

    single_pref1, single_pref2, single_pref3 = st.columns(3)
    with single_pref1:
        single_passengers = st.number_input(
            "Adults",
            min_value=1,
            max_value=9,
            value=1,
            key="single_flight_passengers",
        )
    with single_pref2:
        single_cabin_label = st.selectbox(
            "Cabin",
            ("Economy", "Premium economy", "Business", "First"),
            key="single_flight_cabin",
        )
        single_cabin = {
            "Economy": "economy",
            "Premium economy": "premium_economy",
            "Business": "business",
            "First": "first",
        }[single_cabin_label]
    with single_pref3:
        single_stops = st.selectbox(
            "Maximum stops",
            ("Direct", "At most 1 layover", "At most 2 layovers"),
            index=1,
            key="single_flight_stops",
        )

    if single_provider == "Duffel test only":
        st.warning(
            "Duffel test mode returns synthetic fares only. "
            "These results must not be treated as live prices or booking links."
        )

    single_origin_id = expand_location_id(single_origin)
    single_destination_id = expand_location_id(single_destination)
    if single_origin_id != single_origin or single_destination_id != single_destination:
        st.caption(
            f"Airport aggregation: {single_origin_id} -> {single_destination_id}"
        )

    run_single_flight = False
    if single_provider == "SerpApi":
        st.info("SerpApi results are metasearch comparisons, not locked fares.")
        if not st.session_state["serpapi_api_key"]:
            st.warning("Enter your own SerpApi key in the sidebar.")
            single_confirmed = False
        else:
            single_confirmed = st.checkbox(
                "I confirm this exact-date SerpApi search",
                key="confirm_single_serpapi",
            )
        run_single_flight = st.button(
            "Search single flight",
            type="primary",
            disabled=not (
                st.session_state["serpapi_api_key"] and single_confirmed
            ),
        )
    else:
        single_confirmed = st.checkbox(
            "I confirm this Duffel test-only search",
            key="confirm_single_duffel",
        )
        run_single_flight = st.button(
            "Search Duffel test flights",
            type="primary",
            disabled=not single_confirmed,
        )

    if run_single_flight:
        try:
            if single_provider == "SerpApi":
                travel_class = {
                    "economy": 1,
                    "premium_economy": 2,
                    "business": 3,
                    "first": 4,
                }[single_cabin]
                stops = {
                    "Direct": 1,
                    "At most 1 layover": 2,
                    "At most 2 layovers": 3,
                }[single_stops]
                parameters = {
                    "departure_id": single_origin_id,
                    "arrival_id": single_destination_id,
                    "outbound_date": single_date.isoformat(),
                    "adults": int(single_passengers),
                    "travel_class": travel_class,
                    "type": 2,
                    "gl": "uk",
                    "hl": "en",
                    "currency": "GBP",
                    "stops": stops,
                }
                with SerpApiClient(
                    api_key=st.session_state["serpapi_api_key"],
                    project_root=PROJECT_ROOT,
                ) as client:
                    payload, cache_status = client.search(parameters)
                if cache_status == "network":
                    record_app_request(st.session_state)
                else:
                    record_app_request(st.session_state, cache_hit=True)
                st.session_state["single_flight_offers"] = list(
                    parse_serpapi_itineraries(
                        payload,
                        passenger_count=int(single_passengers),
                        currency="GBP",
                        cache_status=cache_status,
                        searched_at=None,
                    )
                )
            else:
                expanded_origins = single_origin_id.split(",")
                expanded_destinations = single_destination_id.split(",")
                if len(expanded_origins) != 1 or len(expanded_destinations) != 1:
                    raise ValueError(
                        "Duffel test search supports one exact airport per side "
                        "in this phase."
                    )
                maximum_connections = {
                    "Direct": 0,
                    "At most 1 layover": 1,
                    "At most 2 layovers": 2,
                }[single_stops]
                with DuffelClient() as client:
                    _, offers = search_one_way(
                        client,
                        expanded_origins[0],
                        expanded_destinations[0],
                        single_date,
                        int(single_passengers),
                        cabin_class=single_cabin,
                        maximum_connections=maximum_connections,
                    )
                st.session_state["single_flight_offers"] = list(offers)
                record_duffel_test_request(st.session_state)
        except (
            SerpApiConfigurationError,
            SerpApiError,
            DuffelConfigurationError,
            DuffelAPIError,
            ValueError,
        ) as exc:
            st.session_state["single_flight_offers"] = []
            st.error(str(exc))

    if st.session_state["single_flight_offers"]:
        ranked = rank_offers(st.session_state["single_flight_offers"])[:10]
        rows = compact_offer_rows(ranked)
        st.subheader("Top 10 flights")
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
        labels = [
            f"Option {row['Option']}: {row['Price / person']} | "
            f"{row['Duration']} | {row['Stops']} stop(s)"
            for row in rows
        ]
        selected_index = st.radio(
            "Choose a flight",
            range(len(labels)),
            format_func=lambda index: labels[index],
            key="single_flight_selected_option",
        )
        selected_offer = ranked[selected_index]
        st.caption(
            f"Result ID: {selected_offer.offer_id}. "
            "SerpApi and Duffel identifiers are verification IDs, "
            "not guaranteed permanent booking links."
        )
        if selected_offer.booking_url:
            st.link_button("Open provider booking page", selected_offer.booking_url)
        else:
            st.caption("No provider booking URL was returned.")

    st.stop()

if planner_tab == "How to Use":
    st.header("How to Use")
    st.markdown(
        """
**What this app does**
- Plan multi-destination trips from your starting airport through each stop and back home.
- Check **land transfers** between nearby large airports (up to 2,000 km) when flying into one airport and out of another.
- **Save holidays** as local drafts and reopen them anytime from the **Saved Holidays** tab.

**How flight search works**
- Live-comparison searches use **Google Flights** data via SerpApi and include **Google Flights URLs** so you can verify live fares and book directly.
- **Duffel** is available only in **test mode** for synthetic sandbox data—it does not show real fares.

**Getting your SerpApi key**
1. Create a free account at [serpapi.com](https://serpapi.com) and copy your API key.
2. Open the **sidebar** (top-left arrow) and paste it into **My SerpApi key**. Your key stays in this browser session only.

**Request limits & caching**
- SerpApi's free plan includes **250 searches per month**.
- Exact identical searches are cached and don't count as new requests.
- Every search shows a **preflight** count and requires confirmation first, and you can set a session cap in the sidebar.
"""
    )
    st.stop()

if planner_tab == "Saved Holidays":
    st.header("Saved holidays")
    saved_drafts = list_saved_holiday_drafts(PROJECT_ROOT)
    if saved_drafts:
        selected_saved_name = st.selectbox(
            "Open saved draft",
            [""] + [path.name for path in saved_drafts],
        )
        if selected_saved_name:
            selected_path = next(
                path
                for path in saved_drafts
                if path.name == selected_saved_name
            )
            try:
                preview_data = load_holiday_draft(selected_path)
                preview_summary = build_trip_summary(
                    preview_data["draft"],
                    preview_data["selected_first_leg"],
                    preview_data["selected_next_leg"],
                    preview_data.get("transfer_decisions", {}),
                    preview_data.get("transfer_results", {}),
                    preview_data.get("selected_return_leg"),
                )
                if preview_summary["flight_legs"]:
                    st.subheader("Saved flight legs")
                    passengers = max(1, int(preview_data["draft"].get("passengers", 1)))
                    formatted_legs = []
                    for idx, leg in enumerate(preview_summary["flight_legs"], start=1):
                        total_amt = Decimal(str(leg.get("price", "0")))
                        per_person = total_amt / Decimal(passengers)
                        layover_text = ", ".join(
                            f"{l.get('airport', '')} {l.get('duration_minutes', '')}m"
                            + (" overnight" if l.get("overnight") else "")
                            for l in (leg.get("layovers") or [])
                        ) or "None"
                        formatted_legs.append(
                            {
                                "Leg": f"Leg {idx}",
                                "Price / person": f"{per_person:.2f} GBP",
                                "Total price": f"{total_amt:.2f} GBP",
                                "Departure": leg.get("departure_time", "Unknown"),
                                "Duration": (
                                    f"{leg['duration_minutes']} min"
                                    if leg.get("duration_minutes") is not None
                                    else "Unknown"
                                ),
                                "Stops": leg.get("stops", 0),
                                "Layovers": layover_text,
                                "Route": leg.get(
                                    "route",
                                    f"{leg.get('origin', '')}-{leg.get('destination', '')}",
                                ),
                                "Google Flights": leg.get("booking_url") or "N/A",
                            }
                        )
                    st.dataframe(
                        pd.DataFrame(formatted_legs),
                        use_container_width=True,
                        hide_index=True,
                    )
                if preview_summary.get("flight_total") is not None:
                    st.metric(
                        "Total flight cost",
                        f"{Decimal(str(preview_summary['flight_total'])):.2f} GBP",
                    )
            except (OSError, json.JSONDecodeError, ValueError) as exc:
                st.error(f"Could not preview saved draft: {exc}")

        if selected_saved_name and st.button("Load selected holiday"):
            selected_path = next(
                path
                for path in saved_drafts
                if path.name == selected_saved_name
            )
            try:
                restored = load_holiday_draft(selected_path)
                st.session_state["holiday_draft"] = restored["draft"]
                st.session_state["selected_first_leg"] = restored["selected_first_leg"]
                st.session_state["selected_next_leg"] = restored["selected_next_leg"]
                st.session_state["selected_return_leg"] = restored.get(
                    "selected_return_leg"
                )
                st.session_state["surface_transfer_decisions"] = restored[
                    "transfer_decisions"
                ]
                st.session_state["surface_transfer_results"] = restored[
                    "transfer_results"
                ]
                st.session_state["planner_type"] = "Holiday Trip"
                st.success(f"Loaded {selected_saved_name}")
                st.rerun()
            except (OSError, json.JSONDecodeError, ValueError) as exc:
                st.error(f"Could not load saved draft: {exc}")
    else:
        st.caption("No saved holidays yet.")
    st.stop()

if planner_tab == "Flexible Flights":
    st.header("Flexible Dates & Airport Comparison")
    st.caption(
        "Compare nearby airport choices and exact dates. "
        "Nothing is searched until you confirm it."
    )

    provider_name = st.pills(
        "Flight provider",
        ("SerpApi", "Duffel test only"),
        default="SerpApi",
        key="comparison_provider",
    )

    compare_col1, compare_col2 = st.columns([2, 1])
    with compare_col1:
        flex_origin_options = airport_options(
            PROJECT_ROOT,
            include_aggregates=False,
            large_airports_only=st.session_state.get(
                "large_airports_only",
                True,
            ),
        )
        flex_origin_default = next(
            (
                option
                for option in flex_origin_options
                if option_to_location(option) == "LHR"
            ),
            flex_origin_options[0] if flex_origin_options else "",
        )
        flex_origin_selections = st.multiselect(
            "Origin airports",
            flex_origin_options,
            default=[flex_origin_default] if flex_origin_default else [],
            key="flex_tab_origins",
            format_func=lambda option: _short_airport_option(option),
        )
        flex_origins = [
            option_to_location(option)
            for option in flex_origin_selections
        ]
        flex_destination_options = airport_options(
            PROJECT_ROOT,
            large_airports_only=st.session_state.get(
                "large_airports_only",
                True,
            ),
        )
        flex_destination_default = next(
            (
                option
                for option in flex_destination_options
                if option_to_location(option) == "ZAG"
            ),
            flex_destination_options[0] if flex_destination_options else "",
        )
        flex_destination_selections = st.multiselect(
            "Destination airports",
            flex_destination_options,
            default=[flex_destination_default] if flex_destination_default else [],
            key="flex_tab_destinations",
        )
        flex_destinations = [
            option_to_location(option)
            for option in flex_destination_selections
        ]
    with compare_col2:
        flex_start = st.date_input(
            "Start date",
            value=config.date_window.earliest_departure,
            key="flex_tab_start",
        )
        flex_end = st.date_input(
            "End date",
            value=config.date_window.earliest_departure,
            key="flex_tab_end",
        )

    flex_passengers = st.number_input(
        "Adults",
        min_value=1,
        max_value=9,
        value=1,
        key="flex_tab_passengers",
    )
    flex_cabin = st.pills(
        "Cabin",
        ("Economy", "Premium economy", "Business", "First"),
        default="Economy",
        key="flex_tab_cabin",
    )
    flex_stops = st.pills(
        "Layovers",
        ("Direct", "At most 1", "At most 2"),
        default="At most 1",
        key="flex_tab_stops",
    )

    st.divider()
    st.subheader("Cheaper dates")
    try:
        all_flex_queries = []
        for origin in flex_origins:
            all_flex_queries.extend(
                build_flexible_date_queries(
                    origin,
                    flex_destinations,
                    flex_start,
                    flex_end,
                )
            )
        flex_queries = tuple(all_flex_queries)
    except ValueError as exc:
        flex_queries = ()
        st.warning(str(exc))

    if len(flex_queries) > 30:
        st.warning(
            f"This search has {len(flex_queries)} route/date combinations. "
            "Narrow the dates or airports; the limit is 30."
        )
    else:
        st.caption(
            f"{len(flex_queries)} exact route/date "
            f"combination{'s' if len(flex_queries) != 1 else ''}."
        )

    if provider_name == "SerpApi":
        if not st.session_state["serpapi_api_key"]:
            st.warning("Enter your own SerpApi key in the sidebar.")
            flex_confirmed = False
        else:
            flex_confirmed = st.checkbox(
                "I confirm these exact-date SerpApi searches",
                key="confirm_flex_tab_serpapi",
            )
        flex_search_label = "Search flexible dates"
    else:
        st.warning(
            "Duffel results are synthetic test data and not live booking fares."
        )
        flex_confirmed = st.checkbox(
            "I confirm these Duffel test-only searches",
            key="confirm_flex_tab_duffel",
        )
        flex_search_label = "Search Duffel test dates"

    flex_search = st.button(
        flex_search_label,
        type="primary",
        disabled=not (
            flex_confirmed
            and flex_queries
            and len(flex_queries) <= 30
            and (
                provider_name == "Duffel test only"
                or bool(st.session_state["serpapi_api_key"])
            )
        ),
    )

    if flex_search:
        flex_result_rows = []
        try:
            if provider_name == "SerpApi":
                remaining = max(
                    0,
                    int(st.session_state["request_limit"])
                    - int(st.session_state["serpapi_session_requests"]),
                )
                if len(flex_queries) > remaining:
                    raise ValueError(
                        f"This search needs {len(flex_queries)} requests, "
                        f"but only {remaining} remain in this session."
                    )
                with SerpApiClient(
                    api_key=st.session_state["serpapi_api_key"],
                    project_root=PROJECT_ROOT,
                ) as client:
                    for query in flex_queries:
                        parameters = {
                            "departure_id": query.origin,
                            "arrival_id": query.destination,
                            "outbound_date": query.departure_date.isoformat(),
                            "adults": int(flex_passengers),
                            "travel_class": {
                                "Economy": 1,
                                "Premium economy": 2,
                                "Business": 3,
                                "First": 4,
                            }[flex_cabin],
                            "type": 2,
                            "gl": "uk",
                            "hl": "en",
                            "currency": "GBP",
                            "stops": {
                                "Direct": 1,
                                "At most 1": 2,
                                "At most 2": 3,
                            }[flex_stops],
                        }
                        payload, cache_status = client.search(parameters)
                        if cache_status == "network":
                            record_app_request(st.session_state)
                        else:
                            record_app_request(st.session_state, cache_hit=True)
                        offers = parse_serpapi_itineraries(
                            payload,
                            passenger_count=int(flex_passengers),
                            currency="GBP",
                            cache_status=cache_status,
                            searched_at=None,
                        )
                        if offers:
                            cheapest = min(
                                offers,
                                key=lambda offer: (
                                    offer.total_amount / offer.passenger_count,
                                    offer.total_duration_minutes
                                    if offer.total_duration_minutes is not None
                                    else 10**9,
                                    offer.connection_count,
                                ),
                            )
                            flex_result_rows.append(
                                {
                                    "Origin": query.origin,
                                    "Destination": query.destination,
                                    "Date": query.departure_date.isoformat(),
                                    "cheapest_price": str(cheapest.total_amount),
                                    "Price / person": (
                                        f"{cheapest.total_amount / flex_passengers:.2f} GBP"
                                    ),
                                    "Duration": (
                                        f"{cheapest.total_duration_minutes} min"
                                        if cheapest.total_duration_minutes is not None
                                        else "Unknown"
                                    ),
                                    "Stops": cheapest.connection_count,
                                    "Google Flights": (
                                        cheapest.booking_url
                                        if isinstance(getattr(cheapest, "booking_url", None), str)
                                        else "N/A"
                                    ),
                                    "_offers": offers,
                                }
                            )
                        else:
                            flex_result_rows.append(
                                {
                                    "Origin": query.origin,
                                    "Destination": query.destination,
                                    "Date": query.departure_date.isoformat(),
                                    "cheapest_price": None,
                                    "Cheapest price": "No offer",
                                    "Price / person": "",
                                    "Duration": "",
                                    "Stops": "",
                                    "Google Flights": "",
                                }
                            )
            else:
                with DuffelClient() as client:
                    for query in flex_queries:
                        if (
                            len(query.origin.split(",")) != 1
                            or len(query.destination.split(",")) != 1
                        ):
                            continue
                        _, offers = search_one_way(
                            client,
                            query.origin,
                            query.destination,
                            query.departure_date,
                            int(flex_passengers),
                            cabin_class={
                                "Economy": "economy",
                                "Premium economy": "premium_economy",
                                "Business": "business",
                                "First": "first",
                            }[flex_cabin],
                            maximum_connections={
                                "Direct": 0,
                                "At most 1": 1,
                                "At most 2": 2,
                            }[flex_stops],
                        )
                        record_duffel_test_request(st.session_state)
                        if offers:
                            cheapest = min(
                                offers,
                                key=lambda offer: (
                                    offer.total_amount / offer.passenger_count,
                                    offer.total_duration_minutes
                                    if offer.total_duration_minutes is not None
                                    else 10**9,
                                    offer.connection_count,
                                ),
                            )
                            flex_result_rows.append(
                                {
                                    "Origin": query.origin,
                                    "Destination": query.destination,
                                    "Date": query.departure_date.isoformat(),
                                    "cheapest_price": str(cheapest.total_amount),
                                    "Price / person": (
                                        f"{cheapest.total_amount / flex_passengers:.2f} GBP"
                                    ),
                                    "Duration": (
                                        f"{cheapest.total_duration_minutes} min"
                                        if cheapest.total_duration_minutes is not None
                                        else "Unknown"
                                    ),
                                    "Stops": cheapest.connection_count,
                                    "Google Flights": (
                                        cheapest.booking_url
                                        if isinstance(getattr(cheapest, "booking_url", None), str)
                                        else "N/A"
                                    ),
                                    "Provider": "Duffel test",
                                    "_offers": offers,
                                }
                            )
        except (
            SerpApiConfigurationError,
            SerpApiError,
            DuffelConfigurationError,
            DuffelAPIError,
            ValueError,
        ) as exc:
            st.error(str(exc))

        if flex_result_rows:
            ranked_flex_rows = sorted(
                [
                    row
                    for row in flex_result_rows
                    if row.get("cheapest_price")
                ],
                key=lambda row: Decimal(str(row["cheapest_price"]))
                / Decimal(int(flex_passengers)),
            )
            display_flex_rows = [
                {
                    key: value
                    for key, value in row.items()
                    if key not in ("cheapest_price", "_offers", "Cache")
                }
                for row in ranked_flex_rows
            ]
            st.subheader("Flexible flights")
            st.dataframe(
                pd.DataFrame(display_flex_rows),
                use_container_width=True,
                hide_index=True,
            )
            for row in ranked_flex_rows:
                row_offers = row.get("_offers") or []
                if row_offers:
                    with st.expander(
                        f"{row['Origin']} -> {row['Destination']} ({row['Date']}) — Top 10 options",
                        expanded=False,
                    ):
                        st.dataframe(
                            pd.DataFrame(compact_offer_rows(row_offers, limit=10)),
                            use_container_width=True,
                            hide_index=True,
                        )
    st.stop()

st.header("Holiday draft")

draft = st.session_state["holiday_draft"]
draft_col1, draft_col2, draft_col3 = st.columns(3)
with draft_col1:
    draft["origin_airport"] = airport_selectbox(
        "Starting airport",
        draft["origin_airport"],
        "draft_origin_airport",
        None,
    )
with draft_col2:
    draft["departure_date"] = st.date_input(
        "Outbound departure",
        value=draft["departure_date"],
        min_value=config.date_window.earliest_departure,
        max_value=config.date_window.latest_return,
    )
with draft_col3:
    draft["passengers"] = st.number_input(
        "Adults",
        min_value=1,
        max_value=9,
        value=int(draft["passengers"]),
    )

draft_option_col1, draft_option_col2 = st.columns(2)
with draft_option_col1:
    cabin_labels = ("Economy", "Premium economy", "Business", "First")
    cabin_values = ("economy", "premium_economy", "business", "first")
    selected_cabin = st.selectbox(
        "Cabin",
        cabin_labels,
        index=cabin_labels.index(
            cabin_labels[cabin_values.index(draft["cabin"])]
        )
        if draft["cabin"] in cabin_values
        else 0,
        key="draft_cabin",
    )
    draft["cabin"] = cabin_values[cabin_labels.index(selected_cabin)]
with draft_option_col2:
    stops_labels = ("Direct", "At most 1 layover", "At most 2 layovers")
    stops_values = ("nonstop", "one_stop_or_fewer", "two_stops_or_fewer")
    selected_stops = st.selectbox(
        "Maximum stops",
        stops_labels,
        index=(
            stops_labels.index(
                {
                    "nonstop": "Direct",
                    "one_stop_or_fewer": "At most 1 layover",
                    "two_stops_or_fewer": "At most 2 layovers",
                }.get(draft["maximum_stops"], "At most 1 layover")
            )
        ),
        key="draft_maximum_stops",
    )
    draft["maximum_stops"] = stops_values[
        stops_labels.index(selected_stops)
    ]

st.subheader("Destinations and stays")
for index, destination in enumerate(draft["destinations"]):
    destination_col1, destination_col2, destination_col3 = st.columns([2, 1, 1])
    with destination_col1:
        destination["airport"] = airport_selectbox(
            f"Destination {index + 1}",
            destination["airport"],
            f"draft_destination_airport_{index}",
            None,
        )
    with destination_col2:
        destination["nights"] = st.number_input(
            f"Nights {index + 1}",
            min_value=0,
            max_value=60,
            value=int(destination["nights"]),
            key=f"draft_destination_nights_{index}",
        )
    with destination_col3:
        st.write("")
        st.write("")
        if st.button(
            "Remove",
            key=f"draft_destination_remove_{index}",
            disabled=len(draft["destinations"]) == 1,
        ):
            draft["destinations"].pop(index)
            st.rerun()

suggested_airport, suggested_date = "", draft["departure_date"]
if draft["destinations"]:
    try:
        suggested_airport, suggested_date = suggested_next_destination(draft)
    except ValueError:
        pass

with st.expander("Add another destination"):
    with st.form("add_holiday_destination"):
        add_col1, add_col2 = st.columns(2)
        with add_col1:
            new_airport = airport_selectbox(
                "Airport",
                suggested_airport,
                "add_holiday_destination_airport",
                None,
            )
        with add_col2:
            new_nights = st.number_input(
                "Nights",
                min_value=0,
                max_value=60,
                value=3,
            )
        st.caption(f"Arrival date is derived automatically: {suggested_date}")
        if st.form_submit_button("Add destination"):
            draft["destinations"].append(
                {
                    "airport": new_airport,
                    "nights": int(new_nights),
                }
            )
            st.rerun()

try:
    validated_draft = validate_holiday_draft(draft)
except ValueError as exc:
    validated_draft = None
    st.error(str(exc))

if validated_draft:
    timeline = []
    for destination in validated_draft["destinations"]:
        timeline.append(
            f"{destination['airport']} "
            f"{destination['arrival_date']} to "
            f"{destination['departure_date']} "
            f"({destination['nights']} nights)"
        )
    st.success(
        f"Draft complete: {validated_draft['origin_airport']} -> "
        + " -> ".join(timeline)
        + f" -> {validated_draft['origin_airport']} "
        f"(return {validated_draft['return_date']})"
    )

    current_destinations = [
        {
            "airport": d["airport"],
            "arrival_date": str(d["arrival_date"]),
            "departure_date": str(d["departure_date"]),
            "nights": d["nights"],
        }
        for d in validated_draft["destinations"]
    ]
    if "_last_destinations_snapshot" not in st.session_state:
        st.session_state["_last_destinations_snapshot"] = current_destinations
    elif st.session_state["_last_destinations_snapshot"] != current_destinations:
        st.session_state["_last_destinations_snapshot"] = current_destinations
        st.session_state["selected_first_leg"] = None
        st.session_state["first_leg_offers"] = []
        st.session_state["selected_next_leg"] = []
        st.session_state["next_leg_offers"] = []
        st.session_state["selected_return_leg"] = None
        st.session_state["return_leg_offers"] = []
        st.session_state.pop("suggested_nearby", None)

    st.header("Flight legs")
    try:
        first_leg_parameters = build_first_leg_search(validated_draft)
    except ValueError as exc:
        first_leg_parameters = None
        st.error(str(exc))

    if first_leg_parameters:
        st.caption(
            f"{first_leg_parameters['departure_id']} -> "
            f"{first_leg_parameters['arrival_id']} on "
            f"{first_leg_parameters['outbound_date']} "
            f"for {first_leg_parameters['adults']} adult(s)"
        )

        first_leg_uncached = 1
        first_leg_cache_status = "key required"
        if st.session_state["serpapi_api_key"]:
            try:
                with SerpApiClient(
                    api_key=st.session_state["serpapi_api_key"],
                    project_root=PROJECT_ROOT,
                ) as client:
                    is_cached = client.has_fresh_cache(first_leg_parameters)
                    first_leg_uncached = 0 if is_cached else 1
                    first_leg_cache_status = (
                        "exact cache hit" if is_cached else "new network search"
                    )
            except SerpApiConfigurationError as exc:
                st.error(str(exc))

        st.info(
            f"Preflight: {first_leg_uncached} uncached SerpApi request(s); "
            f"{first_leg_cache_status}."
        )

        remaining = max(
            0,
            int(st.session_state["request_limit"])
            - int(st.session_state["serpapi_session_requests"]),
        )
        if first_leg_uncached > remaining:
            st.error(
                f"This first-leg search needs {first_leg_uncached} request(s), "
                f"but only {remaining} remain in the UI session limit."
            )

        if not st.session_state["selected_first_leg"]:
            first_leg_confirmed = st.checkbox(
                "I confirm this first-leg SerpApi search",
                value=False,
                key="confirm_first_leg",
            )
            run_first_leg = st.button(
                "Search first leg",
                type="primary",
                disabled=not (
                    st.session_state["serpapi_api_key"]
                    and first_leg_uncached <= remaining
                    and first_leg_confirmed
                ),
            )
        else:
            run_first_leg = False

        if run_first_leg:
            try:
                with SerpApiClient(
                    api_key=st.session_state["serpapi_api_key"],
                    project_root=PROJECT_ROOT,
                ) as client:
                    payload, cache_status = client.search(first_leg_parameters)
                if cache_status == "network":
                    record_app_request(st.session_state)
                else:
                    record_app_request(st.session_state, cache_hit=True)
                st.session_state["first_leg_offers"] = parse_serpapi_itineraries(
                    payload,
                    passenger_count=int(first_leg_parameters["adults"]),
                    currency="GBP",
                    cache_status=cache_status,
                    searched_at=None,
                )
                if not st.session_state["first_leg_offers"]:
                    st.info("No flights available for this route and date.")
            except (SerpApiConfigurationError, SerpApiError) as exc:
                record_app_request(st.session_state, failed=True)
                st.session_state["first_leg_offers"] = []
                st.error(str(exc))

        if (
            st.session_state["first_leg_offers"]
            and not st.session_state["selected_first_leg"]
        ):
            offer_rows = compact_offer_rows(st.session_state["first_leg_offers"])
            st.dataframe(
                pd.DataFrame(offer_rows),
                use_container_width=True,
                hide_index=True,
            )
            option_labels = [
                (
                    f"Option {row['Option']}: {row['Price / person']} | "
                    f"{row['Duration']} | {row['Stops']} stop(s) | "
                    f"{row['Layovers']}"
                )
                for row in offer_rows
            ]
            ranked_first_leg_offers = rank_offers(
                st.session_state["first_leg_offers"]
            )[:10]
            selected_option = st.radio(
                "Choose the first-leg itinerary",
                range(len(option_labels)),
                format_func=lambda index: option_labels[index],
                key="selected_first_leg_option",
            )
            selected_offer = ranked_first_leg_offers[selected_option]
            if st.button("Save selected first leg"):
                st.session_state["selected_first_leg"] = {
                    "origin": selected_offer.journey_slices[0].origin,
                    "destination": selected_offer.journey_slices[-1].destination,
                    "departure_date": first_leg_parameters["outbound_date"],
                    "price": str(selected_offer.total_amount),
                    "currency": selected_offer.currency,
                    "duration_minutes": selected_offer.total_duration_minutes,
                    "stops": selected_offer.connection_count,
                    "layovers": [
                        {
                            "airport": layover.airport,
                            "duration_minutes": layover.duration_minutes,
                            "overnight": layover.overnight,
                        }
                        for layover in selected_offer.layovers
                    ],
                    "offer_id": selected_offer.offer_id,
                    "booking_url": selected_offer.booking_url,
                    "provider": selected_offer.provider,
                    "provider_mode": selected_offer.provider_mode,
                }
                st.success("Selected first leg saved in this browser session.")
                st.rerun()

        if st.session_state["selected_first_leg"]:
            selected = st.session_state["selected_first_leg"]
            with st.expander(
                "First leg selected",
                expanded=False,
            ):
                st.success(
                    "Saved first leg: "
                    f"{selected['origin']}-{selected['destination']} | "
                    f"{selected['price']} {selected['currency']} | "
                    f"{selected['stops']} stop(s)"
                )
                if st.button("Change first leg", key="change_first_leg"):
                    st.session_state["selected_first_leg"] = None
                    st.rerun()
                if st.button("Delete first leg", key="delete_first_leg"):
                    st.session_state["selected_first_leg"] = None
                    st.session_state["first_leg_offers"] = []
                    st.rerun()

        if st.session_state["selected_first_leg"]:
            destinations = validated_draft["destinations"]
            raw_next = st.session_state.get("selected_next_leg")
            if isinstance(raw_next, list):
                next_legs = list(raw_next)
            elif raw_next:
                next_legs = [raw_next]
            else:
                next_legs = []

            for leg_idx, selected_next in enumerate(next_legs):
                with st.expander(
                    f"Selected leg {leg_idx + 2}: {selected_next['origin']} - {selected_next['destination']}",
                    expanded=False,
                ):
                    next_per_person = Decimal(str(selected_next["price"])) / max(
                        1, int(validated_draft["passengers"])
                    )
                    st.success(
                        f"{selected_next['origin']} - {selected_next['destination']} | "
                        f"{next_per_person:.2f} {selected_next['currency']} / person"
                    )
                    if selected_next.get("booking_url"):
                        st.markdown(f"[Open in Google Flights]({selected_next['booking_url']})")
                    if st.button(
                        f"Change leg {leg_idx + 2}",
                        key=f"change_suggested_next_leg_{leg_idx}",
                    ):
                        next_legs.pop(leg_idx)
                        st.session_state["selected_next_leg"] = next_legs
                        st.rerun()
                    if st.button(
                        f"Delete leg {leg_idx + 2}",
                        key=f"delete_suggested_next_leg_{leg_idx}",
                    ):
                        next_legs.pop(leg_idx)
                        st.session_state["selected_next_leg"] = next_legs
                        st.session_state["next_leg_offers"] = []
                        st.session_state.pop("suggested_nearby", None)
                        st.rerun()

            leg_origin = ""
            leg_destination = ""
            if len(next_legs) >= len(destinations):
                st.success("All flight legs including the return flight are selected.")
            if len(next_legs) < len(destinations):
                leg_origin = (
                next_legs[-1]["destination"]
                if next_legs
                else st.session_state["selected_first_leg"]["destination"]
            )

            next_dest_idx = len(next_legs) + 1
            if next_dest_idx < len(destinations):
                leg_destination = destinations[next_dest_idx]["airport"]
            else:
                leg_destination = validated_draft["origin_airport"]

            st.subheader(
                f"{leg_origin} - {leg_destination}"
                if leg_destination != validated_draft["origin_airport"]
                or leg_origin != leg_destination
                else f"{leg_origin} - {leg_destination}"
            )

            leg_col1, leg_col2 = st.columns(2)
            with leg_col1:
                leg_origin = airport_selectbox(
                    "Leg origin",
                    leg_origin,
                    f"suggested_leg_origin_{len(next_legs)}",
                    None,
                )
            with leg_col2:
                leg_destination = airport_selectbox(
                    "Leg destination",
                    leg_destination,
                    f"suggested_leg_destination_{len(next_legs)}",
                    None,
                )

            use_ground_transfer = st.checkbox(
                "Use a ground transfer or alternate airport",
                value=False,
                key="suggested_leg_ground_transfer",
            )
            if use_ground_transfer:
                nearby_radius = st.slider(
                    "Nearby airport radius (km)",
                    min_value=50,
                    max_value=2000,
                    value=200,
                    step=50,
                    key="suggested_leg_radius",
                )
                if st.button("Find nearby airports", key="suggested_find_nearby"):
                    try:
                        nearby = find_nearby_airports(
                            leg_origin,
                            PROJECT_ROOT,
                            radius_km=float(nearby_radius),
                            airport_types=("large_airport",),
                        )
                        st.session_state["suggested_nearby"] = nearby[:100]
                    except ValueError as exc:
                        st.error(str(exc))
                if st.session_state.get("suggested_nearby"):
                    nearby_rows = [
                        {
                            "Airport": result.airport.iata_code,
                            "Name": result.airport.name,
                            "Straight-line km": round(result.distance_km, 1),
                            "Country": country_name(result.airport.iso_country),
                        }
                        for result in st.session_state["suggested_nearby"]
                    ]
                    st.dataframe(
                        pd.DataFrame(nearby_rows),
                        use_container_width=True,
                        hide_index=True,
                    )
                    alternate_origin = st.selectbox(
                        "Approved alternate departure airport",
                        [
                            result.airport.iata_code
                            for result in st.session_state["suggested_nearby"]
                        ],
                        key="suggested_alternate_origin",
                    )
                    if st.button("Use alternate departure airport"):
                        st.session_state["approved_suggested_origin"] = alternate_origin
                original_arrival_airport = leg_origin
                if st.session_state.get("approved_suggested_origin"):
                    leg_origin = st.session_state["approved_suggested_origin"]
                    st.caption(f"Approved alternate origin: {leg_origin}")

                if st.button("Check Transfer Time"):
                    try:
                        route = get_surface_route(
                            PROJECT_ROOT,
                            original_arrival_airport,
                            leg_origin,
                            max_straight_line_km=nearby_radius,
                        )
                        duration_text = (
                            f"{route.duration_minutes / 60:.1f} hours"
                            if route.duration_minutes is not None
                            and route.duration_minutes >= 60
                            else (
                                f"{route.duration_minutes:.0f} minutes"
                                if route.duration_minutes is not None
                                else "time unknown"
                            )
                        )
                        st.success(
                            f"{route.origin_iata}-{route.destination_iata}: "
                            f"{route.distance_km:.1f} km, {duration_text}"
                        )
                    except (OSRMError, ValueError) as exc:
                        st.error(str(exc))
            else:
                st.session_state.pop("suggested_nearby", None)
                st.session_state.pop("approved_suggested_origin", None)

            try:
                leg_date = (
                    destinations[next_dest_idx]["arrival_date"]
                    if next_dest_idx < len(destinations)
                    else destinations[-1]["departure_date"]
                )
                leg_parameters = build_next_leg_search(
                    leg_origin,
                    leg_destination,
                    leg_date,
                    int(validated_draft["passengers"]),
                    validated_draft["cabin"],
                    validated_draft["maximum_stops"],
                )
            except (ValueError, IndexError) as exc:
                leg_parameters = None
                st.error(str(exc))

            if leg_parameters:
                uncached = 1
                cache_status = "key required"
                if st.session_state["serpapi_api_key"]:
                    try:
                        with SerpApiClient(
                            api_key=st.session_state["serpapi_api_key"],
                            project_root=PROJECT_ROOT,
                        ) as client:
                            cached = client.has_fresh_cache(leg_parameters)
                            uncached = 0 if cached else 1
                            cache_status = "exact cache hit" if cached else "new network search"
                    except SerpApiConfigurationError as exc:
                        st.error(str(exc))
                st.info(
                    f"Preflight: {uncached} uncached SerpApi request(s); "
                    f"{cache_status}."
                )
                confirmed = st.checkbox(
                    "I confirm this flight leg",
                    key="confirm_suggested_leg",
                )
                run_leg = st.button(
                    "Search flight leg",
                    type="primary",
                    disabled=not (
                        st.session_state["serpapi_api_key"]
                        and confirmed
                    ),
                )
                if run_leg:
                    try:
                        with SerpApiClient(
                            api_key=st.session_state["serpapi_api_key"],
                            project_root=PROJECT_ROOT,
                        ) as client:
                            payload, request_status = client.search(leg_parameters)
                        if request_status == "network":
                            record_app_request(st.session_state)
                        else:
                            record_app_request(st.session_state, cache_hit=True)
                        st.session_state["next_leg_offers"] = parse_serpapi_itineraries(
                            payload,
                            passenger_count=int(validated_draft["passengers"]),
                            currency="GBP",
                            cache_status=request_status,
                            searched_at=None,
                        )
                        if not st.session_state["next_leg_offers"]:
                            st.info("No flights available for this route and date.")
                    except (SerpApiConfigurationError, SerpApiError) as exc:
                        record_app_request(st.session_state, failed=True)
                        st.session_state["next_leg_offers"] = []
                        st.error(str(exc))

                if st.session_state["next_leg_offers"]:
                    ranked = rank_offers(st.session_state["next_leg_offers"])[:10]
                    rows = compact_offer_rows(ranked)
                    st.dataframe(
                        pd.DataFrame(rows),
                        use_container_width=True,
                        hide_index=True,
                    )
                    labels = [
                        f"Option {row['Option']}: {row['Price / person']} | "
                        f"{row['Duration']} | {row['Stops']} stop(s)"
                        for row in rows
                    ]
                    choice = st.radio(
                        "Choose flight leg",
                        range(len(labels)),
                        format_func=lambda index: labels[index],
                        key="choose_suggested_leg",
                    )
                    offer = ranked[choice]
                    if st.button("Save selected flight leg"):
                        next_legs.append(
                            {
                                "origin": offer.journey_slices[0].origin,
                                "destination": offer.journey_slices[-1].destination,
                                "departure_date": leg_parameters["outbound_date"],
                                "price": str(offer.total_amount),
                                "currency": offer.currency,
                                "duration_minutes": offer.total_duration_minutes,
                                "stops": offer.connection_count,
                                "layovers": [],
                                "offer_id": offer.offer_id,
                                "booking_url": offer.booking_url,
                                "provider": offer.provider,
                                "provider_mode": offer.provider_mode,
                            }
                        )
                        st.session_state["selected_next_leg"] = next_legs
                        st.session_state["next_leg_offers"] = []
                        st.session_state.pop("suggested_nearby", None)
                        st.rerun()

    if False:
        destinations = validated_draft["destinations"]
        leg_origin_default = (
            st.session_state["selected_next_leg"]["destination"]
            if st.session_state["selected_next_leg"]
            else (
                st.session_state["selected_first_leg"]["destination"]
                if st.session_state["selected_first_leg"]
                else validated_draft["origin_airport"]
            )
        )
        leg_type = st.pills(
            "Flight leg",
            ("Next destination", "Return to origin"),
            default="Next destination",
            key="ordered_flight_leg_type",
        )

        if leg_type == "Next destination":
            destination_options = []
            origin_index = next(
                (
                    index
                    for index, destination in enumerate(destinations)
                    if destination["airport"] == leg_origin_default
                ),
                -1,
            )
            if origin_index >= 0 and origin_index + 1 < len(destinations):
                destination_options = [
                    destinations[origin_index + 1]["airport"]
                ]
            elif origin_index == -1:
                destination_options = [
                    destination["airport"]
                    for destination in destinations
                    if destination["airport"] != leg_origin_default
                ]
            if not destination_options:
                st.info("No additional destination flight legs remain.")
                leg_parameters = None
            else:
                leg_origin = airport_selectbox(
                    "Flight origin",
                    leg_origin_default,
                    "ordered_leg_origin",
                    None,
                )
                leg_destination = airport_selectbox(
                    "Next destination",
                    destination_options[0],
                    "ordered_leg_destination",
                    None,
                )
                use_ground_transfer = st.checkbox(
                    "Use a ground transfer or alternate departure airport",
                    value=False,
                    key="ordered_leg_ground_transfer",
                )
                if use_ground_transfer:
                    ground_radius = st.slider(
                        "Nearby airport radius (km)",
                        min_value=50,
                        max_value=2000,
                        value=200,
                        step=50,
                        key="ordered_leg_nearby_radius",
                    )
                    if st.button("Find nearby airports", key="ordered_leg_find_nearby"):
                        try:
                            nearby = find_nearby_airports(
                                leg_origin,
                                PROJECT_ROOT,
                                radius_km=float(ground_radius),
                            )
                            st.session_state["ordered_leg_nearby"] = nearby[:20]
                        except ValueError as exc:
                            st.error(str(exc))
                    if st.session_state.get("ordered_leg_nearby"):
                        alternate_options = [
                            result.airport.iata_code
                            for result in st.session_state["ordered_leg_nearby"]
                        ]
                        alternate_origin = st.selectbox(
                            "Alternate departure airport",
                            alternate_options,
                            key="ordered_leg_alternate_origin",
                        )
                        if st.button("Use alternate departure airport"):
                            st.session_state["approved_ordered_leg_origin"] = alternate_origin
                    if st.session_state.get("approved_ordered_leg_origin"):
                        leg_origin = st.session_state["approved_ordered_leg_origin"]
                        st.caption(f"Approved alternate origin: {leg_origin}")
                else:
                    st.session_state.pop("ordered_leg_nearby", None)
                    st.session_state.pop("approved_ordered_leg_origin", None)
                leg_date = st.date_input(
                    "Flight departure",
                    value=validated_draft["departure_date"],
                    min_value=validated_draft["departure_date"],
                    max_value=config.date_window.latest_return,
                    key="ordered_leg_date",
                )
                leg_parameters = build_next_leg_search(
                    leg_origin,
                    leg_destination,
                    leg_date,
                    int(validated_draft["passengers"]),
                    validated_draft["cabin"],
                    validated_draft["maximum_stops"],
                )
                result_key = "next_leg_offers"
                selected_key = "selected_next_leg"
        else:
            return_origin_default = (
                st.session_state["selected_next_leg"]["destination"]
                if st.session_state["selected_next_leg"]
                else destinations[-1]["airport"]
            )
            leg_origin = airport_selectbox(
                "Return origin",
                return_origin_default,
                "ordered_return_origin",
                None,
            )
            leg_destination = airport_selectbox(
                "Return destination",
                validated_draft["origin_airport"],
                "ordered_return_destination",
                None,
            )
            leg_date = st.date_input(
                "Return departure",
                value=validated_draft["return_date"],
                min_value=validated_draft["departure_date"],
                max_value=config.date_window.latest_return,
                key="ordered_return_date",
            )
            leg_parameters = build_return_leg_search(
                leg_origin,
                leg_destination,
                leg_date,
                int(validated_draft["passengers"]),
                validated_draft["cabin"],
                validated_draft["maximum_stops"],
            )
            result_key = "return_leg_offers"
            selected_key = "selected_return_leg"

        if leg_parameters is not None:
            uncached = 1
            cache_status = "key required"
            if st.session_state["serpapi_api_key"]:
                try:
                    with SerpApiClient(
                        api_key=st.session_state["serpapi_api_key"],
                        project_root=PROJECT_ROOT,
                    ) as client:
                        cached = client.has_fresh_cache(leg_parameters)
                        uncached = 0 if cached else 1
                        cache_status = "exact cache hit" if cached else "new network search"
                except SerpApiConfigurationError as exc:
                    st.error(str(exc))
            remaining = max(
                0,
                int(st.session_state["request_limit"])
                - int(st.session_state["serpapi_session_requests"]),
            )
            st.info(
                f"Preflight: {uncached} uncached SerpApi request(s); "
                f"{cache_status}. {remaining} remaining."
            )
            confirmed = st.checkbox(
                "I confirm this flight-leg search",
                key=f"confirm_{selected_key}",
            )
            run_leg = st.button(
                "Search flight leg",
                type="primary",
                disabled=not (
                    st.session_state["serpapi_api_key"]
                    and confirmed
                    and uncached <= remaining
                ),
            )
            if run_leg:
                try:
                    with SerpApiClient(
                        api_key=st.session_state["serpapi_api_key"],
                        project_root=PROJECT_ROOT,
                    ) as client:
                        payload, request_status = client.search(leg_parameters)
                    if request_status == "network":
                        record_app_request(st.session_state)
                    else:
                        record_app_request(st.session_state, cache_hit=True)
                    st.session_state[result_key] = parse_serpapi_itineraries(
                        payload,
                        passenger_count=int(validated_draft["passengers"]),
                        currency="GBP",
                        cache_status=request_status,
                        searched_at=None,
                    )
                except (SerpApiConfigurationError, SerpApiError) as exc:
                    record_app_request(st.session_state, failed=True)
                    st.error(str(exc))

            offers = st.session_state.get(result_key, [])
            if offers:
                ranked = rank_offers(offers)[:10]
                rows = compact_offer_rows(ranked)
                st.dataframe(
                    pd.DataFrame(rows),
                    use_container_width=True,
                    hide_index=True,
                )
                labels = [
                    f"Option {row['Option']}: {row['Price / person']} | "
                    f"{row['Duration']} | {row['Stops']} stop(s)"
                    for row in rows
                ]
                choice = st.radio(
                    "Choose flight leg",
                    range(len(labels)),
                    format_func=lambda index: labels[index],
                    key=f"choose_{selected_key}",
                )
                offer = ranked[choice]
                if st.button("Save selected flight leg", key=f"save_{selected_key}"):
                    st.session_state[selected_key] = {
                        "origin": offer.journey_slices[0].origin,
                        "destination": offer.journey_slices[-1].destination,
                        "departure_date": leg_parameters["outbound_date"],
                        "price": str(offer.total_amount),
                        "currency": offer.currency,
                        "duration_minutes": offer.total_duration_minutes,
                        "stops": offer.connection_count,
                        "layovers": [
                            {
                                "airport": layover.airport,
                                "duration_minutes": layover.duration_minutes,
                                "overnight": layover.overnight,
                            }
                            for layover in offer.layovers
                        ],
                        "offer_id": offer.offer_id,
                        "provider": offer.provider,
                        "provider_mode": offer.provider_mode,
                    }
                    st.success("Selected flight leg saved.")
                    if st.button("Delete selected flight leg", key=f"delete_{selected_key}"):
                        st.session_state[selected_key] = None
                        st.session_state[result_key] = []
                        st.rerun()

    if False and validated_draft and len(validated_draft["destinations"]) > 1:
        st.header("Next destination and flight")
        first_destination = validated_draft["destinations"][0]
        next_destination = validated_draft["destinations"][1]
        next_origin_default = (
            st.session_state["selected_first_leg"]["destination"]
            if st.session_state["selected_first_leg"]
            else first_destination["airport"]
        )

        next_col1, next_col2, next_col3 = st.columns(3)
        with next_col1:
            next_origin = airport_selectbox(
                "Next-flight origin",
                next_origin_default,
                "next_leg_origin",
                None,
            )
        with next_col2:
            next_destination_airport = airport_selectbox(
                "Next destination airport",
                next_destination["airport"],
                "next_leg_destination",
                None,
            )
        with next_col3:
            next_departure = st.date_input(
                "Next-flight departure",
                value=next_destination["arrival_date"],
                min_value=first_destination["departure_date"],
                max_value=config.date_window.latest_return,
                key="next_leg_departure",
            )

        use_road_transfer = st.checkbox(
            "Use a road transfer or alternate departure airport",
            value=next_origin_default != first_destination["airport"],
            key="use_next_leg_road_transfer",
        )

        nearby_radius = 200
        if use_road_transfer:
            st.subheader("Nearby airport alternatives")
            nearby_radius = st.slider(
                "Straight-line radius (km)",
                min_value=50,
                max_value=2000,
                value=200,
                step=50,
                key="next_leg_radius",
            )
            nearby_type_label = st.pills(
                "Airport size",
                ("Large", "Medium", "Small", "Any"),
                default="Large",
                key="next_leg_airport_type",
            )
            nearby_type = {
                "Large": "large_airport",
                "Medium": "medium_airport",
                "Small": "small_airport",
                "Any": "Any",
            }[nearby_type_label]
            if st.button("Find nearby airports", key="find_next_leg_airports"):
                try:
                    nearby = find_nearby_airports(
                        next_origin,
                        PROJECT_ROOT,
                        radius_km=float(nearby_radius),
                        airport_types=(
                            ()
                            if nearby_type == "Any"
                            else (nearby_type,)
                        ),
                    )
                    st.session_state["nearby_next_leg_airports"] = nearby[:20]
                except ValueError as exc:
                    st.error(str(exc))

            if st.session_state.get("nearby_next_leg_airports"):
                nearby_rows = [
                    {
                        "Airport": result.airport.iata_code,
                        "Name": result.airport.name,
                        "Straight-line km": round(result.distance_km, 1),
                        "Type": result.airport.airport_type,
                        "Country": country_name(result.airport.iso_country),
                    }
                    for result in st.session_state["nearby_next_leg_airports"]
                ]
                st.dataframe(
                    pd.DataFrame(nearby_rows),
                    use_container_width=True,
                    hide_index=True,
                )
                selected_airport = st.selectbox(
                    "Approved alternate departure airport",
                    [
                        result.airport.iata_code
                        for result in st.session_state["nearby_next_leg_airports"]
                    ],
                    key="approved_next_leg_airport",
                )
                if st.button("Use approved alternate airport"):
                    st.session_state["approved_next_leg_origin"] = selected_airport
                    st.success(
                        f"{selected_airport} selected. Add its road transfer "
                        "approval before treating it as an existing part of the trip."
                    )
        else:
            st.session_state.pop("nearby_next_leg_airports", None)
            st.session_state.pop("approved_next_leg_origin", None)

        if st.session_state.get("approved_next_leg_origin"):
            next_origin = st.session_state["approved_next_leg_origin"]
            st.caption(f"Approved next-leg origin: {next_origin}")

        transfer_origin = (
            st.session_state.get("approved_next_leg_origin")
            if use_road_transfer
            else next_origin
        )
        valid_transfer_origin = (
            isinstance(transfer_origin, str)
            and len(transfer_origin.strip()) == 3
            and transfer_origin.strip().isalpha()
        )
        if use_road_transfer and not valid_transfer_origin:
            st.warning("Select an exact three-letter IATA airport for the road transfer.")

        if (
            use_road_transfer
            and valid_transfer_origin
            and transfer_origin.upper() != first_destination["airport"]
        ):
            if st.button("Check Transfer Time"):
                try:
                    route = get_surface_route(
                        PROJECT_ROOT,
                        first_destination["airport"],
                        transfer_origin,
                        max_straight_line_km=nearby_radius,
                    )
                    st.session_state["surface_transfer_results"][
                        f"{first_destination['airport']}->{transfer_origin}"
                    ] = {
                        "distance_km": route.distance_km,
                        "duration_minutes": route.duration_minutes,
                        "provider": route.provider,
                        "cache_status": route.cache_status,
                    }
                    duration_text = (
                        f"{route.duration_minutes / 60:.1f} hours"
                        if route.duration_minutes is not None
                        and route.duration_minutes >= 60
                        else (
                            f"{route.duration_minutes:.0f} minutes"
                            if route.duration_minutes is not None
                            else "time unknown"
                        )
                    )
                    st.success(
                        f"{route.origin_iata}-{route.destination_iata}: "
                        f"{route.distance_km:.1f} km, "
                        f"{duration_text} "
                        f"({route.cache_status})"
                    )
                    st.caption(
                        "Prototype route only. No toll or live traffic guarantee."
                    )
                except (OSRMError, ValueError) as exc:
                    st.error(str(exc))

            pair_key = f"{first_destination['airport']}->{transfer_origin}"
            pair_result = st.session_state["surface_transfer_results"].get(pair_key)
            if pair_result:
                summary = transfer_summary(
                    first_destination["airport"],
                    transfer_origin,
                    pair_result,
                )
                distance = (
                    f"{summary['distance_km']:.1f} km"
                    if summary["distance_km"] is not None
                    else "distance unknown"
                )
                duration = (
                    f"{summary['duration_minutes']:.1f} min"
                    if summary["duration_minutes"] is not None
                    else "duration unknown"
                )
                st.caption(
                    f"Surface preview: {distance}, {duration}; "
                    f"cost {summary['cost_status']} "
                    f"({summary['provider'] or 'provider unknown'})"
                )

            transfer_decision = "approved"
            if use_road_transfer and valid_transfer_origin:
                transfer_decision = get_transfer_decision(
                    st.session_state,
                    first_destination["airport"],
                    transfer_origin,
                )
            decision_label = st.radio(
                "Transfer decision",
                ("Approved", "Excluded", "Cost unknown"),
                index=("Approved", "Excluded", "Cost unknown").index(
                    {
                        "approved": "Approved",
                        "excluded": "Excluded",
                        "unpriced": "Cost unknown",
                    }.get(
                    transfer_decision
                    )
                ),
                horizontal=True,
                key=f"transfer_decision_{first_destination['airport']}_{transfer_origin}",
            )
            if st.button("Save transfer decision"):
                decision_value = {
                    "Approved": "approved",
                    "Excluded": "excluded",
                    "Cost unknown": "unpriced",
                }[decision_label]
                set_transfer_decision(
                    st.session_state,
                    first_destination["airport"],
                    transfer_origin,
                    decision_value,
                )
                st.success(
                    f"{first_destination['airport']}->{transfer_origin}: "
                    f"{decision_label}"
                )

        transfer_decision = "approved"
        if (
            use_road_transfer
            and valid_transfer_origin
            and transfer_origin.upper()
            != first_destination["airport"].upper()
        ):
            transfer_decision = get_transfer_decision(
                st.session_state,
                first_destination["airport"],
                transfer_origin,
            )
        if transfer_decision == "excluded":
            st.error(
                "This surface transfer is excluded. The next-leg flight search "
                "is blocked until its status is changed."
            )

        try:
            if transfer_decision == "excluded":
                next_parameters = None
            else:
                next_parameters = build_next_leg_search(
                    origin=next_origin,
                    destination=next_destination_airport,
                    departure_date=next_departure,
                    passengers=int(validated_draft["passengers"]),
                    cabin=validated_draft["cabin"],
                    maximum_stops=validated_draft["maximum_stops"],
                )
        except ValueError as exc:
            next_parameters = None
            st.error(str(exc))

        if next_parameters:
            st.subheader("Next-flight SerpApi preflight")
            uncached = 1
            cache_status = "key required"
            if st.session_state["serpapi_api_key"]:
                try:
                    with SerpApiClient(
                        api_key=st.session_state["serpapi_api_key"],
                        project_root=PROJECT_ROOT,
                    ) as client:
                        is_cached = client.has_fresh_cache(next_parameters)
                        uncached = 0 if is_cached else 1
                        cache_status = (
                            "exact cache hit" if is_cached else "new network search"
                        )
                except SerpApiConfigurationError as exc:
                    st.error(str(exc))

            remaining = max(
                0,
                int(st.session_state["request_limit"])
                - int(st.session_state["serpapi_session_requests"]),
            )
            st.info(
                f"Preflight: {uncached} uncached SerpApi request(s); "
                f"{cache_status}. "
                f"{remaining} remaining in the UI session limit."
            )

            confirmed = st.checkbox(
                "I confirm this next-leg SerpApi search",
                value=False,
                key="confirm_next_leg",
            )
            run_next_leg = st.button(
                "Search next leg",
                type="primary",
                disabled=not (
                    st.session_state["serpapi_api_key"]
                    and uncached <= remaining
                    and confirmed
                ),
            )

            if run_next_leg:
                try:
                    with SerpApiClient(
                        api_key=st.session_state["serpapi_api_key"],
                        project_root=PROJECT_ROOT,
                    ) as client:
                        payload, request_status = client.search(next_parameters)
                    if request_status == "network":
                        record_app_request(st.session_state)
                    else:
                        record_app_request(st.session_state, cache_hit=True)
                    st.session_state["next_leg_offers"] = parse_serpapi_itineraries(
                        payload,
                        passenger_count=int(validated_draft["passengers"]),
                        currency="GBP",
                        cache_status=request_status,
                        searched_at=None,
                    )
                except (SerpApiConfigurationError, SerpApiError) as exc:
                    record_app_request(st.session_state, failed=True)
                    st.session_state["next_leg_offers"] = []
                    st.error(str(exc))

            if (
                st.session_state["next_leg_offers"]
                and not st.session_state["selected_next_leg"]
            ):
                st.dataframe(
                    pd.DataFrame(
                        compact_offer_rows(st.session_state["next_leg_offers"])
                    ),
                    use_container_width=True,
                    hide_index=True,
                )
                next_option_labels = [
                    (
                        f"Option {row['Option']}: {row['Price / person']} | "
                        f"{row['Duration']} | {row['Stops']} stop(s) | "
                        f"{row['Layovers']}"
                    )
                    for row in compact_offer_rows(
                        st.session_state["next_leg_offers"]
                    )
                ]
                ranked_next_leg_offers = rank_offers(
                    st.session_state["next_leg_offers"]
                )[:10]
                next_option = st.radio(
                    "Choose the next-leg itinerary",
                    range(len(next_option_labels)),
                    format_func=lambda index: next_option_labels[index],
                    key="selected_next_leg_option",
                )
                next_offer = ranked_next_leg_offers[next_option]
                if st.button("Save selected next leg"):
                    st.session_state["selected_next_leg"] = {
                        "origin": next_offer.journey_slices[0].origin,
                        "destination": next_offer.journey_slices[-1].destination,
                        "departure_date": next_parameters["outbound_date"],
                        "price": str(next_offer.total_amount),
                        "currency": next_offer.currency,
                        "duration_minutes": next_offer.total_duration_minutes,
                        "stops": next_offer.connection_count,
                        "layovers": [
                            {
                                "airport": layover.airport,
                                "duration_minutes": layover.duration_minutes,
                                "overnight": layover.overnight,
                            }
                            for layover in next_offer.layovers
                        ],
                        "offer_id": next_offer.offer_id,
                        "provider": next_offer.provider,
                        "provider_mode": next_offer.provider_mode,
                    }
                    st.success("Selected next leg saved in this browser session.")
                    st.rerun()
            if st.session_state["selected_next_leg"]:
                selected_next = st.session_state["selected_next_leg"]
                with st.expander("Next leg selected", expanded=False):
                    st.success(
                        "Saved next leg: "
                        f"{selected_next['origin']}-{selected_next['destination']} | "
                        f"{selected_next['price']} {selected_next['currency']} | "
                        f"{selected_next['stops']} stop(s)"
                    )
                    if st.button("Change next leg", key="change_next_leg"):
                        st.session_state["selected_next_leg"] = None
                        st.rerun()
if False and validated_draft:
    final_destination = validated_draft["destinations"][-1]
    return_origin_default = (
        st.session_state["selected_next_leg"]["destination"]
        if st.session_state["selected_next_leg"]
        else final_destination["airport"]
    )
    return_col1, return_col2 = st.columns(2)
    with return_col1:
        return_origin = airport_selectbox(
            "Return origin airport",
            return_origin_default,
            "return_leg_origin",
            None,
        )
    with return_col2:
        return_date = st.date_input(
            "Return departure",
            value=final_destination["departure_date"],
            min_value=final_destination["arrival_date"],
            max_value=config.date_window.latest_return,
            key="return_leg_date",
        )

    try:
        return_parameters = build_return_leg_search(
            origin_destination=return_origin,
            return_destination=validated_draft["origin_airport"],
            return_date=return_date,
            passengers=int(validated_draft["passengers"]),
            cabin=validated_draft["cabin"],
            maximum_stops=validated_draft["maximum_stops"],
        )
    except ValueError as exc:
        return_parameters = None
        st.error(str(exc))

    if return_parameters:
        st.caption(
            f"{return_parameters['departure_id']} -> "
            f"{return_parameters['arrival_id']} on "
            f"{return_parameters['outbound_date']}"
        )
        uncached = 1
        cache_status = "key required"
        if st.session_state["serpapi_api_key"]:
            try:
                with SerpApiClient(
                    api_key=st.session_state["serpapi_api_key"],
                    project_root=PROJECT_ROOT,
                ) as client:
                    cached = client.has_fresh_cache(return_parameters)
                    uncached = 0 if cached else 1
                    cache_status = (
                        "exact cache hit" if cached else "new network search"
                    )
            except SerpApiConfigurationError as exc:
                st.error(str(exc))

        remaining = max(
            0,
            int(st.session_state["request_limit"])
            - int(st.session_state["serpapi_session_requests"]),
        )
        st.info(
            f"Preflight: {uncached} uncached SerpApi request(s); "
            f"{cache_status}. "
            f"{remaining} remaining in the UI session limit."
        )
        confirmed = st.checkbox(
            "I confirm this return-leg SerpApi search",
            value=False,
            key="confirm_return_leg",
        )
        run_return = st.button(
            "Search return leg",
            type="primary",
            disabled=not (
                st.session_state["serpapi_api_key"]
                and uncached <= remaining
                and confirmed
            ),
        )

        if run_return:
            try:
                with SerpApiClient(
                    api_key=st.session_state["serpapi_api_key"],
                    project_root=PROJECT_ROOT,
                ) as client:
                    payload, request_status = client.search(return_parameters)
                if request_status == "network":
                    record_app_request(st.session_state)
                else:
                    record_app_request(st.session_state, cache_hit=True)
                st.session_state["return_leg_offers"] = parse_serpapi_itineraries(
                    payload,
                    passenger_count=int(validated_draft["passengers"]),
                    currency="GBP",
                    cache_status=request_status,
                    searched_at=None,
                )
            except (SerpApiConfigurationError, SerpApiError) as exc:
                record_app_request(st.session_state, failed=True)
                st.session_state["return_leg_offers"] = []
                st.error(str(exc))

        if (
            st.session_state["return_leg_offers"]
            and not st.session_state["selected_return_leg"]
        ):
            return_rows = compact_offer_rows(
                st.session_state["return_leg_offers"]
            )
            st.dataframe(
                pd.DataFrame(return_rows),
                use_container_width=True,
                hide_index=True,
            )
            return_labels = [
                (
                    f"Option {row['Option']}: {row['Price / person']} | "
                    f"{row['Duration']} | {row['Stops']} stop(s)"
                )
                for row in return_rows
            ]
            ranked_return_leg_offers = rank_offers(
                st.session_state["return_leg_offers"]
            )[:10]
            return_option = st.radio(
                "Choose the return-leg itinerary",
                range(len(return_labels)),
                format_func=lambda index: return_labels[index],
                key="selected_return_leg_option",
            )
            return_offer = ranked_return_leg_offers[return_option]
            if st.button("Save selected return leg"):
                st.session_state["selected_return_leg"] = {
                    "origin": return_offer.journey_slices[0].origin,
                    "destination": return_offer.journey_slices[-1].destination,
                    "departure_date": return_parameters["outbound_date"],
                    "price": str(return_offer.total_amount),
                    "currency": return_offer.currency,
                    "duration_minutes": return_offer.total_duration_minutes,
                    "stops": return_offer.connection_count,
                    "layovers": [
                        {
                            "airport": layover.airport,
                            "duration_minutes": layover.duration_minutes,
                            "overnight": layover.overnight,
                        }
                        for layover in return_offer.layovers
                    ],
                    "offer_id": return_offer.offer_id,
                    "provider": return_offer.provider,
                    "provider_mode": return_offer.provider_mode,
                }
                st.success("Selected return leg saved in this browser session.")
                st.rerun()
            if st.session_state["selected_return_leg"]:
                selected_return = st.session_state["selected_return_leg"]
                with st.expander("Return leg selected", expanded=False):
                    st.success(
                        "Saved return leg: "
                        f"{selected_return['origin']}-{selected_return['destination']} | "
                        f"{selected_return['price']} {selected_return['currency']} | "
                        f"{selected_return['stops']} stop(s)"
                    )
                    if st.button("Change return leg", key="change_return_leg"):
                        st.session_state["selected_return_leg"] = None
                        st.rerun()

st.header("Complete trip timeline")
try:
    summary_draft = validate_holiday_draft(draft)
except ValueError as exc:
    summary_draft = None
    st.error(str(exc))

if summary_draft:
    trip_summary = build_trip_summary(
        summary_draft,
        st.session_state["selected_first_leg"],
        st.session_state["selected_next_leg"],
        st.session_state["surface_transfer_decisions"],
        st.session_state["surface_transfer_results"],
        st.session_state["selected_return_leg"],
    )

    timeline_rows = []
    for destination in trip_summary["stays"]:
        timeline_rows.append(
            {
                "Order": len(timeline_rows) + 1,
                "Type": "Stay",
                "Route": (
                    f"{destination['airport']} "
                    f"{destination['arrival_date']} to "
                    f"{destination['departure_date']}"
                ),
                "Cost": "",
                "Status": f"{destination['nights']} nights",
            }
        )
    for leg in trip_summary["flight_legs"]:
        timeline_rows.append(
            {
                "Order": len(timeline_rows) + 1,
                "Type": "Flight",
                "Route": (
                    f"{leg['origin']}->{leg['destination']} "
                    f"on {leg['departure_date']}"
                ),
                "Cost": f"{leg['price']} {leg['currency']}",
                "Status": "unverified live comparison",
            }
        )
    for transfer in trip_summary["transfers"]:
        timeline_rows.append(
            {
                "Order": len(timeline_rows) + 1,
                "Type": "Ground transfer",
                "Route": f"{transfer['origin']}->{transfer['destination']}",
                "Cost": "unknown",
                "Status": transfer["decision"],
            }
        )

    st.dataframe(
        pd.DataFrame(timeline_rows),
        use_container_width=True,
        hide_index=True,
    )

    total_col1, total_col2, total_col3 = st.columns(3)
    with total_col1:
        st.metric(
            "Selected flight total",
            f"{trip_summary['flight_total']} {trip_summary['currency']}",
        )
    with total_col2:
        st.metric(
            "Per person",
            f"{trip_summary['per_person_flight_total']} "
            f"{trip_summary['currency']}",
        )
    with total_col3:
        st.metric(
            "Ground costs",
            "Unknown",
        )

    st.warning(
        "Flight totals include only saved selected flight legs. "
        "Ground costs, accommodation and ticket protection are not included."
    )

    export_col1, export_col2, export_col3 = st.columns(3)
    with export_col1:
        draft_export_payload = {
            "draft": summary_draft,
            "selected_first_leg": st.session_state["selected_first_leg"],
            "selected_next_leg": st.session_state["selected_next_leg"],
            "selected_return_leg": st.session_state.get("selected_return_leg"),
            "transfer_decisions": st.session_state["surface_transfer_decisions"],
            "transfer_results": st.session_state["surface_transfer_results"],
        }
        raw_download_name = st.session_state.get("save_draft_filename", "").strip()
        clean_download_name = "".join(
            ch if ch.isalnum() or ch in ("-", "_") else "_"
            for ch in raw_download_name
        ).strip("_")
        download_filename = (
            f"{clean_download_name}.json" if clean_download_name else "holiday_draft.json"
        )
        st.download_button(
            "Export JSON draft",
            data=json.dumps(draft_export_payload, indent=2, default=str),
            file_name=download_filename,
            mime="application/json",
        )
    with export_col2:
        if st.button("Export timeline CSV"):
            timeline_path, totals_path = export_trip_summary_csv(
                trip_summary,
                PROJECT_ROOT / "data" / "drafts",
            )
            st.success(
                f"Saved {timeline_path} and {totals_path}"
            )
    with export_col3:
        save_name = st.text_input(
            "Save as file name",
            value="",
            placeholder="e.g. test_save",
            key="save_draft_filename",
        )
        if st.button("Save holiday draft"):
            saved_path = save_holiday_draft(
                PROJECT_ROOT,
                summary_draft,
                st.session_state["selected_first_leg"],
                st.session_state["selected_next_leg"],
                st.session_state["surface_transfer_decisions"],
                st.session_state["surface_transfer_results"],
                filename=save_name,
            )
            st.success(f"Saved {saved_path}")

if planner_tab == "Holiday Trip":
    st.stop()

st.header("Flexible-date exact-date matrix")
st.caption(
   "SerpApi has no native calendar range. The app creates one exact-date "
   "request for each route/date combination."
)

flex_col1, flex_col2, flex_col3 = st.columns(3)
with flex_col1:
   flex_origin = airport_selectbox(
       "Flexible search origin",
       draft["origin_airport"],
       "flex_origin",
       None,
   )
with flex_col2:
   flex_destination_options = airport_options(
       PROJECT_ROOT,
       country_code=None,
   )
   flex_default = (
       draft["destinations"][0]["airport"]
       if draft["destinations"]
       else "ZAG"
   )
   flex_default_option = next(
       (
           option for option in flex_destination_options
           if option_to_location(option) == flex_default
       ),
       flex_destination_options[0] if flex_destination_options else "",
   )
   flex_destination_selections = st.multiselect(
       "Flexible destination airports",
       flex_destination_options,
       default=[flex_default_option] if flex_default_option else [],
       key="flex_destinations",
   )
   flex_destinations_text = ",".join(
       option_to_location(option)
       for option in flex_destination_selections
   )
with flex_col3:
   flex_start = st.date_input(
       "Window start",
       value=draft["departure_date"],
       key="flex_start",
   )

flex_end = st.date_input(
   "Window end",
   value=min(
       draft["departure_date"],
       config.date_window.latest_return,
   ),
   key="flex_end",
)

try:
   flex_destinations = parse_iata_codes(flex_destinations_text)
   flexible_queries = build_flexible_date_queries(
       flex_origin,
       flex_destinations,
       flex_start,
       flex_end,
   )
except ValueError as exc:
   flexible_queries = ()
   st.error(str(exc))

if flexible_queries:
   st.subheader("Flexible-date preflight")
   st.dataframe(
       pd.DataFrame(
           [
               {
                   "Origin": query.origin,
                   "Destination": query.destination,
                   "Exact date": query.departure_date.isoformat(),
               }
               for query in flexible_queries
           ]
       ),
       use_container_width=True,
       hide_index=True,
   )

   if st.session_state["serpapi_api_key"]:
       try:
           with SerpApiClient(
               api_key=st.session_state["serpapi_api_key"],
               project_root=PROJECT_ROOT,
           ) as client:
               uncached = 0
               statuses = {}
               for query in flexible_queries:
                   parameters = {
                       "departure_id": query.origin,
                       "arrival_id": query.destination,
                       "outbound_date": query.departure_date.isoformat(),
                       "adults": int(draft["passengers"]),
                       "travel_class": {
                           "economy": 1,
                           "premium_economy": 2,
                           "business": 3,
                           "first": 4,
                       }.get(draft["cabin"], 1),
                       "type": 2,
                       "gl": "uk",
                       "hl": "en",
                       "currency": "GBP",
                       "stops": {
                           "nonstop": 1,
                           "one_stop_or_fewer": 2,
                           "two_stops_or_fewer": 3,
                       }.get(draft["maximum_stops"], 2),
                   }
                   cached = client.has_fresh_cache(parameters)
                   statuses[
                       (query.origin, query.destination, query.departure_date)
                   ] = "cache hit" if cached else "new network search"
                   if not cached:
                       uncached += 1
       except SerpApiConfigurationError as exc:
           uncached = len(flexible_queries)
           statuses = {}
           st.error(str(exc))
   else:
       uncached = len(flexible_queries)
       statuses = {}

   cache_hits = len(flexible_queries) - uncached
   remaining = max(
       0,
       int(st.session_state["request_limit"])
       - int(st.session_state["serpapi_session_requests"]),
   )
   st.info(
       f"Preflight: {uncached} uncached request(s), "
       f"{cache_hits} cache hit(s). "
       f"{remaining} remaining in the UI session limit."
   )

   if uncached > remaining:
       st.error(
           f"The flexible-date matrix needs {uncached} uncached request(s), "
           f"but only {remaining} remain."
       )

   flexible_confirmed = st.checkbox(
       f"I confirm {uncached} new SerpApi network search(es)",
       value=False,
       key="confirm_flexible_dates",
   )
   run_flexible = st.button(
       "Run flexible-date matrix",
       type="primary",
       disabled=not (
           st.session_state["serpapi_api_key"]
           and uncached <= remaining
           and flexible_confirmed
       ),
   )

   if run_flexible:
       result_rows = []
       with SerpApiClient(
           api_key=st.session_state["serpapi_api_key"],
           project_root=PROJECT_ROOT,
       ) as client:
           for query in flexible_queries:
               parameters = {
                   "departure_id": query.origin,
                   "arrival_id": query.destination,
                   "outbound_date": query.departure_date.isoformat(),
                   "adults": int(draft["passengers"]),
                   "travel_class": {
                       "economy": 1,
                       "premium_economy": 2,
                       "business": 3,
                       "first": 4,
                   }.get(draft["cabin"], 1),
                   "type": 2,
                   "gl": "uk",
                   "hl": "en",
                   "currency": "GBP",
                   "stops": {
                       "nonstop": 1,
                       "one_stop_or_fewer": 2,
                       "two_stops_or_fewer": 3,
                   }.get(draft["maximum_stops"], 2),
               }
               try:
                   payload, cache_status = client.search(parameters)
                   if cache_status == "network":
                       record_app_request(st.session_state)
                   else:
                       record_app_request(st.session_state, cache_hit=True)
                   offers = parse_serpapi_itineraries(
                       payload,
                       passenger_count=int(draft["passengers"]),
                       currency="GBP",
                       cache_status=cache_status,
                       searched_at=None,
                   )
                   if offers:
                       cheapest = min(
                           offers,
                           key=lambda offer: offer.total_amount,
                       )
                       result_rows.append(
                           {
                               "Origin": query.origin,
                               "Destination": query.destination,
                               "Date": query.departure_date.isoformat(),
                               "cheapest_price": str(cheapest.total_amount),
                               "Cheapest price": f"{cheapest.total_amount:.2f} GBP",
                               "duration_minutes": cheapest.total_duration_minutes,
                               "Duration": (
                                   f"{cheapest.total_duration_minutes} min"
                                   if cheapest.total_duration_minutes is not None
                                   else "Unknown"
                               ),
                               "stops": cheapest.connection_count,
                               "Stops": cheapest.connection_count,
                               "offers": offers,
                               "Cache": cache_status,
                           }
                       )
                   else:
                       result_rows.append(
                           {
                               "Origin": query.origin,
                               "Destination": query.destination,
                               "Date": query.departure_date.isoformat(),
                               "cheapest_price": None,
                               "Cheapest price": "No offer",
                               "duration_minutes": None,
                               "Duration": "",
                               "stops": None,
                               "Stops": "",
                               "offers": [],
                               "Cache": cache_status,
                           }
                       )
               except SerpApiError as exc:
                   record_app_request(st.session_state, failed=True)
                   result_rows.append(
                       {
                           "Origin": query.origin,
                           "Destination": query.destination,
                           "Date": query.departure_date.isoformat(),
                           "cheapest_price": None,
                           "Cheapest price": "Error",
                           "duration_minutes": None,
                           "Duration": str(exc),
                           "stops": None,
                           "Stops": "",
                           "offers": [],
                           "Cache": "failed",
                       }
                   )

       st.session_state["flexible_date_results"] = rank_flexible_date_results(
           result_rows
       )

       if st.session_state["flexible_date_results"]:
           display_rows = [
               {
                   key: value
                   for key, value in row.items()
                   if key not in {
                       "cheapest_price",
                       "duration_minutes",
                       "stops",
                       "offers",
                   }
               }
               for row in st.session_state["flexible_date_results"]
           ]
           st.subheader("Cheapest and shortest flexible-date results")
           st.dataframe(
               pd.DataFrame(display_rows),
               use_container_width=True,
               hide_index=True,
           )

st.header("Quick airport comparison")
st.caption(
    "Compare one origin against multiple airports on one exact departure date."
)

provider = "SerpApi"
st.info(
    "SerpApi results are Google Flights comparison data, not locked fares."
)

col1, col2, col3 = st.columns(3)
with col1:
    origin = airport_selectbox(
        "Origin airport",
        draft["origin_airport"],
        "quick_origin_airport",
        None,
    )
with col2:
    first_destination_default = (
        draft["destinations"][0]["airport"]
        if draft["destinations"]
        else "ZAG"
    )
    quick_destination_options = airport_options(
        PROJECT_ROOT,
        country_code=None,
    )
    quick_defaults = []
    for code in (first_destination_default, "DBV", "SPU"):
        default_option = next(
            (
                option for option in quick_destination_options
                if option_to_location(option) == code
            ),
            "",
        )
        if default_option:
            quick_defaults.append(default_option)
    quick_destination_selections = st.multiselect(
        "Destination airports",
        quick_destination_options,
        default=list(dict.fromkeys(quick_defaults)),
        key="quick_destination_airports",
    )
    destination_text = ",".join(
        option_to_location(option)
        for option in quick_destination_selections
    )
with col3:
    departure_date = st.date_input(
        "Exact departure date",
        value=config.date_window.earliest_departure,
        min_value=config.date_window.earliest_departure,
        max_value=config.date_window.latest_return,
    )

preferences_col1, preferences_col2, preferences_col3 = st.columns(3)
with preferences_col1:
    passengers = st.number_input(
        "Adults",
        min_value=1,
        max_value=9,
        value=config.passengers,
        key="quick_comparison_passengers",
    )
with preferences_col2:
    cabin = st.selectbox(
        "Cabin",
        ("economy", "premium_economy", "business", "first"),
        index=0,
        key="quick_comparison_cabin",
    )
with preferences_col3:
    stops_label = st.selectbox(
        "Maximum stops",
        ("Direct", "At most 1 layover", "At most 2 layovers"),
        index=1,
        key="quick_comparison_stops",
    )

stops_value = {
    "Direct": 1,
    "At most 1 layover": 2,
    "At most 2 layovers": 3,
}[stops_label]
duffel_connections = {
    "Direct": 0,
    "At most 1 layover": 1,
    "At most 2 layovers": 2,
}[stops_label]

try:
    destinations = parse_iata_codes(destination_text)
    queries = build_route_comparison_queries(
        origin,
        destinations,
        departure_date,
    )
except ValueError as exc:
    st.error(str(exc))
    queries = ()

if queries:
    st.subheader("Request preflight")
    preflight_rows = [
        {
            "Origin": query.origin,
            "Destination": query.destination,
            "Date": query.departure_date.isoformat(),
            "Provider": provider,
        }
        for query in queries
    ]
    st.dataframe(pd.DataFrame(preflight_rows), use_container_width=True, hide_index=True)

if provider == "SerpApi":
    if not st.session_state["serpapi_api_key"]:
        st.warning("Enter your own SerpApi key in the sidebar before searching.")

    if queries:
        try:
            with SerpApiClient(
                api_key=st.session_state["serpapi_api_key"] or None,
                project_root=PROJECT_ROOT,
            ) as client:
                uncached = 0
                cache_statuses = {}
                for query in queries:
                    parameters = {
                        "departure_id": query.origin,
                        "arrival_id": query.destination,
                        "outbound_date": query.departure_date.isoformat(),
                        "adults": int(passengers),
                        "travel_class": {
                            "economy": 1,
                            "premium_economy": 2,
                            "business": 3,
                            "first": 4,
                        }[cabin],
                        "type": 2,
                        "gl": "uk",
                        "hl": "en",
                        "currency": "GBP",
                        "stops": stops_value,
                    }
                    fresh = client.has_fresh_cache(parameters)
                    cache_statuses[(query.origin, query.destination)] = (
                        "cache hit" if fresh else "new network search"
                    )
                    if not fresh:
                        uncached += 1
        except SerpApiConfigurationError:
            uncached = len(queries)
            cache_statuses = {
                (query.origin, query.destination): "key required"
                for query in queries
            }

        cache_rows = [
            {
                "Route": f"{query.origin}->{query.destination}",
                "Status": cache_statuses[(query.origin, query.destination)],
            }
            for query in queries
        ]
        st.dataframe(pd.DataFrame(cache_rows), use_container_width=True, hide_index=True)
        st.info(
            f"Preflight: {uncached} uncached SerpApi search(es), "
            f"{len(queries) - uncached} cache hit(s)."
        )

        remaining = max(
            0,
            int(st.session_state["request_limit"])
            - int(st.session_state["serpapi_session_requests"]),
        )
        if uncached > remaining:
            st.error(
                f"This comparison needs {uncached} uncached request(s), "
                f"but only {remaining} remain in the UI session limit."
            )

        confirmed = st.checkbox(
            f"I confirm {uncached} new SerpApi network request(s)",
            value=False,
        )
        run_search = st.button(
            "Run SerpApi comparison",
            type="primary",
            disabled=not (
                queries
                and st.session_state["serpapi_api_key"]
                and uncached <= remaining
                and confirmed
            ),
        )

        if run_search:
            result_rows = []
            with SerpApiClient(
                api_key=st.session_state["serpapi_api_key"],
                project_root=PROJECT_ROOT,
            ) as client:
                for query in queries:
                    parameters = {
                        "departure_id": query.origin,
                        "arrival_id": query.destination,
                        "outbound_date": query.departure_date.isoformat(),
                        "adults": int(passengers),
                        "travel_class": {
                            "economy": 1,
                            "premium_economy": 2,
                            "business": 3,
                            "first": 4,
                        }[cabin],
                        "type": 2,
                        "gl": "uk",
                        "hl": "en",
                        "currency": "GBP",
                        "stops": stops_value,
                    }
                    try:
                        payload, cache_status = client.search(parameters)
                        if cache_status == "network":
                            record_app_request(st.session_state)
                        else:
                            record_app_request(st.session_state, cache_hit=True)
                        offers = parse_serpapi_itineraries(
                            payload,
                            passenger_count=int(passengers),
                            currency="GBP",
                            cache_status=cache_status,
                            searched_at=None,
                        )
                        if offers:
                            cheapest = min(
                                offers,
                                key=lambda offer: offer.total_amount,
                            )
                            layover_text = ", ".join(
                                (
                                    f"{layover.airport} "
                                    f"{layover.duration_minutes}m"
                                    + (" overnight" if layover.overnight else "")
                                )
                                for layover in cheapest.layovers
                            ) or "none"
                            duration_text = (
                                f"{cheapest.total_duration_minutes} min"
                                if cheapest.total_duration_minutes is not None
                                else ""
                            )
                            result_rows.append(
                                {
                                    "Route": f"{query.origin}->{query.destination}",
                                    "Cheapest price": f"{cheapest.total_amount:.2f} GBP",
                                    "Total duration": duration_text,
                                    "Stops": cheapest.connection_count,
                                    "Layovers": layover_text,
                                    "Cache": cache_status,
                                }
                            )
                        else:
                            result_rows.append(
                                {
                                    "Route": f"{query.origin}->{query.destination}",
                                    "Cheapest price": "No offer",
                                    "Total duration": "",
                                    "Stops": "",
                                    "Cache": cache_status,
                                }
                            )
                    except SerpApiError as exc:
                        record_app_request(st.session_state, failed=True)
                        result_rows.append(
                            {
                                "Route": f"{query.origin}->{query.destination}",
                                "Cheapest price": "Error",
                                "Total duration": str(exc),
                                "Stops": "",
                                "Cache": "failed",
                            }
                        )

            st.subheader("SerpApi comparison")
            st.dataframe(pd.DataFrame(result_rows), use_container_width=True, hide_index=True)
            st.caption(
                "Displayed prices are volatile comparisons and are not locked fares."
            )

else:
    st.info(
        "Duffel test quick comparison: request count will be one Duffel offer "
        "request per route/date."
    )
    confirmed = st.checkbox(
        f"I confirm {len(queries)} Duffel test network request(s)",
        value=False,
    )
    run_duffel = st.button(
        "Run Duffel test comparison",
        type="primary",
        disabled=not (queries and confirmed),
    )
    if run_duffel:
        result_rows = []
        try:
            with DuffelClient() as client:
                for query in queries:
                    try:
                        _, offers = search_one_way(
                            client=client,
                            origin=query.origin,
                            destination=query.destination,
                            departure_date=query.departure_date,
                            passenger_count=int(passengers),
                            cabin_class=cabin,
                            maximum_connections=duffel_connections,
                        )
                        st.session_state["duffel_test_requests"] += 1
                        if offers:
                            cheapest = min(offers, key=lambda offer: offer.total_amount)
                            result_rows.append(
                                {
                                    "Route": f"{query.origin}->{query.destination}",
                                    "Cheapest test price": (
                                        f"{cheapest.total_amount:.2f} "
                                        f"{cheapest.currency}"
                                    ),
                                    "Stops": cheapest.connection_count,
                                    "Provider": "Duffel test",
                                }
                            )
                        else:
                            result_rows.append(
                                {
                                    "Route": f"{query.origin}->{query.destination}",
                                    "Cheapest test price": "No test offer",
                                    "Stops": "",
                                    "Provider": "Duffel test",
                                }
                            )
                    except (DuffelAPIError, ValueError) as exc:
                        result_rows.append(
                            {
                                "Route": f"{query.origin}->{query.destination}",
                                "Cheapest test price": "Error",
                                "Stops": str(exc),
                                "Provider": "Duffel test",
                            }
                        )
        except (DuffelConfigurationError, DuffelAPIError) as exc:
            st.error(str(exc))

        if result_rows:
            st.subheader("Duffel test comparison")
            st.dataframe(
                pd.DataFrame(result_rows),
                use_container_width=True,
                hide_index=True,
            )
