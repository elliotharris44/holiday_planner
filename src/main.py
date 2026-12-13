import argparse
from datetime import date
from pathlib import Path

from config.trip_config import TRIP_CONFIG, validate_trip_config
from src.airports.catalogue import AirportCatalogueError
from src.airports.nearby import find_nearby_airports
from src.surface.osrm import OSRMError, get_surface_route
from src.api.duffel_client import DuffelAPIError, DuffelClient, DuffelConfigurationError
from src.providers import (
    FlightProviderConfigurationError,
    get_flight_provider,
)
from src.output.export_results import save_multi_city_search_result, save_search_results
from src.output.comparison_report import (
    export_ranked_itineraries,
    format_comparison_table,
    load_search_parameters,
)
from src.optimisation.itinerary_builder import (
    ItineraryBuildError,
    build_holiday_schedules,
)
from src.optimisation.america_trip import build_america_trip_plan
from src.optimisation.ranking import (
    RankingError,
    rank_complete_itineraries,
    rank_configured_itineraries,
)
from src.search.flight_search import (
    MAX_SEARCHES_PER_RUN,
    FlightSearchError,
    JourneySliceRequest,
    build_multi_city_request,
    build_search_matrix,
    search_many,
    search_multi_city,
    search_one_way,
)
from src.search.planned_search import build_planned_search_plan


def parse_airport_codes(value: str) -> list[str]:
    codes = [code.strip().upper() for code in value.split(",") if code.strip()]
    if not codes or any(len(code) != 3 or not code.isalpha() for code in codes):
        raise argparse.ArgumentTypeError(
            "provide comma-separated three-letter IATA airport codes"
        )
    return codes


def parse_journey_slices(value: str) -> list[JourneySliceRequest]:
    slices: list[JourneySliceRequest] = []
    try:
        for item in value.split(","):
            origin, destination, raw_date = item.strip().split(":")
            slices.append(
                JourneySliceRequest(
                    origin=origin,
                    destination=destination,
                    departure_date=date.fromisoformat(raw_date),
                )
            )
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            "use comma-separated ORIGIN:DESTINATION:YYYY-MM-DD slices"
        ) from exc
    if len(slices) < 2:
        raise argparse.ArgumentTypeError("provide at least two journey slices")
    return slices


def parse_stopover_airports(value: str) -> list[str]:
    try:
        return parse_airport_codes(value)
    except argparse.ArgumentTypeError as exc:
        raise argparse.ArgumentTypeError(
            "provide comma-separated stopover airport IATA codes"
        ) from exc


def parse_csv_filter(value: str) -> tuple[str, ...]:
    values = tuple(item.strip() for item in value.split(",") if item.strip())
    if not values:
        raise argparse.ArgumentTypeError("provide at least one comma-separated value")
    return values


def print_offer(rank: int, offer) -> None:
    per_person = offer.total_amount / offer.passenger_count
    print(
        f"\n{rank}. {offer.total_amount} {offer.currency} total "
        f"({per_person:.2f} {offer.currency} per person); "
        f"{offer.connection_count} connection(s) across {len(offer.journey_slices)} journey slice(s)"
    )
    if offer.expires_at:
        print(f"   Offer expires: {offer.expires_at}")
    for slice_number, journey_slice in enumerate(offer.journey_slices, start=1):
        slice_route = ""
        if journey_slice.origin or journey_slice.destination:
            slice_route = (
                f" ({journey_slice.origin or '?'} -> {journey_slice.destination or '?'})"
            )
        print(f"   Slice {slice_number}{slice_route}:")
        for segment in journey_slice.segments:
            carrier = (
                segment.operating_carrier
                or segment.marketing_carrier
                or "Carrier unavailable"
            )
            flight_number = f" {segment.flight_number}" if segment.flight_number else ""
            print(
                f"     {segment.origin or '?'} -> {segment.destination or '?'} "
                f"| {carrier}{flight_number} "
                f"| {segment.departure or '?'} - {segment.arrival or '?'}"
            )
    for stopover in offer.intentional_stopovers:
        duration = (
            f"{stopover.duration_hours:.1f} hours"
            if stopover.duration_hours is not None
            else "duration unavailable (time-zone/timestamp data missing)"
        )
        print(
            f"   Intentional stopover at {stopover.airport}: {duration}; "
            f"within configured stay duration: {stopover.within_configured_duration}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Americas Holiday Flight Optimiser")
    parser.add_argument(
        "--provider",
        choices=("duffel", "serpapi"),
        default="duffel",
        help="Flight provider; Duffel test-only is the default",
    )
    parser.add_argument(
        "--serpapi-search-confirmed",
        action="store_true",
        help="Explicitly authorize an uncached SerpApi network search",
    )
    parser.add_argument(
        "--serpapi-monthly-budget",
        type=int,
        default=250,
        help="Application-level monthly successful-search budget (default: 250)",
    )
    action = parser.add_mutually_exclusive_group()
    action.add_argument(
        "--verify-duffel",
        action="store_true",
        help="Verify the local Duffel test token using a read-only airport lookup",
    )
    action.add_argument(
        "--search-one-way",
        action="store_true",
        help="Search one-way Heathrow to San Francisco using Duffel test mode",
    )
    action.add_argument(
        "--search-flexible",
        action="store_true",
        help="Search a bounded matrix of one-way routes, airports and dates",
    )
    action.add_argument(
        "--search-multi-city",
        action="store_true",
        help="Search a dated multi-slice itinerary in Duffel test mode",
    )
    action.add_argument(
        "--plan-itineraries",
        action="store_true",
        help="Generate date-valid schedule candidates without contacting Duffel",
    )
    action.add_argument(
        "--plan-america-trip",
        action="store_true",
        help="Integrate Southwest USA and Mexico schedules for a bounded date window",
    )
    action.add_argument(
        "--rank-itineraries",
        action="store_true",
        help="Combine valid offers in one saved flexible-search run with schedule candidates",
    )
    action.add_argument(
        "--search-planned",
        action="store_true",
        help="Search planned schedule legs once, then rank and export complete matches",
    )
    action.add_argument(
        "--find-nearby-airports",
        metavar="IATA",
        help="Find usable IATA airports within a straight-line radius",
    )
    action.add_argument(
        "--surface-route",
        metavar="ORIGIN:DESTINATION",
        help="Prototype a public-OSRM driving route for one IATA airport pair",
    )
    parser.add_argument(
        "--slices",
        type=parse_journey_slices,
        help="Multi-city slices: ORIGIN:DESTINATION:YYYY-MM-DD, repeated comma-separated",
    )
    parser.add_argument(
        "--stopover-airports",
        type=parse_stopover_airports,
        help=(
            "Optional intentional stopovers, as comma-separated airports connecting "
            "adjacent slices (for example JFK)"
        ),
    )
    parser.add_argument(
        "--departure-date",
        type=date.fromisoformat,
        help="Departure date for --search-one-way; defaults to the first configured date",
    )
    parser.add_argument("--start-date", type=date.fromisoformat)
    parser.add_argument("--end-date", type=date.fromisoformat)
    parser.add_argument(
        "--origins",
        type=parse_airport_codes,
        help=(
            "Comma-separated origin IATA codes; defaults to all configured UK "
            "origins (also limits --search-planned)"
        ),
    )
    parser.add_argument(
        "--destinations",
        type=parse_airport_codes,
        help=(
            "Comma-separated destination IATA codes; defaults to configured "
            "Southwest airports"
        ),
    )
    parser.add_argument(
        "--southwest-arrivals",
        type=parse_airport_codes,
        help="Restrict planned searches to these Southwest arrival airports",
    )
    parser.add_argument(
        "--southwest-departures",
        type=parse_airport_codes,
        help="Restrict planned searches to these Southwest departure airports",
    )
    parser.add_argument(
        "--mexico-arrivals",
        type=parse_airport_codes,
        help="Restrict planned searches to these Mexico arrival airports",
    )
    parser.add_argument(
        "--mexico-departures",
        type=parse_airport_codes,
        help="Restrict planned searches to these Mexico departure airports",
    )
    parser.add_argument(
        "--max-searches",
        type=int,
        default=50,
        help=(
            "Maximum API requests for a flexible or planned search "
            f"(default: 50; max: {MAX_SEARCHES_PER_RUN})"
        ),
    )
    parser.add_argument(
        "--show-schedules",
        type=int,
        default=10,
        help="Number of schedule examples to print when planning (default: 10)",
    )
    parser.add_argument(
        "--results-file",
        type=Path,
        help="Path to one saved data/results/search_*.json flexible-search result",
    )
    parser.add_argument(
        "--radius-km",
        type=float,
        default=1000.0,
        help="Straight-line search radius in kilometres (default: 1000)",
    )
    parser.add_argument(
        "--airport-types",
        type=parse_csv_filter,
        help="Comma-separated airport types, for example large_airport,medium_airport",
    )
    parser.add_argument(
        "--countries",
        type=parse_csv_filter,
        help="Comma-separated ISO country codes, for example US,MX",
    )
    parser.add_argument(
        "--surface-max-straight-km",
        type=float,
        default=300.0,
        help="Maximum straight-line airport-pair distance for --surface-route",
    )
    parser.add_argument(
        "--include-nearby-candidates",
        action="store_true",
        help="Include offline large-airport candidates with --plan-america-trip",
    )
    args = parser.parse_args()

    config = validate_trip_config(TRIP_CONFIG)
    project_root = Path(__file__).resolve().parents[1]
    if args.provider == "serpapi":
        if not args.serpapi_search_confirmed:
            parser.exit(
                status=1,
                message=(
                    "SerpApi network searches are disabled. "
                    "Rerun only with --serpapi-search-confirmed."
                ),
            )
        try:
            get_flight_provider(
                "serpapi",
                serpapi_search_confirmed=True,
            )
        except FlightProviderConfigurationError as exc:
            parser.exit(status=1, message=f"Provider unavailable: {exc}\n")
    if args.provider == "duffel":
        print("Flight provider: Duffel test-only")
    if args.slices and not args.search_multi_city:
        parser.error("--slices can only be used with --search-multi-city")
    if args.stopover_airports and not args.search_multi_city:
        parser.error("--stopover-airports can only be used with --search-multi-city")
    if (
        args.plan_itineraries
        or args.plan_america_trip
        or args.rank_itineraries
        or args.search_planned
    ) and args.show_schedules < 0:
        parser.error("--show-schedules cannot be negative")
    if args.rank_itineraries and not args.results_file:
        parser.error("--rank-itineraries requires --results-file")
    if args.results_file and not args.rank_itineraries:
        parser.error("--results-file can only be used with --rank-itineraries")
    if not args.find_nearby_airports and (
        args.airport_types is not None
        or args.countries is not None
        or args.radius_km != 1000.0
    ):
        parser.error(
            "nearby-airport options require --find-nearby-airports"
        )
    if args.search_planned and args.results_file:
        parser.error("--search-planned creates its own results file; omit --results-file")
    if args.search_planned and args.departure_date:
        parser.error("--departure-date cannot be used with --search-planned")
    if args.search_planned and args.destinations:
        parser.error(
            "use --southwest-arrivals/--southwest-departures and "
            "--mexico-arrivals/--mexico-departures with --search-planned"
        )
    if not args.search_planned and any(
        option is not None
        for option in (
            args.southwest_arrivals,
            args.southwest_departures,
            args.mexico_arrivals,
            args.mexico_departures,
        )
    ):
        parser.error("destination-specific airport options require --search-planned")
    print("Americas Holiday Flight Optimiser")
    print(f"Travel year: {config.year}")
    print(
        f"Date window: {config.date_window.earliest_departure} "
        f"to {config.date_window.latest_return}"
    )
    print(f"Passengers: {config.passengers}")
    print(f"Currency: {config.currency}")

    if args.include_nearby_candidates and not args.plan_america_trip:
        parser.error(
            "--include-nearby-candidates requires --plan-america-trip"
        )

    if args.plan_america_trip:
        start_date = args.start_date or config.date_window.earliest_departure
        end_date = args.end_date or start_date
        try:
            plan = build_america_trip_plan(
                config,
                start_date,
                end_date,
                project_root if args.include_nearby_candidates else None,
            )
        except (ValueError, AirportCatalogueError) as exc:
            parser.exit(status=1, message=f"America trip planning failed: {exc}\n")

        print(
            f"\nAmerica trip plan: {len(plan.schedules)} complete schedule "
            f"candidate(s); departure dates {start_date} to {end_date}"
        )
        print(
            "14-day Southwest USA stay and 7-day Mexico stay; "
            "cross-airport transfers are explicit and unpriced."
        )
        for rank, schedule in enumerate(plan.schedules[:args.show_schedules], start=1):
            route = " -> ".join(schedule.route_order)
            print(
                f"{rank}. LHR -> {route} -> LHR"
                if schedule.origin_airport == "LHR"
                else f"{rank}. {schedule.origin_airport} -> {route} -> {schedule.origin_airport}"
            )
            print(
                f"   Depart {schedule.departure_date}; "
                f"return {schedule.return_date}; "
                f"{schedule.total_duration_days} days"
            )
            for stay in schedule.destination_stays:
                print(
                    f"   {stay.location}: {stay.arrival_airport}"
                    f"->{stay.departure_airport}; "
                    f"{stay.duration_days} days"
                )
            for transfer in schedule.airport_transfers:
                print(
                    f"   Surface transfer: {transfer.arrival_airport}"
                    f"->{transfer.departure_airport}; "
                    "distance/duration/cost unknown"
                )

        if args.include_nearby_candidates:
            print("\nNearby regional airport candidates:")
            shown = set()
            for regional in plan.regional_candidates:
                for result in regional.candidates[:5]:
                    key = (regional.region, regional.origin_iata, result.airport.iata_code)
                    if key in shown:
                        continue
                    shown.add(key)
                    print(
                        f"   {regional.region}/{regional.origin_iata}: "
                        f"{result.airport.iata_code} {result.airport.name}; "
                        f"{result.distance_km:.1f} km straight-line"
                    )

    if args.find_nearby_airports:
        try:
            nearby = find_nearby_airports(
                args.find_nearby_airports,
                project_root,
                radius_km=args.radius_km,
                airport_types=args.airport_types or (),
                countries=args.countries or (),
            )
        except AirportCatalogueError as exc:
            parser.exit(
                status=1,
                message=f"Nearby-airport search failed: {exc}\n",
            )

        origin = args.find_nearby_airports.strip().upper()
        filters = []
        if args.airport_types:
            filters.append(f"types={','.join(args.airport_types)}")
        if args.countries:
            filters.append(f"countries={','.join(args.countries)}")
        filter_text = f" ({'; '.join(filters)})" if filters else ""
        print(
            f"\nNearby IATA airport candidates from {origin}: "
            f"{len(nearby)} within {args.radius_km:g} km straight-line{filter_text}"
        )
        for rank, result in enumerate(nearby, start=1):
            airport = result.airport
            print(
                f"{rank}. {airport.iata_code} - {airport.name}; "
                f"{result.distance_km:.1f} km; "
                f"{airport.airport_type}; {airport.iso_country}"
            )
        print(
            "Distances are great-circle estimates. Road distance, duration, "
            "traffic, tolls and route suitability have not been checked."
        )

    if args.surface_route:
        try:
            origin, destination = (
                item.strip() for item in args.surface_route.split(":", 1)
            )
        except ValueError:
            origin = destination = ""
        if not origin or not destination:
            parser.exit(
                status=1,
                message="--surface-route requires ORIGIN:DESTINATION\n",
            )
        if config.surface_preferences.is_excluded(origin, destination):
            parser.exit(
                status=1,
                message=(
                    f"Surface route excluded by configuration: "
                    f"{origin}->{destination}\n"
                ),
            )
        straight_limit = min(
            args.surface_max_straight_km,
            config.surface_preferences.maximum_straight_line_km,
        )
        try:
            route = get_surface_route(
                project_root,
                origin,
                destination,
                max_straight_line_km=straight_limit,
            )
        except OSRMError as exc:
            parser.exit(status=1, message=f"Surface-route search failed: {exc}\n")

        print(
            f"\nSurface route prototype: {route.origin_iata} -> "
            f"{route.destination_iata}"
        )
        if route.distance_km is not None:
            print(f"Road distance: {route.distance_km:.1f} km")
        else:
            print("Road distance: unknown")
        if route.duration_minutes is not None:
            print(f"Estimated duration: {route.duration_minutes:.1f} minutes")
        else:
            print("Estimated duration: unknown")
        print(f"Status: {route.status}")
        print(f"Provider: {route.provider}")
        print(f"Cache status: {route.cache_status}")
        outside_limits = []
        if (
            route.distance_km is not None
            and route.distance_km
            > config.surface_preferences.maximum_road_distance_km
        ):
            outside_limits.append("road distance")
        if (
            route.duration_minutes is not None
            and route.duration_minutes
            > config.surface_preferences.maximum_road_duration_minutes
        ):
            outside_limits.append("road duration")
        if outside_limits:
            print(
                "Configuration warning: route exceeds configured "
                f"{' and '.join(outside_limits)} limit(s)."
            )
        print(
            "Prototype only: public FOSSGIS OSRM has no real-time traffic, "
            "toll or operating-conditions guarantees."
        )
        print(f"Map data attribution: {route.attribution}")

    if args.verify_duffel:
        try:
            with DuffelClient() as duffel:
                airports = duffel.get_airports(limit=1)
            print(
                "Duffel test authentication successful "
                f"({len(airports)} airport record retrieved)."
            )
        except (DuffelConfigurationError, DuffelAPIError) as exc:
            parser.exit(status=1, message=f"Duffel verification failed: {exc}\n")

    if args.search_one_way:
        departure_date = args.departure_date or config.date_window.earliest_departure
        if not (
            config.date_window.earliest_departure
            <= departure_date
            <= config.date_window.latest_return
        ):
            parser.error("departure date must be within the configured travel date window")
        origin = config.origin_airports[0]
        destination = config.destinations["southwest_usa"].airports[0]
        try:
            with DuffelClient() as duffel:
                request_id, offers = search_one_way(
                    client=duffel,
                    origin=origin,
                    destination=destination,
                    departure_date=departure_date,
                    passenger_count=config.passengers,
                    cabin_class=config.flight_preferences.cabin,
                    maximum_connections=config.flight_preferences.maximum_connections,
                )
        except (DuffelConfigurationError, DuffelAPIError, FlightSearchError) as exc:
            parser.exit(status=1, message=f"Duffel flight search failed: {exc}\n")

        print("Duffel test-mode results only - prices are not live fare estimates.")
        print(
            f"Search: {origin} to {destination} on {departure_date}; "
            f"{config.passengers} adults; {config.flight_preferences.cabin}."
        )
        print(f"Offer request: {request_id}")
        if not offers:
            print("Duffel returned no offers for this route and date.")
        for rank, offer in enumerate(offers, start=1):
            print_offer(rank, offer)

    if args.search_flexible:
        start_date = args.start_date or config.date_window.earliest_departure
        end_date = args.end_date or start_date
        if args.departure_date:
            parser.error("--departure-date cannot be combined with --search-flexible")
        if (
            start_date < config.date_window.earliest_departure
            or end_date > config.date_window.latest_return
        ):
            parser.error("search dates must be within the configured travel date window")
        if not 1 <= args.max_searches <= MAX_SEARCHES_PER_RUN:
            parser.error(f"--max-searches must be between 1 and {MAX_SEARCHES_PER_RUN}")

        origins = args.origins or config.origin_airports
        destinations = args.destinations or config.destinations["southwest_usa"].airports
        try:
            queries = build_search_matrix(
                origins=origins,
                destinations=destinations,
                start_date=start_date,
                end_date=end_date,
                maximum_searches=args.max_searches,
            )
            with DuffelClient() as duffel:
                results = search_many(
                    client=duffel,
                    queries=queries,
                    passenger_count=config.passengers,
                    cabin_class=config.flight_preferences.cabin,
                    maximum_connections=config.flight_preferences.maximum_connections,
                )
        except (ValueError, DuffelConfigurationError, DuffelAPIError, FlightSearchError) as exc:
            parser.exit(status=1, message=f"Flexible Duffel search failed: {exc}\n")

        project_root = Path(__file__).resolve().parents[1]
        try:
            output_path = save_search_results(
                results,
                project_root / "data" / "results",
                passengers=config.passengers,
                cabin=config.flight_preferences.cabin,
                maximum_connections=config.flight_preferences.maximum_connections,
            )
        except OSError as exc:
            parser.exit(
                status=1,
                message=f"Searches succeeded but results could not be saved: {exc}\n",
            )

        print("Duffel test-mode results only - prices are not live fare estimates.")
        print(f"Completed {len(results)} distinct searches.")
        print(f"Saved structured results to {output_path}")
        for result in results:
            print(
                f"{result.query.origin} -> {result.query.destination} "
                f"on {result.query.departure_date}: {len(result.offers)} offer(s)"
            )

    if args.search_multi_city:
        if not args.slices:
            parser.error(
                "--search-multi-city requires --slices, for example "
                "--slices LHR:SFO:2027-07-05,SFO:MEX:2027-07-19"
            )
        if args.start_date or args.end_date or args.departure_date:
            parser.error("date range options cannot be combined with --search-multi-city")
        if any(
            journey_slice.departure_date < config.date_window.earliest_departure
            or journey_slice.departure_date > config.date_window.latest_return
            for journey_slice in args.slices
        ):
            parser.error("every journey slice date must be within the configured date window")
        if args.stopover_airports and not config.stopover.enabled:
            parser.error("intentional stopovers are disabled in trip configuration")
        try:
            request_data = build_multi_city_request(
                slices=args.slices,
                passenger_count=config.passengers,
                cabin_class=config.flight_preferences.cabin,
                maximum_connections=config.flight_preferences.maximum_connections,
            )
            with DuffelClient() as duffel:
                request_id, offers = search_multi_city(
                    client=duffel,
                    slices=args.slices,
                    passenger_count=config.passengers,
                    cabin_class=config.flight_preferences.cabin,
                    maximum_connections=config.flight_preferences.maximum_connections,
                    stopover_airports=args.stopover_airports,
                    minimum_stopover_days=config.stopover.minimum_days,
                    maximum_stopover_days=config.stopover.maximum_days,
                )
        except (ValueError, DuffelConfigurationError, DuffelAPIError, FlightSearchError) as exc:
            parser.exit(status=1, message=f"Multi-city Duffel search failed: {exc}\n")

        project_root = Path(__file__).resolve().parents[1]
        try:
            output_path = save_multi_city_search_result(
                offer_request_id=request_id,
                slices=request_data["slices"],
                offers=offers,
                output_directory=project_root / "data" / "results",
                passengers=config.passengers,
                cabin=config.flight_preferences.cabin,
                maximum_connections=config.flight_preferences.maximum_connections,
            )
        except OSError as exc:
            parser.exit(
                status=1,
                message=f"Search succeeded but results could not be saved: {exc}\n",
            )

        print("Duffel test-mode results only - prices are not live fare estimates.")
        print(f"Offer request: {request_id}")
        print("Requested journey slices:")
        for journey_slice in request_data["slices"]:
            print(
                f"  {journey_slice['origin']} -> {journey_slice['destination']} "
                f"on {journey_slice['departure_date']}"
            )
        print(f"Returned {len(offers)} offer(s); saved results to {output_path}")
        for rank, offer in enumerate(offers, start=1):
            print_offer(rank, offer)

    if args.plan_itineraries:
        try:
            schedules = build_holiday_schedules(config)
        except ItineraryBuildError as exc:
            parser.exit(status=1, message=f"Could not build itinerary schedules: {exc}\n")
        print("Schedule planning only - no flight search or prices were requested.")
        print(f"Generated {len(schedules)} date-valid schedule candidate(s).")
        for rank, schedule in enumerate(schedules[:args.show_schedules], start=1):
            route = " -> ".join(schedule.route_order)
            print(
                f"\n{rank}. {schedule.origin_airport} -> {route} -> "
                f"{schedule.origin_airport}"
            )
            print(
                f"   Depart {schedule.departure_date}; return {schedule.return_date}; "
                f"{schedule.total_duration_days} days"
            )
            if schedule.stopover_stay:
                stopover = schedule.stopover_stay
                print(
                    f"   Stopover {stopover.airport}: {stopover.duration_days} day(s)"
                )
            for stay in schedule.destination_stays:
                print(
                    f"   {stay.location}: arrive {stay.arrival_airport}, "
                    f"depart {stay.departure_airport}; "
                    f"{stay.duration_days} days "
                    f"({stay.arrival_flight_date} to {stay.departure_flight_date})"
                )
            for transfer in schedule.airport_transfers:
                print(
                    f"   Unpriced ground transfer in {transfer.location}: "
                    f"{transfer.arrival_airport} -> {transfer.departure_airport}; "
                    "duration and cost unknown"
                )
            for leg in schedule.flight_legs:
                print(
                    f"   Flight leg {leg.origin} -> {leg.destination} "
                    f"on {leg.departure_date}"
                )

    if args.rank_itineraries:
        try:
            search_parameters = load_search_parameters(args.results_file)
            ranked = rank_configured_itineraries(
                config,
                args.results_file,
            )
            summary_csv, details_csv = export_ranked_itineraries(
                ranked,
                Path(__file__).resolve().parents[1] / "data" / "results",
                search_parameters=search_parameters,
            )
        except (RankingError, ItineraryBuildError, ValueError, OSError) as exc:
            parser.exit(status=1, message=f"Could not rank itineraries: {exc}\n")

        if ranked:
            mode_label = (
                "TEST DATA - NOT LIVE FARES"
                if ranked[0].is_test_data
                else "live-mode offer data"
            )
            print(f"Itinerary ranking uses {mode_label}.")
        else:
            print("No prices are being presented because there are no complete matches.")
        print(
            "Only complete schedules with every leg covered by an unexpired offer "
            "in this single search file are included."
        )
        print(f"Found {len(ranked)} complete itinerary candidate(s).")
        print(format_comparison_table(ranked[:args.show_schedules]))
        print(f"Summary CSV: {summary_csv}")
        print(f"Flight and transfer detail CSV: {details_csv}")
        if not ranked:
            print(
                "No schedule has matching, unexpired offers for every flight leg "
                "in this search run. Search all required route/date legs together "
                "in one flexible-search run, then rank its saved result file."
            )
        for rank, itinerary in enumerate(ranked[:args.show_schedules], start=1):
            route = " -> ".join(itinerary.schedule.route_order)
            print(
                f"\n{rank}. {itinerary.schedule.origin_airport} -> {route} -> "
                f"{itinerary.schedule.origin_airport}"
            )
            print(
                f"   {itinerary.total_amount} {itinerary.currency} total; "
                f"{itinerary.amount_per_passenger:.2f} {itinerary.currency}/person; "
                f"{itinerary.schedule.total_duration_days} days; "
                f"{itinerary.total_connections} connection(s); "
                f"{itinerary.separate_offer_count} separate flight offers"
            )
            if itinerary.has_unpriced_airport_transfers:
                print(
                    "   WARNING: this itinerary also requires an airport-to-airport "
                    "ground transfer; transfer time and cost are unknown and excluded."
                )
            print(
                "   Different offers are combined for comparison only; "
                "connections may require separate bookings and may not be protected."
            )
            for offer in itinerary.offers:
                print(
                    f"   {offer.origin} -> {offer.destination} on "
                    f"{offer.departure_date}: {offer.amount} {offer.currency} "
                    f"(offer {offer.offer_id})"
                )

    if args.search_planned:
        start_date = args.start_date or config.date_window.earliest_departure
        end_date = args.end_date or start_date
        try:
            plan = build_planned_search_plan(
                config,
                start_date,
                end_date,
                maximum_searches=args.max_searches,
                origins=args.origins,
                southwest_arrivals=args.southwest_arrivals,
                southwest_departures=args.southwest_departures,
                mexico_arrivals=args.mexico_arrivals,
                mexico_departures=args.mexico_departures,
            )
        except ValueError as exc:
            parser.exit(status=1, message=f"Could not prepare planned searches: {exc}\n")

        print(
            f"Prepared {len(plan.schedules)} schedule(s) using "
            f"{len(plan.queries)} unique flight searches."
        )
        try:
            with DuffelClient() as duffel:
                results = search_many(
                    client=duffel,
                    queries=list(plan.queries),
                    passenger_count=config.passengers,
                    cabin_class=config.flight_preferences.cabin,
                    maximum_connections=config.flight_preferences.maximum_connections,
                )
        except (DuffelConfigurationError, DuffelAPIError, FlightSearchError, ValueError) as exc:
            parser.exit(status=1, message=f"Planned Duffel search failed: {exc}\n")

        project_root = Path(__file__).resolve().parents[1]
        try:
            results_file = save_search_results(
                results,
                project_root / "data" / "results",
                passengers=config.passengers,
                cabin=config.flight_preferences.cabin,
                maximum_connections=config.flight_preferences.maximum_connections,
            )
        except OSError as exc:
            parser.exit(
                status=1,
                message=f"Searches succeeded but results could not be saved: {exc}\n",
            )

        try:
            ranked = rank_complete_itineraries(
                list(plan.schedules),
                results_file,
                expected_passengers=config.passengers,
                expected_currency=config.currency,
            )
            search_parameters = load_search_parameters(results_file)
            summary_csv, details_csv = export_ranked_itineraries(
                ranked,
                project_root / "data" / "results",
                search_parameters=search_parameters,
            )
        except (RankingError, ValueError, OSError) as exc:
            parser.exit(
                status=1,
                message=f"Search results were saved but could not be ranked/exported: {exc}\n",
            )

        print("Duffel test-mode results only - prices are not live fare estimates.")
        print(f"Saved flight searches to {results_file}")
        print(f"Found {len(ranked)} complete itinerary candidate(s).")
        if not ranked:
            print(
                "No schedule has matching, unexpired offers for every flight leg "
                "in this search run. No fares are being presented."
            )
        print(format_comparison_table(ranked[:args.show_schedules]))
        print(f"Summary CSV: {summary_csv}")
        print(f"Flight and transfer detail CSV: {details_csv}")
        if any(itinerary.has_unpriced_airport_transfers for itinerary in ranked):
            print(
                "Some candidates require airport-to-airport ground transfers; "
                "their duration and cost are unknown and excluded."
            )


if __name__ == "__main__":
    main()
