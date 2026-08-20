# alta-fx-api

Standalone FX-rate service for Alta Banka (Serbia). Two containers:

- **updater** — scrapes the official kursna lista from
  [altabanka.rs](https://altabanka.rs/kursna-lista-2/) at startup and every
  15 minutes, storing one row per (date, currency) in SQLite, so history
  accumulates over time.
- **api** — read-only FastAPI service over that database; never talks to
  the bank itself.

The scraper (`alta_client.py`) talks to the bank's wpDataTables backend:
GET the page for the daily nonce, then a DataTables POST to
`admin-ajax.php` — no browser, no HTML table parsing.

## Run

```bash
docker compose up --build
```

or without Docker (two processes, shared SQLite file):

```bash
pip install -r requirements.txt
RATES_DB=./rates.db python updater.py &
RATES_DB=./rates.db uvicorn app:app --host 0.0.0.0 --port 8080
```

Configuration (environment):

- `RATES_DB` — SQLite path (default `/data/rates.db`)
- `UPDATE_INTERVAL_MINUTES` — updater fetch interval (default `15`)

## Endpoints

- `GET /rates` — JSON, base RSD, latest list, all five published rates per
  currency (buy/middle/sell devize + buy/sell efektiva) with quote parity
  (JPY per 100). `?date=YYYY-MM-DD` returns a stored historical list
  (404 if that date isn't stored).
- `GET /rates/history` — full stored history; optional filters
  `currency=EUR`, `from=YYYY-MM-DD`, `to=YYYY-MM-DD`.
- `GET /eurofxref-daily.xml` — European Central Bank `eurofxref-daily.xml`
  format, base EUR: cross rates computed from Alta middle rates, **plus an
  RSD line** the real ECB feed lacks. Drop-in replacement for any
  ECB-format consumer.
- `GET /health`

Until the updater's first successful fetch, `/rates` and the XML feed
return 503.

## Pointing Odoo at this service

Install the `alta_fx` Odoo module from
[`Coriol-is/rs-fxrate-odoo`](https://github.com/Coriol-is/rs-fxrate-odoo)
(branch `19.0`, clone `ssh://git@github.com/Coriol-is/rs-fxrate-odoo`)
and set the system parameter

```
alta_fx.ecb_url = https://<this-service>/eurofxref-daily.xml
```

then choose *European Central Bank* as the currency provider in Automatic
Currency Rates. Works for RSD-based companies because of the extra RSD line.
