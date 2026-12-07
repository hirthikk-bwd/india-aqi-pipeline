"""Orchestration: extract -> lake -> load, as plain testable functions (see docs/design.md)."""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

from aqi.cities import CITIES, City
from aqi.db import delete_after, high_water_mark, load_rows
from aqi.extract import VARIABLES, fetch_city_raw
from aqi.lake import write_raw

DEFAULT_LOOKBACK_DAYS = 7


class PipelineError(Exception):
    pass


@dataclass
class CityResult:
    city: str
    status: str  # "ok" | "failed"
    rows: int = 0
    error: str | None = None
    seconds: float = 0.0


@dataclass
class RunReport:
    results: list[CityResult] = field(default_factory=list)

    @property
    def failed(self) -> list[CityResult]:
        return [r for r in self.results if r.status == "failed"]


def _days(start: date, end: date):
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


def _slice(payload: dict, day: date) -> dict:
    """The payload restricted to the hours of one UTC date."""
    hourly = payload["hourly"]
    keep = [i for i, t in enumerate(hourly["time"]) if t.startswith(day.isoformat())]
    return {**payload, "hourly": {k: [v[i] for i in keep] for k, v in hourly.items()}}


def _rows(city: City, payload: dict, until: datetime | None = None) -> list[dict]:
    """Rows for every hour in the payload; with `until`, only hours that have started by then.

    Open-Meteo returns a whole day, including hours that have not happened yet (model forecasts).
    """
    hourly = payload["hourly"]
    rows = [
        {
            "city": city.slug,
            "observed_at": datetime.fromisoformat(t).replace(tzinfo=UTC),
            **{out: hourly[api][i] for api, out in VARIABLES.items()},
        }
        for i, t in enumerate(hourly["time"])
    ]
    return [r for r in rows if until is None or r["observed_at"] <= until]


def run_city_range(
    conn,
    s3,
    bucket,
    city: City,
    start: date,
    end: date,
    fetch=fetch_city_raw,
    until: datetime | None = None,
) -> int:
    """Fetch [start, end], land each date in the lake, upsert rows. Returns rows written.

    The lake keeps the raw payload; `until` only limits which hours are loaded into Postgres.
    """
    if start > end:
        return 0
    payload = fetch(city, start, end)
    written = 0
    for day in _days(start, end):
        part = _slice(payload, day)
        if not part["hourly"]["time"]:
            continue
        write_raw(s3, bucket, city.slug, day, part)
        written += load_rows(conn, _rows(city, part, until))
    return written


def _run(conn, s3, bucket, cities, window, fetch, until=None) -> RunReport:
    def attempt(city: City) -> CityResult:
        began = time.monotonic()
        try:
            start, end = window(city)
            rows = run_city_range(conn, s3, bucket, city, start, end, fetch=fetch, until=until)
            return CityResult(city.slug, "ok", rows, seconds=time.monotonic() - began)
        except Exception as e:  # one city failing must not stop the others
            conn.rollback()
            error = f"{type(e).__name__}: {e}"
            return CityResult(city.slug, "failed", 0, error, time.monotonic() - began)

    report = RunReport(results=[attempt(city) for city in cities])
    # A slow upstream often recovers within minutes: give each failed city one more try now
    # that the others are done, instead of waiting for tomorrow's run.
    by_slug = {c.slug: c for c in cities}
    for i, result in enumerate(report.results):
        if result.status == "failed":
            report.results[i] = attempt(by_slug[result.city])
    if report.failed:
        names = ", ".join(r.city for r in report.failed)
        err = PipelineError(f"{len(report.failed)} city run(s) failed: {names}")
        err.report = report
        raise err
    return report


def run_daily(
    conn,
    s3,
    bucket,
    today: date,
    cities=CITIES,
    fetch=fetch_city_raw,
    now: datetime | None = None,
) -> RunReport:
    """Incremental run. With `now`, hours after it (forecasts) are not loaded, and any already
    loaded are removed first so they cannot linger as if observed."""
    if now is not None:
        delete_after(conn, now)

    def window(city: City):
        hwm = high_water_mark(conn, city.slug)
        # Re-fetch the last loaded day (not the day after): Open-Meteo returns a full day, so
        # hours loaded earlier that day were forecasts. The upsert replaces them.
        start = (
            hwm.astimezone(UTC).date()
            if hwm
            else today - timedelta(days=DEFAULT_LOOKBACK_DAYS)
        )
        return min(start, today), today

    return _run(conn, s3, bucket, cities, window, fetch, until=now)


def backfill(
    conn, s3, bucket, start: date, end: date, cities=CITIES, fetch=fetch_city_raw
) -> RunReport:
    return _run(conn, s3, bucket, cities, lambda _c: (start, end), fetch)
