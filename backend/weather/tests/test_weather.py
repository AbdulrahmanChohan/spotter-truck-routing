from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

from django.core.cache import cache

from weather.demo_weather import build_demo_weather_series
from weather.open_meteo_client import (
    OpenMeteoClient,
    cm_to_inches,
    coord_cache_key,
    is_valid_coordinate,
    match_weather_for_eta,
    mm_to_inches,
)


def test_unit_conversions_and_coordinate_validation():
    assert mm_to_inches(25.4) == 1.0
    assert mm_to_inches(12.7) == 0.5
    assert cm_to_inches(2.54) == 1.0
    assert cm_to_inches(5.08) == 2.0
    assert is_valid_coordinate(41.88, -87.63) is True
    assert is_valid_coordinate(95.0, -87.63) is False
    assert is_valid_coordinate(41.88, 190.0) is False
    assert is_valid_coordinate(float("nan"), -87.63) is False


def test_open_meteo_normalizes_units_interpolates_eta_and_preserves_missing():
    cache.clear()
    mock_session = MagicMock()
    mock_resp = MagicMock(status_code=200)
    mock_resp.json.return_value = [
        {
            "latitude": 41.88,
            "longitude": -87.63,
            "hourly": {
                "time": ["2026-12-16T12:00", "2026-12-16T13:00"],
                "wind_speed_10m": [20.0, 30.0],
                "wind_gusts_10m": [24.0, 36.0],
                "rain": [0.0, 25.4],  # 25.4 mm == 1.0 in/hr
                "snowfall": [0.0, 2.54],  # 2.54 cm == 1.0 in/hr
                "precipitation": [0.0, 25.4],
                "weather_code": [2, 65],
                "temperature_2m": [5.0, 3.0],
            },
        },
        {
            "latitude": 39.74,
            "longitude": -104.99,
            "hourly": {
                "time": ["2026-12-16T12:00", "2026-12-16T13:00"],
                "wind_speed_10m": [30.0, None],
                "wind_gusts_10m": [46.0, 40.0],
                "rain": [0.0, 0.0],
                "snowfall": [2.54, 1.0],
                "precipitation": [2.54, 1.0],
                "weather_code": [73, 73],
                "temperature_2m": [-4.0, -4.5],
            },
        },
    ]
    mock_session.get.return_value = mock_resp

    client = OpenMeteoClient(session=mock_session, use_cache=False)
    start = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)
    end = datetime(2026, 12, 16, 14, 0, tzinfo=timezone.utc)

    coords = [(41.881, -87.631), (41.883, -87.629), (39.739, -104.990)]
    series_map = client.fetch_hourly_forecasts(coords, start, end)

    assert mock_session.get.call_count == 1
    assert len(series_map) == 2

    chi_series = series_map[coord_cache_key(41.881, -87.631)]
    exact_1300 = match_weather_for_eta(chi_series, datetime(2026, 12, 16, 13, 0, tzinfo=timezone.utc))
    assert exact_1300.status == "AVAILABLE"
    assert exact_1300.is_interpolated is False
    assert exact_1300.rain_in_hr == 1.0
    assert exact_1300.snow_in_hr == 1.0

    # Halfway at 12:30 -> linear interpolation between 12:00 and 13:00
    interp_1230 = match_weather_for_eta(chi_series, datetime(2026, 12, 16, 12, 30, tzinfo=timezone.utc))
    assert interp_1230.status == "AVAILABLE"
    assert interp_1230.is_interpolated is True
    assert interp_1230.wind_speed_mph == 25.0
    assert interp_1230.rain_in_hr == 0.5
    assert interp_1230.snow_in_hr == 0.5
    assert interp_1230.interpolation_note is not None

    # Null wind_speed at 13:00 in Denver MUST yield MISSING (never coerced to 0 / Low!)
    den_series = series_map[coord_cache_key(39.739, -104.990)]
    snap_missing = match_weather_for_eta(den_series, datetime(2026, 12, 16, 13, 0, tzinfo=timezone.utc))
    assert snap_missing.status == "MISSING"
    assert snap_missing.wind_speed_mph is None


def test_open_meteo_caches_responses_to_avoid_redundant_calls():
    cache.clear()
    mock_session = MagicMock()
    mock_resp = MagicMock(status_code=200)
    mock_resp.json.return_value = {
        "latitude": 41.88,
        "longitude": -87.63,
        "hourly": {
            "time": ["2026-12-16T12:00"],
            "wind_speed_10m": [15.0],
            "wind_gusts_10m": [20.0],
            "rain": [0.0],
            "snowfall": [0.0],
            "precipitation": [0.0],
            "weather_code": [1],
            "temperature_2m": [8.0],
        },
    }
    mock_session.get.return_value = mock_resp

    client = OpenMeteoClient(session=mock_session, use_cache=True, cache_ttl_seconds=600)
    start = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)
    end = start + timedelta(hours=2)

    first = client.fetch_hourly_forecasts([(41.88, -87.63)], start, end)
    second = client.fetch_hourly_forecasts([(41.88, -87.63)], start, end)

    assert mock_session.get.call_count == 1
    assert first[coord_cache_key(41.88, -87.63)].from_cache is False
    assert second[coord_cache_key(41.88, -87.63)].from_cache is True


def test_open_meteo_handles_invalid_coords_and_http_failure_as_missing():
    mock_session = MagicMock()
    mock_session.get.return_value = MagicMock(status_code=503)

    client = OpenMeteoClient(session=mock_session, use_cache=False)
    start = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)
    series_map = client.fetch_hourly_forecasts(
        [(41.88, -87.63), (999.0, -87.63)],
        start,
        start + timedelta(hours=3),
    )

    snap_http = match_weather_for_eta(series_map[coord_cache_key(41.88, -87.63)], start)
    assert snap_http.status == "MISSING"
    assert "503" in (snap_http.reason or "")

    snap_invalid = match_weather_for_eta(series_map[(999.0, -87.63)], start)
    assert snap_invalid.status == "MISSING"
    assert "Invalid" in (snap_invalid.reason or "")


def test_open_meteo_out_of_window_eta_returns_missing_without_extrapolation():
    mock_session = MagicMock()
    mock_resp = MagicMock(status_code=200)
    mock_resp.json.return_value = {
        "latitude": 41.88,
        "longitude": -87.63,
        "hourly": {
            "time": ["2026-12-16T12:00"],
            "wind_speed_10m": [10.0],
            "wind_gusts_10m": [14.0],
            "rain": [0.0],
            "snowfall": [0.0],
            "precipitation": [0.0],
            "weather_code": [0],
            "temperature_2m": [10.0],
        },
    }
    mock_session.get.return_value = mock_resp

    client = OpenMeteoClient(session=mock_session, use_cache=False)
    start = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)
    series_map = client.fetch_hourly_forecasts([(41.88, -87.63)], start, start + timedelta(hours=1))

    far_eta = start + timedelta(hours=10)
    snap = match_weather_for_eta(series_map[coord_cache_key(41.88, -87.63)], far_eta)
    assert snap.status == "MISSING"
    assert "outside" in (snap.reason or "").lower()


def test_demo_weather_series_varies_over_time():
    base = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)
    wyoming_pt = (41.14, -104.82)
    series_map = build_demo_weather_series("chicago_denver", [wyoming_pt], base)
    series = series_map[coord_cache_key(*wyoming_pt)]

    early = match_weather_for_eta(series, base + timedelta(hours=4))
    late = match_weather_for_eta(series, base + timedelta(hours=32))
    assert early.status == "AVAILABLE"
    assert late.status == "AVAILABLE"
    assert (early.wind_speed_mph or 0) > (late.wind_speed_mph or 0)
