# Americas Holiday Flight Optimiser - SerpApi Handoff

## Purpose

This document is for continuing the project in a new chat with a new data direction.
The project should move from Duffel **test-mode-only** development toward SerpApi's
Google Flights data, while keeping existing scheduling, ranking, export and test
code intact.

The future implementation will use:

- SerpApi's Google Flights engine for live-looking Google Flights comparison data.
- A provider-neutral flight-offer model for Duffel and SerpApi results.
- Separate result provenance for each provider.
- A strict search-credit budget for the SerpApi free account.

This application should remain search and comparison only unless live booking is
explicitly introduced in a much later, separately approved phase.

## Public Context

- SerpApi offers the Google Flights engine through `engine=google_flights`.
- SerpApi's free plan is advertised at 250 searches per month with 50 successful
  searches per hour of throughput.
- Only successful SerpApi searches count toward the monthly allowance.
- Cached identical searches are free and SerpApi says the cache expires after one
  hour.
- SerpApi is not Google Flights itself; it receives Google Flights pages and
  structures their information. It is a third-party search provider.
- Google Flights result availability and prices can change rapidly.
- A booking link or offer does not guarantee the displayed fare will remain
  available when the user visits the airline or travel agency.
- The public SerpApi documentation does not establish commercial or booking
  guarantees for every returned fare.

Official references:

- https://serpapi.com/google-flights-api
- https://serpapi.com/pricing
- https://serpapi.com/search-api
- https://developers.google.com/travel/flights

The final implementation should recheck current prices and terms before
enabling broad searches.

## Project Location

`C:\Users\Elliot Harris\OneDrive - Imperial College London\Code\americas_holiday_optimiser`

Python environment:

- Project `.venv`, Python 3.14.0
- System default observed as Python 3.14.0
- Project requirements remain in `requirements.txt`

Use Windows paths when working on this machine.

## What Has Already Been Built

Phases 1-10 were implemented and 42 tests passed at the end of the Duffel phase.

Completed capabilities:

- Secure local `.env` configuration and test-token validation
- Duffel authentication and read-only airport verification
- Duffel one-way and multi-city flight searches
- Intentional stopover handling
- Flexible date and airport matrices
- Holiday schedule generation for both route orders
- Alternate Southwest/Mexico arrival and departure airports
- Explicit SFO-to-PHX airport-transfer modelling
- Same-run offer matching and ranking
- Console comparison tables
- Timestamped JSON, summary CSV and flight/transfer detail CSV exports
- Bounded unique-route search planning
- Preflight rejection before exceeding configured API-request limits
- Test-mode provenance and expiry checks

The app can currently generate:

- Southwest USA then Mexico
- Mexico then Southwest USA
- 14-day Southwest stays
- 7-day Mexico stays
- Ground transfers as explicitly configured, but unpriced
- Same-airport stays and explicit cross-airport transfer pairs

It does not currently:

- Book flights
- Include accommodation
- Price ground transfers
- Verify that independently selected offers protect a passenger's connections
- Verify SerpApi live fares
- Integrate rental cars

## Current Duffel State

The code locks the Duffel client to `duffel_test_` tokens. This is deliberate.
The test environment has synthetic or sandboxed flight schedules and prices.
Duffel's test mode is not evidence of a real 2027 fare.

The completed 14-31 July 2027 test run was for:

- LHR as the UK origin
- SFO and LAX as Southwest destinations
- MEX as the Mexico destination
- 180 unique test-mode route/date requests
- 72 complete test schedules
- 4,822 returned test offers

The test result files were written under `data/results/` and should remain labelled
test data. The lowest displayed test itinerary was not a real comparison and must
not be used for budget or booking decisions.

One test search showed possible LHR-SFO routes through SIN, ZRH, MUC and FRA,
including direct alternatives. This further demonstrates why sandbox routes and
prices cannot be treated as realistic.

## SerpApi Access and Credits

SerpApi reports a free plan of 250 searches per month. It also reports 50
successful searches/hour throughput on that plan. Prices and plan limits may
change, so the implementation and the user should check the live SerpApi account
before any run.

The project should treat **250 as a hard application budget** for the free account
unless the user deliberately changes it to a paid plan. A normal search may
consume one successful SerpApi search.

Important accounting details:

- Successful Google Flights searches count.
- Cached identical searches are not counted.
- Cache is only useful for exact identical parameters.
- Failed or errored searches are not counted according to SerpApi's current pricing
  documentation, but code should still log and checkpoint failures.
- Extra follow-up searches may be required:
  - Round-trip return flights may require a `departure_token` request.
  - Booking options may require a `booking_token` request.
  - Multi-city searches may use `multi_city_json`.
- One SerpApi search can return multiple itineraries and many layover variants.

Do not assume every Google Flights UI action is one credit. Count only actual
HTTP searches sent to SerpApi and exact-cache hits as free where supported.

## How SerpApi Google Flights Differs From Duffel

SerpApi is a Google Flights data adapter:

- Search parameters are one API call.
- It can return `best_flights`, `other_flights`, `layovers`, prices, flight
  segments and booking tokens.
- It supports one-way, round-trip and multi-city searches.
- It can search multiple airport IDs in comma-separated lists.
- It can apply stops, airlines, bags, layover duration and time filters.
- It provides Google Flights-style metasearch results and booking links/tokens,
  not an airline-direct Duffel offer lifecycle.
- It does not expose Duffel's offer expiry concept for every returned fare.

Duffel is:

- An integration platform for travel businesses.
- Designed to search and, with production access and commercial approval, book.
- Returned offers can have Duffel IDs and expiry timestamps.
- Test mode is clearly separate from live mode.

The application must not translate SerpApi results into Duffel offers or reuse
Duffel expiry logic. It needs provider-neutral flight data and provider-specific
provenance.

## Recommended Code Adaptation

### 1. Preserve provider-neutral schedule models

Keep these existing models:

- `HolidaySchedule`
- `PlannedStay`
- `PlannedAirportTransfer`
- `PlannedFlightLeg`

These represent the user's holiday, not one API provider.

### 2. Generalise the flight result model

Keep or extend the existing flight model to contain:

- Provider name: `Duffel` or `SerpApi`
- Provider mode: `test`, `sandbox`, `live_comparison`, or `manual`
- Search timestamp
- Origin and destination
- Departure date
- Total price and currency
- Passenger count
- Segment-by-segment flights
- Layovers and layover duration
- Connection count
- Result or booking URL
- Provider result ID/token
- Availability/price freshness metadata
- Whether the result is bookable in a unified transaction

Avoid storing raw Duffel or SerpApi payloads only. Parse both providers into the
shared model and retain a raw-result hash or raw JSON file for provenance.

### 3. Add a flight-provider interface

Add a shared interface or protocol similar to:

- `search_one_way(query, passengers, cabin)`
- `search_schedule(schedules, budget)`
- `check_availability(result)`
- `provider_name`
- `provider_mode`

Implement one adapter for Duffel and one for SerpApi.

Initially the CLI should default to existing Duffel test mode. The future primary
path should be:

```text
--provider serpapi
```

Do not silently replace Duffel output. Require explicit provider selection.

### 4. Add a SerpApi client

Create `src/api/serpapi_client.py`.

It should:

- Load `SERPAPI_API_KEY` from `.env`.
- Never log or export the key.
- Reject missing/empty credentials before making requests.
- Set `engine=google_flights`.
- Set `gl=uk`, `hl=en`, `currency=GBP`.
- Set `type=2` for separate one-way legs.
- Set `adults=5`, and add children/infant fields only if config changes.
- Set `travel_class` using a SerpApi economy-to-numeric mapping.
- Set `stops` and `layover_duration` from preferences.
- Set `deep_search=true` only when intentionally approved because it may increase
  response latency and should not be assumed necessary.
- Record whether a response came from cache.
- Preserve `search_parameters_id` or other search metadata if returned.

Do not expose or add the key to `.env.example` as a real value. Show only
`SERPAPI_API_KEY=`.

### 5. Translate SerpApi responses

One SerpApi result should become one or more provider-neutral offers:

- `best_flights`
- `other_flights`
- any future supported result list

For each returned itinerary:

- Read top-level `price`.
- Read each item in `flights`.
- Translate `departure_airport.id` and `arrival_airport.id`.
- Translate departure/arrival `time`.
- Translate airline, flight number and travel class.
- Translate `layovers` separately.
- Preserve overnight status and layover duration.
- Count connections from flight segments, not by assuming a separate booking.
- Preserve a booking URL or token only if the response provides one.

SerpApi `layovers` explicitly identifies layover airports and durations, for
example with `id`, `name`, `duration` and sometimes `overnight`. This is much
clearer than the current Duffel test parser for the user's layover use case.

Be cautious:

- The same result may be sold by a provider but not protect onward segments.
- The result is a metasearch result, not proof of a final locked fare.
- SerpApi data may change or disappear after the search.

### 6. Search-credit budget

Add provider and account-level limits:

```text
serpapi_search_budget=250
```

Before executing:

1. Gather unique provider-neutral leg/route/date queries.
2. Deduplicate exact route/date/cabin/passenger/localisation combinations.
3. Account for each uncached API request.
4. Reject or split the run before the call if it exceeds the remaining monthly
   allowance.
5. Save a search manifest listing each planned query and status.
6. Sequentially execute searches with an explicit delay and checkpoint.
7. Save partial JSON immediately after a successful batch.

The 250 limit is a monthly account limit, not 250 searches per broad holiday.
A full multi-destination schedule may require 180 or more calls, so the app must
make the cost visible before running.

### 7. Ranking adaptations

Keep the existing ranking principles, but add provider fields:

- Provider-specific mode and timestamp
- Offer freshness
- Separate-ticket status
- Ground transfer status
- Baggage/seat extras
- Booking provider or URL
- Final fare verification requirement

Do not mix Duffel test offers and SerpApi live-comparison offers in one ranked
result set.

Do not claim a complete protected itinerary if SerpApi returns separate ticket
options. Display the likely booking relationship and known caveats.

### 8. CSV and JSON exports

Existing exports should add:

- `provider`
- `provider_mode`
- `searched_at`
- `result_id`
- `booking_url`
- `separate_booking`
- `layover_airport_codes`
- `layover_duration_minutes`
- `overnight_layover`
- `price_freshness`
- `cache_status`
- `search_credit_status`

Keep test and live-comparison results in separate timestamped files.

## Suggested Near-Term Search Strategy

The 250 free searches should cover a small, intentionally chosen experiment.

Recommended first SerpApi batch:

- 14-31 July 2027 outbound dates
- LHR only
- SFO and LAX
- MEX
- Both route orders
- 5 adults
- Economy
- Up to two connections

Preflight before implementation with 250 unchanged:

- This scope previously required 180 Duffel calls.
- It may require roughly a similar number of separate SerpApi one-way leg calls.
- A final 250-account budget should leave room for one or more repeat/search
  checks.
- No final count should be assumed until SerpApi queries are deduplicated exactly.

Do not spend all 250 searches in an initial run. Leave a reserve for:

- A rerun after changing filters
- Manual verification
- Booking-token or return-leg requests
- Debugging malformed responses

## Important Future Decisions

Before code changes, decide:

1. Is SerpApi live-comparison data or only a discovery interface?
2. Should separate flight legs be ranked independently?
3. Are direct, one-stop and multi-stop options all allowed?
4. Is an intentional European or US layover preferred or merely displayable?
5. Should the app search all flexible departure dates or use date blocks?
6. Can the 250-credit account be shared with future work?
7. Is cached search reuse acceptable for fare comparison freshness?
8. When a provider result changes, can it be revalidated?

## Proposed Implementation Sequence

The implementation should proceed in the following order. This puts the
airport and surface-transfer data in place before introducing flight-provider
changes, and keeps SerpApi as a later provider integration rather than a
dependency of the schedule builder.

### Phase 1: Airport catalogue

- Download and cache OurAirports `airports.csv`.
- Record IATA code, name, latitude, longitude, country, region, airport type,
  municipality and data provenance.
- Exclude closed, heliport and seaplane entries for the normal flight workflow.
- Retain the raw downloaded dataset and a timestamped local import.
- Add airport validation and IATA-code lookup.
- Add unit tests for known airports and coordinate edge cases.
- Do not call a routing API in this phase.

### Phase 2: Straight-line nearby-airport finder

- Accept a starting IATA airport and a straight-line radius, initially 1,000 km.
- Load airport coordinates once and calculate haversine distances.
- Use a fast latitude/longitude bounding box first, then haversine for finalists.
- Haversine is sufficient for comparing a selected airport against tens of
  thousands of airports; no routing engine is required.
- Example candidate query: "all IATA airports within 1,000 km of SFO".
- A 1,000 km straight-line circle is deliberately a candidate filter, not a
  promised road-time or road-distance limit.
- Apply optional IATA, airport-type and country filters.
- Sort and present nearby airports by distance.
- Cache the result of repeated airport-radius queries locally.
- This stage should be computationally cheap; tens of thousands of airports
  remain suitable for in-memory calculation.
- Show clearly that road distance and road duration have not yet been checked.

### Phase 3: Public OSRM surface-transfer prototype

- Use the public FOSSGIS OSRM server only for a small shortlist.
- Start with `driving` profile routes and cache every airport-pair result.
- For one pair, use the OSRM `/route/v1/driving/{from};{to}` endpoint.
- For a small matrix, use `/table/v1/driving/{coordinates}` after filtering and
  bounding all coordinates.
- Pace requests conservatively; do not bulk-scrape or use repeated pairs.
- Store distance, duration, road-route status, provider, source date and cache
  expiry in SQLite or a similar local cache.
- Add no-repeat, stale-cache and service-failure handling.
- Use straight-line 1,000 km filtering before every OSRM call.
- Prefer 100-300 km and bounded-duration candidates for first tests.
- Attribute OpenStreetMap where output is displayed or exported.
- Label the public server as a prototype only, not production routing.
- Do not use public OSRM for a worldwide airport matrix.
- Avoid real-time traffic and toll assumptions; report them as unknown.
- Optional later stage: self-host OSRM or Valhalla for a larger regional matrix.

### Phase 4: Surface-transfer availability and configuration

- Represent a surface connection as a provider-neutral segment.
- Fields should include origin airport, destination airport, travel mode,
  distance, estimated duration, cost, provider, cache timestamp and status.
- Add a maximum road distance and/or maximum road duration preference.
- Add explicit permitted airport-pair lists and pair exclusions.
- Allow same-airport pairs and explicit cross-airport transfers.
- Keep SFO-to-PHX-style connections explicit rather than inferred automatically.
- Return unknown rather than inventing cost or duration.
- Add bus/transit as a later provider, not in the first road prototype.

### Phase 5: Improved schedule graph

- Extend the existing schedule builder from fixed flight legs to ordered segments:
  - flight
  - road transfer
  - stay
- Preserve `HolidaySchedule` as a provider-neutral final result.
- Support a flight, a road transfer to a nearby airport, and another flight.
- Support Europe, Southwest USA and Mexico as user-configurable regions.
- Support both destination orders and separate stay durations.
- Validate chronological departure and arrival dates.
- Prevent duplicate segment order, impossible airport pairs and overlapping stays.
- Explicitly choose whether a nearby airport is inferred or user-approved.
- Keep the schedule maker independent of Duffel and SerpApi.

### Phase 6: US/Mexico schedule-maker integration

- Configure 14-day Southwest and 7-day Mexico stays.
- Support SFO, LAX, LAS and other explicit Southwest alternatives.
- Support MEX/NLU and future Mexico alternatives.
- Add the SFO-arrival/PHX-departure-style road transfer.
- Find candidate road airports within the user's straight-line and road-duration
  limits.
- Allow departure-date flexibility over a bounded date window.
- Generate complete schedules for both route orders.
- Rank only complete schedules that satisfy all configured stay constraints.
- Keep final flight search out of this phase until the schedule graph is stable.

### Phase 7: Flight-provider abstraction

- Add a provider-neutral flight-offer interface.
- Preserve Duffel test support behind an explicit provider adapter.
- Keep Duffel test offers clearly separated from live-comparison providers.
- Add SerpApi configuration and credential handling.
- Add `--provider duffel` and `--provider serpapi` only after the existing CLI
  patterns are ready.

### Phase 8: SerpApi Google Flights integration

- Add `SERPAPI_API_KEY` support in local `.env`.
- Search one-way route/date legs with `engine=google_flights`.
- Set UK localization, GBP currency and 5 adults from trip configuration.
- Parse `best_flights`, `other_flights`, nested segments and `layovers`.
- Preserve layover airport, duration and overnight status.
- Cache exact identical SerpApi searches for one hour where supported.
- Preflight the 250-search free-account monthly budget.
- Reserve searches for reruns and result verification.
- Do not mix SerpApi and Duffel test results.

### Phase 9: Provider-aware schedule ranking

- Match schedule flight legs only against offers from the selected provider run.
- Separate flight, surface, rental-car and accommodation totals.
- Label SerpApi results as Google Flights comparison data, not locked fares.
- Include booking URL, booking provider, ticket type and price freshness.
- Highlight separate-booking and self-transfer risk.
- Exclude stale or unverifiable offers.
- Preserve test/live provenance in JSON and CSV exports.

### Phase 10: Rental cars and bus travel

This stage follows stable flight and surface-transfer comparison:

- Add rental-car search after Southwest/Mexico airport choices are known.
- Add pickup/drop-off airport and exact travel dates.
- Separate rental cost from flight and road-transfer totals.
- Add bus or rail where a provider exposes schedules and fares.
- Treat missing fare data as unknown, never zero.

## Future SerpApi Provider Abstraction

The provider abstraction should remain separate from the planning order above.
It is important that schedule generation and road-airport discovery are usable
before a flight API provider is chosen.

Recommended near-term provider sequence:

### Phase A: Provider abstraction and SerpApi client

- Add provider enum and configuration
- Add `.env.example` support for `SERPAPI_API_KEY`
- Add one-way SerpApi HTTP client
- Add request preflight and search-credit counter
- Add test fixtures using a representative SerpApi response

### Phase B: Response parsing

- Parse `best_flights` and `other_flights`
- Parse nested flight segments
- Parse layover airports, durations and overnight status
- Translate to provider-neutral offers
- Preserve raw payload provenance and booking URLs/tokens

### Phase C: SerpApi comparison workflow

- Add `--provider serpapi`
- Add explicit live-comparison labels
- Check `SERPAPI_API_KEY`
- Run only a preflighted, bounded batch
- Save partial progress
- Export provider-specific CSV/JSON

### Phase D: Ranking separation

- Never rank SerpApi and Duffel test offers together
- Rank each SerpApi schedule using matching provider results
- Revalidate the user-facing caveats
- Highlight self-transfer/separate-ticket combinations

### Phase E: Manual verification

- Add a final "verify on Google Flights" step
- Store a search timestamp and booking URL
- Mark price freshness as unverified or expired
- Add optional manual fare overrides if the API response is stale

### Phase F: Rental cars

Keep this entirely separate until flight search is stable:

- Search only after the final Southwest and Mexico airports are chosen
- Search by exact stay dates
- Represent pickup/drop-off airport or location
- Separate flight total, rental cost and transfer cost
- Do not infer availability or price if no successful car search exists

## Risk and Safety Notes

- Duffel test tokens and SerpApi keys must remain local in `.env`.
- Never commit credentials.
- If a SerpApi key is exposed, rotate it immediately.
- Never present SerpApi as directly bookable by the app.
- Use Google Flights' merchant/booking URL only as a handoff to verification.
- Flight prices are volatile and may be cached or stale.
- User consent should be explicit before a paid or high-credit search run.
- SerpApi cache and ZeroTrace behaviour may affect debugging and storage.
- Live comparison should not imply a real 2027 fare has been locked.

## Handoff State

At handoff:

- Duffel test-only phases 1-10 are complete.
- An 180-request, 14-31 July test comparison completed successfully.
- The test run produced 72 complete test schedules and 4,822 test offers.
- It included no ground transfers or rental cars.
- The selected future build starts with worldwide airport data and a straight-line
  nearby-airport finder, not SerpApi.
- Public FOSSGIS OSRM is the initial surface-route prototype for small shortlists.
- A 1,000 km radius is a candidate filter; final road suitability must be
  measured by route duration and distance.
- A separate SerpApi handoff direction remains selected for a later provider phase.
- No SerpApi API key or live request has been used.
- The next implementation chat should start with airport catalogue Phase 1,
  not SerpApi and not a broad live-style flight search.

