"""Scheduled entry point: `python -m aqi.daily` (daily run) or `--backfill START END`.

Applies the (idempotent) raw schema, runs the pipeline for every city, prints one line per
city, and exits 1 if any city failed so a scheduler (GitHub Actions) marks the run red.
Configuration comes from environment variables (see aqi/settings.py).
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, date, datetime

from aqi.db import apply_schema, connect
from aqi.extract import fetch_city_raw
from aqi.lake import make_client
from aqi.pipeline import PipelineError, RunReport, backfill, run_daily
from aqi.settings import load_settings


def _iso_date(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a YYYY-MM-DD date: {text!r}") from None


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m aqi.daily", description=__doc__)
    p.add_argument(
        "--backfill",
        nargs=2,
        type=_iso_date,
        metavar=("START", "END"),
        help="load this inclusive UTC date range instead of the incremental daily run",
    )
    return p


def _print_report(report: RunReport) -> None:
    for r in report.results:
        line = f"{r.city}: {r.status} rows={r.rows} in {r.seconds:.1f}s"
        print(line if r.status == "ok" else f"{line} error={r.error}", file=sys.stderr)


def main(
    argv: Sequence[str] | None = None,
    *,
    env: Mapping[str, str] = os.environ,
    fetch: Callable = fetch_city_raw,
    today: date | None = None,
    now: datetime | None = None,
) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    now = now or datetime.now(UTC)
    if args.backfill and args.backfill[0] > args.backfill[1]:
        parser.error("--backfill START must not be after END")
    if args.backfill and args.backfill[1] > now.date():
        parser.error("--backfill END must not be after today (UTC): those hours are forecasts")

    settings = load_settings(env)
    today = today or now.date()
    s3 = make_client(settings)
    conn = connect(settings.database_url)
    try:
        apply_schema(conn)
        try:
            if args.backfill:
                start, end = args.backfill
                report = backfill(
                    conn, s3, settings.s3_bucket, start, end, fetch=fetch, until=now
                )
            else:
                report = run_daily(
                    conn, s3, settings.s3_bucket, today, fetch=fetch, now=now
                )
        except PipelineError as e:
            report = e.report
            _print_report(report)
            return 1
        _print_report(report)
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
