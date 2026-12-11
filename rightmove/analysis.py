"""Analysis for the property platform: yield, price history, areas and deals.

Everything here reads the same SQLite database as the loader.  Nothing scrapes,
and nothing changes how a hunt or the loader works.

The rent table and the operating-cost rate are planning assumptions, not market
data.  Every result carries the assumptions that produced it, and the Markdown
report prints them in full.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import re
import statistics
import sys
from pathlib import Path
from typing import Any

from .normalize import parse_price
from .store import Store

# ---------------------------------------------------------------------------
# visible assumptions
# ---------------------------------------------------------------------------
#: Planning rent, £ per month, by named area and number of bedrooms.
#: These are rounded South London assumptions for the demo, not a market index.
RENT_ESTIMATES: dict[str, dict[int, int]] = {
    "Morden": {1: 1_250, 2: 1_550, 3: 1_950, 4: 2_400},
    "Mitcham": {1: 1_200, 2: 1_450, 3: 1_850, 4: 2_250},
    "Raynes Park": {1: 1_350, 2: 1_700, 3: 2_150, 4: 2_700},
    "Colliers Wood": {1: 1_300, 2: 1_600, 3: 2_000, 4: 2_500},
    "Wimbledon": {1: 1_450, 2: 1_850, 3: 2_350, 4: 3_000},
}

RENT_TABLE_NOTE = (
    "Planning assumptions for South London, December 2026. "
    "Rounded, not market data. Replace them with your own figures."
)

#: Only used when an address does not name its area.  SW19 is deliberately
#: absent because it covers both Colliers Wood and Wimbledon.
AREA_OUTCODES = {"SM4": "Morden", "CR4": "Mitcham", "SW20": "Raynes Park"}

#: Share of gross rent set aside for management, voids, maintenance and insurance.
DEFAULT_OPERATING_COST_RATE = 0.20
OPERATING_COST_NOTE = (
    "20% of rent: management 10%, voids 4%, maintenance and insurance 6%"
)

#: England SDLT rates effective 1 April 2025.  The Autumn Budget on 28 October
#: 2026 did not change them.  Checked against GOV.UK on 11 December 2026.
STAMP_DUTY_RATES: dict[str, Any] = {
    "standard": (
        {"up_to": 125_000, "rate": 0.00},
        {"up_to": 250_000, "rate": 0.02},
        {"up_to": 925_000, "rate": 0.05},
        {"up_to": 1_500_000, "rate": 0.10},
        {"up_to": None, "rate": 0.12},
    ),
    "first_time_buyer": (
        {"up_to": 300_000, "rate": 0.00},
        {"up_to": 500_000, "rate": 0.05},
    ),
    "first_time_buyer_limit": 500_000,
    "additional_property_surcharge": 0.05,
    "non_uk_resident_surcharge": 0.02,
    "higher_rate_threshold": 40_000,
}

STAMP_DUTY_CHECKED = "11 December 2026"
STAMP_DUTY_SOURCE = (
    "GOV.UK residential SDLT rates and Budget 2026 Annex A; rates from "
    "1 April 2025"
)

_OUTCODE_RE = re.compile(r"^[A-Z]{1,2}\d[A-Z\d]?$", re.I)


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------
def _moment(value: Any) -> _dt.datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        stamp = _dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=_dt.timezone.utc)


def _money(value: Any) -> str:
    if value is None:
        return "—"
    return f"£{int(round(float(value))):,}"


def _pct(value: Any) -> str:
    if value is None:
        return "—"
    return f"{float(value):.2f}%"


def _number(value: Any, name: str, *, minimum: float = 0.0) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a number") from None
    if result < minimum:
        raise ValueError(f"{name} must be at least {minimum:g}")
    return result


def _median(values: list[float]) -> float | None:
    return statistics.median(values) if values else None


# ---------------------------------------------------------------------------
# areas and rent
# ---------------------------------------------------------------------------
def _canonical_area(value: Any) -> str | None:
    text = " ".join(str(value or "").split())
    for name in RENT_ESTIMATES:
        if name.lower() == text.lower():
            return name
    return None


def resolve_area(listing: dict) -> str | None:
    """Find a named area in the address, then by a unique outcode."""
    address = str(listing.get("display_address") or "")
    for name in RENT_ESTIMATES:
        if name.lower() in address.lower():
            return name
    outcode = str(listing.get("outcode") or "").strip().upper()
    return AREA_OUTCODES.get(outcode)


def estimated_monthly_rent(area: str, bedrooms: int | None) -> dict | None:
    """Estimated rent from the shipped table, or ``None`` if it has no row."""
    name = _canonical_area(area)
    if name is None or bedrooms is None:
        return None
    try:
        beds = int(bedrooms)
    except (TypeError, ValueError):
        return None
    amount = RENT_ESTIMATES.get(name, {}).get(beds)
    if amount is None:
        return None
    return {
        "area": name,
        "bedrooms": beds,
        "monthly_rent": amount,
        "source": "repo rent table",
        "note": RENT_TABLE_NOTE,
    }


def rent_estimate_for_listing(listing: dict) -> dict | None:
    """Rent estimate for a sale listing, or ``None`` when the table has no row."""
    if listing.get("channel") == "rent":
        return None
    area = resolve_area(listing)
    if area is None:
        return None
    return estimated_monthly_rent(area, listing.get("bedrooms"))


def _annual_cost(value: Any) -> float:
    """Read a stored display string such as ``£1,450 per year``."""
    if value in (None, ""):
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    parsed = parse_price(value)
    amount = parsed.get("amount")
    if amount is None:
        return 0.0
    text = str(value).lower()
    if any(token in text for token in ("pcm", "per month", "per calendar month", "monthly")):
        return float(amount) * 12
    if any(token in text for token in ("pw", "per week", "weekly")):
        return float(amount) * 52
    if any(token in text for token in ("per day", "daily")):
        return float(amount) * 365
    return float(amount)


# ---------------------------------------------------------------------------
# yield
# ---------------------------------------------------------------------------
def yield_analysis(
    price: Any,
    monthly_rent: Any,
    *,
    annual_costs: Any | None = None,
    operating_cost_rate: float = DEFAULT_OPERATING_COST_RATE,
) -> dict:
    """Gross and net yield on the purchase price.

    ``annual_costs`` is the total yearly cost, not just the operating share.
    When it is omitted, ``operating_cost_rate`` of gross rent is used.
    """
    price_value = _number(price, "price", minimum=0.01)
    rent_value = _number(monthly_rent, "monthly_rent")
    annual_rent = rent_value * 12

    if annual_costs is None:
        costs = annual_rent * operating_cost_rate
        cost_source = f"{operating_cost_rate:.0%} of rent"
    else:
        costs = _number(annual_costs, "annual_costs")
        cost_source = "provided total"

    net_income = annual_rent - costs
    return {
        "price": round(price_value, 2),
        "monthly_rent": round(rent_value, 2),
        "annual_rent": round(annual_rent, 2),
        "gross_yield_pct": round(annual_rent / price_value * 100, 2),
        "annual_costs": round(costs, 2),
        "net_annual_income": round(net_income, 2),
        "net_yield_pct": round(net_income / price_value * 100, 2),
        "assumptions": {
            "gross_yield": "annual rent / purchase price",
            "net_yield": "(annual rent - annual costs) / purchase price",
            "operating_costs": cost_source,
            "finance": "before mortgage payments and tax",
        },
    }


def yield_for_listing(
    listing: dict,
    *,
    monthly_rent: Any | None = None,
) -> dict:
    """Yield for one stored listing.

    Rent comes from the shipped table unless ``monthly_rent`` is passed.  Net
    yield subtracts the operating share, the stored service charge and the
    stored ground rent.
    """
    base = {
        "listing_id": str(listing.get("listing_id") or ""),
        "address": listing.get("display_address"),
        "bedrooms": listing.get("bedrooms"),
        "channel": listing.get("channel"),
    }
    if listing.get("channel") == "rent":
        return {
            **base,
            "available": False,
            "reason": "listing is to rent, so it has no purchase price",
        }

    price = listing.get("price_amount")
    if price is None:
        return {**base, "available": False, "reason": "listing has no price"}
    try:
        price_value = _number(price, "price", minimum=0.01)
    except ValueError as exc:
        return {**base, "available": False, "reason": str(exc)}

    rent_info: dict | None
    if monthly_rent is None:
        rent_info = rent_estimate_for_listing(listing)
        if rent_info is None:
            area = resolve_area(listing)
            return {
                **base,
                "available": False,
                "area": area,
                "reason": (
                    "no rent estimate for this area and bedroom count; "
                    "pass monthly_rent to override"
                ),
            }
        rent_value = float(rent_info["monthly_rent"])
        rent_source = "rent table"
    else:
        rent_value = _number(monthly_rent, "monthly_rent")
        rent_info = {
            "area": resolve_area(listing),
            "bedrooms": listing.get("bedrooms"),
            "monthly_rent": rent_value,
            "note": "manual override",
        }
        rent_source = "override"

    annual_rent = rent_value * 12
    operating = annual_rent * DEFAULT_OPERATING_COST_RATE
    service_charge = _annual_cost(listing.get("service_charge"))
    ground_rent = _annual_cost(listing.get("ground_rent"))
    annual_costs = operating + service_charge + ground_rent

    result = yield_analysis(
        price_value, rent_value, annual_costs=annual_costs
    )
    result["assumptions"]["operating_costs"] = (
        f"{DEFAULT_OPERATING_COST_RATE:.0%} of rent + service charge + ground rent"
    )
    result.update(
        {
            "available": True,
            **base,
            "area": rent_info.get("area") or resolve_area(listing),
            "rent": {
                **rent_info,
                "monthly_rent": round(rent_value, 2),
                "source": rent_source,
            },
            "costs": {
                "operating": round(operating, 2),
                "service_charge": round(service_charge, 2),
                "ground_rent": round(ground_rent, 2),
                "total": round(annual_costs, 2),
            },
        }
    )
    return result


# ---------------------------------------------------------------------------
# price history
# ---------------------------------------------------------------------------
def listing_price_changes(store: Store, listing_id: str | int) -> list[dict]:
    """Every recorded price change for one listing, oldest first."""
    rows = store.price_history(str(listing_id))
    changes: list[dict] = []
    previous_amount: int | None = None
    for row in rows:
        amount = row.get("price_amount")
        if row.get("event") == "price_change" and amount is not None:
            old_amount = row.get("old_price_amount")
            if old_amount is None:
                old_amount = previous_amount
            if old_amount is not None and int(amount) != int(old_amount):
                delta = int(amount) - int(old_amount)
                changes.append(
                    {
                        "date": str(row.get("observed_at") or "")[:10],
                        "observed_at": row.get("observed_at"),
                        "old_price": row.get("old_price")
                        or _money(old_amount),
                        "new_price": row.get("price") or _money(amount),
                        "old_amount": int(old_amount),
                        "new_amount": int(amount),
                        "change_amount": delta,
                        "percent": round(delta / int(old_amount) * 100, 2)
                        if old_amount
                        else None,
                        "direction": "cut" if delta < 0 else "increase",
                    }
                )
        if amount is not None:
            previous_amount = int(amount)
    return changes


def listing_history(store: Store, listing_id: str | int) -> dict | None:
    """A listing with its current price and recorded price changes."""
    listing = store.get_listing(str(listing_id))
    if listing is None:
        return None
    rows = store.price_history(str(listing_id))
    prices = [
        {
            "date": str(row.get("observed_at") or "")[:10],
            "observed_at": row.get("observed_at"),
            "price": row.get("price"),
            "price_amount": row.get("price_amount"),
            "event": row.get("event"),
        }
        for row in rows
        if row.get("price_amount") is not None
    ]
    return {
        "listing_id": str(listing_id),
        "address": listing.get("display_address"),
        "channel": listing.get("channel"),
        "status": listing.get("status"),
        "current_price": listing.get("price"),
        "current_price_amount": listing.get("price_amount"),
        "first_price": prices[0]["price"] if prices else None,
        "first_price_amount": prices[0]["price_amount"] if prices else None,
        "prices": prices,
        "price_changes": listing_price_changes(store, listing_id),
    }


# ---------------------------------------------------------------------------
# area selection and summary
# ---------------------------------------------------------------------------
def _like(term: str) -> str:
    return (
        term.replace("\\", "\\\\")
        .replace("%", "\\%")
        .replace("_", "\\_")
    )


def area_listings(
    store: Store,
    area: str,
    *,
    active_only: bool = True,
    channel: str | None = None,
) -> list[dict]:
    """Active listings whose address, postcode or outcode matches ``area``."""
    term = " ".join(str(area or "").split())
    if not term:
        raise ValueError("area is required")

    if _OUTCODE_RE.fullmatch(term):
        code = term.upper()
        clauses = ["upper(outcode) = ?", "upper(postcode) LIKE ?"]
        params: list[Any] = [code, f"{code}%"]
    else:
        pattern = f"%{_like(term).lower()}%"
        clauses = [
            "lower(display_address) LIKE ? ESCAPE '\\'",
            "lower(postcode) LIKE ? ESCAPE '\\'",
        ]
        params = [pattern, pattern]

    sql = "SELECT * FROM listings WHERE (" + " OR ".join(clauses) + ")"
    if active_only:
        sql += " AND is_active = 1"
    if channel:
        sql += " AND channel = ?"
        params.append(channel)
    sql += " ORDER BY price_amount"
    return [dict(row) for row in store.conn.execute(sql, params).fetchall()]


def _days_on_market(listing: dict) -> int | None:
    first, last = _moment(listing.get("first_seen")), _moment(listing.get("last_seen"))
    if first is None or last is None or last < first:
        return None
    return (last - first).days


def area_summary(store: Store, area: str) -> dict:
    """Counts and medians for an area.  Price figures use sale listings only."""
    rows = area_listings(store, area, active_only=True)
    sales = [row for row in rows if (row.get("channel") or "buy") == "buy"]
    rentals = [row for row in rows if row.get("channel") == "rent"]
    prices = [
        int(row["price_amount"])
        for row in sales
        if row.get("price_amount") is not None
    ]
    per_bed = [
        int(row["price_amount"]) / int(row["bedrooms"])
        for row in sales
        if row.get("price_amount") is not None
        and row.get("bedrooms")
        and int(row["bedrooms"]) > 0
    ]
    cuts = 0
    listings_with_cuts = 0
    rent_cuts = 0
    for listing in sales:
        changes = listing_price_changes(store, listing["listing_id"])
        listing_cuts = sum(1 for change in changes if change["change_amount"] < 0)
        cuts += listing_cuts
        if listing_cuts:
            listings_with_cuts += 1
    for listing in rentals:
        rent_cuts += sum(
            1
            for change in listing_price_changes(store, listing["listing_id"])
            if change["change_amount"] < 0
        )

    days = [
        value
        for value in (_days_on_market(listing) for listing in rows)
        if value is not None
    ]
    return {
        "area": _canonical_area(area) or str(area).strip(),
        "listings": len(rows),
        "for_sale": len(sales),
        "for_rent": len(rentals),
        "median_price": int(round(_median(prices))) if prices else None,
        "median_price_per_bed": round(_median(per_bed), 2) if per_bed else None,
        "price_cuts": cuts,
        "rent_cuts": rent_cuts,
        "listings_with_price_cuts": listings_with_cuts,
        "average_days_on_market": round(statistics.mean(days), 1) if days else None,
    }


def _month_start(moment: _dt.datetime) -> _dt.datetime:
    return moment.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def _next_month(moment: _dt.datetime) -> _dt.datetime:
    if moment.month == 12:
        return moment.replace(year=moment.year + 1, month=1, day=1)
    return moment.replace(month=moment.month + 1, day=1)


def area_median_price_history(store: Store, area: str) -> list[dict]:
    """Median asking price by month for sale listings in an area.

    For each month, the value is the median of each listing's latest price
    known by the end of that month.  The ``listings`` column shows the sample
    size, because early months can contain very few properties.
    """
    rows = area_listings(store, area, active_only=True, channel="buy")
    series: list[list[tuple[_dt.datetime, int]]] = []
    latest_points: list[_dt.datetime] = []
    for listing in rows:
        history = store.conn.execute(
            "SELECT observed_at, price_amount FROM price_history"
            " WHERE listing_id = ? AND price_amount IS NOT NULL"
            " ORDER BY observed_at, id",
            (listing["listing_id"],),
        ).fetchall()
        points = [
            (_moment(row["observed_at"]), int(row["price_amount"]))
            for row in history
            if _moment(row["observed_at"]) is not None
        ]
        if not points:
            continue
        series.append(points)
        latest = _moment(listing.get("last_seen")) or points[-1][0]
        latest_points.append(latest)

    if not series or not latest_points:
        return []

    first = min(points[0][0] for points in series)
    last = max(latest_points)
    current = _month_start(first)
    stop = _next_month(_month_start(last))
    output: list[dict] = []
    while current < stop:
        following = _next_month(current)
        snapshot: list[int] = []
        for points in series:
            price = None
            for moment, amount in points:
                if moment < following:
                    price = amount
                else:
                    break
            if price is not None:
                snapshot.append(price)
        if snapshot:
            output.append(
                {
                    "month": current.strftime("%Y-%m"),
                    "median_price": int(round(statistics.median(snapshot))),
                    "listings": len(snapshot),
                }
            )
        current = following
    return output


# ---------------------------------------------------------------------------
# stamp duty and deals
# ---------------------------------------------------------------------------
def _band_tax(price: float, bands: tuple[dict, ...]) -> tuple[float, list[dict]]:
    tax = 0.0
    lower = 0.0
    rows: list[dict] = []
    for band in bands:
        upper = band["up_to"]
        if price <= lower:
            break
        top = price if upper is None else min(price, upper)
        taxable = max(0.0, top - lower)
        amount = taxable * float(band["rate"])
        if taxable:
            rows.append(
                {
                    "from": int(lower),
                    "to": None if upper is None else int(upper),
                    "rate": float(band["rate"]),
                    "taxable": round(taxable, 2),
                    "tax": round(amount, 2),
                }
            )
        tax += amount
        if upper is None or price <= upper:
            break
        lower = float(upper)
    return round(tax, 2), rows


def stamp_duty(
    price: Any,
    *,
    additional_property: bool = True,
    first_time_buyer: bool = False,
    non_uk_resident: bool = False,
) -> dict:
    """England SDLT for a residential purchase, with surcharges.

    The rates are slices, like income tax.  The additional-property surcharge
    is 5 percentage points on the whole price and the non-UK resident surcharge
    is 2 points, applied on top of the chosen band table.  First-time buyer
    relief only applies at £500,000 or less.
    """
    price_value = _number(price, "price")
    if first_time_buyer and additional_property:
        raise ValueError(
            "first-time buyer relief cannot be combined with the "
            "additional-property surcharge"
        )

    threshold = float(STAMP_DUTY_RATES["higher_rate_threshold"])
    additional_applied = bool(additional_property and price_value >= threshold)
    non_uk_applied = bool(non_uk_resident and price_value >= threshold)

    relief_limit = float(STAMP_DUTY_RATES["first_time_buyer_limit"])
    relief_applied = bool(first_time_buyer and price_value <= relief_limit)
    bands = (
        STAMP_DUTY_RATES["first_time_buyer"]
        if relief_applied
        else STAMP_DUTY_RATES["standard"]
    )
    band_tax, band_rows = _band_tax(price_value, bands)

    surcharge_rate = 0.0
    if additional_applied:
        surcharge_rate += float(STAMP_DUTY_RATES["additional_property_surcharge"])
    if non_uk_applied:
        surcharge_rate += float(STAMP_DUTY_RATES["non_uk_resident_surcharge"])
    surcharge = round(price_value * surcharge_rate, 2)
    total = round(band_tax + surcharge, 2)

    if first_time_buyer and not relief_applied:
        relief_note = "relief not available above £500,000; standard rates used"
    elif relief_applied:
        relief_note = "first-time buyer relief applied"
    else:
        relief_note = None

    return {
        "price": round(price_value, 2),
        "additional_property": bool(additional_property),
        "additional_property_applied": additional_applied,
        "first_time_buyer": bool(first_time_buyer),
        "first_time_buyer_relief_applied": relief_applied,
        "non_uk_resident": bool(non_uk_resident),
        "non_uk_resident_applied": non_uk_applied,
        "surcharge_rate": surcharge_rate,
        "band_tax": band_tax,
        "surcharge": surcharge,
        "total": total,
        "effective_rate_pct": round(total / price_value * 100, 2)
        if price_value
        else 0.0,
        "bands": band_rows,
        "relief_note": relief_note,
        "source": STAMP_DUTY_SOURCE,
    }


def deal_calculator(
    purchase_price: Any,
    *,
    monthly_rent: Any,
    refurb_cost: Any = 0,
    additional_property: bool = True,
    first_time_buyer: bool = False,
    non_uk_resident: bool = False,
    annual_costs: Any | None = None,
    operating_cost_rate: float = DEFAULT_OPERATING_COST_RATE,
) -> dict:
    """A cash purchase deal: annual profit, yields and cash left in.

    Cash left in is purchase price + stamp duty + refurbishment.  No mortgage,
    refinance or sale is modelled.  ``annual_costs`` is the total yearly cost;
    if omitted, ``operating_cost_rate`` of rent is used.
    """
    price = _number(purchase_price, "purchase_price", minimum=1.0)
    rent = _number(monthly_rent, "monthly_rent")
    refurb = _number(refurb_cost, "refurb_cost")
    annual_rent = rent * 12

    duty = stamp_duty(
        price,
        additional_property=additional_property,
        first_time_buyer=first_time_buyer,
        non_uk_resident=non_uk_resident,
    )
    if annual_costs is None:
        costs = annual_rent * operating_cost_rate
        costs_source = f"{operating_cost_rate:.0%} of rent"
    else:
        costs = _number(annual_costs, "annual_costs")
        costs_source = "provided total"

    cash_left_in = price + duty["total"] + refurb
    annual_profit = annual_rent - costs

    return {
        "purchase_price": round(price, 2),
        "stamp_duty": duty,
        "refurb_cost": round(refurb, 2),
        "cash_left_in": round(cash_left_in, 2),
        "annual_rent": round(annual_rent, 2),
        "annual_costs": round(costs, 2),
        "annual_profit": round(annual_profit, 2),
        "monthly_profit": round(annual_profit / 12, 2),
        "gross_yield_pct": round(annual_rent / price * 100, 2),
        "net_yield_pct": round(annual_profit / price * 100, 2),
        "return_on_cash_pct": round(annual_profit / cash_left_in * 100, 2)
        if cash_left_in
        else None,
        "assumptions": {
            "cash_left_in": "purchase price + stamp duty + refurbishment",
            "gross_yield": "annual rent / purchase price",
            "net_yield": "(annual rent - annual costs) / purchase price",
            "return_on_cash": "annual profit / cash left in",
            "annual_costs": costs_source,
            "finance": "cash purchase; no mortgage, refinance or sale modelled",
            "tax": "before income tax",
        },
    }


# ---------------------------------------------------------------------------
# Markdown report
# ---------------------------------------------------------------------------
def _md_money(value: Any) -> str:
    return _money(value)


def _md_pct(value: Any) -> str:
    return _pct(value)


def _stamp_duty_label(band: dict) -> str:
    low, high = band["from"], band["to"]
    if high is None:
        return f"Over {_money(low)}"
    if low == 0:
        return f"Up to {_money(high)}"
    return f"{_money(low + 1)} to {_money(high)}"


def _report_deal(
    store: Store, listings: list[dict], lines: list[str]
) -> None:
    deal_listing = next(
        (row for row in listings if row["listing_id"] == "90000001"),
        next((row for row in listings if (row.get("channel") or "buy") == "buy"), None),
    )
    if deal_listing is None:
        return
    yield_result = yield_for_listing(deal_listing)
    if not yield_result.get("available"):
        return
    rent = float(yield_result["monthly_rent"])
    service = float(yield_result["costs"]["service_charge"])
    ground = float(yield_result["costs"]["ground_rent"])
    operating = rent * 12 * DEFAULT_OPERATING_COST_RATE
    annual_costs = operating + service + ground
    deal = deal_calculator(
        deal_listing["price_amount"],
        monthly_rent=rent,
        refurb_cost=15_000,
        additional_property=True,
        annual_costs=annual_costs,
    )
    lines.extend(
        [
            "## Example deal",
            "",
            f"A cash purchase of **{deal_listing['display_address']}** at "
            f"{_money(deal['purchase_price'])}, with a "
            f"{_money(deal['refurb_cost'])} example refurbishment and rent at the "
            "table estimate.",
            "",
            "| Item | Amount |",
            "| --- | ---: |",
            f"| Purchase price | {_money(deal['purchase_price'])} |",
            f"| Stamp duty (additional property) | {_money(deal['stamp_duty']['total'])} |",
            f"| Refurbishment (example) | {_money(deal['refurb_cost'])} |",
            f"| **Cash left in** | **{_money(deal['cash_left_in'])}** |",
            f"| Annual rent | {_money(deal['annual_rent'])} |",
            f"| Annual costs | {_money(deal['annual_costs'])} |",
            f"| **Annual profit** | **{_money(deal['annual_profit'])}** |",
            f"| Gross yield | {_md_pct(deal['gross_yield_pct'])} |",
            f"| Net yield | {_md_pct(deal['net_yield_pct'])} |",
            f"| Return on cash | {_md_pct(deal['return_on_cash_pct'])} |",
            "",
            "Cash purchase, before mortgage and tax. Band tax is before the "
            "additional-property surcharge:",
            "",
            "| Band | Standard rate | Band tax |",
            "| --- | ---: | ---: |",
        ]
    )
    for band in deal["stamp_duty"]["bands"]:
        lines.append(
            f"| {_stamp_duty_label(band)} | {band['rate'] * 100:.0f}% | "
            f"{_money(band['tax'])} |"
        )
    lines.extend(
        [
            f"| Additional-property surcharge | 5% of price | "
            f"{_money(deal['stamp_duty']['surcharge'])} |",
            "",
            f"Stamp duty total: **{_money(deal['stamp_duty']['total'])}** "
            f"(effective {_md_pct(deal['stamp_duty']['effective_rate_pct'])}).",
            "",
        ]
    )


def build_report(store: Store, *, title: str = "Demo property analysis") -> str:
    """Build a Markdown summary from a database.  Demo data is the shipped use."""
    listings = store.listings(active_only=True)
    if not listings:
        return f"# {title}\n\nNo active listings in this database.\n"

    sales = [row for row in listings if (row.get("channel") or "buy") == "buy"]
    rentals = [row for row in listings if row.get("channel") == "rent"]
    as_of = max(
        (
            moment
            for moment in (_moment(row.get("last_seen")) for row in listings)
            if moment is not None
        ),
        default=None,
    )
    as_of_text = as_of.strftime("%d %B %Y") if as_of else "unknown"

    areas = [
        summary
        for area in RENT_ESTIMATES
        if (summary := area_summary(store, area))["listings"]
    ]
    sale_cuts = 0
    rent_cuts = 0
    for listing in listings:
        cuts = sum(
            1
            for change in listing_price_changes(store, listing["listing_id"])
            if change["change_amount"] < 0
        )
        if listing.get("channel") == "rent":
            rent_cuts += cuts
        else:
            sale_cuts += cuts
    overall_prices = [
        int(row["price_amount"])
        for row in sales
        if row.get("price_amount") is not None
    ]
    overall_median = _median(overall_prices)

    lines = [
        f"# {title}",
        "",
        "**All data in this report is fictional demo data.** It is generated from "
        "the demo SQLite database. It is not market data and says nothing about a "
        "real property or person.",
        "",
        f"Data as of {as_of_text}. Generated by "
        "`python -m rightmove.analyse report`.",
        "",
        "## Snapshot",
        "",
        f"- **{len(listings)} active listings**: {len(sales)} for sale, "
        f"{len(rentals)} to rent.",
        f"- **{len(areas)} areas** with listings.",
        f"- **Median asking price** {_money(overall_median)} across sale listings.",
        f"- **{sale_cuts + rent_cuts} price cuts** recorded: "
        f"{sale_cuts} sale, {rent_cuts} rent.",
        "",
        "## Area summary",
        "",
        "Price figures and price cuts in this table use sale listings only. "
        "Average days on market uses every active listing with both dates.",
        "",
        "| Area | Listings | For sale | Median price | Median per bed | "
        "Price cuts | Avg days on market |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for summary in areas:
        lines.append(
            f"| {summary['area']} | {summary['listings']} | "
            f"{summary['for_sale']} | {_money(summary['median_price'])} | "
            f"{_money(summary['median_price_per_bed'])} | "
            f"{summary['price_cuts']} | "
            f"{summary['average_days_on_market'] if summary['average_days_on_market'] is not None else '—'} |"
        )
    lines.extend(
        [
            "",
            "## Median asking price over time",
            "",
            "For each month, the median is of each sale listing's latest price "
            "known by the end of that month. The count shows the sample size; "
            "early months can be thin.",
            "",
            "| Area | Month | Median asking price | Listings |",
            "| --- | --- | ---: | ---: |",
        ]
    )
    for summary in areas:
        for point in area_median_price_history(store, summary["area"]):
            lines.append(
                f"| {summary['area']} | {point['month']} | "
                f"{_money(point['median_price'])} | {point['listings']} |"
            )

    lines.extend(
        [
            "",
            "## Yield examples",
            "",
            "Rent comes from the table below. Net yield subtracts the operating "
            "share plus the stored service charge and ground rent.",
            "",
            "| Listing | Area | Beds | Price | Est. rent | Gross yield | Net yield |",
            "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for listing in sorted(sales, key=lambda row: row["listing_id"]):
        result = yield_for_listing(listing)
        if not result.get("available"):
            continue
        lines.append(
            f"| {listing['display_address']} | {result['area']} | "
            f"{result['bedrooms']} | {_money(result['price'])} | "
            f"{_money(result['monthly_rent'])} pcm | "
            f"{_md_pct(result['gross_yield_pct'])} | "
            f"{_md_pct(result['net_yield_pct'])} |"
        )

    history_listing = next(
        (row for row in sales if row["listing_id"] == "90000001"),
        sales[0] if sales else None,
    )
    if history_listing is not None:
        history = listing_history(store, history_listing["listing_id"])
        lines.extend(
            [
                "",
                f"## Price history: {history_listing['display_address']}",
                "",
            ]
        )
        changes = history["price_changes"] if history else []
        if not changes:
            lines.append("No price changes recorded.")
        else:
            lines.extend(
                [
                    "| Date | Old price | New price | Change |",
                    "| --- | ---: | ---: | ---: |",
                ]
            )
            for change in changes:
                sign = "-" if change["change_amount"] < 0 else "+"
                amount = _money(abs(change["change_amount"]))
                lines.append(
                    f"| {change['date']} | {_money(change['old_amount'])} | "
                    f"{_money(change['new_amount'])} | "
                    f"{sign}{amount} ({_md_pct(change['percent'])}) |"
                )
        lines.append("")

    _report_deal(store, sales, lines)

    lines.extend(
        [
            "## Stamp duty rates used",
            "",
            f"England, from 1 April 2025. Checked {STAMP_DUTY_CHECKED}. The rates "
            "apply to slices of the price, not the whole price.",
            "",
            "| Band | Standard | Additional property | Non-UK resident | "
            "Additional + non-UK |",
            "| --- | ---: | ---: | ---: | ---: |",
        ]
    )
    additional = STAMP_DUTY_RATES["additional_property_surcharge"]
    non_uk = STAMP_DUTY_RATES["non_uk_resident_surcharge"]
    for band in STAMP_DUTY_RATES["standard"]:
        label = _stamp_duty_label(
            {"from": _previous_upper(band), "to": band["up_to"]}
        )
        rate = band["rate"] * 100
        lines.append(
            f"| {label} | {rate:.0f}% | {rate + additional * 100:.0f}% | "
            f"{rate + non_uk * 100:.0f}% | {rate + (additional + non_uk) * 100:.0f}% |"
        )

    lines.extend(
        [
            "",
            "## Assumptions",
            "",
            "### Rent estimates",
            "",
            f"{RENT_TABLE_NOTE}",
            "",
            "| Area | 1 bed | 2 bed | 3 bed | 4 bed |",
            "| --- | ---: | ---: | ---: | ---: |",
        ]
    )
    for area, table in RENT_ESTIMATES.items():
        lines.append(
            f"| {area} | "
            + " | ".join(_money(table.get(beds)) for beds in (1, 2, 3, 4))
            + " |"
        )
    lines.extend(
        [
            "",
            "### Yields and deals",
            "",
            f"- Operating costs: {OPERATING_COST_NOTE}.",
            "- Service charge and ground rent come from the listing text where "
            "present; missing values are treated as zero.",
            "- Net yield is before mortgage payments and income tax.",
            "- Cash left in is purchase price + stamp duty + refurbishment. No "
            "mortgage, refinance or sale is modelled.",
            "",
            "### Stamp duty",
            "",
            "- Additional property adds 5 percentage points on the whole price.",
            "- A non-UK resident buyer adds 2 percentage points on the whole price.",
            "- First-time buyer relief is 0% to £300,000 and 5% to £500,000; it is "
            "not available above £500,000.",
            "- The higher rates apply to purchases of £40,000 or more.",
            f"- Source: {STAMP_DUTY_SOURCE}.",
            "",
            "---",
            "",
            "Demo data only. No private search criteria or real listing data is "
            "used.",
            "",
        ]
    )
    return "\n".join(lines)


def _previous_upper(band: dict) -> int:
    """The upper bound of the previous band, for a readable label."""
    previous = 0
    for candidate in STAMP_DUTY_RATES["standard"]:
        if candidate is band:
            return previous
        if candidate["up_to"] is not None:
            previous = candidate["up_to"]
    return previous


# ---------------------------------------------------------------------------
# command line
# ---------------------------------------------------------------------------
def _add_db(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--db",
        default="data/demo.sqlite3",
        metavar="PATH",
        help="SQLite database (default: data/demo.sqlite3)",
    )


def _add_json(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--json", action="store_true", help="machine-readable output")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m rightmove.analyse",
        description=(
            "Analyse stored property listings: yield, price history, area "
            "summaries, deals and a Markdown report."
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    area = sub.add_parser("area", help="area summary: counts, medians and cuts")
    _add_db(area)
    area.add_argument("--area", required=True, help="area name, outcode or postcode")
    _add_json(area)

    history = sub.add_parser("history", help="price history for a listing or area")
    _add_db(history)
    target = history.add_mutually_exclusive_group(required=True)
    target.add_argument("--listing", help="Rightmove listing id")
    target.add_argument("--area", help="area name, outcode or postcode")
    _add_json(history)

    rent = sub.add_parser("yield", help="gross and net yield for one listing")
    _add_db(rent)
    rent.add_argument("--listing", required=True, help="Rightmove listing id")
    rent.add_argument(
        "--rent",
        type=float,
        help="monthly rent override (default: the shipped rent table)",
    )
    _add_json(rent)

    deal = sub.add_parser("deal", help="stamp duty, profit, yield and cash left in")
    deal.add_argument("--price", type=float, required=True, help="purchase price")
    deal.add_argument("--rent", type=float, required=True, help="monthly rent")
    deal.add_argument("--refurb", type=float, default=0, help="refurbishment cost")
    deal.add_argument(
        "--annual-costs",
        type=float,
        help="total yearly costs (default: 20% of rent)",
    )
    sdlt = deal.add_mutually_exclusive_group()
    sdlt.add_argument(
        "--additional-property",
        dest="additional_property",
        action="store_true",
        default=None,
        help="apply the 5%% additional-property surcharge",
    )
    sdlt.add_argument(
        "--standard-rate",
        dest="additional_property",
        action="store_false",
        help="do not apply the additional-property surcharge",
    )
    deal.add_argument(
        "--first-time-buyer",
        action="store_true",
        help="apply first-time buyer relief (not with an additional property)",
    )
    deal.add_argument(
        "--non-uk-resident",
        action="store_true",
        help="apply the 2%% non-UK resident surcharge",
    )
    _add_json(deal)

    report = sub.add_parser(
        "report", help="write a Markdown summary from the database"
    )
    _add_db(report)
    report.add_argument(
        "--out",
        help="Markdown file to write (default: print to stdout)",
    )
    report.add_argument("--title", default="Demo property analysis")
    return parser


def _load(db: str) -> Store:
    path = Path(db)
    if not path.exists():
        raise FileNotFoundError(
            f"database not found: {path}\n"
            "build the demo database first: "
            "python -m rightmove.dataload --demo --db data/demo.sqlite3"
        )
    return Store(path)


def _print_area(result: dict) -> None:
    print(f"Area — {result['area']}")
    print(f"  Listings            {result['listings']} "
          f"({result['for_sale']} for sale, {result['for_rent']} to rent)")
    print(f"  Median price        {_money(result['median_price'])}")
    print(f"  Median per bed      {_money(result['median_price_per_bed'])}")
    print(
        f"  Price cuts          {result['price_cuts']} sale, "
        f"{result['rent_cuts']} rent "
        f"({result['listings_with_price_cuts']} sale listings cut)"
    )
    average = result["average_days_on_market"]
    print(f"  Avg days on market  {average if average is not None else '—'}")


def _print_history(result: dict) -> None:
    print(f"Price history — {result['address']} ({result['listing_id']})")
    print(f"  Current price     {result['current_price'] or _money(result['current_price_amount'])}")
    changes = result["price_changes"]
    if not changes:
        print("  No price changes recorded.")
        return
    for change in changes:
        print(
            f"  {change['date']}  {_money(change['old_amount'])} → "
            f"{_money(change['new_amount'])}  {change['percent']:+.2f}%"
        )


def _print_yield(result: dict) -> None:
    if not result.get("available"):
        print(f"Yield — {result.get('address') or result.get('listing_id')}")
        print(f"  Not available: {result.get('reason')}")
        return
    print(f"Yield — {result['address']} ({result['listing_id']})")
    print(f"  Price             {_money(result['price'])}")
    print(
        f"  Rent              {_money(result['monthly_rent'])} pcm "
        f"({result['rent']['source']})"
    )
    print(f"  Gross yield       {_md_pct(result['gross_yield_pct'])}")
    print(f"  Costs             {_money(result['annual_costs'])} a year")
    print(f"                    {OPERATING_COST_NOTE}")
    print(
        "                    plus service charge "
        f"{_money(result['costs']['service_charge'])} and ground rent "
        f"{_money(result['costs']['ground_rent'])}"
    )
    print(f"  Net yield         {_md_pct(result['net_yield_pct'])}")
    print("  Before mortgage payments and tax.")


def _print_deal(result: dict) -> None:
    duty = result["stamp_duty"]
    print(f"Deal — purchase {_money(result['purchase_price'])}")
    print(
        f"  Stamp duty        {_money(duty['total'])} "
        f"({'additional property' if duty['additional_property'] else 'standard'}"
        f"{', non-UK resident' if duty['non_uk_resident'] else ''})"
    )
    print(f"  Refurbishment     {_money(result['refurb_cost'])}")
    print(f"  Cash left in      {_money(result['cash_left_in'])}")
    print(f"  Annual rent       {_money(result['annual_rent'])}")
    print(f"  Annual costs      {_money(result['annual_costs'])}")
    print(f"  Annual profit     {_money(result['annual_profit'])}")
    print(f"  Gross yield       {_md_pct(result['gross_yield_pct'])}")
    print(f"  Net yield         {_md_pct(result['net_yield_pct'])}")
    print(f"  Return on cash    {_md_pct(result['return_on_cash_pct'])}")
    print("  Cash purchase; before mortgage and tax.")


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "deal":
            additional = args.additional_property
            if additional is None:
                additional = not args.first_time_buyer
            result = deal_calculator(
                args.price,
                monthly_rent=args.rent,
                refurb_cost=args.refurb,
                additional_property=additional,
                first_time_buyer=args.first_time_buyer,
                non_uk_resident=args.non_uk_resident,
                annual_costs=args.annual_costs,
            )
            if args.json:
                print(json.dumps(result, indent=2, ensure_ascii=False))
            else:
                _print_deal(result)
            return 0

        with _load(args.db) as store:
            if args.command == "area":
                result = area_summary(store, args.area)
                if not result["listings"]:
                    print(f"No active listings found in {args.area}.", file=sys.stderr)
                    return 1
                if args.json:
                    print(json.dumps(result, indent=2, ensure_ascii=False))
                else:
                    _print_area(result)
                return 0

            if args.command == "history":
                if args.listing:
                    result = listing_history(store, args.listing)
                    if result is None:
                        print(f"Listing not found: {args.listing}", file=sys.stderr)
                        return 1
                    if args.json:
                        print(json.dumps(result, indent=2, ensure_ascii=False))
                    else:
                        _print_history(result)
                    return 0
                points = area_median_price_history(store, args.area)
                if not points:
                    print(f"No sale listings found in {args.area}.", file=sys.stderr)
                    return 1
                payload = {"area": args.area, "points": points}
                if args.json:
                    print(json.dumps(payload, indent=2, ensure_ascii=False))
                else:
                    print(f"Median asking price — {args.area}")
                    for point in points:
                        print(
                            f"  {point['month']}  {_money(point['median_price'])} "
                            f"({point['listings']} listings)"
                        )
                return 0

            if args.command == "yield":
                listing = store.get_listing(str(args.listing))
                if listing is None:
                    print(f"Listing not found: {args.listing}", file=sys.stderr)
                    return 1
                result = yield_for_listing(listing, monthly_rent=args.rent)
                if args.json:
                    print(json.dumps(result, indent=2, ensure_ascii=False))
                else:
                    _print_yield(result)
                return 0 if result.get("available") else 1

            if args.command == "report":
                markdown = build_report(store, title=args.title)
                if args.out:
                    destination = Path(args.out)
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.write_text(markdown, encoding="utf-8")
                    print(f"Markdown report: {destination}")
                else:
                    print(markdown)
                return 0

    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    parser.error("unknown command")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
