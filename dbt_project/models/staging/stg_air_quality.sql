with src as (
    select
        city::text as city,
        observed_at::timestamptz as observed_at,
        pm2_5::double precision as pm2_5,
        pm10::double precision as pm10,
        no2::double precision as no2,
        o3::double precision as o3,
        us_aqi::integer as us_aqi,
        loaded_at
    from {{ source('raw', 'air_quality_hourly') }}
    where coalesce(pm2_5, pm10, no2, o3) is not null
),

ranked as (
    select *, row_number() over (
        partition by city, observed_at order by loaded_at desc
    ) as rn
    from src
)

select city, observed_at, pm2_5, pm10, no2, o3, us_aqi
from ranked
where rn = 1
