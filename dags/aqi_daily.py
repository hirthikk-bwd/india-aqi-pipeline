"""Daily AQI DAG: thin Airflow wrapper; the real logic lives in aqi.pipeline (docs/design.md).

This file has only been syntax/structure-checked (tests/test_dag_file.py); it has not been run
under Airflow.
"""
import subprocess
import sys
from datetime import UTC, date, datetime
from pathlib import Path

try:
    from airflow.decorators import dag, task

    AIRFLOW_AVAILABLE = True
except ImportError:
    AIRFLOW_AVAILABLE = False

    def dag(**_kwargs):
        return lambda fn: fn

    def task(fn):
        return fn


ROOT = Path(__file__).resolve().parents[1]


@dag(
    dag_id="aqi_daily",
    schedule="@daily",
    start_date=datetime(2025, 1, 1, tzinfo=UTC),
    catchup=True,
    max_active_runs=1,
)
def aqi_daily():
    @task
    def extract_and_load(ds=None):
        from aqi.db import connect
        from aqi.lake import make_client
        from aqi.pipeline import run_daily
        from aqi.settings import load_settings

        s = load_settings()
        with connect(s.database_url) as conn:
            # raises PipelineError if any city failed, which fails this task and blocks dbt
            run_daily(
                conn, make_client(s), s.s3_bucket, date.fromisoformat(ds), now=datetime.now(UTC)
            )

    @task
    def dbt_build():
        cmd = [sys.executable, "-m", "dbt.cli.main", "build"]
        cmd += ["--project-dir", "dbt_project", "--profiles-dir", "dbt_project"]
        subprocess.run(cmd, cwd=ROOT, check=True)

    extract_and_load() >> dbt_build()


if AIRFLOW_AVAILABLE:
    aqi_daily_dag = aqi_daily()
