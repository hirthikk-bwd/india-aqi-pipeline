# India Air Quality Data Pipeline: design

Goal: a small, correct, tested daily pipeline over public hourly air-quality data for Indian
cities. This file is the contract the build tasks follow.

## Source
Open-Meteo Air Quality API (no key): `https://air-quality-api.open-meteo.com/v1/air-quality`
with `latitude`, `longitude`, `start_date`, `end_date` (YYYY-MM-DD), `timezone=UTC`,
`hourly=pm2_5,pm10,nitrogen_dioxide,ozone,us_aqi`. Response: `hourly.time` (ISO, UTC) plus one
list per variable; values may be `null`.

## Layers
1. extract: `aqi/extract.py` fetches one city and a date range.
2. lake: `aqi/lake.py` writes the raw JSON to S3 at a DETERMINISTIC key
   `raw/city=<slug>/date=<YYYY-MM-DD>.json` (re-running overwrites; never duplicates).
3. load: `aqi/db.py` upserts into `raw.air_quality_hourly` (PK city, observed_at).
4. transform: dbt project in `dbt_project/` builds `staging.stg_air_quality` and
   `marts.mart_city_daily` and tests them; a failing dbt test must fail the run.
5. orchestrate: `aqi/pipeline.py` (plain functions, fully testable) and `dags/aqi_daily.py`
   (thin Airflow wrapper around them).

## Rules every task must respect
- Idempotent: running a date twice gives the same rows, no duplicates. Backfill = same code
  over a date range.
- Incremental: the daily run only fetches dates after the last loaded hour per city.
- All timestamps are timezone-aware UTC.
- No network in unit tests (use `responses`); S3 tests use `moto`; DB tests use the `pg_url`
  fixture from tests/conftest.py (a real PostgreSQL, one throwaway database per session).
- Configuration comes from environment variables with safe local defaults; no secrets in code.
- Python 3.11, ruff-clean (line length 100).

## Known limits (state them, do not hide them)
- Airflow cannot run on this Windows machine; the DAG file is only syntax/structure-checked.
- S3 is simulated (moto) in tests; nothing here has been deployed to AWS.
