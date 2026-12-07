"""Load raw hourly rows into PostgreSQL (idempotent upsert)."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import psycopg

SCHEMA_FILE = Path(__file__).resolve().parent.parent / "sql" / "001_schema.sql"

_UPSERT = """
INSERT INTO raw.air_quality_hourly (city, observed_at, pm2_5, pm10, no2, o3, us_aqi)
VALUES (%(city)s, %(observed_at)s, %(pm2_5)s, %(pm10)s, %(no2)s, %(o3)s, %(us_aqi)s)
ON CONFLICT (city, observed_at) DO UPDATE SET
    pm2_5 = EXCLUDED.pm2_5, pm10 = EXCLUDED.pm10, no2 = EXCLUDED.no2,
    o3 = EXCLUDED.o3, us_aqi = EXCLUDED.us_aqi, loaded_at = now()
"""


def connect(url: str) -> psycopg.Connection:
    return psycopg.connect(url)


def apply_schema(conn: psycopg.Connection) -> None:
    conn.execute(SCHEMA_FILE.read_text(encoding="utf-8"))
    conn.commit()


def load_rows(conn: psycopg.Connection, rows: list[dict]) -> int:
    """Upsert rows; returns the number of rows written (inserted or updated)."""
    rows = list(rows)
    if not rows:
        return 0
    with conn.cursor() as cur:
        cur.executemany(_UPSERT, rows)
    conn.commit()
    return len(rows)


def high_water_mark(conn: psycopg.Connection, city: str) -> datetime | None:
    row = conn.execute(
        "SELECT max(observed_at) FROM raw.air_quality_hourly WHERE city = %s", (city,)
    ).fetchone()
    return row[0]


def delete_after(conn: psycopg.Connection, moment: datetime) -> int:
    """Remove rows for hours after `moment` (forecasts loaded before they were filtered out)."""
    cur = conn.execute("DELETE FROM raw.air_quality_hourly WHERE observed_at > %s", (moment,))
    conn.commit()
    return cur.rowcount
