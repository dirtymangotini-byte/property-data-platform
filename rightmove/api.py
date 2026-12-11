"""FastAPI app for the property data platform.

Start it with::

    uvicorn rightmove.api:app --reload

On startup it builds the fictional demo database at ``data/demo.sqlite3`` if
that file is missing.  The endpoints are read-only; the only POST is a pure deal
calculation and writes nothing.  The public API is for the demo data only.
"""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .analysis import (
    RENT_ESTIMATES,
    area_listings,
    area_summary,
    build_report,
    deal_calculator,
    listing_history,
    resolve_area,
    yield_for_listing,
)
from .demo import build_demo_database
from .store import Store

API_DB_ENV = "RIGHTMOVE_API_DB"
DEFAULT_DB = Path("data/demo.sqlite3")
DASHBOARD_ORIGIN_ENV = "RIGHTMOVE_DASHBOARD_ORIGIN"

#: Local development origins: Vite dev, Vite preview, and a common dev port.
LOCAL_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:4173",
    "http://127.0.0.1:4173",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
]


def cors_origins() -> list[str]:
    """Local origins plus the dashboard origin from the environment."""
    origins = list(LOCAL_ORIGINS)
    configured = os.getenv(DASHBOARD_ORIGIN_ENV, "")
    for item in configured.split(","):
        origin = item.strip()
        if origin and origin not in origins:
            origins.append(origin)
    return origins


# ---------------------------------------------------------------------------
# response and request models
# ---------------------------------------------------------------------------
class Health(BaseModel):
    status: str
    database: str
    listings: int


class ListingSummary(BaseModel):
    listing_id: str
    url: str | None = None
    channel: str | None = None
    status: str | None = None
    price: str | None = None
    price_amount: int | None = None
    display_address: str | None = None
    postcode: str | None = None
    outcode: str | None = None
    area: str | None = None
    property_type: str | None = None
    bedrooms: int | None = None
    bathrooms: int | None = None
    receptions: int | None = None
    agent_name: str | None = None
    agent_company: str | None = None
    first_seen: str | None = None
    last_seen: str | None = None
    days_on_market: int | None = None
    size_sqft: float | None = None
    size_sqm: float | None = None
    price_per_sqft: float | None = None
    price_change_count: int | None = None
    latitude: float | None = None
    longitude: float | None = None
    is_active: bool = True


class ListingList(BaseModel):
    items: list[ListingSummary]
    total: int
    limit: int
    offset: int


class PricePoint(BaseModel):
    date: str
    observed_at: str | None = None
    price: str | None = None
    price_amount: int | None = None
    event: str | None = None


class PriceChange(BaseModel):
    date: str
    observed_at: str | None = None
    old_price: str | None = None
    new_price: str | None = None
    old_amount: int
    new_amount: int
    change_amount: int
    percent: float | None = None
    direction: str


class PriceHistory(BaseModel):
    prices: list[PricePoint] = Field(default_factory=list)
    price_changes: list[PriceChange] = Field(default_factory=list)


class StampDutyBand(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    from_amount: int = Field(alias="from")
    to: int | None = None
    rate: float
    taxable: float
    tax: float


class StampDuty(BaseModel):
    price: float
    additional_property: bool
    additional_property_applied: bool
    first_time_buyer: bool
    first_time_buyer_relief_applied: bool
    non_uk_resident: bool
    non_uk_resident_applied: bool
    surcharge_rate: float
    band_tax: float
    surcharge: float
    total: float
    effective_rate_pct: float
    bands: list[StampDutyBand]
    relief_note: str | None = None
    source: str


class RentAssumption(BaseModel):
    area: str | None = None
    bedrooms: int | None = None
    monthly_rent: float | None = None
    source: str | None = None
    note: str | None = None


class CostBreakdown(BaseModel):
    operating: float
    service_charge: float
    ground_rent: float
    total: float


class YieldResult(BaseModel):
    available: bool
    reason: str | None = None
    listing_id: str | None = None
    address: str | None = None
    area: str | None = None
    bedrooms: int | None = None
    channel: str | None = None
    price: float | None = None
    monthly_rent: float | None = None
    annual_rent: float | None = None
    gross_yield_pct: float | None = None
    annual_costs: float | None = None
    net_annual_income: float | None = None
    net_yield_pct: float | None = None
    rent: RentAssumption | None = None
    costs: CostBreakdown | None = None
    assumptions: dict[str, str] | None = None


class DealRequest(BaseModel):
    purchase_price: float = Field(gt=0)
    monthly_rent: float = Field(ge=0)
    refurb_cost: float = Field(default=0, ge=0)
    additional_property: bool = True
    first_time_buyer: bool = False
    non_uk_resident: bool = False
    annual_costs: float | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _check_sdlt_combination(self) -> "DealRequest":
        if self.first_time_buyer and self.additional_property:
            raise ValueError(
                "first_time_buyer cannot be combined with additional_property"
            )
        return self


class DealResult(BaseModel):
    purchase_price: float
    stamp_duty: StampDuty
    refurb_cost: float
    cash_left_in: float
    annual_rent: float
    annual_costs: float
    annual_profit: float
    monthly_profit: float
    gross_yield_pct: float
    net_yield_pct: float
    return_on_cash_pct: float | None = None
    assumptions: dict[str, str]


class AreaSummary(BaseModel):
    area: str
    listings: int
    for_sale: int
    for_rent: int
    median_price: int | None = None
    median_price_per_bed: float | None = None
    price_cuts: int
    rent_cuts: int
    listings_with_price_cuts: int
    average_days_on_market: float | None = None


class ListingDetail(ListingSummary):
    model_config = ConfigDict(populate_by_name=True)

    price_qualifier: str | None = None
    price_period: str | None = None
    title: str | None = None
    property_phrase: str | None = None
    description: str | None = None
    key_features: list[str] = Field(default_factory=list)
    size_source: str | None = None
    size_method: str | None = None
    size_confidence: float | None = None
    floorplan_rooms: list[dict[str, Any]] = Field(default_factory=list)
    tenure: str | None = None
    lease_years_remaining: int | None = None
    ground_rent: str | None = None
    service_charge: str | None = None
    council_tax_band: str | None = None
    epc_current: str | None = None
    epc_potential: str | None = None
    agent_address: str | None = None
    agent_phone: str | None = None
    agent_branch_id: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    uk_country: str | None = None
    country_code: str | None = None
    first_visible_date: str | None = None
    let_available_date: str | None = None
    furnish_type: str | None = None
    deposit: str | None = None
    image_count: int | None = None
    nearest_stations: list[Any] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    first_price: str | None = None
    first_price_amount: int | None = None
    price_change_count: int | None = None
    last_changed: str | None = None
    delisted_at: str | None = None
    price_history: PriceHistory
    yield_result: YieldResult = Field(alias="yield")
    deal: DealResult | None = None


# ---------------------------------------------------------------------------
# app lifecycle
# ---------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    db_path = Path(os.getenv(API_DB_ENV, str(DEFAULT_DB)))
    if not db_path.exists():
        try:
            build_demo_database(db_path)
        except FileExistsError:
            # Another worker created it first; use it.
            pass
    store = Store(db_path)
    app.state.store = store
    app.state.db_path = db_path
    try:
        yield
    finally:
        store.close()


app = FastAPI(
    title="Property Data Platform API",
    version="0.1.0",
    description=(
        "Read-only API over the fictional demo property database. "
        "No auth, no private data."
    ),
    lifespan=lifespan,
    openapi_url="/openapi.json",
    docs_url="/docs",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins(),
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


def get_store(request: Request) -> Store:
    store = getattr(request.app.state, "store", None)
    if store is None:
        raise HTTPException(status_code=503, detail="database not ready")
    return store


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _json_list(value: Any) -> list:
    if isinstance(value, list):
        return value
    if not value:
        return []
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        return []
    return parsed if isinstance(parsed, list) else []


def _summary(row: dict) -> dict:
    return {
        "listing_id": str(row.get("listing_id")),
        "url": row.get("url"),
        "channel": row.get("channel"),
        "status": row.get("status"),
        "price": row.get("price"),
        "price_amount": row.get("price_amount"),
        "display_address": row.get("display_address"),
        "postcode": row.get("postcode"),
        "outcode": row.get("outcode"),
        "area": resolve_area(row),
        "property_type": row.get("property_type"),
        "bedrooms": row.get("bedrooms"),
        "bathrooms": row.get("bathrooms"),
        "receptions": row.get("receptions"),
        "agent_name": row.get("agent_name"),
        "agent_company": row.get("agent_company"),
        "first_seen": row.get("first_seen"),
        "last_seen": row.get("last_seen"),
        "days_on_market": row.get("days_on_market"),
        "size_sqft": row.get("size_sqft"),
        "size_sqm": row.get("size_sqm"),
        "price_per_sqft": row.get("price_per_sqft"),
        "price_change_count": row.get("price_changes"),
        "latitude": row.get("latitude"),
        "longitude": row.get("longitude"),
        "is_active": bool(row.get("is_active", 1)),
    }


def _detail(row: dict) -> dict:
    data = _summary(row)
    data.update(
        {
            "price_qualifier": row.get("price_qualifier"),
            "price_period": row.get("price_period"),
            "title": row.get("title"),
            "property_phrase": row.get("property_phrase"),
            "description": row.get("description"),
            "key_features": _json_list(row.get("key_features")),
            "size_source": row.get("size_source"),
            "size_method": row.get("size_method"),
            "size_confidence": row.get("size_confidence"),
            "floorplan_rooms": _json_list(row.get("floorplan_rooms")),
            "tenure": row.get("tenure"),
            "lease_years_remaining": row.get("lease_years_remaining"),
            "ground_rent": row.get("ground_rent"),
            "service_charge": row.get("service_charge"),
            "council_tax_band": row.get("council_tax_band"),
            "epc_current": row.get("epc_current"),
            "epc_potential": row.get("epc_potential"),
            "agent_address": row.get("agent_address"),
            "agent_phone": row.get("agent_phone"),
            "agent_branch_id": row.get("agent_branch_id"),
            "latitude": row.get("latitude"),
            "longitude": row.get("longitude"),
            "uk_country": row.get("uk_country"),
            "country_code": row.get("country_code"),
            "first_visible_date": row.get("first_visible_date"),
            "let_available_date": row.get("let_available_date"),
            "furnish_type": row.get("furnish_type"),
            "deposit": row.get("deposit"),
            "image_count": row.get("image_count"),
            "nearest_stations": _json_list(row.get("nearest_stations")),
            "tags": _json_list(row.get("tags")),
            "first_price": row.get("first_price"),
            "first_price_amount": row.get("first_price_amount"),
            "price_change_count": row.get("price_changes"),
            "last_changed": row.get("last_changed"),
            "delisted_at": row.get("delisted_at"),
        }
    )
    return data


# ---------------------------------------------------------------------------
# endpoints
# ---------------------------------------------------------------------------
@app.get("/health", response_model=Health, tags=["system"])
def health(store: Store = Depends(get_store)) -> dict:
    """Liveness and database readiness."""
    try:
        count = store.conn.execute("SELECT COUNT(*) FROM listings").fetchone()[0]
    except sqlite3.Error as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc
    return {"status": "ok", "database": "ok", "listings": int(count)}


@app.get("/api/listings", response_model=ListingList, tags=["listings"])
def list_listings(
    area: str | None = Query(None, description="Area name, outcode or postcode"),
    min_price: int | None = Query(None, ge=0),
    max_price: int | None = Query(None, ge=0),
    beds: int | None = Query(None, ge=0, le=20),
    property_type: str | None = Query(None, description="Exact type, case-insensitive"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    store: Store = Depends(get_store),
) -> dict:
    """Filtered, paginated listings with the total count before pagination."""
    if min_price is not None and max_price is not None and min_price > max_price:
        raise HTTPException(
            status_code=422, detail="min_price must not exceed max_price"
        )

    rows = (
        area_listings(store, area, active_only=True)
        if area
        else store.listings(active_only=True)
    )
    wanted_type = property_type.strip().lower() if property_type else None
    selected: list[dict] = []
    for row in rows:
        amount = row.get("price_amount")
        if min_price is not None and (amount is None or amount < min_price):
            continue
        if max_price is not None and (amount is None or amount > max_price):
            continue
        if beds is not None and row.get("bedrooms") != beds:
            continue
        if wanted_type and (row.get("property_type") or "").strip().lower() != wanted_type:
            continue
        selected.append(row)

    selected.sort(
        key=lambda row: (
            row.get("price_amount") is None,
            row.get("price_amount") or 0,
            str(row.get("listing_id")),
        )
    )
    total = len(selected)
    page = selected[offset : offset + limit]
    return {
        "items": [_summary(row) for row in page],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@app.get(
    "/api/listings/{listing_id}",
    response_model=ListingDetail,
    tags=["listings"],
)
def get_listing(listing_id: str, store: Store = Depends(get_store)) -> dict:
    """One listing with its full stored record, price history, yield and deal."""
    row = store.get_listing(listing_id)
    if row is None:
        raise HTTPException(status_code=404, detail="listing not found")

    history = listing_history(store, listing_id) or {
        "prices": [],
        "price_changes": [],
    }
    data = _detail(row)
    data["price_history"] = {
        "prices": history["prices"],
        "price_changes": history["price_changes"],
    }
    rental_yield = yield_for_listing(row)
    data["yield"] = rental_yield
    data["deal"] = None
    if rental_yield.get("available"):
        data["deal"] = deal_calculator(
            row["price_amount"],
            monthly_rent=rental_yield["monthly_rent"],
            refurb_cost=0,
            additional_property=True,
            annual_costs=rental_yield["costs"]["total"],
        )
    return data


@app.get("/api/areas", response_model=list[AreaSummary], tags=["analysis"])
def get_areas(store: Store = Depends(get_store)) -> list[dict]:
    """One summary row per demo area that has listings."""
    rows = []
    for name in RENT_ESTIMATES:
        summary = area_summary(store, name)
        if summary["listings"]:
            rows.append(summary)
    return rows


@app.post("/api/deal", response_model=DealResult, tags=["analysis"])
def calculate_deal(payload: DealRequest) -> dict:
    """The analysis deal calculator with the same rules and assumptions."""
    try:
        return deal_calculator(
            payload.purchase_price,
            monthly_rent=payload.monthly_rent,
            refurb_cost=payload.refurb_cost,
            additional_property=payload.additional_property,
            first_time_buyer=payload.first_time_buyer,
            non_uk_resident=payload.non_uk_resident,
            annual_costs=payload.annual_costs,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get(
    "/api/report.md",
    response_class=PlainTextResponse,
    tags=["report"],
    responses={200: {"content": {"text/markdown": {}}}},
)
def get_report(store: Store = Depends(get_store)) -> PlainTextResponse:
    """The Markdown report the analysis layer already builds."""
    return PlainTextResponse(build_report(store), media_type="text/markdown")
