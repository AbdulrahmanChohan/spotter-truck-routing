from datetime import datetime, timedelta, timezone

import pytest

from risk_engine.scoring import (
    calculate_checkpoint_risk,
    combine_segment_risk,
    evaluate_route_risk,
)
from routing.models_types import CheckpointNode, RouteSegmentGeo
from weather.models_types import WeatherForecastData


def _cp(index: int, mile: float) -> CheckpointNode:
    return CheckpointNode(
        index=index,
        lat=41.0,
        lng=-90.0 - index * 0.5,
        distance_miles=mile,
        elapsed_seconds=mile * 60.0,
        eta_utc=datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc) + timedelta(minutes=mile),
    )


def _wx(
    wind: float | None = 10.0,
    rain: float | None = 0.0,
    snow: float | None = 0.0,
    status: str = "AVAILABLE",
) -> WeatherForecastData:
    return WeatherForecastData(
        status=status,  # type: ignore[arg-type]
        forecast_time_utc=datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc),
        wind_speed_mph=wind,
        wind_gusts_mph=wind,
        rain_in_hr=rain,
        snowfall_cm=None if snow is None else snow * 2.54,
        rain_in_hr_override=None,
    ) if False else WeatherForecastData(
        status=status,  # type: ignore[arg-type]
        forecast_time_utc=datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc),
        wind_speed_mph=wind,
        wind_gusts_mph=wind,
        rain_in_hr=rain,
        snow_in_hr=snow,
        precipitation_in_hr=(rain or 0.0) + (snow or 0.0) if (rain is not None and snow is not None) else None,
        temperature_c=2.0,
        weather_code=2,
        weather_summary="Test weather",
    )


@pytest.mark.parametrize(
    ("wind", "expected"),
    [
        (0.0, "LOW"),
        (24.99, "LOW"),
        (25.0, "MODERATE"),
        (34.99, "MODERATE"),
        (35.0, "HIGH"),
        (44.99, "HIGH"),
        (45.0, "SEVERE"),
        (54.99, "SEVERE"),
        (55.0, "NO_TRAVEL"),
        (70.0, "NO_TRAVEL"),
    ],
)
def test_exact_wind_threshold_boundaries(wind, expected):
    res = calculate_checkpoint_risk(_wx(wind=wind, rain=0.0, snow=0.0), truck_load_weight_lbs=20000.0)
    assert res.wind_risk == expected
    assert res.risk_level == expected


@pytest.mark.parametrize(
    ("rain", "expected"),
    [
        (0.0, "LOW"),
        (0.099, "LOW"),
        (0.10, "MODERATE"),
        (0.249, "MODERATE"),
        (0.25, "HIGH"),
        (0.499, "HIGH"),
        (0.50, "SEVERE"),
        (1.00, "SEVERE"),
        (1.01, "NO_TRAVEL"),
    ],
)
def test_exact_rain_threshold_boundaries(rain, expected):
    res = calculate_checkpoint_risk(_wx(wind=5.0, rain=rain, snow=0.0), truck_load_weight_lbs=20000.0)
    assert res.rain_risk == expected
    assert res.risk_level == expected


@pytest.mark.parametrize(
    ("snow", "expected"),
    [
        (0.0, "LOW"),
        (0.499, "LOW"),
        (0.5, "MODERATE"),
        (0.999, "MODERATE"),
        (1.0, "HIGH"),
        (1.999, "HIGH"),
        (2.0, "SEVERE"),
        (3.0, "SEVERE"),
        (3.01, "NO_TRAVEL"),
    ],
)
def test_exact_snow_threshold_boundaries(snow, expected):
    res = calculate_checkpoint_risk(_wx(wind=5.0, rain=0.0, snow=snow), truck_load_weight_lbs=20000.0)
    assert res.snow_risk == expected
    assert res.risk_level == expected


def test_load_weight_overrides_exact_boundaries():
    # Wind 45-54 mph + load > 30,000 lb -> No Travel (<= 30,000 lb stays Severe)
    assert calculate_checkpoint_risk(_wx(wind=45.0), 30000.0).risk_level == "SEVERE"
    assert calculate_checkpoint_risk(_wx(wind=45.0), 30001.0).risk_level == "NO_TRAVEL"
    assert calculate_checkpoint_risk(_wx(wind=54.0), 35000.0).risk_level == "NO_TRAVEL"

    # Wind 35-44 mph + load > 40,000 lb -> Severe (<= 40,000 lb stays High)
    assert calculate_checkpoint_risk(_wx(wind=35.0), 40000.0).risk_level == "HIGH"
    assert calculate_checkpoint_risk(_wx(wind=35.0), 40001.0).risk_level == "SEVERE"
    assert calculate_checkpoint_risk(_wx(wind=44.0), 45000.0).risk_level == "SEVERE"

    # Wind >= 55 mph -> No Travel for every load (including empty 0 lb)
    assert calculate_checkpoint_risk(_wx(wind=55.0), 0.0).risk_level == "NO_TRAVEL"


def test_combined_weather_takes_highest_hazard_and_missing_stays_unknown():
    # Wind Low (10), Rain High (0.30), Snow Severe (2.5) -> Overall Severe
    combined = calculate_checkpoint_risk(_wx(wind=10.0, rain=0.30, snow=2.5), 25000.0)
    assert combined.risk_level == "SEVERE"

    # Missing individual field (snow=None) -> overall UNKNOWN (never Low!)
    partial_missing = calculate_checkpoint_risk(_wx(wind=10.0, rain=0.0, snow=None), 25000.0)
    assert partial_missing.snow_risk == "UNKNOWN"
    assert partial_missing.risk_level == "UNKNOWN"
    assert partial_missing.overall_score is None

    # Full MISSING status -> UNKNOWN
    full_missing = calculate_checkpoint_risk(_wx(wind=None, rain=None, snow=None, status="MISSING"), 25000.0)
    assert full_missing.risk_level == "UNKNOWN"

    # Confirmed NO_TRAVEL with another field missing still triggers NO_TRAVEL
    confirmed_no_travel = calculate_checkpoint_risk(_wx(wind=56.0, rain=0.0, snow=None), 25000.0)
    assert confirmed_no_travel.risk_level == "NO_TRAVEL"


def test_segment_with_unknown_endpoint_is_unknown_unless_severe_or_no_travel():
    low_res = calculate_checkpoint_risk(_wx(wind=8.0, rain=0.0, snow=0.0), 25000.0)
    unknown_res = calculate_checkpoint_risk(_wx(wind=None, rain=None, snow=None, status="MISSING"), 25000.0)
    seg_level, seg_score = combine_segment_risk(low_res, unknown_res)
    assert seg_level == "UNKNOWN"
    assert seg_score is None


def test_evaluate_route_risk_distance_weighted_metrics_and_checkpoint_count():
    cps = [_cp(0, 0.0), _cp(1, 25.0), _cp(2, 50.0), _cp(3, 60.0)]
    segs = [
        RouteSegmentGeo(0, 0.0, 25.0, 25.0, [(41.0, -90.0), (41.0, -90.5)]),
        RouteSegmentGeo(1, 25.0, 50.0, 25.0, [(41.0, -90.5), (41.0, -91.0)]),
        RouteSegmentGeo(2, 50.0, 60.0, 10.0, [(41.0, -91.0), (41.0, -91.2)]),
    ]
    # Segment 0 (25 mi): LOW
    # Segment 1 (25 mi): HIGH (wind 36 mph)
    # Segment 2 (10 mi): NO_TRAVEL (wind 56 mph)
    weathers = [
        _wx(wind=10.0),
        _wx(wind=12.0),
        _wx(wind=36.0),
        _wx(wind=56.0),
    ]

    _, scored_segs, summary = evaluate_route_risk(
        checkpoints=cps,
        weathers=weathers,
        segments_geo=segs,
        total_duration_seconds=3600.0,
        truck_load_weight_lbs=25000.0,
    )

    assert len(scored_segs) == 3
    assert summary.checkpoint_count == 4
    assert summary.total_miles == 60.0
    assert summary.low_miles == 25.0
    assert summary.high_miles == 25.0
    assert summary.no_travel_miles == 10.0
    assert summary.severe_miles == 0.0
    assert summary.unknown_miles == 0.0
    assert summary.max_checkpoint_risk == "NO_TRAVEL"
    assert summary.average_risk is not None
