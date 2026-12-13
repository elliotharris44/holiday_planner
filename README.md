# Americas Holiday Flight Optimiser

A modular Python command-line application for finding and comparing complete flight itineraries for a flexible 2027 trip across the American Southwest and Mexico.

The application is being developed in explicit phases. It will use Duffel test mode during development and will clearly label test and live prices.

## Current status

**Phases 1–10 are complete:**

- Python configuration and trip defaults
- Pydantic configuration validation
- Secure environment-variable template
- Test and source folders
- Initial airport reference data
- Test-mode-only Duffel API client
- One-way Heathrow to San Francisco search with offer parsing
- Bounded multi-airport and flexible-date searches with JSON result files
- Multi-city offer requests that preserve slice boundaries and per-slice connections
- Explicit optional stopovers distinguished from normal flight connections
- Complete date-valid holiday schedules built for both configured route orders
- Complete itinerary candidates ranked using same-run, unexpired flight offers
- Readable comparison tables and summary/detail CSV exports
- Integrated bounded searches for schedule-required routes, followed by same-run ranking and exports

## Setup

Run these commands from the project folder:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m src.main
python -m pytest
python -m src.main --verify-duffel
python -m src.main --search-one-way
python -m src.main --search-flexible --start-date 2027-07-05 --end-date 2027-07-06 --origins LHR,MAN --destinations SFO,OAK --max-searches 8
python -m src.main --search-multi-city --slices LHR:SFO:2027-07-05,SFO:MEX:2027-07-19
python -m src.main --search-multi-city --slices LHR:JFK:2027-07-20,JFK:SFO:2027-07-23 --stopover-airports JFK
python -m src.main --plan-itineraries
python -m src.main --rank-itineraries --results-file data/results/search_YYYYMMDDTHHMMSSZ.json
python -m src.main --search-planned --start-date 2027-07-05 --end-date 2027-07-05 --origins LHR --southwest-arrivals SFO --southwest-departures SFO --mexico-arrivals MEX --mexico-departures MEX --max-searches 10
python -m src.main --find-nearby-airports SFO --radius-km 1000
python -m src.main --find-nearby-airports SFO --radius-km 1000 --airport-types large_airport,medium_airport --countries US,MX
python -m src.main --surface-route SFO:OAK
python -m src.main --plan-america-trip --start-date 2027-07-05 --end-date 2027-07-06 --show-schedules 10
python -m src.main --plan-america-trip --include-nearby-candidates --start-date 2027-07-05 --end-date 2027-07-05 --show-schedules 5
python -m src.main --surface-route SFO:SJC --surface-max-straight-km 200
```

The first one-way search defaults to 2027-07-05. To choose another date within the configured travel window:

```powershell
python -m src.main --search-one-way --departure-date 2027-07-12
```

Returned amounts are test-mode data and are not estimates of actual 2027 fares.
Flexible search issues one offer request per route/date combination. It defaults to a maximum of 50 requests and is capped at 250 per run. Searches run sequentially, and duplicate route/date combinations are deduplicated within each run. Results are saved under `data/results/` with test-mode metadata. Offers are not reused across runs because they may expire.

Multi-city searches submit all dated slices in one Duffel offer request, following the [Offer Requests API](https://duffel.com/docs/api/offer-requests/create-offer-request). `max_connections` is the maximum connections within **each slice**, not across the whole holiday. The offer model and JSON output preserve the individual slices so connections on each leg can be counted correctly.

An optional `--stopover-airports` value explicitly labels a shared boundary between adjacent slices as an intentional stopover. For each returned offer, the app calculates the time between the inbound arrival and outbound departure using Duffel airport time zones where available, and marks whether it falls within configured duration bounds. A missing timestamp/time zone is reported as unknown rather than estimated. An unlabelled destination gap is not automatically called a stopover. Accommodation, surface transfers, ticket protection, and extra costs are not inferred.

`--plan-itineraries` generates schedule candidates from the configured origin airports, route orders, destination airports, preferred stay durations, date window and optional stopover configuration. It does not call Duffel or estimate flight arrival times, costs, or availability. Schedule dates are based on planned flight departure dates; actual offer dates and arrival times will need validation when candidate schedules are connected to search results.

Each destination may define separate `arrival_airports` and `departure_airports`, plus explicit `permitted_airport_transfers` pairs. The Southwest defaults permit arrival at SFO and departure from PHX. This creates a separate ground-transfer requirement; it is not counted as a flight, and its duration and cost remain unknown. Other different-airport combinations are omitted unless explicitly allowed in `config/trip_config.py`. The same configuration approach can model areas such as Florida by listing MIA as an arrival airport, another airport as a departure airport, and explicitly allowing that pair.

`--rank-itineraries --results-file ...` compares generated schedules against one saved flexible-search result file. A schedule is ranked only if every flight leg has an unexpired matching offer for the same passenger count and GBP currency. Ground transfers between configured destination entry/exit airports are shown as unpriced and are not included in flight totals; candidates with such transfers are not fully costed. The chosen offers all come from that one search run; results from different files are never mixed. The app combines the cheapest matching offer for each leg and sorts complete candidates by total flight price, per-person flight price, trip duration, connection count, and number of separate flight offers. Separate offers may require separate bookings; protection between them is not assumed. Expired offers are excluded. Test-mode prices are always labelled as test data and must not be interpreted as live fares.

`--search-planned` is the integrated alternative: it creates schedules for the selected departure-date window, gathers and deduplicates every required flight route/date, checks the full request count against `--max-searches` (default 50, maximum 250) **before making any API call**, searches those legs sequentially in one run, then ranks and exports complete schedules from that run. It defaults to the earliest configured departure date only. Narrow or widen coverage with `--start-date`/`--end-date`, `--origins`, and destination-specific airport filters. If the unique route/date count exceeds the cap, the command fails without searching rather than silently dropping candidates. This workflow does not estimate flight arrival feasibility; separately purchased offers and unpriced ground transfers remain important caveats.

Ranking also writes two timestamped CSV files in `data/results/`: an itinerary comparison summary and a flight/ground-transfer detail file. Both include the search timestamp, Duffel source/mode, and parameters. Unknown costs are left blank and explicitly labelled; the report does not imply ground costs, accommodation, or protected-ticket status are included.

To use the application later:

1. Copy `.env.example` to `.env`.
2. Set `DUFFEL_ACCESS_TOKEN` yourself.
3. Never commit `.env` or share the token.

## Big-picture architecture

The application searches individual flight slices, such as UK to a Southwest airport or Mexico to the UK. Search results are normalised into internal flight models so the rest of the application does not depend directly on Duffel response shapes.

The itinerary builder combines slices according to configured route orders and destinations, while enforcing date windows and preferred stays. An ordinary flight connection is modelled as part of one flight offer; an intentional stopover is modelled as a separate schedule stay between slices.

The optimiser will combine the actual offered flight costs, passenger counts, journey durations and connection counts. It will rank practical complete itineraries while separately tracking unavailable data, estimated costs and Duffel offer expiry.

CSV and console output will include the search timestamp, parameters, source, test/live mode and missing-cost warnings. No accommodation or transport price will be invented.

## Next steps

## Airport catalogue

Phase 1 uses the public OurAirports `airports.csv` dataset. The raw download is
cached under `data/airports/raw/`, and timestamped imports are written under
`data/airports/`. Closed, heliport and seaplane entries and entries without a
three-letter IATA code are excluded from normal catalogue lookups.

Refresh and import the catalogue with:

```powershell
python -c "from pathlib import Path; from src.airports.catalogue import download_airports, import_airports_csv; root = Path.cwd(); raw = download_airports(root); print(import_airports_csv(raw, root))"
```

The current airport import is `data/airports/airport_catalogue.json`. It includes
coordinates and provenance needed for the later nearby-airport calculation.

## Nearby-airport finder

Phase 2 provides a fast offline straight-line candidate search:

```powershell
python -m src.main --find-nearby-airports SFO --radius-km 1000
python -m src.main --find-nearby-airports SFO --radius-km 1000 --airport-types large_airport,medium_airport --countries US
```

The finder applies a latitude/longitude bounding-box filter before haversine
distance calculations, sorts candidates by straight-line distance and caches exact
query results locally in `data/airports/nearby_cache.json`. The cache is tied to
the current catalogue file, so catalogue replacements invalidate it.

The radius is only a candidate filter. Road distance, road duration, traffic,
tolls and route suitability are not estimated in Phase 2.

## Public OSRM surface-route prototype

Phase 3 supports one short-list airport-pair route at a time:

```powershell
python -m src.main --surface-route SFO:OAK
```

The public FOSSGIS OSRM `driving` endpoint is used as an explicit prototype. It
does not represent a production routing service. Pairs beyond 300 km
straight-line are rejected before a network request, and routes are cached in
SQLite under `data/surface/osrm_cache.sqlite`.

OSRM results include OpenStreetMap attribution. The app reports no toll,
real-time traffic or operating-condition guarantees.

## Surface-transfer availability and configuration

Phase 4 keeps road/ground transfers provider-neutral and unpriced unless a route
is explicitly queried. `surface_preferences` in `config/trip_config.py` supports:

- Maximum straight-line distance
- Maximum road distance
- Maximum road duration
- Explicit excluded airport pairs

Permitted cross-airport pairs remain destination configuration: same-airport
pairs are automatic, while different-airport pairs require an explicit entry in
`permitted_airport_transfers`. Unknown route duration or cost is never converted
to zero or invented.

The CLI rejects configured excluded pairs and warns when a returned route exceeds
configured road distance or duration limits.

## Improved schedule graph

Phase 5 exposes an ordered `HolidaySchedule.segments` sequence containing explicit
`flight`, `stay` and `road_transfer` segments. It preserves the existing flight-leg,
destination-stay and airport-transfer collections for compatibility.

The graph validates segment dates and prevents overlapping or negative-duration
segments. Road transfers are placed at the end of the affected destination stay,
before the next flight. No flight API, OSRM service or fare is called while
building the graph.

## US/Mexico America-trip integration

Phase 6 provides a bounded America-trip schedule plan with 14-day Southwest USA
stays and 7-day Mexico stays:

```powershell
python -m src.main --plan-america-trip --start-date 2027-07-05 --end-date 2027-07-06 --show-schedules 10
python -m src.main --plan-america-trip --include-nearby-candidates --start-date 2027-07-05 --end-date 2027-07-05
```

The plan uses both configured route orders, validates the date window and filters
out explicit surface transfers the user has excluded. Nearby candidates are only
suggestions; they are not silently added to flight schedules or paired into
unapproved airport transfers.

The Southwest schedule currently includes SFO, OAK, SJC, LAX, LAS and SAN as
configured arrival/departure options. SFO→PHX is explicitly permitted as a road
transfer. Additional Southwest or Mexico road pairs can be added to
`permitted_airport_transfers`; the builder will only create a transfer for listed
pairs and will never infer a road route or cost.

## Flight-provider abstraction

Phase 7 keeps flight providers behind a shared interface:

- `src/providers/base.py` defines provider names, modes and methods
- `src/providers/duffel.py` contains the Duffel test-mode adapter
- `src/providers/serpapi.py` is prepared but deliberately rejects use until
  Phase 8
- `src/providers/factory.py` creates the explicitly selected provider
- `FlightOffer` carries provider, provider-mode and provenance fields

The CLI remains explicitly test-only by default:

```powershell
python -m src.main --provider duffel --verify-duffel
python -m src.main --provider serpapi --verify-duffel
```

SerpApi selection is rejected unless `--serpapi-search-confirmed` is supplied.
That flag authorizes a network search; cached exact searches remain free and do
not consume the monthly successful-search budget.

## SerpApi integration

Phase 8 adds a local SerpApi client, exact-search cache and successful-search
credit ledger. Network execution is intentionally disabled unless both are true:

1. `--provider serpapi` is selected.
2. `--serpapi-search-confirmed` is supplied.

No SerpApi request is made by normal planning, Duffel commands or provider
selection without that confirmation. Copy `SERPAPI_API_KEY=` into `.env` only
when you have deliberately chosen to enable a live-comparison search.

## Provider-aware ranking

Phase 9 ranks only results from one provider and one search run. Duffel test
offers require the existing Duffel expiry check. SerpApi live-comparison offers
do not use Duffel expiry semantics and are always labelled as requiring final
verification on the booking provider's site.

SerpApi results must remain:

- Clearly identified as Google Flights comparison data
- Separate from Duffel test-mode itineraries
- Marked with booking-verification requirements
- Marked when separate tickets or a metasearch handoff may not protect connections
- Excluded from any claim that a fare is locked or bookable by this application

## Streamlit interface

UI Phase 1 provides the application shell and provider/request-usage placeholders:

```powershell
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

The shell supports:

- Session-only SerpApi key entry
- Session network/cache/failure counters
- Explicit SerpApi live-comparison selection
- An explicit Duffel test-only selection for future indicative test comparisons
- A quick airport-comparison request preview

No SerpApi or Duffel network request is sent by UI Phase 1. SerpApi keys entered
in the sidebar are kept in Streamlit session state and are not written to output
files or the local `.env.example`.

UI Phase 3 adds an editable browser-session holiday draft:

- Origin airport and outbound departure date
- Passenger count, cabin and maximum-stop preference
- Multiple destinations with individual arrival dates and stay lengths
- Automatic chronological validation
- Suggested next destination date based on the previous stay
- Return date calculated from the final destination stay

UI Phase 5 adds exact-date first-leg searching:

- Builds a one-way SerpApi request from the draft
- Shows cache status and uncached request count before confirmation
- Requires an explicit search checkbox
- Shows compact price, duration, stop and layover results
- Saves one selected itinerary in browser-session state

The selected first leg is not a locked fare. It remains SerpApi live-comparison
data and requires later verification.

UI Phase 6 adds the next destination and next flight:

- Uses the final destination stay date as the suggested next departure
- Allows an approved alternate departure airport
- Finds offline nearby large, medium or small airports
- Checks an explicit public-OSRM road transfer
- Builds one exact-date SerpApi search for the next flight leg
- Reuses the same preflight, cache and explicit-confirmation controls

UI Phase 7 persists a surface-transfer decision per airport pair:

- `approved`: include the route as a planned, explicitly approved transfer
- `excluded`: block the next flight and remove that pair from the draft
- `unpriced`: show the route if available, but keep cost unknown

Approved road routes do not create a fare or convert unknown cost to zero.

UI Phase 8 adds a complete trip timeline:

- Selected flight legs
- Planned destination stays
- Approved, excluded or unpriced ground transfers
- Selected flight total and per-person flight total
- Ground-cost warning
- Booking-verification and separate-ticket caveats
- JSON holiday-draft export
- Timeline and totals CSV exports

Exports contain only selected itinerary and transfer state, not SerpApi API keys
or raw provider payloads.

UI Phase 9 supports flexible-date comparison by generating exact-date
route/date combinations. It does not send SerpApi a native date range. It
deduplicates combinations, checks each exact cache key, shows uncached request
count and requires a batch confirmation before network execution.

UI Phase 10 stores reopenable holiday drafts under `data/drafts/`. Saved
payloads include the draft, selected flight legs and surface-transfer decisions.
They do not contain SerpApi API keys or raw provider response payloads.

UI Phase 11 adds the final return-leg search:

- Uses the final destination airport or approved alternate departure airport
- Uses the final stay departure date
- Builds an exact-date SerpApi one-way search back to the origin
- Reuses preflight, cache, confirmation and result-selection controls
- Includes the selected return leg in the trip total and timeline

The draft state is browser-session state and is not a saved itinerary. API keys
and draft details are not written to JSON or CSV exports until a later
persistence phase explicitly implements that behavior.

1. **Later phases:** consider future destination regions and optional additional cost comparisons.

For the selected move from Duffel test data to live-looking Google Flights
comparison data, see [HANDOFF_SERPAPI.md](HANDOFF_SERPAPI.md). It records the
current Duffel/test state, SerpApi account limits and parameters, provider
adapter design, credit budgeting, ranking changes and the proposed
implementation sequence.

## Development control

Each phase should be requested explicitly, for example:

- `Start Phase 1.`
- `Move on to Phase 2.`
- `Move on to Phase 4.`
- `Move on to Phase 5.`
- `Move on to Phase 6.`
- `Move on to Phase 7.`
- `Move on to Phase 8.`
- `Move on to Phase 9.`
- `Move on to Phase 10.`
- `Fix the latest test error.`
