"""Fictional sample listings for the demo database.

Nothing in this module is real.  The addresses, agents, phone numbers and
prices are invented so the data layer can be shown, tested and reviewed with
no scraping, no network and no private data.  Every agent name ends in
``(demo)`` on purpose.
"""

from __future__ import annotations

from pathlib import Path

from .store import Store

#: The last time the fictional hunt saw every sample listing.
DEMO_LAST_SEEN = "2026-12-10T07:05:00+00:00"

#: One observation is one price/status reading.  The first is the listing's
#: first-seen row; later readings only write history when something changed.
DEMO_LISTINGS: tuple[dict, ...] = (
    {
        "listing": {
            "listing_id": "90000001",
            "url": "https://www.rightmove.co.uk/properties/90000001",
            "channel": "buy",
            "display_address": "1 Alder Grove, Morden, SM4 5AA",
            "postcode": "SM4 5AA",
            "outcode": "SM4",
            "incode": "5AA",
            "property_type": "Flat",
            "bedrooms": 2,
            "bathrooms": 1,
            "receptions": 1,
            "title": "Two-bedroom purpose-built flat",
            "description": "A fictional two-bedroom flat used in the demo dataset.",
            "key_features": ["Private balcony", "Close to Morden station"],
            "tenure": "Leasehold",
            "lease_years_remaining": 104,
            "service_charge": "£1,450 per year",
            "ground_rent": "£250 per year",
            "council_tax_band": "C",
            "epc_current": "C",
            "epc_potential": "B",
            "agent_name": "Alder & Finch (demo)",
            "agent_company": "Alder & Finch (demo)",
            "agent_phone": "020 7946 0001",
            "agent_address": "1 Demo Parade, Morden, SM4 1AA",
            "agent_branch_id": "demo-01",
            "size_sqft": 775,
            "size_sqm": 72.0,
            "latitude": 51.4015,
            "longitude": -0.1945,
            "floorplan_rooms": [
                {"name": "Living room", "area_sqm": 18.4},
                {"name": "Kitchen", "area_sqm": 9.1},
                {"name": "Bedroom 1", "area_sqm": 12.6},
            ],
        },
        "history": (
            {
                "observed_at": "2026-09-12T08:10:00+00:00",
                "price": "£325,000",
                "price_amount": 325_000,
                "status": "available",
            },
            {
                "observed_at": "2026-10-24T07:40:00+00:00",
                "price": "£315,000",
                "price_amount": 315_000,
                "status": "available",
            },
        ),
    },
    {
        "listing": {
            "listing_id": "90000002",
            "url": "https://www.rightmove.co.uk/properties/90000002",
            "channel": "buy",
            "display_address": "4 Bramble Path, Morden, SM4 6BB",
            "postcode": "SM4 6BB",
            "outcode": "SM4",
            "incode": "6BB",
            "property_type": "Terraced",
            "bedrooms": 3,
            "bathrooms": 2,
            "receptions": 2,
            "title": "Three-bedroom terraced house",
            "description": "A fictional terraced house with a small garden.",
            "key_features": ["South-facing garden", "Two bathrooms"],
            "tenure": "Freehold",
            "council_tax_band": "D",
            "epc_current": "D",
            "epc_potential": "C",
            "agent_name": "Bramble Estates (demo)",
            "agent_company": "Bramble Estates (demo)",
            "agent_phone": "020 7946 0002",
            "agent_address": "2 Demo Parade, Morden, SM4 1AA",
            "agent_branch_id": "demo-02",
            "size_sqft": 1050,
            "size_sqm": 97.5,
            "latitude": 51.4032,
            "longitude": -0.1912,
            "floorplan_rooms": [
                {"name": "Living room", "area_sqm": 21.2},
                {"name": "Kitchen / diner", "area_sqm": 16.8},
                {"name": "Bedroom 1", "area_sqm": 14.1},
            ],
        },
        "history": (
            {
                "observed_at": "2026-09-20T07:30:00+00:00",
                "price": "£490,000",
                "price_amount": 490_000,
                "status": "available",
            },
            {
                "observed_at": "2026-11-18T07:45:00+00:00",
                "price": "£475,000",
                "price_amount": 475_000,
                "status": "available",
            },
            {
                "observed_at": "2026-12-05T07:20:00+00:00",
                "price": "£475,000",
                "price_amount": 475_000,
                "status": "under_offer",
            },
        ),
    },
    {
        "listing": {
            "listing_id": "90000003",
            "url": "https://www.rightmove.co.uk/properties/90000003",
            "channel": "buy",
            "display_address": "12 Cedar Row, Mitcham, CR4 3CC",
            "postcode": "CR4 3CC",
            "outcode": "CR4",
            "incode": "3CC",
            "property_type": "Flat",
            "bedrooms": 1,
            "bathrooms": 1,
            "receptions": 1,
            "title": "One-bedroom flat near the common",
            "description": "A fictional one-bedroom flat for the demo dataset.",
            "key_features": ["Chain free", "Communal garden"],
            "tenure": "Leasehold",
            "lease_years_remaining": 89,
            "service_charge": "£980 per year",
            "council_tax_band": "B",
            "epc_current": "B",
            "epc_potential": "B",
            "agent_name": "Cedar Living (demo)",
            "agent_company": "Cedar Living (demo)",
            "agent_phone": "020 7946 0003",
            "agent_address": "3 Demo Parade, Mitcham, CR4 1AA",
            "agent_branch_id": "demo-03",
            "size_sqft": 520,
            "size_sqm": 48.3,
            "latitude": 51.4051,
            "longitude": -0.1662,
        },
        "history": (
            {
                "observed_at": "2026-11-01T09:05:00+00:00",
                "price": "£235,000",
                "price_amount": 235_000,
                "status": "available",
            },
        ),
    },
    {
        "listing": {
            "listing_id": "90000004",
            "url": "https://www.rightmove.co.uk/properties/90000004",
            "channel": "buy",
            "display_address": "8 Fern Walk, Morden, SM4 4DD",
            "postcode": "SM4 4DD",
            "outcode": "SM4",
            "incode": "4DD",
            "property_type": "Semi-detached",
            "bedrooms": 3,
            "bathrooms": 1,
            "receptions": 2,
            "title": "Three-bedroom semi with a driveway",
            "description": "A fictional semi-detached family house.",
            "key_features": ["Driveway", "Potential to extend"],
            "tenure": "Freehold",
            "council_tax_band": "D",
            "epc_current": "C",
            "epc_potential": "B",
            "agent_name": "Fern & Co (demo)",
            "agent_company": "Fern & Co (demo)",
            "agent_phone": "020 7946 0004",
            "agent_address": "4 Demo Parade, Morden, SM4 1AA",
            "agent_branch_id": "demo-04",
            "size_sqft": 1180,
            "size_sqm": 109.6,
            "latitude": 51.3998,
            "longitude": -0.1978,
        },
        "history": (
            {
                "observed_at": "2026-08-18T08:00:00+00:00",
                "price": "£560,000",
                "price_amount": 560_000,
                "status": "available",
            },
            {
                "observed_at": "2026-11-30T07:55:00+00:00",
                "price": "£545,000",
                "price_amount": 545_000,
                "status": "available",
            },
        ),
    },
    {
        "listing": {
            "listing_id": "90000005",
            "url": "https://www.rightmove.co.uk/properties/90000005",
            "channel": "buy",
            "display_address": "21 Hawthorn Rise, Raynes Park, SW20 8EE",
            "postcode": "SW20 8EE",
            "outcode": "SW20",
            "incode": "8EE",
            "property_type": "Flat",
            "bedrooms": 2,
            "bathrooms": 2,
            "receptions": 1,
            "title": "Two-bedroom flat with two bathrooms",
            "description": "A fictional two-bedroom flat close to the station.",
            "key_features": ["En-suite", "Lift access"],
            "tenure": "Leasehold",
            "lease_years_remaining": 121,
            "service_charge": "£1,900 per year",
            "council_tax_band": "C",
            "epc_current": "B",
            "epc_potential": "B",
            "agent_name": "Hawthorn Residential (demo)",
            "agent_company": "Hawthorn Residential (demo)",
            "agent_phone": "020 7946 0005",
            "agent_address": "5 Demo Parade, Raynes Park, SW20 1AA",
            "agent_branch_id": "demo-05",
            "size_sqft": 850,
            "size_sqm": 79.0,
            "latitude": 51.4102,
            "longitude": -0.2354,
        },
        "history": (
            {
                "observed_at": "2026-10-10T08:25:00+00:00",
                "price": "£385,000",
                "price_amount": 385_000,
                "status": "available",
            },
        ),
    },
    {
        "listing": {
            "listing_id": "90000006",
            "url": "https://www.rightmove.co.uk/properties/90000006",
            "channel": "rent",
            "display_address": "3 Juniper Mews, Morden, SM4 5FF",
            "postcode": "SM4 5FF",
            "outcode": "SM4",
            "incode": "5FF",
            "property_type": "Flat",
            "bedrooms": 2,
            "bathrooms": 1,
            "receptions": 1,
            "title": "Two-bedroom rental flat",
            "description": "A fictional rental flat used in the demo dataset.",
            "key_features": ["Part furnished", "Available now"],
            "tenure": "Leasehold",
            "council_tax_band": "C",
            "epc_current": "C",
            "epc_potential": "C",
            "agent_name": "Juniper Lets (demo)",
            "agent_company": "Juniper Lets (demo)",
            "agent_phone": "020 7946 0006",
            "agent_address": "6 Demo Parade, Morden, SM4 1AA",
            "agent_branch_id": "demo-06",
            "size_sqft": 700,
            "size_sqm": 65.0,
            "latitude": 51.4021,
            "longitude": -0.1931,
            "price_period": "month",
            "furnish_type": "Part furnished",
        },
        "history": (
            {
                "observed_at": "2026-09-05T09:30:00+00:00",
                "price": "£1,700 pcm",
                "price_amount": 1_700,
                "status": "available",
            },
            {
                "observed_at": "2026-11-20T08:10:00+00:00",
                "price": "£1,650 pcm",
                "price_amount": 1_650,
                "status": "available",
            },
        ),
    },
    {
        "listing": {
            "listing_id": "90000007",
            "url": "https://www.rightmove.co.uk/properties/90000007",
            "channel": "buy",
            "display_address": "15 Larch Way, Colliers Wood, SW19 2GG",
            "postcode": "SW19 2GG",
            "outcode": "SW19",
            "incode": "2GG",
            "property_type": "Terraced",
            "bedrooms": 4,
            "bathrooms": 2,
            "receptions": 2,
            "title": "Four-bedroom terraced house",
            "description": "A fictional four-bedroom house for the demo dataset.",
            "key_features": ["Four bedrooms", "Close to the Northern line"],
            "tenure": "Freehold",
            "council_tax_band": "E",
            "epc_current": "D",
            "epc_potential": "C",
            "agent_name": "Larch Property (demo)",
            "agent_company": "Larch Property (demo)",
            "agent_phone": "020 7946 0007",
            "agent_address": "7 Demo Parade, Colliers Wood, SW19 1AA",
            "agent_branch_id": "demo-07",
            "size_sqft": 1420,
            "size_sqm": 132.0,
            "latitude": 51.4183,
            "longitude": -0.1781,
        },
        "history": (
            {
                "observed_at": "2026-07-30T08:45:00+00:00",
                "price": "£675,000",
                "price_amount": 675_000,
                "status": "available",
            },
            {
                "observed_at": "2026-10-15T07:35:00+00:00",
                "price": "£650,000",
                "price_amount": 650_000,
                "status": "under_offer",
            },
        ),
    },
    {
        "listing": {
            "listing_id": "90000008",
            "url": "https://www.rightmove.co.uk/properties/90000008",
            "channel": "buy",
            "display_address": "7 Maple Gardens, Wimbledon, SW19 3HH",
            "postcode": "SW19 3HH",
            "outcode": "SW19",
            "incode": "3HH",
            "property_type": "Flat",
            "bedrooms": 1,
            "bathrooms": 1,
            "receptions": 1,
            "title": "One-bedroom flat in a period conversion",
            "description": "A fictional period-conversion flat for the demo dataset.",
            "key_features": ["High ceilings", "Share of freehold"],
            "tenure": "Share of freehold",
            "lease_years_remaining": 962,
            "council_tax_band": "C",
            "epc_current": "C",
            "epc_potential": "B",
            "agent_name": "Maple & Reed (demo)",
            "agent_company": "Maple & Reed (demo)",
            "agent_phone": "020 7946 0008",
            "agent_address": "8 Demo Parade, Wimbledon, SW19 1AA",
            "agent_branch_id": "demo-08",
            "size_sqft": 480,
            "size_sqm": 44.6,
            "latitude": 51.4212,
            "longitude": -0.2063,
        },
        "history": (
            {
                "observed_at": "2026-11-02T08:15:00+00:00",
                "price": "£295,000",
                "price_amount": 295_000,
                "status": "available",
            },
            {
                "observed_at": "2026-12-08T07:25:00+00:00",
                "price": "£295,000",
                "price_amount": 295_000,
                "status": "sold_stc",
            },
        ),
    },
)


def build_demo_database(path: Path | str, *, force: bool = False) -> dict:
    """Build a SQLite database from the fictional sample listings.

    The builder refuses to replace an existing file unless ``force`` is true,
    so a mistyped path cannot delete a real database.
    """
    destination = Path(path)
    if destination.exists():
        if not force:
            raise FileExistsError(
                f"{destination} already exists; use --force to replace the demo database"
            )
        for suffix in ("-wal", "-shm"):
            sidecar = Path(str(destination) + suffix)
            if sidecar.exists():
                sidecar.unlink()
        destination.unlink()

    with Store(destination) as store:
        run_id = store.start_run("demo", "fictional sample listings")
        price_changes = 0
        status_changes = 0
        for sample in DEMO_LISTINGS:
            base = dict(sample["listing"])
            observations = sample["history"]
            first_seen = observations[0]["observed_at"]
            last_seen = DEMO_LAST_SEEN
            for observation in observations:
                record = {
                    **base,
                    "first_seen": first_seen,
                    "last_seen": last_seen,
                    "price": observation["price"],
                    "price_amount": observation["price_amount"],
                    "status": observation["status"],
                }
                change = store.upsert_listing(
                    record,
                    observed_at=observation["observed_at"],
                    last_seen=last_seen,
                )
                price_changes += 1 if change["price_changed"] else 0
                status_changes += 1 if change["status_changed"] else 0

        history_rows = int(
            store.conn.execute("SELECT COUNT(*) FROM price_history").fetchone()[0]
        )
        store.finish_run(
            run_id,
            listings_seen=len(DEMO_LISTINGS),
            listings_new=len(DEMO_LISTINGS),
            price_changes=price_changes,
            notes="fictional demo data; no network",
        )

    return {
        "db": str(destination),
        "listings": len(DEMO_LISTINGS),
        "history_rows": history_rows,
        "price_changes": price_changes,
        "status_changes": status_changes,
    }
