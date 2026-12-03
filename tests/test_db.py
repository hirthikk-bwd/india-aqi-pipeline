from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from aqi import db

T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)


def row(city, hour, pm2_5=10.0, us_aqi=40):
    return {
        "city": city,
        "observed_at": T0 + timedelta(hours=hour),
        "pm2_5": pm2_5,
        "pm10": 20.0,
        "no2": None,
        "o3": 5.0,
        "us_aqi": us_aqi,
    }


@pytest.fixture()
def conn(pg_url):
    with db.connect(pg_url) as c:
        db.apply_schema(c)
        c.execute("TRUNCATE raw.air_quality_hourly")
        c.commit()
        yield c


def count(conn):
    return conn.execute("SELECT count(*) FROM raw.air_quality_hourly").fetchone()[0]


def test_schema_twice_ok(conn):
    db.apply_schema(conn)
    db.apply_schema(conn)


def test_load_twice_one_row_each(conn):
    rows = [row("delhi", 0), row("delhi", 1)]
    assert db.load_rows(conn, rows) == 2
    assert db.load_rows(conn, rows) == 2
    assert count(conn) == 2


def test_upsert_updates_values(conn):
    db.load_rows(conn, [row("delhi", 0, pm2_5=10.0, us_aqi=40)])
    db.load_rows(conn, [row("delhi", 0, pm2_5=99.0, us_aqi=170)])
    assert conn.execute("SELECT pm2_5, us_aqi FROM raw.air_quality_hourly").fetchall() == [
        (99.0, 170)
    ]


def test_load_empty(conn):
    assert db.load_rows(conn, []) == 0


def test_high_water_mark_per_city(conn):
    assert db.high_water_mark(conn, "delhi") is None
    db.load_rows(conn, [row("delhi", 0), row("delhi", 5), row("pune", 2)])
    assert db.high_water_mark(conn, "delhi") == T0 + timedelta(hours=5)
    assert db.high_water_mark(conn, "pune") == T0 + timedelta(hours=2)
    assert db.high_water_mark(conn, "patna") is None
