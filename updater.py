# -*- coding: utf-8 -*-
"""Rate updater: fetches the Alta Banka list and upserts it into SQLite.

Runs once at startup, then every UPDATE_INTERVAL_MINUTES (default 15).
Intended as the `updater` service in docker-compose; the api container
only reads the database this process writes.
"""

import logging
import os

from apscheduler.schedulers.blocking import BlockingScheduler

import alta_client
import db

INTERVAL_MINUTES = int(os.environ.get("UPDATE_INTERVAL_MINUTES", "15"))

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("updater")


def update_rates():
    rates = alta_client.fetch_rates()
    written = db.upsert_rates(rates)
    log.info("stored %d rates for %s", written, rates[0]["date"].isoformat())


def main():
    log.info("db=%s interval=%dmin", db.DB_PATH, INTERVAL_MINUTES)
    try:
        update_rates()
    except Exception:
        log.exception("initial fetch failed; will retry on schedule")

    scheduler = BlockingScheduler()
    scheduler.add_job(update_rates, "interval", minutes=INTERVAL_MINUTES,
                      max_instances=1, coalesce=True)
    scheduler.start()


if __name__ == "__main__":
    main()
