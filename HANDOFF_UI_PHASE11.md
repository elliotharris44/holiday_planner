# Americas Holiday Optimiser - UI Phase 11 Handoff

## Project Purpose

This application is a provider-aware holiday itinerary planner for the UK,
Southwest USA and Mexico.

The application should eventually let a user:

- Enter origin, destination and stay information
- Search and compare exact-date flights
- Use flexible dates as repeated exact-date searches
- Compare alternate airports
- Approve or exclude ground transfers
- Add intentional stopovers and stays
- Select a first, intermediate and return flight
- Review total flight cost and unknown ground/accommodation costs
- Save reopenable holiday drafts
- Run with a user-provided SerpApi API key
- Use Duffel only as synthetic test-mode comparison data

The application must not present itself as a booking system. SerpApi results are
Google Flights metasearch comparison data, not locked fares.

## Project Location

`C:\Users\Elliot Harris\OneDrive - Imperial College London\Code\americas_holiday_optimiser`

Windows virtual environment:

```powershell
.\.venv\Scripts\Activate.ps1
```

Run the interface:

```powershell
python -m streamlit run app.py
```

The interface should normally be available at `http://localhost:8501`.

Run tests:

```powershell
python -m pytest
```

## Current Test State

The latest validation collected 90 tests and all 90 passed.

No live SerpApi search was made during UI implementation or the test suite.

No booking or account action is performed by the application.

## Current UI Phases

### UI Phase 1: Application shell

- Streamlit browser interface
- Provider selector
- Session-only SerpApi key field
- Session request/cache/failure counters
- Duffel test-mode warning

### UI Phase 2: User SerpApi credential and request controls

- SerpApi key entry in the sidebar
- Session-only key storage
- API key never written to exports
- Configurable UI request limit
- Cache-hit and uncached-request preflight
- User confirmation before network search

### UI Phase 3: Holiday draft

- Origin airport
- Outbound departure date
- Passenger count
- Cabin
- Maximum-stop preference
- Multiple destination airports
- Individual arrival dates
- Individual stay lengths
- Chronological validation
- Calculated return date

### UI Phase 4: Quick airport comparison

- One origin
- Multiple destination airports
- Exact departure date
- SerpApi or Duffel test-only provider
- Compact route comparison
- Request count preflight

### UI Phase 5: First-leg flight selection

- Exact-date one-way search built from the draft
- SerpApi cache status
- One uncached-request preflight
- Explicit confirmation
- Compact price/duration/stops/layover table
- Save selected first leg in browser state

### UI Phase 6: Next destination and next flight

- Next destination airport
- Next exact departure date
- Nearby-airport search
- Airport-type filter
- Approved alternate departure airport
- Exact-date next-leg search
- Nearby airport suggestions are not automatically approved transfers

### UI Phase 7: Surface-transfer decisions

For each airport pair:

- `approved`: explicitly included
- `excluded`: blocks the linked next flight
- `unpriced`: preserved but cost remains unknown

Public OSRM is a prototype only. It supplies rough road distance/duration and
uses OpenStreetMap attribution. It does not provide toll or live traffic data.

### UI Phase 8: Complete trip timeline

- Selected flight legs
- Planned stays
- Ground transfers
- Flight total
- Per-person flight total
- Unknown ground-cost warning
- JSON and CSV exports

### UI Phase 9: Flexible-date comparison

SerpApi does not accept a native calendar date range. The UI creates one exact-date
request for each route/date combination.

It:

- Deduplicates route/date combinations
- Checks exact search cache status
- Shows uncached requests and cache hits
- Checks the user session request limit
- Requires explicit batch confirmation
- Ranks matches by price, duration and stops

### UI Phase 10: Reopenable saved drafts

The UI can save local JSON drafts under `data/drafts/`.

Saved data includes:

- Holiday draft
- Selected first leg
- Selected next leg
- Selected return leg
- Surface-transfer decisions
- Surface-route results

Saved data does not include:

- SerpApi API keys
- Duffel credentials
- Raw SerpApi response payloads

### UI Phase 11: Return flight

The UI now supports:

- Return origin airport
- Return departure date
- Exact-date SerpApi one-way search
- Cache/preflight/confirmation
- Compact itinerary result selection
- Selected return leg in the timeline and total

## Provider Rules

### SerpApi

SerpApi is the primary live-comparison provider.

Each user should enter their own key in the UI.

The key is session-only in the current UI. It must never be written to:

- JSON exports
- CSV exports
- Saved drafts
- Source files
- Logs
- Screenshots

Before a live request, the UI should show:

- Exact route(s)
- Exact date(s)
- Estimated uncached request count
- Cache-hit count
- Session request limit
- Explicit confirmation

The exact-date one-way test pattern is currently preferred over multi-city because
multi-city only returned the first leg in testing and returned `departure_token`
follow-ups.

### Duffel

Duffel remains test-only.

It must only appear as synthetic `Duffel test` data.

It must never be presented as a real 2027 indicative fare or mixed with SerpApi
results in one ranked data set.

The existing Duffel test token and API client remain behind explicit test mode.

## Flight Data Currently Retained

The UI and provider-neutral model keep:

- Price
- Currency
- Passenger count
- Total duration
- Stops/connection count
- Layover airport
- Layover duration
- Overnight layover status
- Departure/arrival airports and times
- Airline
- Flight number
- Booking token/result ID
- Booking URL if returned
- Provider name and mode
- Search timestamp/cache status

Amenity details and carbon estimates are not ranking fields.

## Test and Debugging Workflow

When testing a bug or UI change:

1. Preserve the user's selected provider.
2. Verify no unexpected HTTP search was sent.
3. Run:
   ```powershell
   python -m pytest
   ```
4. For UI changes, start:
   ```powershell
   python -m streamlit run app.py
   ```
5. Verify `http://localhost:8501`.
6. Test:
   - Missing API key
   - Invalid IATA code
   - Cache hit
   - New network request
   - Request-limit rejection
   - Explicit confirmation
   - Chronological stay dates
   - Excluded surface transfer
   - Unpriced surface transfer
   - Save and reopen
   - Return-leg selection

Do not ask for a live SerpApi request unless the user explicitly asks for one.
Do not run a request matrix without a visible preflight and confirmation.

## Important Known Limitations

- No native SerpApi flexible-date range exists.
- Flexible dates require one exact-date HTTP search per route/date.
- Multi-city returns follow-up tokens for subsequent legs.
- Booking/fare availability can change after search.
- SerpApi ticket relationship and booking protection are unknown.
- Overnight or long stopovers are not yet a completed accommodation workflow.
- Public OSRM is only a prototype.
- OSRM road duration excludes live traffic, tolls and closures unless the provider
  returns them.
- Ground-transfer cost is unknown.
- Accommodation is not searched or included.
- Rental cars and buses remain out of scope.
- Duffel test prices are synthetic.

## Deployment Status

The application is not deployed.

Deployment should happen only after UI testing and bug fixes are complete.

The deployment direction is:

- Streamlit first
- Public web app
- User-provided SerpApi API key
- Session-only key handling
- Server-side cache/database if needed
- No app-wide key stored in source or browser code
- Optional authentication before persistent saved drafts
- Hosted database if saved drafts need to survive beyond local disk

The live app must continue to show SerpApi credit usage estimates and explicit
confirmation for uncached requests.

## Files Likely Needed by the Next Chat

- [app.py](app.py)
- [README.md](README.md)
- [HANDOFF_SERPAPI.md](HANDOFF_SERPAPI.md)
- [src/ui/](src/ui/)
- [src/providers/](src/providers/)
- [src/api/serpapi_client.py](src/api/serpapi_client.py)
- [src/api/serpapi_parser.py](src/api/serpapi_parser.py)
- [src/api/serpapi_credit.py](src/api/serpapi_credit.py)
- [src/models/flight.py](src/models/flight.py)
- [src/models/itinerary.py](src/models/itinerary.py)
- [src/optimisation/itinerary_builder.py](src/optimisation/itinerary_builder.py)
- [src/optimisation/ranking.py](src/optimisation/ranking.py)
- [src/airports/nearby.py](src/airports/nearby.py)
- [src/surface/osrm.py](src/surface/osrm.py)

## Next UI Work

UI Phase 12 should be UI polish and deployment preparation:

- Improve layout and loading states
- Reduce duplicate controls
- Improve mobile responsiveness
- Add clear route/timeline navigation
- Improve empty/error states
- Verify all session state keys
- Add hosted-safe configuration
- Add secret handling without exposing user keys
- Add optional authentication
- Decide local SQLite versus hosted database for saved drafts
- Keep Duffel test mode visually separate
- Prepare deployment instructions
- Run end-to-end browser tests

Do not enable broad live-search defaults or prefill a real API key.
