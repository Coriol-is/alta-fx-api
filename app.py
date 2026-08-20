# -*- coding: utf-8 -*-
"""Alta Banka FX rate API (read-only).

Serves rates from the SQLite database maintained by updater.py — this
process never talks to altabanka.rs itself.

  GET /rates                  latest list (JSON, base RSD)
  GET /rates?date=YYYY-MM-DD  list for a stored date
  GET /rates/history          stored history; optional currency/from/to
  GET /eurofxref-daily.xml    ECB eurofxref-daily.xml format, base EUR,
                              cross rates from Alta middle rates plus an
                              RSD line the real ECB feed lacks
  GET /health

Run:  uvicorn app:app --host 0.0.0.0 --port 8080
"""

from datetime import date

from fastapi import FastAPI, Query
from fastapi.responses import JSONResponse, Response

import db

app = FastAPI(title="Alta Banka FX", version="2.0")

_NOT_READY = JSONResponse({"error": "no rates stored yet"}, status_code=503)


def _rates_payload(rates):
    return {
        "date": rates[0]["date"],
        "base": "RSD",
        "source": "Alta Banka (altabanka.rs)",
        "rates": rates,
    }


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/rates")
def rates_json(day: date | None = Query(None, alias="date")):
    rates = db.rates_for_date(day) if day else db.latest_rates()
    if not rates:
        if day:
            return JSONResponse({"error": "no rates for %s" % day.isoformat()},
                                status_code=404)
        return _NOT_READY
    return JSONResponse(_rates_payload(rates))


@app.get("/rates/history")
def rates_history(currency: str | None = None,
                  date_from: date | None = Query(None, alias="from"),
                  date_to: date | None = Query(None, alias="to")):
    rates = db.history(currency=currency, date_from=date_from, date_to=date_to)
    return JSONResponse({
        "base": "RSD",
        "source": "Alta Banka (altabanka.rs)",
        "count": len(rates),
        "rates": rates,
    })


@app.get("/eurofxref-daily.xml")
def eurofxref_daily():
    rates = db.latest_rates()
    if not rates:
        return _NOT_READY
    by_code = {rate["currency"]: rate for rate in rates}
    eur = by_code.get("EUR")
    if eur is None or not eur["middle"]:
        return JSONResponse({"error": "EUR rate missing from Alta list"},
                            status_code=502)

    # ECB semantics: 1 EUR = rate units of the quoted currency.
    # Alta quotes middle as RSD per `unit` units, so:
    #   currency_per_eur = middle_EUR / (middle_cur / unit_cur)
    eur_in_rsd = eur["middle"] / eur["unit"]
    cubes = ['\t\t\t<Cube currency="RSD" rate="%.6f"/>' % eur_in_rsd]
    for code in sorted(by_code):
        rate = by_code[code]
        if code == "EUR" or not rate["middle"]:
            continue
        value = eur_in_rsd / (rate["middle"] / rate["unit"])
        cubes.append('\t\t\t<Cube currency="%s" rate="%.6f"/>' % (code, value))

    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<gesmes:Envelope'
        ' xmlns:gesmes="http://www.gesmes.org/xml/2002-08-01"'
        ' xmlns="http://www.ecb.int/vocabulary/2002-08-01/eurofxref">\n'
        "\t<gesmes:subject>Reference rates</gesmes:subject>\n"
        "\t<gesmes:Sender>\n"
        "\t\t<gesmes:name>Alta Banka middle rates (altabanka.rs)</gesmes:name>\n"
        "\t</gesmes:Sender>\n"
        "\t<Cube>\n"
        '\t\t<Cube time="%s">\n'
        "%s\n"
        "\t\t</Cube>\n"
        "\t</Cube>\n"
        "</gesmes:Envelope>\n"
        % (rates[0]["date"], "\n".join(cubes))
    )
    return Response(content=xml, media_type="application/xml")
