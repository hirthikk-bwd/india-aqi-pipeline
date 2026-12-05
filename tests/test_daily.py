"""The scheduled entry point: `python -m aqi.daily` (daily run) and `--backfill START END`."""

from datetime import date, timedelta

import boto3
import pytest
from moto import mock_aws

from aqi import daily
from aqi.cities import CITIES
from aqi.db import connect
from aqi.lake import list_dates

BUCKET = "aqi-test"
TODAY = date(2026, 12, 5)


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
def env(pg_url):
    return {"DATABASE_URL": pg_url, "S3_BUCKET": BUCKET}


@pytest.fixture(autouse=True)
def fresh_db(pg_url):
    """Start each test with no raw schema at all: the entry point must create it."""
    with connect(pg_url) as c:
        c.execute("DROP SCHEMA IF EXISTS raw CASCADE")
        c.commit()


def fetch_for(failing=()):
    def fetch(city, start, end):
        if city.slug in failing:
            raise RuntimeError("upstream down")
        times, d = [], start
        while d <= end:
            times.append(f"{d.isoformat()}T00:00")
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


def count_rows(url, city=None):
    with connect(url) as c:
        sql = "SELECT count(*) FROM raw.air_quality_hourly"
        if city:
            return c.execute(sql + " WHERE city = %s", (city,)).fetchone()[0]
        return c.execute(sql).fetchone()[0]


def test_daily_creates_schema_loads_every_city_and_exits_zero(s3, env, pg_url):
    code = daily.main([], env=env, fetch=fetch_for(), today=TODAY)
    assert code == 0
    # 7-day default lookback on an empty database: 8 dates (today-7 .. today), 1 row each
    assert count_rows(pg_url) == len(CITIES) * 8
    assert len(list_dates(s3, BUCKET, "delhi")) == 8


def test_second_daily_run_adds_nothing_new_for_the_same_day(s3, env, pg_url):
    daily.main([], env=env, fetch=fetch_for(), today=TODAY)
    before = count_rows(pg_url)
    assert daily.main([], env=env, fetch=fetch_for(), today=TODAY) == 0
    assert count_rows(pg_url) == before


def test_backfill_loads_exactly_the_requested_range(s3, env, pg_url):
    code = daily.main(
        ["--backfill", "2026-01-01", "2026-01-03"], env=env, fetch=fetch_for(), today=TODAY
    )
    assert code == 0
    assert count_rows(pg_url, "delhi") == 3


def test_one_failing_city_gives_exit_code_1_and_others_still_load(s3, env, pg_url, capsys):
    code = daily.main([], env=env, fetch=fetch_for(failing={"delhi"}), today=TODAY)
    assert code == 1
    assert "delhi" in capsys.readouterr().err
    assert count_rows(pg_url, "mumbai") == 8
    assert count_rows(pg_url, "delhi") == 0


def test_backfill_rejects_an_end_before_the_start(env):
    with pytest.raises(SystemExit) as exc:
        daily.main(["--backfill", "2026-01-05", "2026-01-01"], env=env, today=TODAY)
    assert exc.value.code != 0
