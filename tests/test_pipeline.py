from datetime import UTC, date, datetime, timedelta

import boto3
import pytest
from moto import mock_aws

from aqi.cities import get_city
from aqi.db import apply_schema, connect, high_water_mark
from aqi.lake import list_dates, read_raw
from aqi.pipeline import PipelineError, backfill, run_city_range, run_daily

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


def fake_fetch(calls=None, hours=(0, 12)):
    def fetch(city, start, end):
        if calls is not None:
            calls.append((city.slug, start, end))
        times, n = [], 0
        d = start
        while d <= end:
            for h in hours:
                times.append(f"{d.isoformat()}T{h:02d}:00")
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


def count(conn, slug=None):
    q, args = "SELECT count(*) FROM raw.air_quality_hourly", ()
    if slug:
        q, args = q + " WHERE city = %s", (slug,)
    return conn.execute(q, args).fetchone()[0]


def test_idempotent_rerun(conn, s3):
    a, b = date(2025, 1, 1), date(2025, 1, 3)
    assert run_city_range(conn, s3, BUCKET, DELHI, a, b, fetch=fake_fetch()) == 6
    assert run_city_range(conn, s3, BUCKET, DELHI, a, b, fetch=fake_fetch()) == 6
    assert count(conn) == 6
    assert list_dates(s3, BUCKET, "delhi") == [date(2025, 1, d) for d in (1, 2, 3)]
    assert len(s3.list_objects_v2(Bucket=BUCKET)["Contents"]) == 3


def test_incremental_window(conn, s3):
    today = date(2025, 1, 20)
    calls = []
    run_daily(conn, s3, BUCKET, today, cities=[DELHI], fetch=fake_fetch(calls))
    assert calls == [("delhi", date(2025, 1, 13), today)]  # no hwm -> 7 days back
    assert high_water_mark(conn, "delhi") == datetime(2025, 1, 20, 12, tzinfo=UTC)

    calls.clear()
    run_daily(conn, s3, BUCKET, date(2025, 1, 22), cities=[DELHI], fetch=fake_fetch(calls))
    # the last loaded day (Jan 20) is re-fetched: its later hours were forecasts
    assert calls == [("delhi", date(2025, 1, 20), date(2025, 1, 22))]

    calls.clear()  # hwm is on `today`: that day is still re-fetched, not skipped
    report = run_daily(conn, s3, BUCKET, date(2025, 1, 22), cities=[DELHI], fetch=fake_fetch(calls))
    assert calls == [("delhi", date(2025, 1, 22), date(2025, 1, 22))]
    assert report.results[0].rows == 2


def test_daily_replaces_forecast_hours_of_last_day(conn, s3):
    """Hours loaded as forecast on day D must be overwritten by the next run."""
    d1, d2 = date(2025, 1, 20), date(2025, 1, 21)
    run_daily(conn, s3, BUCKET, d1, cities=[DELHI], fetch=fake_fetch())  # pm2_5 = 10.0

    def updated(city, start, end):
        payload = fake_fetch()(city, start, end)
        payload["hourly"]["pm2_5"] = [99.0] * len(payload["hourly"]["time"])
        return payload

    run_daily(conn, s3, BUCKET, d2, cities=[DELHI], fetch=updated)
    row = conn.execute(
        "SELECT pm2_5 FROM raw.air_quality_hourly WHERE city='delhi' AND observed_at = %s",
        (datetime(2025, 1, 20, 12, tzinfo=UTC),),
    ).fetchone()
    assert row[0] == 99.0
    assert count(conn) == 18  # Jan 13-21, two hours each: re-fetching Jan 20 adds no duplicates


def test_daily_skips_hours_that_have_not_started_yet(conn, s3):
    now = datetime(2025, 1, 20, 6, 30, tzinfo=UTC)  # fake_fetch has hours 00:00 and 12:00
    run_daily(conn, s3, BUCKET, now.date(), cities=[DELHI], fetch=fake_fetch(), now=now)
    assert high_water_mark(conn, "delhi") == datetime(2025, 1, 20, 0, tzinfo=UTC)
    assert count(conn) == 15  # Jan 13-19 two hours each + the 00:00 hour of Jan 20
    # the raw lake still holds the whole day as returned by the API
    assert len(read_raw(s3, BUCKET, "delhi", date(2025, 1, 20))["hourly"]["time"]) == 2


def test_failed_city_gets_one_more_attempt_after_the_others(conn, s3):
    good, calls = fake_fetch(), []

    def flaky_once(city, start, end):
        calls.append(city.slug)
        if city.slug == "delhi" and calls.count("delhi") == 1:
            raise RuntimeError("slow upstream")
        return good(city, start, end)

    report = backfill(
        conn, s3, BUCKET, date(2025, 3, 1), date(2025, 3, 1), cities=[DELHI, MUMBAI],
        fetch=flaky_once,
    )
    assert calls == ["delhi", "mumbai", "delhi"]  # retried after mumbai, not immediately
    assert [(r.city, r.status, r.rows) for r in report.results] == [
        ("delhi", "ok", 2),
        ("mumbai", "ok", 2),
    ]


def test_daily_removes_forecast_rows_loaded_earlier(conn, s3):
    day = date(2025, 1, 20)
    run_daily(conn, s3, BUCKET, day, cities=[DELHI], fetch=fake_fetch())  # loads 00:00 + 12:00
    assert high_water_mark(conn, "delhi") == datetime(2025, 1, 20, 12, tzinfo=UTC)

    now = datetime(2025, 1, 20, 6, 30, tzinfo=UTC)
    run_daily(conn, s3, BUCKET, day, cities=[DELHI], fetch=fake_fetch(), now=now)
    assert high_water_mark(conn, "delhi") == datetime(2025, 1, 20, 0, tzinfo=UTC)


def test_backfill(conn, s3):
    report = backfill(
        conn, s3, BUCKET, date(2025, 2, 1), date(2025, 2, 2), cities=[DELHI, MUMBAI],
        fetch=fake_fetch(),
    )
    assert [(r.city, r.status, r.rows) for r in report.results] == [
        ("delhi", "ok", 4),
        ("mumbai", "ok", 4),
    ]
    assert count(conn) == 8
    assert list_dates(s3, BUCKET, "mumbai") == [date(2025, 2, 1), date(2025, 2, 2)]


def test_partial_failure(conn, s3):
    good = fake_fetch()

    def flaky(city, start, end):
        if city.slug == "delhi":
            raise RuntimeError("boom")
        return good(city, start, end)

    with pytest.raises(PipelineError) as exc:
        backfill(
            conn, s3, BUCKET, date(2025, 3, 1), date(2025, 3, 1), cities=[DELHI, MUMBAI],
            fetch=flaky,
        )
    results = {r.city: r for r in exc.value.report.results}
    assert results["delhi"].status == "failed" and "boom" in results["delhi"].error
    assert results["mumbai"].status == "ok" and results["mumbai"].rows == 2
    assert count(conn, "mumbai") == 2 and count(conn, "delhi") == 0
