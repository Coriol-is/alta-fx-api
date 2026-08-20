# -*- coding: utf-8 -*-
"""SQLite storage for Alta Banka rates.

One row per (date, currency); the updater upserts, so re-fetching the same
day's list overwrites in place. WAL mode lets the api container read while
the updater writes without lock errors.

Dates are stored and returned as ISO strings ('YYYY-MM-DD').
"""

import os
import sqlite3
from datetime import date, datetime, timezone

DB_PATH = os.environ.get("RATES_DB", "/data/rates.db")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS rates (
    date       TEXT    NOT NULL,
    currency   TEXT    NOT NULL,
    unit       INTEGER NOT NULL,
    buy        REAL,
    middle     REAL,
    sell       REAL,
    buy_cash   REAL,
    sell_cash  REAL,
    fetched_at TEXT    NOT NULL,
    PRIMARY KEY (date, currency)
)
"""

_UPSERT = """
INSERT INTO rates (date, currency, unit, buy, middle, sell,
                   buy_cash, sell_cash, fetched_at)
VALUES (:date, :currency, :unit, :buy, :middle, :sell,
        :buy_cash, :sell_cash, :fetched_at)
ON CONFLICT (date, currency) DO UPDATE SET
    unit = excluded.unit,
    buy = excluded.buy,
    middle = excluded.middle,
    sell = excluded.sell,
    buy_cash = excluded.buy_cash,
    sell_cash = excluded.sell_cash,
    fetched_at = excluded.fetched_at
"""


def connect():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(_SCHEMA)
    return conn


def _iso(value):
    return value.isoformat() if isinstance(value, date) else str(value)


def upsert_rates(rates):
    """Insert or update a batch of rate dicts (alta_client.fetch_rates shape).

    Missing per-rate keys (e.g. NBS backfill rows without buy/sell) land as
    NULL. Returns the number of rows written.
    """
    fetched_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    rows = [{
        "date": _iso(rate["date"]),
        "currency": rate["currency"],
        "unit": rate["unit"],
        "buy": rate.get("buy"),
        "middle": rate.get("middle"),
        "sell": rate.get("sell"),
        "buy_cash": rate.get("buy_cash"),
        "sell_cash": rate.get("sell_cash"),
        "fetched_at": fetched_at,
    } for rate in rates]
    with connect() as conn:
        conn.executemany(_UPSERT, rows)
    return len(rows)


def latest_rates():
    """All rates for the most recent stored date ([] if the DB is empty)."""
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM rates"
            " WHERE date = (SELECT MAX(date) FROM rates)"
            " ORDER BY currency"
        ).fetchall()
    return [dict(row) for row in rows]


def rates_for_date(day):
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM rates WHERE date = ? ORDER BY currency",
            (_iso(day),),
        ).fetchall()
    return [dict(row) for row in rows]


def history(currency=None, date_from=None, date_to=None):
    query = "SELECT * FROM rates WHERE 1=1"
    params = []
    if currency:
        query += " AND currency = ?"
        params.append(currency.strip().upper())
    if date_from:
        query += " AND date >= ?"
        params.append(_iso(date_from))
    if date_to:
        query += " AND date <= ?"
        params.append(_iso(date_to))
    query += " ORDER BY date, currency"
    with connect() as conn:
        rows = conn.execute(query, params).fetchall()
    return [dict(row) for row in rows]
