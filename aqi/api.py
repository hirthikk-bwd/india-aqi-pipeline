"""Read-only HTTP API for the daily AQI mart."""

import logging
import os
from pathlib import Path

import psycopg
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from aqi.cities import CITIES, get_city

logger = logging.getLogger("aqi.api")
app = FastAPI(title="India AQI API", version="1.0.0")
WEB_DIR = Path(__file__).resolve().parent / "web"


def _record(fields: tuple[str, ...], row: tuple) -> dict:
    """One mart row as a dict, with float aggregates rounded to 1 decimal for display."""
    return {
        name: round(value, 1) if isinstance(value, float) else value
        for name, value in zip(fields, row, strict=True)
    }


@app.get("/healthz")
def health_check() -> dict[str, str]:
    """Liveness check; does not require the database to be reachable."""
    return {"status": "ok"}


@app.get("/api/v1/cities")
def list_cities() -> list[dict[str, str]]:
    """List the cities tracked by the pipeline."""
    return [{"slug": city.slug, "name": city.name} for city in CITIES]


@app.get("/api/v1/cities/{city}/daily")
def daily_city_data(
    city: str,
    days: int = Query(default=30, ge=1, le=365),
) -> dict:
    """Return up to one year of daily mart data for a known city."""
    try:
        get_city(city)
    except KeyError:
        raise HTTPException(status_code=404, detail="Unknown city") from None

    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        raise HTTPException(status_code=503, detail="Database is not configured")

    query = """
        SELECT date, avg_pm2_5, max_pm2_5, avg_pm10,
               hours_reported, worst_us_aqi, aqi_category
        FROM marts.mart_city_daily
        WHERE city = %s AND date >= CURRENT_DATE - (%s - 1)
        ORDER BY date
    """
    try:
        with psycopg.connect(database_url) as connection:
            rows = connection.execute(query, (city, days)).fetchall()
    except psycopg.Error:
        logger.exception("database query failed for city=%s days=%s", city, days)
        raise HTTPException(status_code=503, detail="Database is unavailable") from None

    fields = (
        "date",
        "avg_pm2_5",
        "max_pm2_5",
        "avg_pm10",
        "hours_reported",
        "worst_us_aqi",
        "aqi_category",
    )
    return {
        "city": city,
        "days": days,
        "data": [_record(fields, row) for row in rows],
    }


@app.get("/", include_in_schema=False)
def dashboard() -> FileResponse:
    """Serve the city dashboard from the same origin as the API."""
    return FileResponse(WEB_DIR / "index.html")


app.mount("/assets", StaticFiles(directory=WEB_DIR), name="assets")
app.mount("/", StaticFiles(directory=WEB_DIR), name="web-root")
