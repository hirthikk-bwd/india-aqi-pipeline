"""Configuration from environment variables with safe local defaults."""

import os
from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str
    s3_bucket: str
    s3_endpoint_url: str | None
    aws_region: str


def load_settings(env: Mapping[str, str] = os.environ) -> Settings:
    return Settings(
        database_url=env.get("DATABASE_URL", "postgresql://aqi@127.0.0.1:5455/aqi_dev"),
        s3_bucket=env.get("S3_BUCKET", "aqi-raw"),
        s3_endpoint_url=env.get("S3_ENDPOINT_URL"),
        aws_region=env.get("AWS_REGION", "ap-south-1"),
    )
