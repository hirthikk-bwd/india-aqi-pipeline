"""Raw JSON landing zone in S3 at deterministic keys (reruns overwrite, never duplicate)."""

import json
import re
from datetime import date

import boto3
from botocore.exceptions import ClientError

from aqi.settings import Settings

_DATE_RE = re.compile(r"date=(\d{4}-\d{2}-\d{2})\.json$")


def make_client(settings: Settings):
    return boto3.client(
        "s3", region_name=settings.aws_region, endpoint_url=settings.s3_endpoint_url
    )


def raw_key(city_slug: str, date: date | str) -> str:
    return f"raw/city={city_slug}/date={date}.json"


def write_raw(s3, bucket: str, city_slug: str, date: date | str, payload: dict) -> str:
    key = raw_key(city_slug, date)
    s3.put_object(
        Bucket=bucket, Key=key, Body=json.dumps(payload).encode(), ContentType="application/json"
    )
    return key


def read_raw(s3, bucket: str, city_slug: str, date: date | str) -> dict | None:
    try:
        obj = s3.get_object(Bucket=bucket, Key=raw_key(city_slug, date))
    except ClientError as e:
        if e.response["Error"]["Code"] == "NoSuchKey":
            return None
        raise
    return json.loads(obj["Body"].read())


def list_dates(s3, bucket: str, city_slug: str) -> list[date]:
    dates = []
    pages = s3.get_paginator("list_objects_v2").paginate(
        Bucket=bucket, Prefix=f"raw/city={city_slug}/"
    )
    for page in pages:
        for item in page.get("Contents", []):
            m = _DATE_RE.search(item["Key"])
            if m:
                dates.append(date.fromisoformat(m.group(1)))
    return sorted(dates)
