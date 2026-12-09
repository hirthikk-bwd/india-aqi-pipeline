"""Edge cases from the Opus review (A1-A3, A9): backfill and daily never load forecast hours,
the retry has a time budget, a dead DB connection is survived, and the delete/boundary rules hold.
"""

from datetime import UTC, date, datetime, timedelta

import boto3
import pytest
from moto import mock_aws

from aqi import daily
from aqi.cities import get_city
from aqi.db import apply_schema, connect, high_water_mark
from aqi.pipeline import PipelineError, backfill, run_daily

BUCKET = "aqi-test"
DELHI, MUMBAI = get_city("delhi"), get_city("mumbai")


@pytest.fixture
def s3(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    with mock_aws():
        client = boto3.client("s3", region_name="ap-south-1")
        client.create_bucket(
            Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": "ap-south-1"}
        )
        yield client


@pytest.fixture
def conn(pg_url):
    c = connect(pg_url)
    apply_schema(c)
    c.execute("TRUNCATE raw.air_quality_hourly")
    c.commit()
    yield c
    c.close()


@pytest.fixture
def env(pg_url):
    """CLI settings on a database with no raw schema at all: the entry point must create it."""
    with connect(pg_url) as c:
        c.execute("DROP SCHEMA IF EXISTS raw CASCADE")
        c.commit()
    return {"DATABASE_URL": pg_url, "S3_BUCKET": BUCKET}


def fake_fetch(calls=None, hours=(0, 12)):
    """Whole days of hourly values, like Open-Meteo: includes hours that have not happened."""

    def fetch(city, start, end):
        if calls is not None:
            calls.append((city.slug, start, end))
        times, d = [], start
        while d <= end:
            times += [f"{d.isoformat()}T{h:02d}:00" for h in hours]
            d += timedelta(days=1)
        n = len(times)
        return {
            "hourly": {
                "time": times,
                "pm2_5": [10.0] * n,
                "pm10": [20.0] * n,
                "nitrogen_dioxide": [None] * n,
                "ozone": [30.0] * n,
                "us_aqi": [50] * n,
            }
        }

    return fetch


def empty_fetch(city, start, end):
    """The API answered but had no hours: nothing can be re-loaded."""
    keys = ("time", "pm2_5", "pm10", "nitrogen_dioxide", "ozone", "us_aqi")
    return {"hourly": {k: [] for k in keys}}


def rows_of(conn, city=None):
    sql = "SELECT city, observed_at FROM raw.air_quality_hourly"
    if city:
        return conn.execute(sql + " WHERE city = %s ORDER BY observed_at", (city,)).fetchall()
    return conn.execute(sql + " ORDER BY city, observed_at").fetchall()


class FakeConn:
    """Enough of a connection for runs where every fetch fails before the DB is touched."""

    def __init__(self, rollback_error=None):
        self.rollback_error = rollback_error
        self.rollbacks = 0

    def rollback(self):
        self.rollbacks += 1
        if self.rollback_error:
            raise self.rollback_error


def always_failing(calls, only=None):
    def fetch(city, start, end):
        calls.append(city.slug)
        if only is None or city.slug in only:
            raise RuntimeError(f"upstream down #{calls.count(city.slug)}")
        return fake_fetch()(city, start, end)

    return fetch


def stepping_clock(*values):
    """A clock returning the given readings in turn, then the last one forever."""
    readings = list(values)

    def clock():
        return readings.pop(0) if len(readings) > 1 else readings[0]

    return clock


# ---------------------------------------------------------------- A1: backfill and forecasts


def test_backfill_loads_only_hours_that_have_started(conn, s3):
    now = datetime(2025, 1, 20, 6, 30, tzinfo=UTC)
    backfill(
        conn, s3, BUCKET, date(2025, 1, 19), date(2025, 1, 20), cities=[DELHI],
        fetch=fake_fetch(), until=now,
    )
    assert [r[1] for r in rows_of(conn)] == [
        datetime(2025, 1, 19, 0, tzinfo=UTC),
        datetime(2025, 1, 19, 12, tzinfo=UTC),
        datetime(2025, 1, 20, 0, tzinfo=UTC),  # 12:00 has not started at 06:30
    ]


def test_cli_backfill_ending_after_today_is_rejected_before_any_fetch():
    spy = []
    now = datetime(2025, 1, 20, 6, 30, tzinfo=UTC)
    with pytest.raises(SystemExit) as exc:
        daily.main(
            ["--backfill", "2025-01-20", "2025-01-21"], env={}, fetch=always_failing(spy), now=now
        )
    assert exc.value.code == 2
    assert spy == []


def test_cli_backfill_ending_today_is_allowed_and_skips_future_hours(s3, env, pg_url):
    now = datetime(2025, 1, 20, 6, 30, tzinfo=UTC)
    code = daily.main(
        ["--backfill", "2025-01-20", "2025-01-20"], env=env, fetch=fake_fetch(), now=now
    )
    assert code == 0
    with connect(pg_url) as c:
        assert rows_of(c, "delhi") == [("delhi", datetime(2025, 1, 20, 0, tzinfo=UTC))]


def test_cli_daily_run_does_not_load_hours_after_the_injected_now(s3, env, pg_url):
    now = datetime(2025, 1, 20, 6, 30, tzinfo=UTC)
    assert daily.main([], env=env, fetch=fake_fetch(), now=now) == 0
    with connect(pg_url) as c:
        assert c.execute(
            "SELECT count(*) FROM raw.air_quality_hourly WHERE observed_at > %s", (now,)
        ).fetchone()[0] == 0
        # 7 whole days of 2 hours, plus the 00:00 hour of the 20th, for each city
        assert rows_of(c, "delhi")[-1][1] == datetime(2025, 1, 20, 0, tzinfo=UTC)
        assert len(rows_of(c, "delhi")) == 7 * 2 + 1


# ---------------------------------------------------------------- A2: retry budget


def test_a_failed_city_is_not_retried_once_the_run_budget_is_used():
    calls = []
    conn = FakeConn()
    with pytest.raises(PipelineError) as exc:
        backfill(
            conn, None, BUCKET, date(2025, 1, 1), date(2025, 1, 1), cities=[DELHI, MUMBAI],
            fetch=always_failing(calls, only={"delhi"}), clock=stepping_clock(0, 1000),
        )
    assert calls == ["delhi", "mumbai"]  # delhi was not tried a second time
    delhi = exc.value.report.results[0]
    assert "not retried" in delhi.error and "900" in delhi.error


def test_a_failed_city_is_retried_while_the_run_budget_remains():
    calls = []
    with pytest.raises(PipelineError):
        backfill(
            FakeConn(), None, BUCKET, date(2025, 1, 1), date(2025, 1, 1), cities=[DELHI],
            fetch=always_failing(calls), clock=stepping_clock(0, 10),
        )
    assert calls == ["delhi", "delhi"]


# ---------------------------------------------------------------- A3: both errors, dead DB


def test_a_city_that_fails_twice_is_tried_exactly_twice_and_keeps_both_errors():
    calls = []
    with pytest.raises(PipelineError) as exc:
        backfill(
            FakeConn(), None, BUCKET, date(2025, 1, 1), date(2025, 1, 1), cities=[DELHI],
            fetch=always_failing(calls),
        )
    assert calls == ["delhi", "delhi"]
    error = exc.value.report.results[0].error
    assert "upstream down #2" in error and "first attempt" in error and "upstream down #1" in error


def test_a_dead_database_connection_ends_the_run_with_a_complete_report():
    calls = []
    conn = FakeConn(rollback_error=RuntimeError("server closed the connection"))
    with pytest.raises(PipelineError) as exc:
        backfill(
            conn, None, BUCKET, date(2025, 1, 1), date(2025, 1, 1), cities=[DELHI, MUMBAI],
            fetch=always_failing(calls, only={"delhi"}),
        )
    first, second = exc.value.report.results
    assert calls == ["delhi"]  # no retry, and mumbai was never attempted
    assert first.status == "failed" and "connection lost" in first.error
    assert second.status == "failed" and "not attempted" in second.error


# ---------------------------------------------------------------- A4: delete and boundary


def test_daily_deletes_only_rows_after_now_for_every_city(conn, s3):
    hours = (0, 6, 12, 18)
    day = date(2025, 1, 20)
    run_daily(conn, s3, BUCKET, day, cities=[DELHI, MUMBAI], fetch=fake_fetch(hours=hours))
    assert len(rows_of(conn, "delhi")) == 8 * 4  # Jan 13-20, 4 hours a day

    now = datetime(2025, 1, 20, 12, 0, tzinfo=UTC)
    # the API now returns nothing, so what is left is exactly what the delete kept
    run_daily(conn, s3, BUCKET, day, cities=[DELHI, MUMBAI], fetch=empty_fetch, now=now)

    for city in ("delhi", "mumbai"):
        kept = [r[1] for r in rows_of(conn, city)]
        assert len(kept) == 8 * 4 - 1
        assert max(kept) == now  # the 12:00 row (not after now) survives
        assert all(t <= now for t in kept)


def test_an_hour_exactly_at_now_is_loaded(conn, s3):
    now = datetime(2025, 1, 20, 12, 0, tzinfo=UTC)
    run_daily(conn, s3, BUCKET, now.date(), cities=[DELHI], fetch=fake_fetch(), now=now)
    assert high_water_mark(conn, "delhi") == now
