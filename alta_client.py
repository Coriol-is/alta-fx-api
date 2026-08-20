# -*- coding: utf-8 -*-
"""Pure HTTP client for the Alta Banka exchange-rate list.

The rates on https://altabanka.rs/kursna-lista-2/ are rendered by the
wpDataTables WordPress plugin in server-side mode: the page itself contains
no data, only a per-day nonce. The data comes from a DataTables-protocol
POST to admin-ajax.php. Flow:

  1. GET the page, extract ``wdtNonceFrontendServerSide_1``.
  2. POST a DataTables request (11 declared columns) with that nonce.

The server applies its own default filter and returns only the most recent
kursna lista (one row per currency).

No Odoo imports here so the module can be tested standalone:

    python3 -m alta_fx.models.alta_client
"""

import re
from datetime import datetime

import requests

PAGE_URL = "https://altabanka.rs/kursna-lista-2/"
AJAX_URL = "https://altabanka.rs/wp-admin/admin-ajax.php?action=get_wdtable&table_id=1"
NONCE_RE = re.compile(r'wdtNonceFrontendServerSide_1"\s+value="([^"]+)"')
TIMEOUT = 30
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; OdooAltaFX/1.0)",
    "Referer": PAGE_URL,
    "X-Requested-With": "XMLHttpRequest",
}
# formula_1, DATUM, SIFVAL, OZNVAL, PARITET, IOTKHART, ISREDEN, IPRODHART,
# IOTKEFEKT, IPRODEFEKT — plus the hidden wdt_ID column the server expects.
N_COLUMNS = 11


def parse_sr_number(value):
    """Parse a Serbian-formatted number: '1.234,5678' -> 1234.5678"""
    return float(value.strip().replace(".", "").replace(",", "."))


def fetch_nonce(session):
    response = session.get(PAGE_URL, headers=HEADERS, timeout=TIMEOUT)
    response.raise_for_status()
    match = NONCE_RE.search(response.text)
    if not match:
        raise ValueError("Alta Banka: wpDataTables nonce not found on %s" % PAGE_URL)
    return match.group(1)


def fetch_rates(session=None):
    """Return the latest kursna lista as a list of dicts.

    Each dict: {'date': date, 'currency': 'EUR', 'unit': 1,
                'buy': float, 'middle': float, 'sell': float,
                'buy_cash': float, 'sell_cash': float}
    """
    session = session or requests.Session()
    nonce = fetch_nonce(session)

    params = {
        "draw": "1",
        "start": "0",
        "length": "100",
        "wdtNonce": nonce,
        "search[value]": "",
        "search[regex]": "false",
        "order[0][column]": "1",
        "order[0][dir]": "desc",
    }
    for i in range(N_COLUMNS):
        params["columns[%d][data]" % i] = str(i)
        params["columns[%d][name]" % i] = ""
        params["columns[%d][searchable]" % i] = "true"
        params["columns[%d][orderable]" % i] = "true"
        params["columns[%d][search][value]" % i] = ""
        params["columns[%d][search][regex]" % i] = "false"

    response = session.post(AJAX_URL, data=params, headers=HEADERS, timeout=TIMEOUT)
    response.raise_for_status()
    payload = response.json()
    rows = payload.get("data") or []
    if not rows:
        raise ValueError("Alta Banka: empty rate table (nonce expired or layout changed)")

    rates = []
    for row in rows:
        # [formula, DATUM, SIFVAL, OZNVAL, PARITET, buy, middle, sell, buy_cash, sell_cash]
        rates.append({
            "date": datetime.strptime(row[1], "%d/%m/%Y %H:%M").date(),
            "currency": row[3].strip().upper(),
            "unit": int(parse_sr_number(row[4])),
            "buy": parse_sr_number(row[5]),
            "middle": parse_sr_number(row[6]),
            "sell": parse_sr_number(row[7]),
            "buy_cash": parse_sr_number(row[8]),
            "sell_cash": parse_sr_number(row[9]),
        })

    # The endpoint returns only the current list, but guard against the
    # server-side filter ever widening: keep only the most recent date.
    latest = max(rate["date"] for rate in rates)
    return [rate for rate in rates if rate["date"] == latest]


NBS_DAY_URL = "https://kurs.resenje.org/api/v1/rates/%s"


def fetch_nbs_day(day, session=None):
    """Middle rates for one date from the NBS mirror kurs.resenje.org.

    Alta Banka's srednji kurs equals the official NBS middle rate exactly
    (verified: EUR 117.3594, USD 101.2767 on 2026-08-19), so NBS data is a
    valid source for backfilling *middle* rates. Buy/sell are Alta-specific
    and are not available historically.

    Returns a list of dicts:
      {'date': date, 'currency': 'EUR', 'unit': 1, 'middle': float}
    where 'date' is the list's validity start (date_from), so weekends
    resolve to the preceding published list and dedupe naturally.
    """
    session = session or requests.Session()
    response = session.get(NBS_DAY_URL % day.isoformat(), timeout=TIMEOUT)
    if response.status_code == 404:
        return []
    response.raise_for_status()
    rates = []
    for row in response.json().get("rates", []):
        middle = row.get("exchange_middle")
        if not middle:
            continue
        rates.append({
            "date": datetime.strptime(row["date_from"], "%Y-%m-%d").date(),
            "currency": row["code"].strip().upper(),
            "unit": int(row.get("parity") or 1),
            "middle": float(middle),
        })
    return rates


if __name__ == "__main__":
    for rate in fetch_rates():
        print(rate)
