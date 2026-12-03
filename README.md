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

## Run a backfill locally

There is no CLI; call `aqi.pipeline.backfill` from Python. This hits the real Open-Meteo API
and needs a PostgreSQL database plus an S3 bucket (real, or any S3-compatible endpoint set via
`S3_ENDPOINT_URL`) with credentials in the usual AWS environment variables.

```python
from datetime import date
from aqi.db import apply_schema, connect
from aqi.lake import make_client
from aqi.pipeline import backfill
from aqi.settings import load_settings

s = load_settings()
conn = connect(s.database_url)
apply_schema(conn)
report = backfill(conn, make_client(s), s.s3_bucket, date(2025, 1, 1), date(2025, 1, 7))
print(report)
```

The bucket must already exist. One failing city does not stop the others; `PipelineError` is
raised at the end if any failed. Then build the marts with
`cd dbt_project && python -m dbt.cli.main build` (see `dbt_project/profiles.yml`).

## Limitations

- **Airflow was not run.** It is not installed on the development machine, so
  `dags/aqi_daily.py` was only checked for syntax and structure, never executed.
- **S3 was simulated.** Tests use `moto`; the lake has not been exercised against real S3.
- **Nothing was deployed.** No AWS resources, scheduler or hosted database exist for this project.
- The backfill snippet above, and the live Open-Meteo calls, are not covered by the automated
  tests, which use mocked responses.
- No performance measurements have been made.
