"""The fixed set of Indian cities the pipeline tracks."""

from dataclasses import dataclass


@dataclass(frozen=True)
class City:
    slug: str
    name: str
    lat: float
    lon: float


CITIES: list[City] = [
    City("delhi", "Delhi", 28.6139, 77.2090),
    City("mumbai", "Mumbai", 19.0760, 72.8777),
    City("kolkata", "Kolkata", 22.5726, 88.3639),
    City("chennai", "Chennai", 13.0827, 80.2707),
    City("bengaluru", "Bengaluru", 12.9716, 77.5946),
    City("hyderabad", "Hyderabad", 17.3850, 78.4867),
    City("ahmedabad", "Ahmedabad", 23.0225, 72.5714),
    City("pune", "Pune", 18.5204, 73.8567),
    City("jaipur", "Jaipur", 26.9124, 75.7873),
    City("lucknow", "Lucknow", 26.8467, 80.9462),
    City("patna", "Patna", 25.5941, 85.1376),
    City("guwahati", "Guwahati", 26.1445, 91.7362),
]

_BY_SLUG = {c.slug: c for c in CITIES}


def get_city(slug: str) -> City:
    try:
        return _BY_SLUG[slug]
    except KeyError:
        raise KeyError(f"unknown city slug {slug!r}; known: {sorted(_BY_SLUG)}") from None
