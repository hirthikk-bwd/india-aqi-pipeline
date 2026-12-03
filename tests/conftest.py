"""Shared fixtures (written by the human lead, not by an agent).

`pg_url` gives every test session its OWN throwaway Postgres database, so several agents
(each in its own git worktree) and the post-merge test run can use one server at once
without colliding. Server location: AQI_PG_ADMIN_URL (default: the local dev server).
"""
from __future__ import annotations

import os
import uuid

import psycopg
import pytest

ADMIN_URL = os.environ.get("AQI_PG_ADMIN_URL", "postgresql://aqi@127.0.0.1:5455/postgres")


@pytest.fixture(scope="session")
def pg_url():
    name = f"aqi_t_{uuid.uuid4().hex[:10]}"
    with psycopg.connect(ADMIN_URL, autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{name}"')
    base, _, _ = ADMIN_URL.rpartition("/")
    try:
        yield f"{base}/{name}"
    finally:
        with psycopg.connect(ADMIN_URL, autocommit=True) as admin:
            admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
