import psycopg
from fastapi.testclient import TestClient

from aqi.api import app

client = TestClient(app)


def test_health_endpoint_is_available_without_database():
    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_dashboard_page_and_assets_are_served():
    page = client.get("/")
    stylesheet = client.get("/assets/styles.css")
    script = client.get("/assets/app.js")

    assert page.status_code == 200
    assert 'id="city-list"' in page.text
    assert stylesheet.status_code == 200
    assert "--ink" in stylesheet.text
    assert script.status_code == 200
    assert "api/v1/cities" in script.text


def test_dashboard_assets_are_available_at_cloudflare_pages_paths():
    script = client.get("/app.js")
    stylesheet = client.get("/styles.css")

    assert script.status_code == 200
    assert "loadCities" in script.text
    assert stylesheet.status_code == 200
    assert "--ink" in stylesheet.text


def test_cities_endpoint_lists_supported_cities():
    response = client.get("/api/v1/cities")

    assert response.status_code == 200
    cities = response.json()
    assert len(cities) == 12
    assert {city["slug"] for city in cities} >= {"delhi", "mumbai"}


def test_daily_endpoint_returns_city_mart_rows(monkeypatch):
    class Result:
        def fetchall(self):
            return [("2026-12-04", 32.5, 80.0, 40.2, 24, 110, "Unhealthy for Sensitive Groups")]

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, query, params):
            assert "marts.mart_city_daily" in query
            assert params == ("delhi", 30)
            return Result()

    monkeypatch.setenv("DATABASE_URL", "postgresql://example.invalid/aqi")
    monkeypatch.setattr("aqi.api.psycopg.connect", lambda _: Connection())

    response = client.get("/api/v1/cities/delhi/daily?days=30")

    assert response.status_code == 200
    assert response.json() == {
        "city": "delhi",
        "days": 30,
        "data": [
            {
                "date": "2026-12-04",
                "avg_pm2_5": 32.5,
                "max_pm2_5": 80.0,
                "avg_pm10": 40.2,
                "hours_reported": 24,
                "worst_us_aqi": 110,
                "aqi_category": "Unhealthy for Sensitive Groups",
            }
        ],
    }


def test_daily_endpoint_rejects_unknown_city():
    response = client.get("/api/v1/cities/unknown/daily")

    assert response.status_code == 404


def test_daily_endpoint_limits_days_to_one_year():
    response = client.get("/api/v1/cities/delhi/daily?days=366")

    assert response.status_code == 422


def test_daily_endpoint_rounds_float_aggregates(monkeypatch):
    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, query, params):
            class Result:
                def fetchall(self):
                    return [
                        ("2026-12-04", 174.48333333333335, 229.1, 177.24166666666665, 24, 260, "x")
                    ]

            return Result()

    monkeypatch.setenv("DATABASE_URL", "postgresql://example.invalid/aqi")
    monkeypatch.setattr("aqi.api.psycopg.connect", lambda _: Connection())

    row = client.get("/api/v1/cities/delhi/daily").json()["data"][0]

    assert (row["avg_pm2_5"], row["max_pm2_5"], row["avg_pm10"]) == (174.5, 229.1, 177.2)
    assert row["hours_reported"] == 24 and row["worst_us_aqi"] == 260


def test_database_failure_is_logged_and_returns_503(monkeypatch, caplog):
    def boom(_url):
        raise psycopg.OperationalError("password authentication failed")

    monkeypatch.setenv("DATABASE_URL", "postgresql://example.invalid/aqi")
    monkeypatch.setattr("aqi.api.psycopg.connect", boom)

    response = client.get("/api/v1/cities/delhi/daily")

    assert response.status_code == 503
    assert "password authentication failed" in caplog.text
    assert "delhi" in caplog.text
