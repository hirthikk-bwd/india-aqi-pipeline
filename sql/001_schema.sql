CREATE SCHEMA IF NOT EXISTS raw;

CREATE TABLE IF NOT EXISTS raw.air_quality_hourly (
    city        text             NOT NULL,
    observed_at timestamptz      NOT NULL,
    pm2_5       double precision,
    pm10        double precision,
    no2         double precision,
    o3          double precision,
    us_aqi      integer,
    loaded_at   timestamptz      NOT NULL DEFAULT now(),
    PRIMARY KEY (city, observed_at)
);
