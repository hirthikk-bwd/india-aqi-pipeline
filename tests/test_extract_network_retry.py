"""Network-level failures (timeouts, dropped connections) are retried like 429/5xx are.

Found in the first real GitHub run: 5 of 12 cities died on a single Open-Meteo read timeout
because only HTTP status codes were retried.
"""

from datetime import date

import pytest
import requests
import responses

from aqi.cities import get_city
from aqi.extract import URL, ExtractError, fetch_city_hours

CITY = get_city("delhi")
D = date(2024, 1, 1)


def ok_body():
    return {
        "hourly": {
            "time": ["2024-01-01T00:00"],
            "pm2_5": [1.0],
            "pm10": [2.0],
            "nitrogen_dioxide": [3.0],
            "ozone": [4.0],
            "us_aqi": [5],
        }
    }


@responses.activate
@pytest.mark.parametrize("exc", [requests.ReadTimeout("slow"), requests.ConnectionError("reset")])
def test_transient_network_error_then_success(exc):
    responses.add(responses.GET, URL, body=exc)
    responses.add(responses.GET, URL, json=ok_body())
    sleeps = []
    assert len(fetch_city_hours(CITY, D, D, sleep=sleeps.append)) == 1
    assert sleeps == [1]
    assert len(responses.calls) == 2


@responses.activate
def test_persistent_timeout_gives_up_after_retries_with_backoff():
    responses.add(responses.GET, URL, body=requests.ReadTimeout("slow"))
    sleeps = []
    with pytest.raises(ExtractError, match="request failed"):
        fetch_city_hours(CITY, D, D, sleep=sleeps.append)
    assert sleeps == [1, 2, 4]
    assert len(responses.calls) == 4


@responses.activate
def test_non_transient_request_error_is_not_retried():
    responses.add(responses.GET, URL, body=requests.exceptions.InvalidURL("bad"))
    with pytest.raises(ExtractError, match="request failed"):
        fetch_city_hours(CITY, D, D, sleep=lambda s: pytest.fail("slept"))
    assert len(responses.calls) == 1
