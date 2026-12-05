# India Air Quality Data Pipeline

A small daily pipeline over public hourly air-quality data for Indian cities, from the
[Open-Meteo Air Quality API](https://open-meteo.com/en/docs/air-quality-api) (no key needed).
It pulls PM2.5, PM10, NO2, ozone and US AQI per city, keeps the raw JSON in an S3 lake, loads
it into PostgreSQL, and builds daily per-city marts with dbt. Design contract: `docs/design.md`.

## Architecture

1. **extract**: `aqi/extract.py` fetches one city and a date range (hourly, UTC).
2. **lake**: `aqi/lake.py` writes raw JSON to S3 at the deterministic key
   `raw/city=<slug>/date=<YYYY-MM-DD>.json`. Re-running overwrites; it never duplicates.
3. **load**: `aqi/db.py` upserts into `raw.air_quality_hourly` (PK city, observed_at).
4. **transform**: the dbt project in `dbt_project/` builds `staging.stg_air_quality` and
   `marts.mart_city_daily` and tests them. A failing dbt test fails the run.
5. **orchestrate**: `aqi/pipeline.py` (plain, testable functions) and `dags/aqi_daily.py`
   (thin Airflow wrapper around them).

Rules: runs are idempotent (a date run twice gives the same rows), the daily run is
incremental (only dates after each city's last loaded hour), all timestamps are UTC, and
configuration comes from environment variables (see `aqi/settings.py`): `DATABASE_URL`,
`S3_BUCKET`, `S3_ENDPOINT_URL`, `AWS_REGION`.

## Run the tests

You need Python 3.11 and a PostgreSQL server reachable at `127.0.0.1:5455` (user `aqi`,
trust auth), or point `AQI_PG_ADMIN_URL` at another server. Tests create a throwaway
database. HTTP is mocked with `responses` and S3 with `moto`; no network is used.

```bash
pip install -e .[dev]
python -m ruff check .
python -m pytest -q
```

CI (`.github/workflows/ci.yml`) does the same against a `postgres:16` service.

## Run it

`python -m aqi.daily` applies the raw schema, then loads every city incrementally (the daily
run). `python -m aqi.daily --backfill 2025-01-01 2025-01-07` loads an inclusive UTC date range
instead. It prints one line per city and exits 1 if any city failed. Both hit the real
Open-Meteo API and need a PostgreSQL database plus an existing S3-compatible bucket.
Configuration is by environment variable:

| Variable | Meaning | Default |
|---|---|---|
| `DATABASE_URL` | Postgres connection string | local dev server |
| `S3_BUCKET` | raw-data bucket (must already exist) | `aqi-raw` |
| `S3_ENDPOINT_URL` | set for S3-compatible stores such as Cloudflare R2 | AWS S3 |
| `AWS_REGION` | `auto` for R2 | `ap-south-1` |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | bucket credentials | none |

Then build and test the marts with `python -m dbt.cli.main build --project-dir dbt_project
--profiles-dir dbt_project`. dbt reads `AQI_PG_HOST/PORT/USER/PASSWORD/DB` (and optional
`AQI_PG_SSLMODE`, default `prefer`; hosted databases usually need `require`).

## Scheduled refresh (GitHub Actions)

`.github/workflows/daily.yml` runs `python -m aqi.daily` and then `dbt build` every day at
01:30 UTC, and can be started by hand with optional backfill dates. It needs these repository
secrets: `AQI_PG_HOST`, `AQI_PG_USER`, `AQI_PG_PASSWORD`, `AQI_PG_DB`, `S3_BUCKET`,
`S3_ENDPOINT_URL`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`. The database password is placed
in a URL unescaped, so it must not contain URL-special characters. Until the database, bucket
and secrets exist, the workflow cannot succeed.

## Limitations

- **Airflow was not run.** It is not installed on the development machine, so
  `dags/aqi_daily.py` was only checked for syntax and structure, never executed.
- **S3 was simulated.** Tests use `moto`; the lake has not been exercised against real S3.
- **Nothing was deployed.** No hosted database, bucket or secrets exist for this project, and
  `daily.yml` has never run on GitHub. `aqi.daily` is tested against a local Postgres and mocked
  S3/HTTP only.
- The live Open-Meteo calls are not covered by the automated
  tests, which use mocked responses.
- No performance measurements have been made.
