from unittest.mock import patch

import pytest
from rest_framework.test import APIClient

from routing.models_types import GeocodedLocation, RawRouteData, RoutingUpstreamError


@pytest.mark.django_db
def test_health_and_demo_scenarios_endpoints(settings):
    settings.HERE_API_KEY = ""
    settings.ORS_API_KEY = ""
    client = APIClient()

    health = client.get("/api/health/")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert health.json()["here_api_configured"] is False
    assert health.json()["ors_api_configured"] is False
    assert health.json()["active_live_provider"] is None

    scenarios = client.get("/api/demo-scenarios/")
    assert scenarios.status_code == 200
    assert len(scenarios.json()["scenarios"]) >= 4


@pytest.mark.django_db
def test_live_mode_without_api_keys_returns_explicit_503(settings):
    settings.HERE_API_KEY = ""
    settings.ORS_API_KEY = ""
    client = APIClient()

    resp = client.post(
        "/api/routes/analyze/",
        {
            "origin": "Chicago, IL",
            "destination": "Denver, CO",
            "departure_datetime": "2026-12-16T12:00:00Z",
            "truck_load_weight_lbs": 25000,
            "checkpoint_interval_miles": 25,
            "forecast_offset_hours": 0,
            "mode": "live",
        },
        format="json",
    )
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "ROUTING_API_KEY_MISSING"


@pytest.mark.django_db
def test_live_mode_handles_routing_upstream_failure_cleanly(settings):
    settings.HERE_API_KEY = "test-here-key"
    settings.ORS_API_KEY = ""
    client = APIClient()

    with patch("routing.here_client.HereRoutingClient.geocode") as mock_geo:
        mock_geo.side_effect = RoutingUpstreamError("HERE Geocoding timeout", status_code=502)
        resp = client.post(
            "/api/routes/analyze/",
            {
                "origin": "Chicago, IL",
                "destination": "Denver, CO",
                "departure_datetime": "2026-12-16T12:00:00Z",
                "truck_load_weight_lbs": 25000,
                "checkpoint_interval_miles": 25,
                "forecast_offset_hours": 0,
                "mode": "live",
            },
            format="json",
        )
    assert resp.status_code == 502
    assert resp.json()["error"]["code"] == "ROUTING_UPSTREAM_ERROR"


@pytest.mark.django_db
def test_validation_rejects_bad_interval_weight_or_offset():
    client = APIClient()

    resp = client.post(
        "/api/routes/analyze/",
        {
            "origin": "Chicago, IL",
            "destination": "Denver, CO",
            "departure_datetime": "2026-12-16T12:00:00Z",
            "truck_load_weight_lbs": 95000,
            "checkpoint_interval_miles": 15,
            "forecast_offset_hours": 60,
            "mode": "demo",
        },
        format="json",
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"


@pytest.mark.django_db
def test_demo_mode_end_to_end_and_slider_offset_reevaluation():
    client = APIClient()

    resp = client.post(
        "/api/routes/analyze/",
        {
            "origin": "Chicago, IL",
            "destination": "Denver, CO",
            "departure_datetime": "2026-12-16T12:00:00Z",
            "truck_load_weight_lbs": 36000,
            "checkpoint_interval_miles": 50,
            "forecast_offset_hours": 0,
            "mode": "demo",
            "demo_scenario_id": "chicago_denver",
        },
        format="json",
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["is_demo"] is True
    assert data["no_safe_route_available"] is False
    assert data["routes_count"] == 3
    assert len(data["timeline_0_48h"]) == 49
    assert data["routes"][0]["rank"] == 1
    assert data["routes"][0]["route_id"] == "demo-chi-den-i70"
    assert data["routes"][0]["is_recommended"] is True
    assert data["routes"][0]["summary"]["checkpoint_count"] > 0

    analysis_id = data["analysis_id"]
    shifted = client.get(f"/api/analyses/{analysis_id}/?offset_hours=30")
    assert shifted.status_code == 200
    shifted_data = shifted.json()
    assert shifted_data["forecast_offset_hours"] == 30
    assert shifted_data["routes"][0]["summary"]["no_travel_miles"] == 0.0


@pytest.mark.django_db
def test_all_unsafe_blizzard_demo_reports_no_safe_route_available():
    client = APIClient()
    resp = client.post(
        "/api/routes/analyze/",
        {
            "departure_datetime": "2026-12-16T12:00:00Z",
            "truck_load_weight_lbs": 35000,
            "checkpoint_interval_miles": 25,
            "forecast_offset_hours": 0,
            "mode": "demo",
            "demo_scenario_id": "all_unsafe_blizzard",
        },
        format="json",
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["no_safe_route_available"] is True
    assert "NO SAFE ROUTE AVAILABLE" in data["overall_recommendation"]
    assert all(r["is_recommended"] is False for r in data["routes"])


@pytest.mark.django_db
def test_live_mode_with_mocked_clients_preserves_missing_weather_as_unknown(settings):
    settings.HERE_API_KEY = "unit-test-key"
    settings.ORS_API_KEY = ""
    client = APIClient()

    with (
        patch("routing.here_client.HereRoutingClient.geocode") as mock_geocode,
        patch("routing.here_client.HereRoutingClient.fetch_truck_routes") as mock_routes,
        patch("api.services.OpenMeteoClient.fetch_hourly_forecasts") as mock_weather,
    ):
        mock_geocode.side_effect = [
            GeocodedLocation("Chicago, IL", "Chicago, IL, USA", 41.88, -87.63),
            GeocodedLocation("Milwaukee, WI", "Milwaukee, WI, USA", 43.04, -87.91),
        ]
        mock_routes.return_value = [
            RawRouteData(
                route_id="here-1",
                name="Route 1 (I-94 W)",
                polyline_points=[(41.88, -87.63), (42.45, -87.85), (43.04, -87.91)],
                total_length_meters=90 * 1609.344,
                total_duration_seconds=5400.0,
                notices=[],
                provider_id="here",
            )
        ]
        mock_weather.return_value = {}

        resp = client.post(
            "/api/routes/analyze/",
            {
                "origin": "Chicago, IL",
                "destination": "Milwaukee, WI",
                "departure_datetime": "2026-12-16T12:00:00Z",
                "truck_load_weight_lbs": 30000,
                "checkpoint_interval_miles": 25,
                "forecast_offset_hours": 0,
                "mode": "live",
            },
            format="json",
        )

    assert resp.status_code == 200
    body = resp.json()
    assert body["is_demo"] is False
    assert body["routes_count"] == 1
    route = body["routes"][0]
    assert route["is_recommended"] is False
    assert route["summary"]["has_missing_weather"] is True
    assert route["summary"]["unknown_miles"] == route["summary"]["total_miles"]
    assert route["summary"]["low_miles"] == 0.0
    assert route["recommendation_status"] == "INCOMPLETE_DATA"


@pytest.mark.django_db
def test_weather_point_check_endpoint_validates_and_evaluates():
    client = APIClient()
    bad = client.post(
        "/api/weather/check/",
        {"lat": 120.0, "lng": -87.63, "eta_datetime": "2026-12-16T12:00:00Z"},
        format="json",
    )
    assert bad.status_code == 400

    with patch("api.views.OpenMeteoClient.fetch_hourly_forecasts") as mock_wx:
        mock_wx.return_value = {}
        ok = client.post(
            "/api/weather/check/",
            {
                "lat": 41.88,
                "lng": -87.63,
                "eta_datetime": "2026-12-16T12:00:00Z",
                "truck_load_weight_lbs": 35000,
            },
            format="json",
        )
    assert ok.status_code == 200
    assert ok.json()["weather"]["status"] == "MISSING"
    assert ok.json()["risk"]["risk_level"] == "UNKNOWN"


@pytest.mark.django_db
@pytest.mark.parametrize("scenario_id", ["seattle_salt_lake", "chicago_denver", "all_unsafe_blizzard"])
def test_demo_offsets_0_16_24_48_all_succeed_cleanly(scenario_id):
    client = APIClient()
    init = client.post(
        "/api/routes/analyze/",
        {
            "departure_datetime": "2026-12-16T12:45:00Z",
            "truck_load_weight_lbs": 42000,
            "checkpoint_interval_miles": 25,
            "forecast_offset_hours": 0,
            "mode": "demo",
            "demo_scenario_id": scenario_id,
        },
        format="json",
    )
    assert init.status_code == 200
    analysis_id = init.json()["analysis_id"]

    for offset in (0, 16, 24, 48):
        shifted = client.get(f"/api/analyses/{analysis_id}/?offset_hours={offset}")
        assert shifted.status_code == 200
        body = shifted.json()
        assert body["forecast_offset_hours"] == offset
        assert body["departure_advice"]["current_offset_hours"] == offset
        assert len(body["routes"]) >= 2


@pytest.mark.django_db
def test_live_auto_fallback_from_here_timeout_to_ors_and_48h_beyond_forecast(settings):
    from datetime import datetime, timedelta, timezone
    from weather.models_types import HourlyWeatherSeries, WeatherForecastData
    from weather.open_meteo_client import coord_cache_key

    settings.HERE_API_KEY = "here-key"
    settings.ORS_API_KEY = "ors-key"
    settings.ROUTING_PROVIDER = "auto"

    client = APIClient()
    dep = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)

    # Forecast only covers 52 hours; +48h + 10h trip reaches hour +58 -> tail checkpoints become UNKNOWN cleanly
    def fake_weather(coordinates, start_utc, end_utc):
        out = {}
        for lat, lng in coordinates:
            key = coord_cache_key(lat, lng)
            slots = {}
            for h in range(-1, 53):
                t = dep + timedelta(hours=h)
                slots[t] = WeatherForecastData(
                    status="AVAILABLE",
                    forecast_time_utc=t,
                    wind_speed_mph=14.0,
                    wind_gusts_mph=18.0,
                    rain_in_hr=0.0,
                    snow_in_hr=0.0,
                    precipitation_in_hr=0.0,
                    temperature_c=3.0,
                    weather_code=1,
                    weather_summary="Mainly clear",
                )
            out[key] = HourlyWeatherSeries(
                lat=key[0],
                lng=key[1],
                hourly_by_utc=slots,
                forecast_range_start_utc=dep - timedelta(hours=1),
                forecast_range_end_utc=dep + timedelta(hours=52),
            )
        return out

    ors_routes = [
        RawRouteData(
            route_id=f"ors-{i}",
            name=f"ORS HGV Route {i}",
            polyline_points=[(41.88, -87.63), (41.25 + i * 0.4, -96.0), (39.74, -104.99)],
            total_length_meters=900 * 1609.344,
            total_duration_seconds=36000.0,  # 10h trip
            notices=[],
            provider_id="ors",
        )
        for i in range(1, 4)
    ]

    with (
        patch("routing.here_client.HereRoutingClient.geocode") as here_geo,
        patch("routing.ors_client.OpenRouteServiceClient.geocode") as ors_geo,
        patch("routing.ors_client.OpenRouteServiceClient.fetch_truck_routes") as ors_fetch,
        patch("api.services.OpenMeteoClient.fetch_hourly_forecasts", side_effect=fake_weather),
    ):
        here_geo.side_effect = RoutingUpstreamError("HERE timeout", status_code=502)
        ors_geo.side_effect = [
            GeocodedLocation("Chicago, IL", "Chicago, IL, USA", 41.88, -87.63),
            GeocodedLocation("Denver, CO", "Denver, CO, USA", 39.74, -104.99),
        ]
        ors_fetch.return_value = ors_routes

        resp = client.post(
            "/api/routes/analyze/",
            {
                "origin": "Chicago, IL",
                "destination": "Denver, CO",
                "departure_datetime": "2026-12-16T12:00:00Z",
                "truck_load_weight_lbs": 36000,
                "checkpoint_interval_miles": 50,
                "forecast_offset_hours": 0,
                "mode": "live",
                "provider_preference": "auto",
            },
            format="json",
        )

    assert resp.status_code == 200
    body = resp.json()
    assert body["routes_count"] == 3
    assert body["provider_info"]["provider_id"] == "ors"
    assert "Auto-Fallback" in body["provider_info"]["display_name"]

    # Re-evaluating at +48h where trip ends at +58h (> 52h horizon) must succeed 200 and flag UNKNOWN
    shifted_48 = client.get(f"/api/analyses/{body['analysis_id']}/?offset_hours=48")
    assert shifted_48.status_code == 200
    body_48 = shifted_48.json()
    assert body_48["forecast_offset_hours"] == 48
    assert body_48["routes"][0]["summary"]["has_missing_weather"] is True
    assert body_48["routes"][0]["summary"]["unknown_miles"] > 0
