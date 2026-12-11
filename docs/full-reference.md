# UK property data platform

> Detailed technical reference. Start with the [README](../README.md) for the
> project overview and live demo.

This repository is a UK property data platform for property investors. The `rightmove` package collects Rightmove listings; SQLite stores them with a full
price history; the analysis layer turns that history into yield, area and deal
figures. A FastAPI service serves those figures, and the React dashboard in
`web/` turns them into an overview, search, listing detail, deal calculator and
report.

The collector is a comprehensive scraper for Rightmove: every field on a
listing page, full-resolution photos, floor plans read with OCR to recover
square footage, a price/status history that records changes between crawls,
and sold prices from the Land Registry-backed `house-prices` pages.

It parses the JSON that Rightmove already embeds in the HTML (`window.__PAGE_MODEL`
on listing pages, `__NEXT_DATA__` on search pages), so one HTTP request per listing
gives you the entire payload without a headless browser.

---

## Platform data layer

The first product piece is a storage and load layer. It turns the reports a
hunt already writes into one searchable SQLite database: a row per listing and
every price or status it has been seen at. It does not scrape, and it does not
change how a hunt works.

### Build the demo database

No network, no scraping, no private data. Every listing, agent, price and phone
number in the demo is fictional.

```bash
python -m rightmove.dataload --demo --db data/demo.sqlite3
```

Rebuild it at any time with `--force`:

```bash
python -m rightmove.dataload --demo --force --db data/demo.sqlite3
```

### Load a hunt run

A hunt writes `reports/latest.json` and a timestamped `hunt-*.json` copy.
Point the loader at the folder:

```bash
python -m rightmove hunt --criteria search_criteria.yaml --out reports
python -m rightmove.dataload --from reports --db data/platform.sqlite3
```

It reads every timestamped report in the folder, oldest first, and falls back
to `latest.json` when there is no timestamped copy. Re-running is safe:
listings are matched by Rightmove id, and a price-history row is added only
when the price or status changes. A report older than what the database already
holds is skipped.

A quick check:

```bash
python -m rightmove.dataload --from reports --db data/platform.sqlite3 --json
sqlite3 data/platform.sqlite3 \
  "SELECT display_address, price_amount, last_seen FROM listings ORDER BY price_amount DESC;"
```

The data layer is deliberately separate from the scraper. A hunt can fail or be
blocked without corrupting the dataset, and a report can be loaded on a machine
that never talks to Rightmove.

---

## Analysis

Build the demo database first, then run any of these. Nothing scrapes, and the
analysis only reads the database.

```bash
python -m rightmove.analyse area --db data/demo.sqlite3 --area Morden
python -m rightmove.analyse yield --db data/demo.sqlite3 --listing 90000001
python -m rightmove.analyse history --db data/demo.sqlite3 --listing 90000001
python -m rightmove.analyse history --db data/demo.sqlite3 --area Morden
python -m rightmove.analyse deal --price 315000 --rent 1550 --refurb 15000 --annual-costs 5420
python -m rightmove.analyse report --db data/demo.sqlite3 --out docs/demo-analysis.md
```

Add `--json` to `area`, `yield`, `history` and `deal` for machine-readable
output. `deal` needs no database.

- **Yield** — gross and net yield from the asking price and an estimated rent.
  Rent comes from a small table of £/month by area and bedrooms in
  `rightmove/analysis.py`. Gross is rent / price; net subtracts 20% of rent for
  management, voids, maintenance and insurance, plus any service charge and
  ground rent stored on the listing. It is before mortgage and tax.
- **Price history** — every recorded price change for a listing, with the date
  and percent change; or the median asking price by month for an area.
- **Area summary** — active listings, median asking price, median price per bed,
  sale price cuts, and average days on market.
- **Deal calculator** — cash left in, annual profit, gross and net yield, and
  return on cash. Stamp duty is calculated in slices. The calculator treats the
  buyer as an additional-property owner by default; `--standard-rate` removes
  the 5% surcharge, and `--first-time-buyer` applies relief. Without
  `--annual-costs`, the calculator uses 20% of rent.

Stamp duty follows the current England rates from 1 April 2025, checked on
11 December 2026: standard 0/2/5/10/12%, first-time buyer 0% to £300,000 and 5%
to £500,000, additional property +5 percentage points, non-UK resident +2. The
bands and surcharges are in one table, `STAMP_DUTY_RATES`, with a test for each
band.

A full example report from the fictional demo database is committed at
[demo-analysis.md](demo-analysis.md), so it can be read without
running anything.

---

## API

A FastAPI service serves the demo database and the same analysis. Start it from
the repository root with one command:

```bash
uvicorn rightmove.api:app --reload
```

Open <http://127.0.0.1:8000/docs> for the interactive docs, or
<http://127.0.0.1:8000/openapi.json> for the schema. On first start it builds
`data/demo.sqlite3` if the file is missing; it never rebuilds or writes to an
existing database. Set `RIGHTMOVE_API_DB` to use another SQLite file.

The API is read-only. `POST /api/deal` is a pure calculation and writes nothing.
It is public, serves fictional demo data only, and has no authentication.

| Method | Path | Returns |
| --- | --- | --- |
| `GET` | `/health` | Status, database readiness and the listing count |
| `GET` | `/api/listings` | Filtered listings plus `total`, `limit` and `offset` |
| `GET` | `/api/listings/{id}` | Full record, price history, yield and deal |
| `GET` | `/api/areas` | One summary row per demo area |
| `POST` | `/api/deal` | Deal result from a JSON request body |
| `GET` | `/api/report.md` | The Markdown report |

`GET /api/listings` accepts `area` (name, outcode or postcode), `min_price`,
`max_price`, `beds` (exact), `property_type` (case-insensitive), `limit` (1–200,
default 50) and `offset`. `total` is the count before pagination. Unknown areas
return an empty page, not an error. The list is active listings only, sale and
rent together. Rent `price_amount` is the monthly rent in pounds (`pcm`), not an
annual figure.

Examples from the demo database. Long records are trimmed to the useful fields.

`GET /health`

```json
{"status": "ok", "database": "ok", "listings": 8}
```

`GET /api/listings?area=Morden&limit=1`

```json
{
  "items": [
    {
      "listing_id": "90000006",
      "url": "https://www.rightmove.co.uk/properties/90000006",
      "channel": "rent",
      "status": "available",
      "price": "£1,650 pcm",
      "price_amount": 1650,
      "display_address": "3 Juniper Mews, Morden, SM4 5FF",
      "postcode": "SM4 5FF",
      "outcode": "SM4",
      "area": "Morden",
      "property_type": "Flat",
      "bedrooms": 2,
      "bathrooms": 1,
      "receptions": 1,
      "agent_name": "Juniper Lets (demo)",
      "agent_company": "Juniper Lets (demo)",
      "first_seen": "2026-09-05T09:30:00+00:00",
      "last_seen": "2026-12-10T07:05:00+00:00",
      "days_on_market": 95,
      "size_sqft": 700.0,
      "size_sqm": 65.0,
      "price_per_sqft": 2.36,
      "price_change_count": 1,
      "latitude": 51.4021,
      "longitude": -0.1931,
      "is_active": true
    }
  ],
  "total": 4,
  "limit": 1,
  "offset": 0
}
```

`GET /api/listings/90000001` (selected fields; the full record has 62 keys)

```json
{
  "listing_id": "90000001",
  "display_address": "1 Alder Grove, Morden, SM4 5AA",
  "area": "Morden",
  "price": "£315,000",
  "price_amount": 315000,
  "bedrooms": 2,
  "property_type": "Flat",
  "key_features": ["Private balcony", "Close to Morden station"],
  "price_change_count": 1,
  "price_history": {
    "prices": [
      {"date": "2026-09-12", "price": "£325,000", "price_amount": 325000, "event": "first_seen"},
      {"date": "2026-10-24", "price": "£315,000", "price_amount": 315000, "event": "price_change"}
    ],
    "price_changes": [
      {
        "date": "2026-10-24",
        "old_amount": 325000,
        "new_amount": 315000,
        "change_amount": -10000,
        "percent": -3.08,
        "direction": "cut"
      }
    ]
  },
  "yield": {
    "available": true,
    "monthly_rent": 1550.0,
    "annual_rent": 18600.0,
    "gross_yield_pct": 5.9,
    "annual_costs": 5420.0,
    "net_annual_income": 13180.0,
    "net_yield_pct": 4.18
  },
  "deal": {
    "stamp_duty": {"total": 21500.0},
    "refurb_cost": 0.0,
    "cash_left_in": 336500.0,
    "annual_profit": 13180.0,
    "return_on_cash_pct": 3.92
  }
}
```

`GET /api/areas` (Morden; one of five rows)

```json
{
  "area": "Morden",
  "listings": 4,
  "for_sale": 3,
  "for_rent": 1,
  "median_price": 475000,
  "median_price_per_bed": 158333.33,
  "price_cuts": 3,
  "rent_cuts": 1,
  "listings_with_price_cuts": 3,
  "average_days_on_market": 94.0
}
```

`POST /api/deal` with
`{"purchase_price": 315000, "monthly_rent": 1550, "refurb_cost": 15000, "additional_property": true, "annual_costs": 5420}`
(selected fields)

```json
{
  "purchase_price": 315000.0,
  "stamp_duty": {
    "additional_property_applied": true,
    "surcharge_rate": 0.05,
    "band_tax": 5750.0,
    "surcharge": 15750.0,
    "total": 21500.0,
    "effective_rate_pct": 6.83,
    "bands": [
      {"from": 0, "to": 125000, "rate": 0.0, "taxable": 125000.0, "tax": 0.0},
      {"from": 125000, "to": 250000, "rate": 0.02, "taxable": 125000.0, "tax": 2500.0},
      {"from": 250000, "to": 925000, "rate": 0.05, "taxable": 65000.0, "tax": 3250.0}
    ]
  },
  "refurb_cost": 15000.0,
  "cash_left_in": 351500.0,
  "annual_rent": 18600.0,
  "annual_costs": 5420.0,
  "annual_profit": 13180.0,
  "monthly_profit": 1098.33,
  "gross_yield_pct": 5.9,
  "net_yield_pct": 4.18,
  "return_on_cash_pct": 3.75,
  "assumptions": {
    "cash_left_in": "purchase price + stamp duty + refurbishment",
    "annual_costs": "provided total",
    "finance": "cash purchase; no mortgage, refinance or sale modelled",
    "tax": "before income tax"
  }
}
```

`POST /api/deal` takes `purchase_price` and `monthly_rent`, plus optional
`refurb_cost` (default 0), `additional_property` (default true),
`first_time_buyer` (default false), `non_uk_resident` (default false) and
`annual_costs` (default 20% of rent). First-time buyer relief cannot be
combined with the additional-property surcharge: send
`"additional_property": false`.

`GET /api/report.md` starts with the committed report:

```markdown
# Demo property analysis

**All data in this report is fictional demo data.** It is generated from the demo SQLite database. It is not market data and says nothing about a real property or person.

Data as of 10 December 2026. Generated by `python -m rightmove.analyse report`.
```

CORS allows the Vite dev and preview origins (`localhost` and `127.0.0.1` on
ports 5173, 4173 and 3000). Set `RIGHTMOVE_DASHBOARD_ORIGIN` to the production
dashboard origin, comma-separated for more than one, before starting the API.

## Dashboard

The dashboard lives in `web/`. It uses React 18, Vite, TypeScript, React Router,
TanStack Query, Leaflet and Recharts. It has five screens: overview, search,
listing detail, deal calculator and the rendered report. Every number comes from
the demo data.

### Live mode

Start the API, then the dashboard:

```bash
uvicorn rightmove.api:app --reload
cd web
npm install
npm run dev
```

`npm run dev` reads the live API at `VITE_API_URL`, default
`http://127.0.0.1:8000`. Set it for another host:

```bash
VITE_API_URL=https://api.example.com npm run dev
```

The API already allows the local Vite ports. Set `RIGHTMOVE_DASHBOARD_ORIGIN`
on the API for a deployed dashboard origin.

### Static demo mode

The static build has no API. It reads JSON and Markdown files exported from the
demo database, and the deal calculator runs in the browser with the same rules.

```bash
# with the API running on :8000
cd web
npm run export:demo
npm run build
npm run preview
```

`npm run build` with no `VITE_API_URL` produces the static demo. The export
writes `web/public/demo-api/`. `npm run build:demo` runs both steps. For GitHub
Pages, publish `web/dist`; the app uses relative asset paths and hash routes, so
it works from a project subpath.

To make a live production build instead:

```bash
VITE_API_URL=https://api.example.com npm run build
```

### Dashboard tests

```bash
cd web
npm test          # Vitest: filters, price cuts, calculator, listing logic
npm run test:e2e  # Playwright: one smoke test over every static screen
```

The Playwright test starts `vite preview` and needs `npx playwright install
chromium` once.

The dashboard uses only the demo data. It has no auth, no write actions, and no
private search criteria.

## Deployment

The static demo is built from the committed JSON and published to GitHub Pages
by `.github/workflows/pages.yml` on every push to `main`.

The platform is public and uses demo data only. It ships no private search
criteria and no real listing data.

---

## What it collects

| Area | Fields |
| --- | --- |
| Price | Asking price, numeric amount, qualifier ("Guide price", "Offers over"), rent period (pcm/pw), price per sq ft, secondary price |
| Place | Display address, postcode, outcode/incode, latitude/longitude, UK country, country code, nearest stations with distances |
| Property | Bedrooms, bathrooms, receptions, property sub-type, listing channel (buy/rent), status (available / under offer / sold STC / let agreed / archived), tags |
| Descriptions | Page title, property phrase, full description (HTML stripped), key features |
| Size | Square feet and square metres — from Rightmove's `sizings`, the description, or OCR of the floor plan (see below) |
| Tenure & compliance | Tenure, lease years remaining, ground rent, service charge, council tax band, current and potential EPC rating |
| Agent | Branch name, company, address, phone, branch id |
| Media | Every photo with caption and original full-resolution URL, floor plans, brochures, virtual tours — all downloadable |
| Rental terms | Available date, furnishing type, deposit, let type |
| History | Rightmove's own advertised history (listed / reduced / sold) **plus** every price and status change this tool observes over time |
| Sold prices | Address, sale date, price paid, property type, bedrooms, bathrooms, tenure, new-build flag, coordinates, photo, and every earlier sale of that address |
| Provenance | Listing id, canonical URL, first-seen / last-seen timestamps, observation timeline |

---

## Install

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt      # or: pip install -e ".[ocr,dev]"
```

The scraper needs `httpx`, `beautifulsoup4`, `lxml`, `pillow` and `curl_cffi`;
the API adds `fastapi` and `uvicorn`. `curl_cffi` matters: it gives the requests
a real Chrome TLS fingerprint, which Rightmove's CDN checks. Without it the
scraper falls back to `httpx` and will be blocked far more often.

For floor-plan OCR:

* **pip only (recommended):** `pip install rapidocr-onnxruntime opencv-python-headless`
* **or Tesseract:** install the `tesseract` binary, then `pip install pytesseract`

OCR is optional — everything except image-derived square footage works without it.

---

## Quick start (CLI)

```bash
# Resolve a place name to Rightmove's opaque location identifier
rightmove locations "Bristol"

# List an area (cards only, cheap)
rightmove search "Bristol" --pages 2
rightmove search "BS1" --channel rent --min-beds 2 --max-price 2000

# One listing in full, printed as a readable report
rightmove property 12345678
rightmove property https://www.rightmove.co.uk/properties/12345678 --json

# Full crawl: search -> every listing in full -> media -> OCR -> SQLite
rightmove scrape "Bristol" --pages 3
rightmove scrape "BS1" --channel rent --sold

# Dense area: split an over-full search into price bands
rightmove scrape "London" --split-prices

# Record every page fetched, then replay it offline (see "Capture and replay")
rightmove scrape "Bristol" --pages 2 --capture corpus/
rightmove property 12345678 --replay corpus/

# Watch for new listings and price cuts (ideal for cron)
rightmove watch "Bristol" --channel buy

# Sold prices for a postcode, outcode or area
rightmove sold "BS1 4AA" --pages 2
rightmove sold "bristol"

# What changed for one property
rightmove history 12345678

# Export
rightmove export --out listings.csv
rightmove export --out sold.csv --what sold
rightmove export --out data.json --format json
rightmove export --out listings.geojson --format geojson

rightmove bbox --north 51.49 --south 51.42 --east -2.50 --west -2.65

rightmove stats
```

Useful flags on every command: `--data-dir`, `--db`, `--proxy`, `--delay-min`,
`--delay-max`, `--concurrency`, `--no-cache`, `--keep-raw`, `--capture DIR`,
`--replay DIR`, `--json`, `-v`.

---

## Quick start (Python)

```python
from rightmove import RightmoveClient, Settings

client = RightmoveClient(Settings(data_dir="data", delay_min=2.0, delay_max=4.0))

# 1. Search
cards = client.search("Bristol", channel="buy", max_pages=2, min_bedrooms=3)
for card in cards[:5]:
    print(card["listing_id"], card["price"], card["display_address"])

# 2. One listing in full
record = client.listing(cards[0]["listing_id"])
print(record["size_sqft"], record["size_sqm"], record["size_source"])
print(record["images"][0]["local_path"])
for event in record["history"]:
    print(event["date"], event["price"], event["event"])

# 3. Whole area, stored with change tracking
summary = client.scrape("Bristol", channel="buy", max_pages=3, sold=True)
print(summary["seen"], summary["new"], summary["price_changes"])
for change in summary["changes"]:
    print(change["kind"], change["address"], change["old_price"], "->", change["new_price"])

# 4. Sold prices
sold = client.sold_prices("BS1 4AA", pages=2)

# 5. History and exports
print(client.history(cards[0]["listing_id"]))
client.export("listings.csv")
client.close()
```

Every command also works as `python -m rightmove ...`.

---

## Floor plans and square footage

Floor area is the field agents most often omit, so it is resolved from three
sources, in order of trust:

1. **`sizings`** — Rightmove's own structured field, e.g.
   `{"unit": "sqft", "minimumSize": 995}`. Used as-is.
2. **The description** — "Total floor area approximately 92.4 sq m (995 sq ft)".
3. **OCR of the floor-plan image** — downloaded at full resolution, upscaled,
   greyscaled, thresholded, then read by RapidOCR (or Tesseract).

The OCR text is parsed by `rightmove.floorplan.parse_size_text`, which:

* matches `sq ft`, `sqft`, `ft²`, `square feet` and `sq m`, `sqm`, `m²`, `sq. metres`;
* cross-checks the two units (`1 sq m = 10.764 sq ft`) and **trusts the imperial
  figure when they disagree**, because agents quote sq ft far more often;
* reads room dimensions (`3.65m x 4.20m`, `3650 x 4200` in mm) and sums them,
  but only derives a total from **three or more** rooms — two rooms is not a
  floor area, so those are stored as room extents instead;
* boosts confidence when the text is labelled "total floor area" and when the
  sum of room areas roughly corroborates the stated total (room boxes overstate
  area slightly because of wall depth).

So each measurement carries its provenance:

```python
record["size_sqft"]        # 995.0
record["size_sqm"]         # 92.4
record["size_source"]      # "rightmove_sizings" | "description" | "/path/to/floorplan.png"
record["size_method"]      # "explicit_total" | "unit_conversion" | "room_sum"
record["size_confidence"]  # 0.0 - 0.98
record["floorplan_rooms"]  # [{"name": "Kitchen", "width_m": 3.1, "length_m": 4.2, "area_sqm": 13.02}]
record["floorplan_measurements"]  # one entry per plan, including the raw OCR text
```

Rightmove's own `sizings` value is never overwritten unless OCR disagrees by more
than 10% *and* is highly confident. Skip OCR entirely with `--no-ocr`.

---

## Price history and monitoring

Two independent histories are stored:

* **Observed** (`price_history` table) — written by this tool. The first crawl
  records `first_seen`; every later crawl only writes a row when the price or
  status actually changed (`price_change`, `status_change`). Nothing is
  overwritten, so you get the date each cut happened.
* **Advertised** (`listing_history` table) — Rightmove's own event list from the
  payload (listed, reduced, sold), de-duplicated when the same event appears in
  both `propertyHistory` and `listingUpdate`.

`watch` prints only new listings and changes, which makes it a decent cron job:

```cron
*/30 * * * * cd /srv/rightmove && .venv/bin/rightmove watch "Bristol" --pages 2 >> watch.log 2>&1
```

Add `--mark-delisted` on an *unpaginated* full crawl to flag listings that have
disappeared from the results (`is_active = 0`, `delisted_at` set). It only runs
when the crawl was complete and started at page 1, because a partial or resumed
crawl would mark everything else as gone.

A listing whose detail page returns 404/410 is marked inactive automatically, so a
`watch` cron keeps the active set honest without a full crawl. Runs also print
`Warning` lines when a search returns nothing, a large share of detail pages fail,
the result count collapses against the previous run, or the search hits Rightmove's
page ceiling.

### Interrupted crawls

A block or a lost page no longer throws a crawl away. Listings from the pages
already fetched are stored, the next page is saved, and re-running the **same
command** continues from there:

```bash
rightmove scrape "Bristol" --pages 20
# blocked after page 6; later:
rightmove scrape "Bristol" --pages 20   # resumes at page 7
```

A detail page that failed is kept in a retry queue and fetched first on the next
run of that crawl; a listing that is genuinely gone (HTTP 404/410) is reported
but not retried. Resume state is keyed on the whole request — place, channel,
filters and page limit — so a different search starts from page 1, and it is
deleted once the crawl finishes.

An incomplete crawl prints `Incomplete` and exits with status **4**; its JSON
output carries `complete`, `start_page`, `next_page`, `retried` and `error`.

### Dense areas and the result ceiling

Rightmove serves at most 42 pages (~1,050 results) per search. `--split-prices`
(on `scrape` and `watch`) probes the result count and recursively halves the price
range until every band fits, then crawls each band with its own resume state:

```bash
rightmove scrape "London" --split-prices
```

It is opt-in because it multiplies requests, only applies to a full crawl (not
`--pages`), and price filters can omit price-on-application listings — check the
first split run against a narrow manual search. Without it, truncation is
reported as `Warning    stopped at Rightmove's page limit; results are incomplete`.

---

## Flat hunting: saved searches, daily diffs and room sizes

`rightmove hunt` is the scheduled side of the scraper. It reads saved searches
from a YAML file, stores everything it finds in the same SQLite database as
`scrape`, then reports only what is **new**, **cheaper** or **changed** since
the previous run. Every listing keeps its first-seen date, last-seen date and
full price history, so a later run can show "living room 18.4 m²" without
re-reading the floor plan.

Define the searches in `search_criteria.yaml` (committed; the file shipped here
is an example and should be replaced with your own searches):

```yaml
searches:
  - name: "Bristol flats"
    location: "Bristol"          # a place, postcode or outcode
    channel: buy
    max_pages: 2
    min_price: 150000
    max_price: 325000
    min_bedrooms: 2
    property_types: [flat]
    must_have_keywords: [balcony]      # every word must appear
    exclude_keywords: ["shared ownership", "retirement"]

  - name: "Bristol rentals"
    url: "https://www.rightmove.co.uk/property-to-rent/find.html?locationIdentifier=REGION%5E219&minPrice=1200&maxPrice=1600&minBedrooms=2&propertyTypes=f"
    must_have_keywords: [balcony]
```

A `url` is the most faithful option: copy it from Rightmove's results page and
it carries the location identifier and every filter you set in the browser.
Explicit keys in the YAML override the URL's own filters. `must_have_keywords`
and `exclude_keywords` are matched against the title, property phrase, address,
description, key features and tags; unknown prices (POA) never satisfy a price
bound. `details: false` on one search keeps it to search cards only.

```bash
# Run every saved search and write reports/latest.md + latest.json
python -m rightmove hunt --criteria search_criteria.yaml --out reports

# Print the report JSON to stdout instead of the console digest
python -m rightmove hunt --criteria search_criteria.yaml --out reports --json

# Look further back than the previous run (or report everything on a first run)
python -m rightmove hunt --criteria search_criteria.yaml --out reports \
  --baseline 2026-11-01T00:00:00+00:00
```

The default baseline is the previous hunt's **finish** time, so a listing the
last run discovered is not "new" twice. The first run on an empty database
reports everything it finds as new.

Example console output (offline replay, synthetic fixture):

```text
Flat hunt: 1 search, 1 seen, 1 matched, 1 new, 0 price changes, 0 status changes.
Baseline: first hunt (everything found is new).

New:
  Guide price £650,000 · 3 bed · terraced · Example Street, Bristol
    Living Room 18.4 m² · Kichen 9.1 m² · Bedroom 11.9 m²

Markdown  reports/latest.md
JSON      reports/latest.json
History   data/rightmove.sqlite3
```

The next run, after the price dropped:

```text
Flat hunt: 1 search, 1 seen, 1 matched, 0 new, 1 price change, 0 status changes.
Since:    2026-12-06T23:22:55.552271+00:00

Price changes:
  Guide price £650,000 → Guide price £625,000 (-£25,000, -3.8%) — Example Street, Bristol, changed 2026-12-06
```

`reports/latest.md` reads like this (a second copy is kept per run, e.g.
`reports/hunt-20261206T232256Z.md`):

```markdown
# Flat hunt — 2026-12-06 23:22:56 UTC

Changes since the previous hunt (2026-12-06 23:22:55 UTC).

**0 new** · **1 price change** · **0 status changes** · 1 seen in 1 search (1 matched)

## New listings (0)

Nothing new that matches the criteria.

## Price changes (1)

- **Guide price £650,000 → Guide price £625,000 (-£25,000, -3.8%)** — Example Street, Bristol
  changed 2026-12-06 · first seen 2026-12-06 · Living Room 18.4 m² · Kichen 9.1 m² · Bedroom 11.9 m² · [listing](https://www.rightmove.co.uk/properties/11112222)

## Floor plans that could not be read (0)

All matched listings with a floor plan had readable room sizes.

## Searches

| search | criteria | seen | matched | new | price changes |
| --- | --- | ---: | ---: | ---: | ---: |
| Bristol terraced houses (replay demo) | buy | 1 | 1 | 0 | 1 |
```

The JSON file carries the same data for a notifier: `totals`, `searches`,
`new`, `price_changes` (with `old_price`, `new_price`, `amount`, `percent`,
`at` and `first_seen`), `status_changes`, `floorplan_gaps` and `errors`.

### History and storage

Each run upserts by listing id into `data/rightmove.sqlite3` (gitignored):

* `listings.first_seen` / `last_seen` / `price`, plus `floorplan_checked_at`;
* `price_history` rows for `first_seen`, `price_change` and `status_change`,
  now including `old_price`, `old_price_amount` and `old_status`, so a change
  is never just an unexplained new number;
* `runs` with a `hunt` row per run, which supplies the next baseline.

Re-running never deletes or rewrites earlier history: prices are appended, and
a listing that disappears from a search keeps its old rows. Existing databases
migrate automatically (schema version 5). A hunt fetches a detail page only for
listings that are new, changed, or have not had their floor plan read yet, so a
daily run stays small.

### Scheduling

The public demo does not ship a scheduled hunt workflow. Run the hunt locally
with `python -m rightmove hunt --criteria search_criteria.yaml --out reports`
when you want fresh data. The example search in `search_criteria.yaml` is a
placeholder; replace it with your own results URLs (or place names).

### Fetch modes: direct, reader and proxy

Every page request — typeahead, search results and listing details — runs
through one fallback chain, controlled by `RIGHTMOVE_FETCH_MODE`:

| mode | order of attempts |
| --- | --- |
| `direct` | Rightmove only, with the browser headers/TLS profile |
| `reader` | the reader only |
| `auto` (default) | direct → reader → `RIGHTMOVE_PROXY` (only if configured) |

Direct is always tried first in `auto`. On a 403, 429, 5xx or a block page it
falls through to the reader at once (a 429 still honours `Retry-After` once).
The reader is `https://r.jina.ai` by default and is called as
`https://r.jina.ai/<rightmove-url>` with `x-return-format: html`; set
`RIGHTMOVE_READER_URL` to use another reader, with `{url}` in the value if the
service needs the target inside the URL. `RIGHTMOVE_READER_API_KEY` is sent as
a bearer token; `RIGHTMOVE_READER_TIMEOUT` (default 90s) bounds a slow reader.

```bash
# Default: direct, then the reader on a block
python -m rightmove hunt --criteria search_criteria.yaml --out reports

# Force one route
python -m rightmove hunt --criteria search_criteria.yaml --fetch-mode reader
RIGHTMOVE_FETCH_MODE=direct python -m rightmove hunt --criteria search_criteria.yaml

# A different reader
python -m rightmove hunt --criteria search_criteria.yaml \
  --fetch-mode reader --reader-url https://reader.example/{url}
```

What the reader can and cannot do:

* It returns the HTML page, so the existing parsers run unchanged. Search pages
  keep their `__NEXT_DATA__`; Rightmove's `__PAGE_MODEL` arrives in the reader's
  indexed JSON encoding and is decoded back to the listing object.
* The typeahead comes back as XML rather than JSON; it is parsed in that form.
* **Binary assets never use a text reader.** Floor-plan and photo downloads stay
  direct (then the proxy, if configured). If both fail, the listing is kept and
  appears under **Floor plans that could not be read** — it is never silently
  dropped or given a guessed size.
* The public reader is rate limited and slower than Rightmove. A free key raises
  the limit; a UK proxy is the alternative. Neither is needed for a small
  `max_pages`, but a first crawl of thousands of listings should use a key.
* The reader cannot sign in, solve a CAPTCHA or bypass a site that refuses it;
  failures are reported with what to set next.

### Floor plans in the report

Listings with a floor plan get a `Rooms:` line built from the stored measurement
("Living Room 18.4 m² · Kitchen 9.1 m²"). The overall area is shown separately,
because it may come from Rightmove's `sizings` or the description while the
room sizes come from the plan. If a plan exists but no dimensions could be read,
the listing appears under **Floor plans that could not be read** with the reason;
the tool never invents a size. `--no-ocr` skips the attempt entirely (and then
says so the same way).

---

## Sold prices

`/house-prices/<area>.html` pages carry Land Registry (and Registers of Scotland)
sales. The area part of the URL is derived from whatever you pass:

| You pass | URL |
| --- | --- |
| `BS1 4AA` | `/house-prices/bs1-4aa.html` |
| `BS1` | `/house-prices/bs1.html` |
| `Bristol` | `/house-prices/bristol.html` |

Each card is stored with its full transaction list, so a re-sale shows both the
2026 and the 2019 price. Rows are unique on address + sale date + price, so
repeated crawls are idempotent. `--pages` caps the walk; without it the scraper
follows Rightmove's pagination up to 10 pages, so an area's sales are covered
rather than a single 25-row sample.

Rightmove's sold-price *detail* pages (`/house-prices/details/<uuid>`) are
disallowed in `robots.txt`, so they are never fetched — the uuid is stored as an
identifier only.

---

## Storage

Everything lands in one SQLite file (`data/rightmove.sqlite3` by default):

| Table | Holds |
| --- | --- |
| `listings` | Current state of every listing, plus first/last seen and change counters |
| `price_history` | One row per observed price/status change, with the old and new price/status |
| `listing_history` | Rightmove's advertised event history |
| `media` | Photos, floor plans, brochures with local paths |
| `floorplan_measurements` | Per-plan sq ft / sq m, method, confidence, OCR text, rooms |
| `sold_prices` | Land Registry sales with full transaction lists |
| `runs` | One row per crawl with counts, for auditing |
| `crawls` / `crawl_failures` | Resume position and retry queue for unfinished crawls |
| `ocr_cache` | OCR text keyed by image digest and OCR backend |

Media is written to `data/media/<listing_id>/photos|floorplans|brochures/`.
HTML responses are cached in `data/cache/` for a day (`--no-cache` to bypass),
which makes re-parsing free and keeps request volume down.

Listings also carry derived fields: `price_per_sqft`, `days_on_market`, and a
conservative `property_key` (normalised address + postcode). The key is what lets
`rightmove history` show recorded sales at the same property and other listing
ids that look like a re-list of it. OCR text is cached by image digest and OCR
backend, so repeat crawls do not re-OCR unchanged plans. The schema is versioned
with `PRAGMA user_version` and migrated when the database is opened.

Exports: `rightmove export --out listings.csv` (flat CSV of listings),
`--what sold` for sold prices, `--format json` for listings, sold prices and
stats in one file (json dumps everything and ignores `--what`), or
`--format geojson` for a map-ready FeatureCollection (listings, or `--what sold`).
GeoJSON uses `[longitude, latitude]` order and skips rows without coordinates;
listings carry a `(latitude, longitude)` index for bounding-box queries.

`rightmove bbox --north … --south … --east … --west …` lists stored listings
inside those inclusive bounds; it reads through the spatial index and accepts
`--channel`, `--active-only`, `--limit` (default 100) and `--json`.

---

## Capture and replay

Recording a corpus is how you get real Rightmove pages in front of the parsers
without depending on the network, and it is the only way to test from a
machine Rightmove blocks.

```bash
# 1. Record. Every page fetched is written to corpus/, with a manifest.
rightmove scrape "Bristol" --pages 2 --sold --capture corpus/

# 2. Replay. No requests are sent at all.
rightmove property 12345678 --replay corpus/
rightmove scrape "Bristol" --pages 2 --replay corpus/
```

The corpus mirrors each URL as a file path, so it is browsable and diffable:

```
corpus/
  manifest.jsonl
  www.rightmove.co.uk/
    properties/12345678.html
    property-for-sale/find.html--locationIdentifier-REGION-219-index-0.html
    house-prices/bs1-4aa.html
  media.rightmove.co.uk/
    1k/2/3/FP_00_0000.gif
    1k/2/3/IMG_00_0000.jpeg
```

`manifest.jsonl` is the source of truth: one JSON object per captured response
with `url`, `status`, `file`, `bytes`, `kind` (`property` / `search` / `sold` /
`location` for pages, `image` / `floorplan` / `brochure` for media), `from_cache`
and `fetched_at`. Asset entries also carry `"binary": true`. Replay matches the
exact URL first, then the URL with its query parameters sorted, so a re-ordered
query string still resolves. `ReplayHttp` contains no network code, so a replay
run cannot reach the web even by accident.

Photos, floor plans and brochures are captured too, so a replay downloads the
same bytes the live run did and floor-plan OCR works offline. Assets already
present in `data/media/` are copied into the corpus rather than re-fetched, and
pages served from the local HTTP cache are captured, so a corpus is complete
even when both caches were warm.

A capture can be partial — a listing went 404, or the crawl stopped early. That
must not produce a report that looks complete, so every replay command counts
requests and misses: it prints `Source replayed from corpus/ (47 of 50 pages)`
and lists the missing URLs on stderr, and exits with status **3**
(`REPLAY_INCOMPLETE`) when any page was missing. The same data is available in
Python as `client.replay_requests`, `client.replay_misses` (pages) and
`client.replay_asset_misses` (photos and floor plans the capture lacks).

Drop a corpus in `tests/corpus/` (or point `RIGHTMOVE_CORPUS` at it) and
`tests/test_corpus.py` replays it: every captured property, search and
sold-prices page is pushed through its parser, and the property pages are run
through the full client into a scratch database. That is the quickest way to
find out that Rightmove changed their markup before a long crawl fails:

```bash
rightmove scrape "Bristol" --pages 2 --capture tests/corpus
python -m pytest tests/test_corpus.py -v
```

---

## Getting blocked, rate limits and the rules

* **Requests are serialised** with a jittered 1.5–3.5s gap by default.
  `--concurrency N` fetches details in parallel, but HTTP requests and OCR stay
  serialised: only parsing overlaps, so raising it does not hammer Rightmove.
* **Retry-After is honoured** (capped at five minutes) when Rightmove asks for a
  pause on a block or server error; otherwise retries use exponential backoff
  with jitter.
* **Datacenter IPs are refused.** Rightmove's CDN answers cloud/datacenter
  addresses with HTTP 403 before any content is served. The default
  `RIGHTMOVE_FETCH_MODE=auto` retries through a reader, then through
  `RIGHTMOVE_PROXY` if one is configured; see **Fetch modes** above. Run it from
  a UK residential connection for the fewest moving parts. Only when every route
  fails is a 403 reported as `BlockedError`, with the routes tried and what to
  set next.
* **Search is capped at 42 pages (~1,050 listings)** per query no matter what
  `resultCount` says. Crawl by postcode/outcode, or use `--split-prices`, for full
  coverage.
* **HTTP 404/410** means the listing was removed; it is reported, marked inactive,
  and the crawl continues.
* **Rightmove has no public API.** Its internal `/api/_search` endpoint carries a
  `termsOfUse` string saying it is for Rightmove Group Limited only, so this
  package does not use it and reads the same HTML pages a browser does.
* **Respect their terms.** Rightmove's terms prohibit systematic scraping for
  commercial use. This tool is intended for personal research and analysis on
  your own connection, at a polite rate. If you need production-scale data,
  use Rightmove's official data services or a licensed provider.
* No CAPTCHA solving, no proxy rotation to evade blocks, no login bypass. If you
  get blocked, slow down.

### Configuration via environment

`RIGHTMOVE_DATA_DIR`, `RIGHTMOVE_DB`, `RIGHTMOVE_PROXY`, `RIGHTMOVE_DELAY_MIN`,
`RIGHTMOVE_DELAY_MAX`, `RIGHTMOVE_TIMEOUT`, `RIGHTMOVE_RETRIES`,
`RIGHTMOVE_FETCH_MODE` (`auto|direct|reader`), `RIGHTMOVE_READER_URL`,
`RIGHTMOVE_READER_API_KEY`, `RIGHTMOVE_READER_TIMEOUT`,
`RIGHTMOVE_USER_AGENT`, `RIGHTMOVE_ENGINE` (`auto|curl_cffi|httpx`),
`RIGHTMOVE_IMPERSONATE`, `RIGHTMOVE_CACHE`, `RIGHTMOVE_CACHE_TTL`,
`RIGHTMOVE_CAPTURE`, `RIGHTMOVE_REPLAY`,
`RIGHTMOVE_OCR_BACKEND` (`auto|rapidocr|tesseract|none`).

---

## Tests

```bash
python -m pytest -q
```

The suite is fully offline: real HTML fixtures drive the parsers, the HTTP layer
is stubbed for the end-to-end pipeline test, and the OCR tests render a floor plan
image and read it back (skipped automatically when no OCR engine is installed).

`tests/test_capture.py` also covers the whole capture→replay loop — pages and
media, including a replayed floor plan read by OCR — so the recording path is
tested without a network. `tests/test_dataload.py` checks the platform schema,
the idempotent re-run, price-change detection and the demo builder.
`tests/test_analysis.py` covers yield, price history, area summaries, every
stamp duty band and the Markdown report. `tests/test_api.py` covers every
endpoint, the filters, pagination, the deal maths, CORS, `openapi.json` and the
startup build/reuse. All of these use no network.

The dashboard suite is in `web/`: `npm test` runs the Vitest component and logic
tests, and `npm run test:e2e` runs the Playwright smoke test over the static
build. The GitHub workflow runs the frontend build, the Vitest suite and the
Playwright smoke test as a separate job.
`tests/test_corpus.py` additionally replays a real capture if one is present,
and skips otherwise. The GitHub workflow runs the suite on every push to `main`, on pull
requests and weekly, so once a corpus is committed to `tests/corpus/` a
Rightmove markup change shows up as a failing replay instead of an empty crawl.

---

## Layout

```
rightmove/
  config.py      settings and env vars
  http.py        TLS impersonation, throttling, retries, cache, downloads
  extract.py     finds __PAGE_MODEL / __NEXT_DATA__ / ld+json in HTML
  normalize.py   payload -> flat record (prices, sizes, history, status)
  locations.py   typeahead resolution with a disk cache
  search.py      search pagination (42-page cap handled)
  property.py    one listing, with a DOM fallback if the JSON moves
  floorplan.py   size parsing, OCR, confidence scoring
  sold.py        house-prices pages
  store.py       SQLite schema, upserts, change tracking, exports
  capture.py     raw page and media capture, offline replay
  client.py      orchestration: search -> detail -> media -> OCR -> store
  criteria.py    saved searches: YAML loading, URL parsing, matching rules
  hunt.py        scheduled diff: run criteria, report new/changed, Markdown/JSON
  dataload.py    load saved hunt reports; build the demo database
  demo.py        fictional sample listings for the demo database
  analysis.py    yield, price history, areas, stamp duty, deals, Markdown report
  analyse.py     `python -m rightmove.analyse` command entry
  api.py         FastAPI app: listings, areas, deal, report, health
  cli.py         command line interface

web/                    React dashboard (Vite, TypeScript)
  src/api/              typed API client, models and TanStack Query hooks
  src/pages/            overview, search, detail, deal, report
  src/lib/deal.ts       browser calculator for the static demo
  public/demo-api/      exported JSON and Markdown for the static build
  e2e/                  Playwright smoke test
  scripts/export-demo.mjs
docs/demo-analysis.md   generated report from the fictional demo database
search_criteria.yaml   saved flat-hunting searches (committed, no secrets)
.github/workflows/ci.yml     tests, static build and Playwright smoke test
.github/workflows/pages.yml  build web/dist and deploy to GitHub Pages
```

## Troubleshooting

| Symptom | Cause and fix |
| --- | --- |
| `BlockedError` / HTTP 403 | Datacenter IP or too fast. Use a UK connection or proxy, raise `--delay-min`. |
| `ParseError: no property data found` | Rightmove changed the page, or the listing was removed. Run with `-vv` and check the cached HTML. |
| `size_sqft` is `None` | No `sizings`, no measurement in the description, and OCR unavailable or unable to read the plan. Check `floorplan_measurements[].ocr_text`. |
| `OcrUnavailable` | Install `rapidocr-onnxruntime` + `opencv-python-headless`, or the `tesseract` binary. |
| Only ~1,050 results for a big city | Rightmove's cap. Crawl by outcode (`BS1`, `BS2`, ...). |
| Empty cards | Search markup moved, or the response was a soft block (empty HTML). Check `data/cache/`. |
| `replay miss (not captured)` | The corpus has no page (or image) for that URL, and the run exits 3. Record it live, or widen the capture run. |
