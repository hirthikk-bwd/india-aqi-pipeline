import os
import subprocess
import sys
from pathlib import Path

import psycopg
import pytest
from psycopg.conninfo import conninfo_to_dict

ROOT = Path(__file__).resolve().parent.parent
INSERT = (
    "INSERT INTO raw.air_quality_hourly (city, observed_at, pm2_5, pm10, no2, o3, us_aqi) "
    "VALUES (%s, %s, %s, %s, %s, %s, %s)"
)
ROWS = [
    ("tcity", "2026-01-01T00:00:00Z", 10, 20, 1, 2, 40),
    ("tcity", "2026-01-01T01:00:00Z", 30, 40, 1, 2, 120),
    ("tcity", "2026-01-01T02:00:00Z", None, None, None, None, 500),  # all-null: dropped
    ("tcity", "2026-01-02T00:00:00Z", 50, 60, 1, 2, 80),
]


@pytest.fixture
def db(pg_url):
    with psycopg.connect(pg_url, autocommit=True) as conn:
        conn.execute((ROOT / "sql" / "001_schema.sql").read_text())
        conn.execute("TRUNCATE raw.air_quality_hourly")
        conn.cursor().executemany(INSERT, ROWS)
        yield conn
        conn.execute("TRUNCATE raw.air_quality_hourly")
        conn.execute("DROP SCHEMA IF EXISTS staging CASCADE")
        conn.execute("DROP SCHEMA IF EXISTS marts CASCADE")


def dbt_build(pg_url, tmp_path):
    u = conninfo_to_dict(pg_url)
    env = {
        **os.environ,
        "AQI_PG_HOST": u["host"],
        "AQI_PG_PORT": str(u.get("port", 5432)),
        "AQI_PG_USER": u["user"],
        "AQI_PG_DB": u["dbname"],
    }
    if u.get("password"):
        env["AQI_PG_PASSWORD"] = u["password"]
    cmd = [sys.executable, "-m", "dbt.cli.main", "build", "--project-dir", "dbt_project",
           "--profiles-dir", "dbt_project", "--target-path", str(tmp_path / "target")]
    return subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True)


def test_build_and_mart(db, pg_url, tmp_path):
    r = dbt_build(pg_url, tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    rows = db.execute(
        "SELECT date::text, avg_pm2_5, max_pm2_5, avg_pm10, hours_reported, worst_us_aqi, "
        "aqi_category FROM marts.mart_city_daily WHERE city='tcity' ORDER BY date"
    ).fetchall()
    assert rows == [
        ("2026-01-01", 20, 30, 30, 2, 120, "Unhealthy for Sensitive Groups"),
        ("2026-01-02", 50, 50, 60, 1, 80, "Moderate"),
    ]


def test_bad_value_fails_build(db, pg_url, tmp_path):
    db.execute(INSERT, ("tcity", "2026-01-03T00:00:00Z", 5000, 1, 1, 1, 50))
    assert dbt_build(pg_url, tmp_path).returncode != 0
