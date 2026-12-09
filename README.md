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
6. **serve**: `aqi/api.py` exposes the daily mart through a read-only FastAPI API.

Rules: runs are idempotent (a date run twice gives the same rows), the daily run is
incremental (it re-fetches each city's last loaded day and loads only hours that have started),
all timestamps are UTC, and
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

## Read API

Run locally with `uvicorn aqi.api:app --host 127.0.0.1 --port 8000` and set `DATABASE_URL` to
a database containing the dbt-built `marts.mart_city_daily` table. The read-only endpoints
are `/healthz`, `/api/v1/cities`, and `/api/v1/cities/{city}/daily?days=30` (1–365 days).
Interactive API docs are available at `/docs`.

## Dashboard

The responsive city monitor in `aqi/web/` is a static HTML/CSS/JavaScript site. FastAPI can serve
it locally at `/`; the Cloudflare Pages configuration serves the same files from its CDN. The
page presents daily aggregates, not real-time roadside measurements.

## Cloudflare Pages frontend

`wrangler.toml` configures the Pages output directory as `aqi/web/`. Pages Functions in
`functions/` proxy `/api/*` and `/healthz` to the Render API using `API_ORIGIN`, keeping browser
requests same-origin and avoiding CORS configuration. The proxy only forwards GET and HEAD,
matching the API's read-only contract. The Render API and Neon database remain unchanged.

For a local Pages preview, run `npx wrangler pages dev`. The Pages project name and upstream API
origin are in `wrangler.toml`. After authenticating Wrangler and creating/linking the Pages
project, deploy with `npx wrangler pages deploy`. Test the proxy logic with
`node --experimental-default-type=module --test tests/test_cloudflare_proxy.mjs`.

`render.yaml` defines the free Render API service, which reads `DATABASE_URL` from Render's
environment. Do not commit connection strings. Render's own Auto-Deploy (deploy after CI
passes) is enabled, so a push to `master` that passes CI deploys the API automatically.


## dbt marts

Build and test the marts with `python -m dbt.cli.main build --project-dir dbt_project
--profiles-dir dbt_project`. dbt reads `AQI_PG_HOST/PORT/USER/PASSWORD/DB` (and optional
`AQI_PG_SSLMODE`, default `prefer`; hosted databases usually need `require`).

## Deploying

`.github/workflows/deploy.yml` is a manual workflow (Actions tab > Deploy > Run workflow) that
triggers a Render deploy via a deploy hook and publishes the dashboard to Cloudflare Pages with
Wrangler. It needs the secrets `RENDER_DEPLOY_HOOK_URL`, `CLOUDFLARE_API_TOKEN` and
`CLOUDFLARE_ACCOUNT_ID`, and uses a `production` environment (add required reviewers there for an
approval gate). It has not been run yet because those secrets are not configured.

## Scheduled refresh (GitHub Actions)

`.github/workflows/daily.yml` runs `python -m aqi.daily` and then `dbt build` every day at
01:30 UTC (GitHub may start scheduled runs hours late), re-fetching the last loaded day each
time, so later model values replace earlier ones, and never loading hours that have not started
yet. It can also be started by hand with optional backfill dates (the range must not end after
today, UTC). It needs these repository secrets: `AQI_PG_HOST`, `AQI_PG_USER`, `AQI_PG_PASSWORD`, `AQI_PG_DB`, `S3_BUCKET`,
`S3_ENDPOINT_URL`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`. The database password is placed
in a URL unescaped, so it must not contain URL-special characters. These secrets are configured,
and the first 3-day backfill completed successfully.

## Limitations

- **Airflow was not run.** It is not installed on the development machine, so
  `dags/aqi_daily.py` was only checked for syntax and structure, never executed.
- **S3 was exercised against R2.** The successful backfill used the configured S3-compatible
  endpoint; local tests still use `moto`.

- **Daily refresh was exercised on GitHub.** The workflow was backfilled for 2026-12-02 through
  2026-12-04, loaded 72 rows per city across 12 cities, and completed dbt build/tests. The API
  is deployed at https://india-aqi-api-466y.onrender.com, and the dashboard is served at its root.

- **The data is modelled.** Open-Meteo's air-quality feed is CAMS model output, not readings
  from ground stations.
- **Dates are UTC days** (05:30-05:30 IST). The newest day is partial, and GitHub often starts
  the scheduled run hours late.
- **A city that fails to load keeps its previous data;** the API has no freshness field yet.
- **The category is the highest hourly US AQI of the day so far.** Open-Meteo documents that
  its hourly US AQI uses a rolling 24 hour average for particulate matter, so each hourly value
  is already smoothed.
- The live Open-Meteo calls are not covered by the automated
  tests, which use mocked responses.
- No performance measurements have been made.
