with daily as (
    select
        city,
        (observed_at at time zone 'UTC')::date as date,
        avg(pm2_5) as avg_pm2_5,
        max(pm2_5) as max_pm2_5,
        avg(pm10) as avg_pm10,
        count(*) as hours_reported,
        max(us_aqi) as worst_us_aqi
    from {{ ref('stg_air_quality') }}
    group by 1, 2
)

select
    *,
    case
        when worst_us_aqi is null then null
        when worst_us_aqi <= 50 then 'Good'
        when worst_us_aqi <= 100 then 'Moderate'
        when worst_us_aqi <= 150 then 'Unhealthy for Sensitive Groups'
        when worst_us_aqi <= 200 then 'Unhealthy'
        when worst_us_aqi <= 300 then 'Very Unhealthy'
        else 'Hazardous'
    end as aqi_category
from daily
