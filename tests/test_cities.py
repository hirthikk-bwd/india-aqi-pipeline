import dataclasses

import pytest

from aqi.cities import CITIES, City, get_city


def test_twelve_unique_cities():
    assert len(CITIES) == 12
    assert len({c.slug for c in CITIES}) == 12


def test_coordinates_are_in_india():
    for c in CITIES:
        assert 6 < c.lat < 38 and 68 < c.lon < 98, c.slug


def test_get_city():
    assert get_city("delhi").name == "Delhi"


def test_get_city_unknown_raises_clear_keyerror():
    with pytest.raises(KeyError, match="unknown city slug 'atlantis'"):
        get_city("atlantis")


def test_city_is_frozen():
    with pytest.raises(dataclasses.FrozenInstanceError):
        City("x", "X", 0, 0).slug = "y"  # type: ignore[misc]
