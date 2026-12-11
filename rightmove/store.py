"""SQLite storage with change tracking.

The schema is append-friendly: a listing row holds the current state, while
``price_history`` keeps every observed price and status so a price cut or a
move to "under offer" is preserved with a timestamp.  Media and floor-plan
measurements live in their own tables, and sold prices are keyed on
address + date + price so repeated crawls are idempotent.
"""

from __future__ import annotations

import csv
import datetime as _dt
import json
import logging
import sqlite3
import threading
from pathlib import Path
from typing import Any, Iterable

from .normalize import property_key

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS listings (
    listing_id TEXT PRIMARY KEY,
    url TEXT,
    channel TEXT,
    status TEXT,
    price TEXT,
    price_amount INTEGER,
    price_qualifier TEXT,
    price_period TEXT,
    display_address TEXT,
    postcode TEXT,
    outcode TEXT,
    incode TEXT,
    latitude REAL,
    longitude REAL,
    uk_country TEXT,
    country_code TEXT,
    property_type TEXT,
    bedrooms INTEGER,
    bathrooms INTEGER,
    receptions INTEGER,
    title TEXT,
    property_phrase TEXT,
    description TEXT,
    key_features TEXT,
    size_sqft REAL,
    size_sqm REAL,
    size_source TEXT,
    size_method TEXT,
    size_confidence REAL,
    floorplan_rooms TEXT,
    tenure TEXT,
    lease_years_remaining INTEGER,
    ground_rent TEXT,
    service_charge TEXT,
    council_tax_band TEXT,
    epc_current TEXT,
    epc_potential TEXT,
    agent_name TEXT,
    agent_company TEXT,
    agent_address TEXT,
    agent_phone TEXT,
    agent_branch_id TEXT,
    first_visible_date TEXT,
    let_available_date TEXT,
    furnish_type TEXT,
    deposit TEXT,
    image_count INTEGER,
    nearest_stations TEXT,
    tags TEXT,
    media_dir TEXT,
    raw TEXT,
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    last_changed TEXT,
    first_price TEXT,
    first_price_amount INTEGER,
    price_changes INTEGER DEFAULT 0,
    is_active INTEGER DEFAULT 1,
    delisted_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_listings_postcode ON listings(postcode);
CREATE INDEX IF NOT EXISTS idx_listings_active ON listings(is_active);
CREATE INDEX IF NOT EXISTS idx_listings_price ON listings(price_amount);

CREATE TABLE IF NOT EXISTS price_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    listing_id TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    price TEXT,
    price_amount INTEGER,
    status TEXT,
    event TEXT,
    UNIQUE(listing_id, observed_at, price_amount, status)
);

CREATE INDEX IF NOT EXISTS idx_history_listing ON price_history(listing_id, observed_at);

CREATE TABLE IF NOT EXISTS listing_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    listing_id TEXT NOT NULL,
    date TEXT,
    price TEXT,
    price_amount INTEGER,
    event TEXT,
    UNIQUE(listing_id, date, price_amount, event)
);

CREATE TABLE IF NOT EXISTS media (
    listing_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    url TEXT NOT NULL,
    caption TEXT,
    local_path TEXT,
    position INTEGER,
    PRIMARY KEY (listing_id, kind, url)
);

CREATE TABLE IF NOT EXISTS floorplan_measurements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    listing_id TEXT NOT NULL,
    url TEXT,
    local_path TEXT,
    sqft REAL,
    sqm REAL,
    method TEXT,
    confidence REAL,
    rooms TEXT,
    ocr_text TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(listing_id, url)
);

CREATE TABLE IF NOT EXISTS sold_prices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sold_id TEXT,
    address TEXT,
    postcode TEXT,
    outcode TEXT,
    incode TEXT,
    price TEXT,
    price_amount INTEGER,
    date_sold TEXT,
    property_type TEXT,
    bedrooms INTEGER,
    bathrooms INTEGER,
    tenure TEXT,
    new_build INTEGER,
    latitude REAL,
    longitude REAL,
    image_url TEXT,
    transactions TEXT,
    area TEXT,
    source_url TEXT,
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    UNIQUE(address, date_sold, price_amount)
);

CREATE INDEX IF NOT EXISTS idx_sold_postcode ON sold_prices(postcode);
CREATE INDEX IF NOT EXISTS idx_sold_area ON sold_prices(area);

CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    target TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    listings_seen INTEGER DEFAULT 0,
    listings_new INTEGER DEFAULT 0,
    price_changes INTEGER DEFAULT 0,
    sold_seen INTEGER DEFAULT 0,
    notes TEXT
);

-- Where an unfinished crawl stopped.  A row exists only while a crawl is
-- incomplete; finishing the crawl deletes it.
CREATE TABLE IF NOT EXISTS crawls (
    crawl_key TEXT PRIMARY KEY,
    next_page INTEGER NOT NULL DEFAULT 1
);

-- Listings whose detail page failed, retried first by the next run.  The
-- reason is already logged with the run, so only the id is kept.
CREATE TABLE IF NOT EXISTS crawl_failures (
    crawl_key TEXT NOT NULL,
    listing_id TEXT NOT NULL,
    PRIMARY KEY (crawl_key, listing_id)
);
"""

#: Bumped whenever MIGRATIONS gains an entry; stored in PRAGMA user_version.
SCHEMA_VERSION = 5

MIGRATIONS: dict[int, str] = {
    1: SCHEMA,
    2: """
ALTER TABLE listings ADD COLUMN property_key TEXT;
ALTER TABLE listings ADD COLUMN price_per_sqft REAL;
ALTER TABLE listings ADD COLUMN days_on_market INTEGER;
CREATE INDEX IF NOT EXISTS idx_listings_property ON listings(property_key);
ALTER TABLE sold_prices ADD COLUMN property_key TEXT;
CREATE INDEX IF NOT EXISTS idx_sold_property ON sold_prices(property_key);
CREATE TABLE IF NOT EXISTS ocr_cache (
    digest TEXT NOT NULL,
    backend TEXT NOT NULL,
    text TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (digest, backend)
);
""",
    # Data-only migration: backfill rows written before property_key existed.
    3: "",
    4: """
CREATE INDEX IF NOT EXISTS idx_listings_geo ON listings(latitude, longitude);
""",
    # What a hunt needs to report a change without guessing: the price and
    # status a listing moved from, and when its floor plan was last read.
    5: """
ALTER TABLE price_history ADD COLUMN old_price TEXT;
ALTER TABLE price_history ADD COLUMN old_price_amount INTEGER;
ALTER TABLE price_history ADD COLUMN old_status TEXT;
ALTER TABLE listings ADD COLUMN floorplan_checked_at TEXT;
CREATE INDEX IF NOT EXISTS idx_history_event ON price_history(event, observed_at);
""",
}


def _backfill_property_keys(conn: sqlite3.Connection) -> None:
    """Fill ``property_key`` on listings and sales stored before it existed."""
    for table, address_column in (
        ("listings", "display_address"),
        ("sold_prices", "address"),
    ):
        rows = conn.execute(
            f"SELECT rowid AS row_id, {address_column}, postcode FROM {table}"
            " WHERE property_key IS NULL"
        ).fetchall()
        updates = []
        for row in rows:
            key = property_key(row[address_column], row["postcode"])
            if key:
                updates.append((key, row["row_id"]))
        if updates:
            conn.executemany(
                f"UPDATE {table} SET property_key = ? WHERE rowid = ?", updates
            )


_DATA_MIGRATIONS = {3: _backfill_property_keys}

#: record key -> column, for the scalar fields of a listing.
LISTING_COLUMNS = {
    "listing_id": "listing_id",
    "url": "url",
    "channel": "channel",
    "status": "status",
    "price": "price",
    "price_amount": "price_amount",
    "price_qualifier": "price_qualifier",
    "price_period": "price_period",
    "display_address": "display_address",
    "postcode": "postcode",
    "outcode": "outcode",
    "incode": "incode",
    "latitude": "latitude",
    "longitude": "longitude",
    "uk_country": "uk_country",
    "country_code": "country_code",
    "property_type": "property_type",
    "bedrooms": "bedrooms",
    "bathrooms": "bathrooms",
    "receptions": "receptions",
    "title": "title",
    "property_phrase": "property_phrase",
    "description": "description",
    "size_sqft": "size_sqft",
    "size_sqm": "size_sqm",
    "size_source": "size_source",
    "size_method": "size_method",
    "size_confidence": "size_confidence",
    "tenure": "tenure",
    "lease_years_remaining": "lease_years_remaining",
    "ground_rent": "ground_rent",
    "service_charge": "service_charge",
    "council_tax_band": "council_tax_band",
    "epc_current": "epc_current",
    "epc_potential": "epc_potential",
    "agent_name": "agent_name",
    "agent_company": "agent_company",
    "agent_address": "agent_address",
    "agent_phone": "agent_phone",
    "agent_branch_id": "agent_branch_id",
    "first_visible_date": "first_visible_date",
    "let_available_date": "let_available_date",
    "furnish_type": "furnish_type",
    "deposit": "deposit",
    "image_count": "image_count",
    "media_dir": "media_dir",
    "property_key": "property_key",
    "price_per_sqft": "price_per_sqft",
    "days_on_market": "days_on_market",
    "floorplan_checked_at": "floorplan_checked_at",
}

JSON_COLUMNS = {
    "key_features": "key_features",
    "nearest_stations": "nearest_stations",
    "tags": "tags",
    "floorplan_rooms": "floorplan_rooms",
}


def utcnow() -> str:
    # Microseconds matter: a hunt's diff baseline is the previous run's finish
    # time, and two runs can otherwise land in the same second.
    return _dt.datetime.now(_dt.timezone.utc).isoformat()


def _days_between(start: str | None, end: str) -> int | None:
    def parse(value: str | None) -> _dt.datetime | None:
        try:
            stamp = _dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except (TypeError, ValueError):
            return None
        return stamp if stamp.tzinfo else stamp.replace(tzinfo=_dt.timezone.utc)

    first, last = parse(start), parse(end)
    if first is None or last is None:
        return None
    return max(0, (last - first).days)


class Store:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Detail workers call upsert_listing from their own threads; writes are
        # serialised by _lock and the connection allows cross-thread use.
        self.conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self._lock = threading.RLock()
        self._migrate()

    def _migrate(self) -> None:
        version = self.conn.execute("PRAGMA user_version").fetchone()[0]
        for target in sorted(MIGRATIONS):
            if target <= version:
                continue
            with self.conn:
                sql = MIGRATIONS[target]
                if sql:
                    self.conn.executescript(sql)
                backfill = _DATA_MIGRATIONS.get(target)
                if backfill:
                    backfill(self.conn)
                self.conn.execute(f"PRAGMA user_version = {target}")

    # -- writes ----------------------------------------------------------
    def upsert_listing(
        self,
        record: dict,
        *,
        observed_at: str | None = None,
        last_seen: str | None = None,
    ) -> dict:
        """Insert or update a listing, recording any price/status change.

        ``observed_at`` stamps the price-history row.  ``last_seen`` is when
        the listing was last observed and defaults to ``observed_at``.  The
        loader passes both so a historical report keeps its own dates.

        Returns ``{"is_new", "price_changed", "status_changed"}``.
        """
        with self._lock:
            return self._upsert_listing(
                record, observed_at=observed_at, last_seen=last_seen
            )

    def _upsert_listing(
        self,
        record: dict,
        *,
        observed_at: str | None = None,
        last_seen: str | None = None,
    ) -> dict:
        listing_id = str(record["listing_id"])
        now = observed_at or record.get("observed_at") or utcnow()
        seen_at = last_seen or record.get("last_seen") or now
        data = dict(record)
        data["property_key"] = data.get("property_key") or property_key(
            data.get("display_address"), data.get("postcode")
        )
        # Only a detail page carries ``floorplans``; recording when one was
        # read lets the hunt retry a listing whose plan failed to parse.
        if "floorplans" in data:
            data["floorplan_checked_at"] = now
        existing = self.conn.execute(
            "SELECT listing_id, price_amount, status, price, first_price, first_price_amount,"
            " price_changes, first_seen FROM listings WHERE listing_id = ?",
            (listing_id,),
        ).fetchone()

        is_new = existing is None
        price_changed = False
        status_changed = False

        started = data.get("first_visible_date") or (
            existing["first_seen"]
            if existing
            else data.get("first_seen") or now
        )
        data["days_on_market"] = _days_between(started, seen_at)
        if (
            data.get("price_per_sqft") is None
            and data.get("price_amount")
            and data.get("size_sqft")
        ):
            data["price_per_sqft"] = round(data["price_amount"] / data["size_sqft"], 2)

        if is_new:
            columns: list[str] = []
            values: list[Any] = []
            for key, column in LISTING_COLUMNS.items():
                value = data.get(key)
                if key == "price_amount" and value is None:
                    continue
                columns.append(column)
                values.append(value)
            for key, column in JSON_COLUMNS.items():
                value = data.get(key)
                columns.append(column)
                values.append(json.dumps(value, ensure_ascii=False) if value else None)
            first_seen = data.get("first_seen") or now
            columns.extend(["raw", "first_seen", "last_seen", "last_changed",
                            "first_price", "first_price_amount", "price_changes", "is_active"])
            values.extend([
                json.dumps(data.get("raw"), ensure_ascii=False) if data.get("raw") else None,
                first_seen, seen_at, first_seen,
                data.get("price"), data.get("price_amount"), 0, 1,
            ])
            placeholders = ",".join("?" for _ in columns)
            self.conn.execute(
                f"INSERT INTO listings ({','.join(columns)}) VALUES ({placeholders})", values
            )
        else:
            old_price = existing["price_amount"]
            old_status = existing["status"]
            new_price = data.get("price_amount", old_price)
            new_status = data.get("status", old_status)

            price_changed = old_price is not None and new_price is not None and int(new_price) != int(old_price)
            status_changed = old_status is not None and new_status is not None and new_status != old_status

            assignments: list[str] = []
            values = []
            for key, column in LISTING_COLUMNS.items():
                if key == "listing_id":
                    continue
                value = data.get(key)
                if value is None:
                    continue  # never overwrite known data with a blank
                assignments.append(f"{column} = ?")
                values.append(value)
            for key, column in JSON_COLUMNS.items():
                value = data.get(key)
                if value:
                    assignments.append(f"{column} = ?")
                    values.append(json.dumps(value, ensure_ascii=False))
            assignments.extend(["last_seen = ?", "is_active = 1", "delisted_at = NULL"])
            values.append(seen_at)
            if price_changed or status_changed:
                assignments.append("last_changed = ?")
                values.append(now)
            if price_changed:
                assignments.append("price_changes = COALESCE(price_changes, 0) + 1")
            values.append(listing_id)
            self.conn.execute(
                f"UPDATE listings SET {', '.join(assignments)} WHERE listing_id = ?", values
            )

        # Always keep a first observation, then only log real changes.
        self._log_price(
            listing_id,
            now,
            data,
            event="first_seen" if is_new else None,
            price_changed=price_changed,
            status_changed=status_changed,
            old_price=existing["price"] if existing else None,
            old_price_amount=existing["price_amount"] if existing else None,
            old_status=existing["status"] if existing else None,
        )
        self._store_media(data)
        self._store_listing_history(data)
        self._store_floorplans(data, now)
        self.conn.commit()
        return {
            "is_new": is_new,
            "price_changed": price_changed,
            "status_changed": status_changed,
            "listing_id": listing_id,
            "old_price": None if is_new else existing["price"],
            "new_price": data.get("price"),
            "old_status": None if is_new else existing["status"],
            "new_status": data.get("status"),
        }

    def _log_price(
        self,
        listing_id,
        now,
        record,
        *,
        event,
        price_changed,
        status_changed,
        old_price=None,
        old_price_amount=None,
        old_status=None,
    ) -> None:
        if event is None:
            if price_changed:
                event = "price_change"
            elif status_changed:
                event = "status_change"
            else:
                return
        try:
            self.conn.execute(
                "INSERT OR IGNORE INTO price_history"
                " (listing_id, observed_at, price, price_amount, status, event,"
                "  old_price, old_price_amount, old_status)"
                " VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    listing_id,
                    now,
                    record.get("price"),
                    record.get("price_amount"),
                    record.get("status"),
                    event,
                    old_price,
                    old_price_amount,
                    old_status,
                ),
            )
        except sqlite3.Error as exc:  # pragma: no cover
            log.debug("price history insert failed: %s", exc)

    def _store_media(self, record: dict) -> None:
        listing_id = record.get("listing_id")
        if not listing_id:
            return
        rows = []
        for kind in ("images", "floorplans", "brochures", "virtual_tours"):
            for position, item in enumerate(record.get(kind) or []):
                url = item.get("url")
                if not url:
                    continue
                rows.append(
                    (
                        listing_id,
                        kind,
                        url,
                        item.get("caption"),
                        item.get("local_path"),
                        position,
                    )
                )
        if rows:
            self.conn.executemany(
                "INSERT OR REPLACE INTO media"
                " (listing_id, kind, url, caption, local_path, position) VALUES (?,?,?,?,?,?)",
                rows,
            )

    def _store_listing_history(self, record: dict) -> None:
        listing_id = record.get("listing_id")
        entries = record.get("history") or []
        if not listing_id or not entries:
            return
        rows = [
            (
                listing_id,
                entry.get("date"),
                entry.get("price"),
                entry.get("price_amount"),
                entry.get("event"),
            )
            for entry in entries
        ]
        self.conn.executemany(
            "INSERT OR IGNORE INTO listing_history"
            " (listing_id, date, price, price_amount, event) VALUES (?,?,?,?,?)",
            rows,
        )

    def _store_floorplans(self, record: dict, now: str) -> None:
        listing_id = record.get("listing_id")
        measurements = record.get("floorplan_measurements") or []
        if not listing_id or not measurements:
            return
        rows = []
        for item in measurements:
            rows.append(
                (
                    listing_id,
                    item.get("url"),
                    item.get("local_path"),
                    item.get("sqft"),
                    item.get("sqm"),
                    item.get("method"),
                    item.get("confidence"),
                    json.dumps(item.get("rooms"), ensure_ascii=False) if item.get("rooms") else None,
                    item.get("ocr_text"),
                    now,
                )
            )
        self.conn.executemany(
            "INSERT OR REPLACE INTO floorplan_measurements"
            " (listing_id, url, local_path, sqft, sqm, method, confidence, rooms, ocr_text, created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            rows,
        )

    def record_sold(self, records: Iterable[dict]) -> int:
        """Store sold-price rows; returns the number of newly inserted rows."""
        now = utcnow()
        inserted = 0
        for record in records:
            if not record.get("address"):
                continue
            new_build = record.get("new_build")
            cursor = self.conn.execute(
                "INSERT INTO sold_prices"
                " (sold_id, address, postcode, outcode, incode, price, price_amount, date_sold,"
                "  property_type, bedrooms, bathrooms, tenure, new_build, latitude, longitude,"
                "  image_url, transactions, area, source_url, property_key, first_seen, last_seen)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"
                " ON CONFLICT(address, date_sold, price_amount) DO UPDATE SET"
                " last_seen = excluded.last_seen,"
                " property_key = COALESCE(excluded.property_key, sold_prices.property_key)",
                (
                    record.get("sold_id"),
                    record.get("address"),
                    record.get("postcode"),
                    record.get("outcode"),
                    record.get("incode"),
                    record.get("price"),
                    record.get("price_amount"),
                    record.get("date_sold"),
                    record.get("property_type"),
                    record.get("bedrooms"),
                    record.get("bathrooms"),
                    record.get("tenure"),
                    None if new_build is None else int(bool(new_build)),
                    record.get("latitude"),
                    record.get("longitude"),
                    record.get("image_url"),
                    json.dumps(record.get("transactions") or [], ensure_ascii=False),
                    record.get("area"),
                    record.get("source_url"),
                    record.get("property_key")
                    or property_key(record.get("address"), record.get("postcode")),
                    now,
                    now,
                ),
            )
            inserted += cursor.rowcount if cursor.rowcount and cursor.rowcount > 0 else 0
        self.conn.commit()
        return inserted

    def mark_delisted(self, seen_ids: Iterable[str], *, channel: str | None = None) -> int:
        """Flag listings not seen in the latest full crawl of an area."""
        seen = list(seen_ids)
        clause = "is_active = 1"
        params: list[Any] = []
        if seen:
            clause += f" AND listing_id NOT IN ({','.join('?' for _ in seen)})"
            params.extend(seen)
        if channel:
            clause += " AND channel = ?"
            params.append(channel)
        cursor = self.conn.execute(
            f"UPDATE listings SET is_active = 0, delisted_at = ? WHERE {clause}",
            [utcnow(), *params],
        )
        self.conn.commit()
        return cursor.rowcount

    def mark_listing_delisted(self, listing_id: str) -> bool:
        """Flag one listing gone (its detail page returned 404/410)."""
        with self._lock:
            row = self.conn.execute(
                "SELECT status FROM listings WHERE listing_id = ? AND is_active = 1",
                (str(listing_id),),
            ).fetchone()
            if row is None:
                return False
            now = utcnow()
            self.conn.execute(
                "UPDATE listings SET is_active = 0, delisted_at = ? WHERE listing_id = ?",
                (now, str(listing_id)),
            )
            self.conn.execute(
                "INSERT OR IGNORE INTO price_history"
                " (listing_id, observed_at, price, price_amount, status, event)"
                " VALUES (?,?,?,?,?,?)",
                (str(listing_id), now, None, None, row["status"], "delisted"),
            )
            self.conn.commit()
            return True

    def sold_comps(self, key: str | None, *, limit: int = 20) -> list[dict]:
        """Recorded sales at the same property (same address and postcode)."""
        if not key:
            return []
        rows = self.conn.execute(
            "SELECT * FROM sold_prices WHERE property_key = ?"
            " ORDER BY date_sold DESC LIMIT ?",
            (key, limit),
        ).fetchall()
        return [dict(row) for row in rows]

    def sibling_listings(self, key: str | None, exclude_id: str) -> list[dict]:
        """Other listing ids with the same property key (a re-list)."""
        if not key:
            return []
        rows = self.conn.execute(
            "SELECT listing_id, display_address, status, price, price_amount, is_active,"
            " first_seen, last_seen FROM listings"
            " WHERE property_key = ? AND listing_id != ? ORDER BY last_seen DESC",
            (key, str(exclude_id)),
        ).fetchall()
        return [dict(row) for row in rows]

    def last_run_started(self, kind: str) -> str | None:
        """When the most recent run of ``kind`` started."""
        row = self.conn.execute(
            "SELECT started_at FROM runs WHERE kind = ? ORDER BY id DESC LIMIT 1",
            (kind,),
        ).fetchone()
        return row["started_at"] if row else None

    def last_run_finished(self, kind: str) -> str | None:
        """When the last completed run of ``kind`` ended, for a diff baseline.

        Using the finish rather than the start stops a report repeating the
        listings the previous run itself discovered.
        """
        row = self.conn.execute(
            "SELECT finished_at FROM runs WHERE kind = ? AND finished_at IS NOT NULL"
            " ORDER BY id DESC LIMIT 1",
            (kind,),
        ).fetchone()
        return row["finished_at"] if row else None

    def changes_since(
        self, since: str | None, *, listing_ids: Iterable[str] | None = None
    ) -> dict:
        """Listings first seen and changes recorded after ``since``.

        ``since=None`` means a first run, so every stored listing counts as
        new.  Restricting to ``listing_ids`` keeps a report to the searches it
        actually ran, even when another command touched the same store.
        """
        ids = [str(value) for value in listing_ids] if listing_ids is not None else None
        if ids is not None and not ids:
            return {"new": [], "price_changes": [], "status_changes": []}

        id_clause = f" AND {{column}} IN ({','.join('?' for _ in ids)})" if ids else ""
        new_sql = (
            "SELECT l.*, EXISTS(SELECT 1 FROM media m"
            "   WHERE m.listing_id = l.listing_id AND m.kind = 'floorplans')"
            " AS has_floorplan"
            " FROM listings l WHERE l.first_seen > ?"
            + id_clause.format(column="l.listing_id")
            + " ORDER BY l.first_seen, l.price_amount"
        )
        new_rows = self.conn.execute(new_sql, [since or "", *(ids or [])]).fetchall()

        history_sql = (
            "SELECT ph.listing_id, ph.observed_at, ph.price, ph.price_amount,"
            " ph.status, ph.event, ph.old_price, ph.old_price_amount, ph.old_status,"
            " l.url, l.channel, l.display_address, l.postcode, l.outcode,"
            " l.bedrooms, l.bathrooms, l.property_type, l.property_phrase, l.title,"
            " l.first_seen, l.last_seen, l.is_active, l.size_sqm, l.size_sqft,"
            " l.floorplan_rooms,"
            " COALESCE(ph.old_price_amount, (SELECT p2.price_amount"
            "   FROM price_history p2 WHERE p2.listing_id = ph.listing_id"
            "   AND p2.observed_at < ph.observed_at"
            "   ORDER BY p2.observed_at DESC, p2.id DESC LIMIT 1)) AS previous_price_amount,"
            " COALESCE(ph.old_price, (SELECT p2.price FROM price_history p2"
            "   WHERE p2.listing_id = ph.listing_id AND p2.observed_at < ph.observed_at"
            "   ORDER BY p2.observed_at DESC, p2.id DESC LIMIT 1)) AS previous_price,"
            " EXISTS(SELECT 1 FROM media m WHERE m.listing_id = ph.listing_id"
            "   AND m.kind = 'floorplans') AS has_floorplan"
            " FROM price_history ph JOIN listings l ON l.listing_id = ph.listing_id"
            " WHERE ph.observed_at > ?"
            " AND ph.event IN ('price_change', 'status_change')"
            + id_clause.format(column="ph.listing_id")
            + " ORDER BY ph.observed_at, ph.id"
        )
        history_rows = self.conn.execute(
            history_sql, [since or "", *(ids or [])]
        ).fetchall()

        price_changes: list[dict] = []
        status_changes: list[dict] = []
        for row in history_rows:
            item = dict(row)
            if item.get("event") == "price_change":
                old = item.get("previous_price_amount")
                new = item.get("price_amount")
                if old is not None and new is not None:
                    item["change_amount"] = int(new) - int(old)
                    item["change_pct"] = round((int(new) - int(old)) / int(old) * 100, 1) if old else None
                price_changes.append(item)
            else:
                status_changes.append(item)

        return {
            "new": [dict(row) for row in new_rows],
            "price_changes": price_changes,
            "status_changes": status_changes,
        }

    def floorplan_gaps(self, listing_ids: Iterable[str]) -> list[dict]:
        """Matched listings that have a floor plan but no room measurements."""
        ids = [str(value) for value in listing_ids]
        if not ids:
            return []
        rows = self.conn.execute(
            "SELECT l.listing_id, l.url, l.display_address, l.price, l.price_amount,"
            " l.size_sqm, l.size_sqft, l.floorplan_rooms,"
            " EXISTS(SELECT 1 FROM media m WHERE m.listing_id = l.listing_id"
            "   AND m.kind = 'floorplans') AS has_floorplan"
            " FROM listings l WHERE l.listing_id IN ("
            + ",".join("?" for _ in ids)
            + ") AND l.floorplan_rooms IS NULL"
            " AND EXISTS(SELECT 1 FROM media m WHERE m.listing_id = l.listing_id"
            "   AND m.kind = 'floorplans')"
            " ORDER BY l.price_amount",
            ids,
        ).fetchall()
        return [dict(row) for row in rows]

    def last_run_seen(self, target: str, *, before_id: int) -> int | None:
        """``listings_seen`` of the previous scrape of the same target."""
        row = self.conn.execute(
            "SELECT listings_seen FROM runs WHERE kind = 'scrape' AND target = ? AND id < ?"
            " ORDER BY id DESC LIMIT 1",
            (target, before_id),
        ).fetchone()
        return int(row["listings_seen"]) if row else None

    # -- OCR cache -------------------------------------------------------
    def ocr_text(self, digest: str, backend: str) -> str | None:
        with self._lock:
            row = self.conn.execute(
                "SELECT text FROM ocr_cache WHERE digest = ? AND backend = ?",
                (digest, backend),
            ).fetchone()
        return row["text"] if row else None

    def save_ocr_text(self, digest: str, backend: str, text: str) -> None:
        with self._lock:
            self.conn.execute(
                "INSERT OR REPLACE INTO ocr_cache (digest, backend, text, created_at)"
                " VALUES (?,?,?,?)",
                (digest, backend, text, utcnow()),
            )
            self.conn.commit()

    # -- resumable crawls ------------------------------------------------
    def save_crawl(self, crawl_key: str, *, next_page: int) -> None:
        """Remember the first page an unfinished crawl still has to fetch."""
        self.conn.execute(
            "INSERT INTO crawls (crawl_key, next_page) VALUES (?,?)"
            " ON CONFLICT(crawl_key) DO UPDATE SET next_page = excluded.next_page",
            (crawl_key, max(1, int(next_page))),
        )
        self.conn.commit()

    def crawl_page(self, crawl_key: str) -> int | None:
        row = self.conn.execute(
            "SELECT next_page FROM crawls WHERE crawl_key = ?", (crawl_key,)
        ).fetchone()
        return int(row["next_page"]) if row else None

    def clear_crawl(self, crawl_key: str) -> None:
        """Forget a finished crawl and its retry queue."""
        self.conn.execute("DELETE FROM crawls WHERE crawl_key = ?", (crawl_key,))
        self.conn.execute("DELETE FROM crawl_failures WHERE crawl_key = ?", (crawl_key,))
        self.conn.commit()

    def record_failure(self, crawl_key: str, listing_id: str) -> None:
        """Queue a listing for another attempt on the next run of this crawl."""
        with self._lock:
            self.conn.execute(
                "INSERT OR IGNORE INTO crawl_failures (crawl_key, listing_id) VALUES (?,?)",
                (crawl_key, str(listing_id)),
            )
            self.conn.commit()

    def clear_failure(self, crawl_key: str, listing_id: str) -> None:
        with self._lock:
            self.conn.execute(
                "DELETE FROM crawl_failures WHERE crawl_key = ? AND listing_id = ?",
                (crawl_key, str(listing_id)),
            )
            self.conn.commit()

    def pending_failures(self, crawl_key: str) -> list[str]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT listing_id FROM crawl_failures WHERE crawl_key = ? ORDER BY listing_id",
                (crawl_key,),
            ).fetchall()
        return [row["listing_id"] for row in rows]

    def start_run(self, kind: str, target: str | None = None) -> int:
        cursor = self.conn.execute(
            "INSERT INTO runs (kind, target, started_at) VALUES (?,?,?)", (kind, target, utcnow())
        )
        self.conn.commit()
        return int(cursor.lastrowid)

    def finish_run(self, run_id: int, **stats) -> None:
        allowed = {
            "listings_seen", "listings_new", "price_changes", "sold_seen", "notes"
        }
        fields = {key: value for key, value in stats.items() if key in allowed}
        if fields:
            assignments = ", ".join(f"{key} = ?" for key in fields)
            self.conn.execute(
                f"UPDATE runs SET finished_at = ?, {assignments} WHERE id = ?",
                [utcnow(), *fields.values(), run_id],
            )
        else:
            self.conn.execute("UPDATE runs SET finished_at = ? WHERE id = ?", (utcnow(), run_id))
        self.conn.commit()

    # -- reads -----------------------------------------------------------
    def get_listing(self, listing_id: str) -> dict | None:
        row = self.conn.execute(
            "SELECT * FROM listings WHERE listing_id = ?", (str(listing_id),)
        ).fetchone()
        return dict(row) if row else None

    def price_history(self, listing_id: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT observed_at, price, price_amount, status, event,"
            " old_price, old_price_amount, old_status FROM price_history"
            " WHERE listing_id = ? ORDER BY observed_at",
            (str(listing_id),),
        ).fetchall()
        return [dict(row) for row in rows]

    def listing_history(self, listing_id: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT date, price, price_amount, event FROM listing_history"
            " WHERE listing_id = ? ORDER BY date",
            (str(listing_id),),
        ).fetchall()
        return [dict(row) for row in rows]

    def listings(self, *, active_only: bool = False, channel: str | None = None) -> list[dict]:
        clause = "WHERE 1=1"
        params: list[Any] = []
        if active_only:
            clause += " AND is_active = 1"
        if channel:
            clause += " AND channel = ?"
            params.append(channel)
        rows = self.conn.execute(f"SELECT * FROM listings {clause} ORDER BY last_seen DESC", params)
        return [dict(row) for row in rows.fetchall()]

    def listings_in_bbox(
        self,
        *,
        north: float,
        south: float,
        east: float,
        west: float,
        channel: str | None = None,
        active_only: bool = False,
        limit: int | None = None,
    ) -> list[dict]:
        """Listings with coordinates inside an inclusive lat/lon box.

        The predicate starts with ``latitude BETWEEN`` so SQLite can use
        ``idx_listings_geo`` instead of scanning the table.
        """
        if south > north or west > east:
            raise ValueError("south must not exceed north, and west must not exceed east")
        clause = "WHERE latitude BETWEEN ? AND ? AND longitude BETWEEN ? AND ?"
        params: list[Any] = [south, north, west, east]
        if active_only:
            clause += " AND is_active = 1"
        if channel:
            clause += " AND channel = ?"
            params.append(channel)
        sql = f"SELECT * FROM listings {clause} ORDER BY latitude, longitude"
        if limit is not None:
            sql += " LIMIT ?"
            params.append(limit)
        rows = self.conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]

    def sold(self, *, area: str | None = None, postcode: str | None = None) -> list[dict]:
        clause = "WHERE 1=1"
        params: list[Any] = []
        if area:
            clause += " AND area = ?"
            params.append(area)
        if postcode:
            clause += " AND postcode = ?"
            params.append(postcode)
        rows = self.conn.execute(
            f"SELECT * FROM sold_prices {clause} ORDER BY date_sold DESC", params
        )
        return [dict(row) for row in rows.fetchall()]

    def stats(self) -> dict:
        def scalar(sql: str, params: tuple = ()) -> Any:
            row = self.conn.execute(sql, params).fetchone()
            return row[0] if row else 0

        return {
            "listings_total": scalar("SELECT COUNT(*) FROM listings"),
            "listings_active": scalar("SELECT COUNT(*) FROM listings WHERE is_active = 1"),
            "listings_by_channel": {
                row["channel"] or "unknown": row["count"]
                for row in self.conn.execute(
                    "SELECT channel, COUNT(*) AS count FROM listings GROUP BY channel"
                )
            },
            "price_changes": scalar("SELECT COUNT(*) FROM price_history WHERE event = 'price_change'"),
            "with_floor_area": scalar(
                "SELECT COUNT(*) FROM listings WHERE size_sqft IS NOT NULL"
            ),
            "sold_records": scalar("SELECT COUNT(*) FROM sold_prices"),
            "media_files": scalar("SELECT COUNT(*) FROM media WHERE local_path IS NOT NULL"),
            "last_run": dict(
                self.conn.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 1").fetchone() or {}
            ),
        }

    # -- exports ---------------------------------------------------------
    def export_listings_csv(self, path: Path | str) -> Path:
        return _write_csv(self.listings(), Path(path))

    def export_sold_csv(self, path: Path | str) -> Path:
        return _write_csv(self.sold(), Path(path))

    def export_json(self, path: Path | str) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "generated_at": utcnow(),
            "listings": self.listings(),
            "sold_prices": self.sold(),
            "stats": self.stats(),
        }
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), "utf-8")
        return path

    def export_geojson(self, path: Path | str, *, what: str = "listings") -> Path:
        """Write a map-ready FeatureCollection; rows without coordinates are skipped."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        rows = self.sold() if what == "sold" else self.listings()
        features = []
        for row in rows:
            latitude, longitude = row.get("latitude"), row.get("longitude")
            if latitude is None or longitude is None:
                continue
            features.append(
                {
                    "type": "Feature",
                    "geometry": {
                        "type": "Point",
                        "coordinates": [float(longitude), float(latitude)],
                    },
                    "properties": {
                        key: value
                        for key, value in row.items()
                        if key not in {"latitude", "longitude"}
                    },
                }
            )
        payload = {"type": "FeatureCollection", "features": features}
        path.write_text(json.dumps(payload, ensure_ascii=False), "utf-8")
        return path

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()


def _write_csv(rows: list[dict], path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", "utf-8")
        return path
    columns: list[str] = []
    for row in rows:
        for key in row:
            if key not in columns:
                columns.append(key)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    return path
