# Property Data Platform

[![tests](https://github.com/dirtymangotini-byte/property-data-platform/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/dirtymangotini-byte/property-data-platform/actions/workflows/ci.yml)
[![pages](https://github.com/dirtymangotini-byte/property-data-platform/actions/workflows/pages.yml/badge.svg?branch=main)](https://github.com/dirtymangotini-byte/property-data-platform/actions/workflows/pages.yml)
[![licence: MIT](https://img.shields.io/badge/licence-MIT-e0a45e)](LICENSE)

A UK property data platform: a Rightmove collector, a SQLite price-history store, analysis, a FastAPI service and a React dashboard. Every listing in the demo is fictional.

**[Open the live demo](https://dirtymangotini-byte.github.io/property-data-platform/)** · [Technical reference](docs/full-reference.md) · [Demo report](docs/demo-analysis.md)

![Meridian dashboard: portfolio overview with KPIs, price-cut table and map](web/screenshots/overview-1440.png)

## What this is

- **Collector** — parses the JSON Rightmove already embeds in its pages, with full listing payloads, media, floor-plan OCR, price/status history and sold prices.
- **Store** — SQLite with one row per listing and every price or status it has been seen at.
- **Analysis** — gross yields, area summaries, price history, stamp duty, deal returns and a Markdown report.
- **API** — a typed, read-only FastAPI service over the store, with OpenAPI docs at `/docs`.
- **Dashboard** — five React screens: overview, search, listing detail, deal calculator and report.

## Architecture

The Python collector parses Rightmove's embedded JSON and writes listings, media and every observed price or status change into SQLite. The analysis layer reads that store to calculate yields, area summaries, price history, stamp duty and deal returns, then renders a Markdown report. FastAPI exposes the results as read-only, typed endpoints. The React and Vite dashboard consumes them with TanStack Query, Leaflet and Recharts. A static build exports the same API responses to JSON, so all five screens run on GitHub Pages; the deal calculator mirrors the API's SDLT and deal rules in the browser.

## One-command demo

```bash
npm --prefix web ci && npm --prefix web run demo
```

Builds the static demo and serves it at <http://127.0.0.1:4173>. The demo itself needs no API, database or network. Requires Node 20+.

The production build also checks the split: it fails if the first load exceeds 250 kB gzip or the route chunks disappear.

## Live mode

```bash
python3 -m pip install -e ".[dev]"
uvicorn rightmove.api:app --reload
```

The API seeds a fictional demo database on first start. In another terminal:

```bash
cd web && npm install && npm run dev
```

Vite proxies `/api` to `127.0.0.1:8000`. See the [technical reference](docs/full-reference.md) for the database, CLI and deployment details.

## API

| Method | Path | Returns |
| --- | --- | --- |
| `GET` | `/api/health` | readiness and schema version |
| `GET` | `/api/summary` | portfolio KPIs |
| `GET` | `/api/listings` | filterable listing summaries |
| `GET` | `/api/listings/{id}` | full listing, media and history |
| `GET` | `/api/areas` | area yield and price summaries |
| `POST` | `/api/deal` | SDLT, yield and deal returns |
| `GET` | `/api/report.md` | Markdown report |

## Tests

```bash
python -m pytest -q
cd web && npm test
cd web && npm run test:e2e   # Playwright smoke test; needs Chromium
```

CI runs the Python suite, the static build, the bundle check, Vitest and the Playwright smoke test on every push to `main`.

## Data

Everything here is fictional demo data: listings, agents, phone numbers, emails, addresses and reports. No real listings, no private search criteria and no database are committed. `search_criteria.yaml` is a generic example. Do not use the demo for real property decisions.

## Licence

MIT. See [LICENSE](LICENSE).
