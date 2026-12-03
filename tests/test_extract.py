from datetime import UTC, date, datetime

import pytest
import responses

from aqi.cities import get_city
from aqi.extract import URL, ExtractError, fetch_city_hours, fetch_city_raw

CITY = get_city("delhi")
D = date(2024, 1, 1)


def body(**over):
    hourly = {
        "time": ["2024-01-01T00:00", "2024-01-01T01:00"],
        "pm2_5": [10.5, 11.0],
        "pm10": [20.0, 21.0],
        "nitrogen_dioxide": [5.0, 6.0],
        "ozone": [30.0, 31.0],
        "us_aqi": [50, 55],
    }
    hourly.update(over)
    return {"hourly": hourly}


@responses.activate
def test_success():
    responses.add(responses.GET, URL, json=body())
    rows = fetch_city_hours(CITY, D, D)
    assert rows[0] == {
        "city": "delhi",
        "observed_at": datetime(2024, 1, 1, 0, tzinfo=UTC),
        "pm2_5": 10.5,
        "pm10": 20.0,
        "no2": 5.0,
        "o3": 30.0,
        "us_aqi": 50,
    }
    assert len(rows) == 2
    q = responses.calls[0].request.params
    assert q["timezone"] == "UTC" and q["start_date"] == "2024-01-01"


@responses.activate
def test_nulls():
    responses.add(responses.GET, URL, json=body(pm2_5=[None, 1.0], us_aqi=[None, None]))
    rows = fetch_city_hours(CITY, D, D)
    assert rows[0]["pm2_5"] is None and rows[0]["us_aqi"] is None


@responses.activate
def test_429_then_success():
    responses.add(responses.GET, URL, status=429)
    responses.add(responses.GET, URL, json=body())
    sleeps = []
    assert len(fetch_city_hours(CITY, D, D, sleep=sleeps.append)) == 2
    assert sleeps == [1]


@responses.activate
def test_permanent_500():
    responses.add(responses.GET, URL, status=500)
    sleeps = []
    with pytest.raises(ExtractError, match="HTTP 500"):
        fetch_city_hours(CITY, D, D, sleep=sleeps.append)
    assert sleeps == [1, 2, 4]
    assert len(responses.calls) == 4


@responses.activate
def test_client_error_not_retried():
    responses.add(responses.GET, URL, status=400)
    with pytest.raises(ExtractError, match="HTTP 400"):
        fetch_city_raw(CITY, D, D, sleep=lambda s: pytest.fail("slept"))
    assert len(responses.calls) == 1


@responses.activate
@pytest.mark.parametrize(
    "resp",
    [
        {"body": "not json"},
        {"json": [1, 2]},
        {"json": {"nope": 1}},
        {"json": body(pm10=[1.0])},
        {"json": body(time=["garbage", "garbage"])},
    ],
)
def test_malformed(resp):
    responses.add(responses.GET, URL, **resp)
    with pytest.raises(ExtractError):
        fetch_city_hours(CITY, D, D)
