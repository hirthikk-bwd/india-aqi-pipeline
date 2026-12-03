import dataclasses

import pytest

from aqi.settings import load_settings


def test_defaults():
    s = load_settings({})
    assert s.database_url == "postgresql://aqi@127.0.0.1:5455/aqi_dev"
    assert s.s3_bucket == "aqi-raw"
    assert s.s3_endpoint_url is None
    assert s.aws_region == "ap-south-1"


def test_overrides():
    s = load_settings(
        {
            "DATABASE_URL": "postgresql://x/y",
            "S3_BUCKET": "b",
            "S3_ENDPOINT_URL": "http://localhost:4566",
            "AWS_REGION": "us-east-1",
        }
    )
    assert (s.database_url, s.s3_bucket) == ("postgresql://x/y", "b")
    assert (s.s3_endpoint_url, s.aws_region) == ("http://localhost:4566", "us-east-1")


def test_frozen():
    with pytest.raises(dataclasses.FrozenInstanceError):
        load_settings({}).s3_bucket = "z"  # type: ignore[misc]
