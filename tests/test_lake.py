from datetime import date

import boto3
import pytest
from moto import mock_aws

from aqi.lake import list_dates, make_client, raw_key, read_raw, write_raw
from aqi.settings import load_settings

BUCKET = "aqi-test"


@pytest.fixture
def s3(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    with mock_aws():
        client = boto3.client("s3", region_name="ap-south-1")
        client.create_bucket(
            Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": "ap-south-1"}
        )
        yield client


def test_raw_key():
    assert raw_key("delhi", date(2025, 1, 5)) == "raw/city=delhi/date=2025-01-05.json"


def test_write_read_roundtrip(s3):
    write_raw(s3, BUCKET, "delhi", date(2025, 1, 5), {"a": 1})
    assert read_raw(s3, BUCKET, "delhi", date(2025, 1, 5)) == {"a": 1}


def test_read_missing_returns_none(s3):
    assert read_raw(s3, BUCKET, "delhi", date(2025, 1, 5)) is None


def test_rewrite_overwrites_without_duplicates(s3):
    write_raw(s3, BUCKET, "delhi", date(2025, 1, 5), {"v": 1})
    write_raw(s3, BUCKET, "delhi", date(2025, 1, 5), {"v": 2})
    assert read_raw(s3, BUCKET, "delhi", date(2025, 1, 5)) == {"v": 2}
    assert len(s3.list_objects_v2(Bucket=BUCKET)["Contents"]) == 1


def test_list_dates_sorted_and_per_city(s3):
    for d in (date(2025, 1, 7), date(2025, 1, 5), date(2025, 1, 6)):
        write_raw(s3, BUCKET, "delhi", d, {})
    write_raw(s3, BUCKET, "mumbai", date(2025, 1, 1), {})
    assert list_dates(s3, BUCKET, "delhi") == [date(2025, 1, 5), date(2025, 1, 6), date(2025, 1, 7)]
    assert list_dates(s3, BUCKET, "pune") == []


def test_make_client_honours_endpoint(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    settings = load_settings({"S3_ENDPOINT_URL": "http://localhost:9000"})
    assert make_client(settings).meta.endpoint_url == "http://localhost:9000"
