"""Fetch hourly air-quality data for one city from Open-Meteo (see docs/design.md)."""

import time
from datetime import UTC, date, datetime

import requests

from aqi.cities import City

URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
# API variable -> output key
VARIABLES = {
    "pm2_5": "pm2_5",
    "pm10": "pm10",
    "nitrogen_dioxide": "no2",
    "ozone": "o3",
    "us_aqi": "us_aqi",
}
RETRIES = 3  # retries after the first attempt
RETRY_STATUSES = {429} | set(range(500, 600))


class ExtractError(Exception):
    pass


def fetch_city_raw(
    city: City,
    start_date: date,
    end_date: date,
    session: requests.Session | None = None,
    sleep=time.sleep,
) -> dict:
    """Return the raw Open-Meteo JSON payload.

    Retries timeouts, connection errors, 429 and 5xx with backoff (1s, 2s, 4s).
    """
    http = session or requests
    params = {
        "latitude": city.lat,
        "longitude": city.lon,
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "timezone": "UTC",
        "hourly": ",".join(VARIABLES),
    }
    where = f"{city.slug} {start_date}..{end_date}"
    for attempt in range(RETRIES + 1):
        try:
            resp = http.get(URL, params=params, timeout=30)
        except (requests.Timeout, requests.ConnectionError) as e:
            if attempt < RETRIES:
                sleep(2**attempt)
                continue
            raise ExtractError(f"request failed for {where}: {e}") from e
        except requests.RequestException as e:
            raise ExtractError(f"request failed for {where}: {e}") from e
        if resp.status_code in RETRY_STATUSES and attempt < RETRIES:
            sleep(2**attempt)
            continue
        if resp.status_code != 200:
            raise ExtractError(f"HTTP {resp.status_code} for {where} (attempt {attempt + 1})")
        try:
            payload = resp.json()
        except ValueError as e:
            raise ExtractError(f"response for {where} is not valid JSON") from e
        if not isinstance(payload, dict):
            raise ExtractError(f"malformed response for {where}: expected a JSON object")
        return payload
    raise AssertionError("unreachable")


def fetch_city_hours(
    city: City,
    start_date: date,
    end_date: date,
    session: requests.Session | None = None,
    sleep=time.sleep,
) -> list[dict]:
    payload = fetch_city_raw(city, start_date, end_date, session=session, sleep=sleep)
    try:
        hourly = payload["hourly"]
        times = hourly["time"]
        series = {out: hourly[api] for api, out in VARIABLES.items()}
        if any(len(s) != len(times) for s in series.values()):
            raise ValueError("series length differs from time length")
        return [
            {
                "city": city.slug,
                "observed_at": datetime.fromisoformat(t).replace(tzinfo=UTC),
                **{k: s[i] for k, s in series.items()},
            }
            for i, t in enumerate(times)
        ]
    except (KeyError, TypeError, ValueError) as e:
        raise ExtractError(f"malformed response for {city.slug}: {e!r}") from e
