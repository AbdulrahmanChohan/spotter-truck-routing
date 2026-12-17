from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import flexpolyline
import pytest

from routing.demo_provider import get_demo_scenario, list_demo_scenarios
from routing.factory import get_routing_provider
from routing.geometry import generate_checkpoints_and_segments, haversine_miles
from routing.here_client import HereRoutingClient
from routing.models_types import (
    GeocodedLocation,
    LocationNotFoundError,
    NoRouteFoundError,
    RoutingConfigurationError,
)
from routing.ors_client import OpenRouteServiceClient


def test_haversine_miles_known_distance():
    miles = haversine_miles(41.8781, -87.6298, 43.0389, -87.9065)
    assert 78.0 <= miles <= 85.0
    assert haversine_miles(41.8781, -87.6298, 41.8781, -87.6298) == 0.0


@pytest.mark.parametrize("interval", [10, 25, 50])
def test_generate_checkpoints_at_required_intervals(interval):
    pts = [(41.0, -88.0), (41.0, -89.0), (41.0, -89.91)]
    total_meters = 100.0 * 1609.344
    duration_sec = 7200.0
    dep = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)

    checkpoints, segments = generate_checkpoints_and_segments(
        polyline_points=pts,
        total_length_meters=total_meters,
        total_duration_seconds=duration_sec,
        departure_utc=dep,
        interval_miles=interval,
    )

    expected_count = (100 // interval) + 1
    assert len(checkpoints) == expected_count
    assert checkpoints[0].distance_miles == 0.0
    assert checkpoints[0].eta_utc == dep
    assert checkpoints[-1].distance_miles == 100.0
    assert checkpoints[-1].elapsed_seconds == 7200.0
    assert checkpoints[-1].eta_method == "uniform_duration_interpolation"
    assert len(segments) == len(checkpoints) - 1

    assert round(sum(s.length_miles for s in segments), 2) == 100.0
    for i in range(len(checkpoints) - 1):
        assert checkpoints[i].eta_utc < checkpoints[i + 1].eta_utc
        assert len(segments[i].coordinates) >= 2


def test_generate_checkpoints_uses_provider_section_durations_when_available():
    pts = [(41.0, -88.0), (41.0, -89.0), (41.0, -90.0)]
    # Two 50-mile sections: first takes 1 hour (fast), second takes 3 hours (congested/mountain)
    section_spans = [
        (50.0 * 1609.344, 3600.0),
        (50.0 * 1609.344, 10800.0),
    ]
    dep = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)
    checkpoints, _ = generate_checkpoints_and_segments(
        polyline_points=pts,
        total_length_meters=100.0 * 1609.344,
        total_duration_seconds=14400.0,
        departure_utc=dep,
        interval_miles=25,
        section_spans=section_spans,
    )

    # Mile 25 should be 0.5 * 3600 = 1800s; Mile 50 = 3600s; Mile 75 = 3600 + 5400 = 9000s
    assert checkpoints[1].elapsed_seconds == 1800.0
    assert checkpoints[2].elapsed_seconds == 3600.0
    assert checkpoints[3].elapsed_seconds == 9000.0
    assert checkpoints[2].eta_method == "provider_section_durations"
    assert checkpoints[2].eta_utc == dep + timedelta(seconds=3600)


def test_generate_checkpoints_short_route_and_partial_final_segment():
    pts = [(41.88, -87.63), (41.88, -88.20), (41.88, -88.80)]
    total_meters = 62.0 * 1609.344
    dep = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)

    checkpoints, segments = generate_checkpoints_and_segments(
        polyline_points=pts,
        total_length_meters=total_meters,
        total_duration_seconds=3600.0,
        departure_utc=dep,
        interval_miles=25,
    )

    assert [cp.distance_miles for cp in checkpoints] == [0.0, 25.0, 50.0, 62.0]
    assert [seg.length_miles for seg in segments] == [25.0, 25.0, 12.0]


def test_generate_checkpoints_rejects_invalid_interval():
    pts = [(41.0, -88.0), (41.5, -88.5)]
    with pytest.raises(ValueError):
        generate_checkpoints_and_segments(
            polyline_points=pts,
            total_length_meters=40000.0,
            total_duration_seconds=1800.0,
            departure_utc=datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc),
            interval_miles=15,
        )


def test_here_client_missing_api_key_fails_explicitly():
    client = HereRoutingClient(api_key="")
    with pytest.raises(RoutingConfigurationError) as exc_info:
        client.geocode("Chicago, IL")
    assert exc_info.value.code == "HERE_API_KEY_MISSING"


def test_here_client_geocode_and_preserves_exact_route_count():
    encoded_route_1 = flexpolyline.encode([(41.88, -87.63), (41.60, -90.50), (41.25, -95.93)])
    encoded_route_2 = flexpolyline.encode([(41.88, -87.63), (38.62, -90.20), (39.10, -94.58)])

    mock_session = MagicMock()
    geo_resp = MagicMock(status_code=200)
    geo_resp.json.return_value = {
        "items": [
            {
                "title": "Chicago, IL, United States",
                "address": {"label": "Chicago, IL, USA"},
                "position": {"lat": 41.8781, "lng": -87.6298},
            }
        ]
    }

    route_resp = MagicMock(status_code=200)
    route_resp.json.return_value = {
        "routes": [
            {
                "id": "r1",
                "routeLabels": [{"name": "I-80 W"}],
                "sections": [
                    {"polyline": encoded_route_1, "summary": {"length": 750000, "duration": 27000}}
                ],
            },
            {
                "id": "r2",
                "routeLabels": [{"name": "I-55 S"}],
                "sections": [
                    {"polyline": encoded_route_2, "summary": {"length": 820000, "duration": 29500}}
                ],
            },
        ]
    }

    mock_session.get.side_effect = [geo_resp, route_resp]
    client = HereRoutingClient(api_key="test-fake-key-for-unit-mock", session=mock_session)

    origin = client.geocode("Chicago, IL")
    dest = GeocodedLocation(query="Denver, CO", label="Denver, CO, USA", lat=39.7392, lng=-104.9903)
    routes = client.fetch_truck_routes(
        origin=origin,
        destination=dest,
        departure_utc=datetime(2026, 12, 16, 14, 0, tzinfo=timezone.utc),
        truck_load_weight_lbs=25000.0,
    )

    assert len(routes) == 2
    assert routes[0].provider_id == "here"
    assert routes[0].supports_truck_profile is True
    assert routes[0].supports_weight_limits is True
    assert routes[0].name == "Route 1 (I-80 W)"
    assert routes[0].section_spans == [(750000.0, 27000.0)]

    _, route_call_kwargs = mock_session.get.call_args_list[1]
    assert route_call_kwargs["params"]["transportMode"] == "truck"
    assert route_call_kwargs["params"]["alternatives"] == 2
    assert route_call_kwargs["params"]["vehicle[grossWeight]"] == 27216


def test_ors_client_geocode_and_hgv_corridor_alternatives():
    mock_session = MagicMock()
    geo_resp = MagicMock(status_code=200)
    geo_resp.json.return_value = {
        "features": [
            {
                "geometry": {"coordinates": [-87.6298, 41.8781]},
                "properties": {"label": "Chicago, IL, USA"},
            }
        ]
    }
    direct_resp = MagicMock(status_code=200)
    direct_resp.json.return_value = {
        "features": [
            {
                "geometry": {
                    "coordinates": [[-87.6298, 41.8781], [-95.9345, 41.2565], [-104.9903, 39.7392]]
                },
                "properties": {
                    "summary": {"distance": 1610000.0, "duration": 68000.0},
                    "segments": [{"distance": 1610000.0, "duration": 68000.0}],
                },
            }
        ]
    }
    alt_south = MagicMock(status_code=200)
    alt_south.json.return_value = {
        "features": [
            {
                "geometry": {
                    "coordinates": [[-87.6298, 41.8781], [-94.5786, 39.0997], [-104.9903, 39.7392]]
                },
                "properties": {
                    "summary": {"distance": 1810000.0, "duration": 78000.0},
                    "segments": [
                        {"distance": 900000.0, "duration": 39000.0},
                        {"distance": 910000.0, "duration": 39000.0},
                    ],
                },
            }
        ]
    }
    alt_north = MagicMock(status_code=200)
    alt_north.json.return_value = {
        "features": [
            {
                "geometry": {
                    "coordinates": [[-87.6298, 41.8781], [-96.7311, 43.5446], [-104.9903, 39.7392]]
                },
                "properties": {
                    "summary": {"distance": 1790000.0, "duration": 81000.0},
                    "segments": [
                        {"distance": 895000.0, "duration": 40500.0},
                        {"distance": 895000.0, "duration": 40500.0},
                    ],
                },
            }
        ]
    }
    mock_session.get.return_value = geo_resp
    mock_session.post.side_effect = [direct_resp, alt_south, alt_north]

    client = OpenRouteServiceClient(api_key="test-ors-key", session=mock_session)
    origin = client.geocode("Chicago, IL")
    dest = GeocodedLocation("Denver, CO", "Denver, CO, USA", 39.7392, -104.9903)
    routes = client.fetch_truck_routes(
        origin, dest, datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc), 35000.0
    )

    assert len(routes) == 3
    assert routes[0].provider_id == "ors"
    assert routes[0].supports_truck_profile is True
    assert "Direct" in routes[0].name
    assert len(routes[1].section_spans or []) == 2

    first_post_kwargs = mock_session.post.call_args_list[0].kwargs
    assert "alternative_routes" not in first_post_kwargs["json"]
    assert first_post_kwargs["json"]["options"]["profile_params"]["restrictions"]["weight"] > 30.0


def test_ors_client_falls_back_cleanly_if_corridor_alternatives_fail():
    mock_session = MagicMock()
    direct_resp = MagicMock(status_code=200)
    direct_resp.json.return_value = {
        "features": [
            {
                "geometry": {"coordinates": [[-87.63, 41.88], [-90.20, 38.63]]},
                "properties": {"summary": {"distance": 480000.0, "duration": 18000.0}},
            }
        ]
    }
    failed_alt = MagicMock(status_code=400)
    mock_session.post.side_effect = [direct_resp, failed_alt, failed_alt]

    client = OpenRouteServiceClient(api_key="test-ors-key", session=mock_session)
    origin = GeocodedLocation("Chicago, IL", "Chicago, IL", 41.88, -87.63)
    dest = GeocodedLocation("St. Louis, MO", "St. Louis, MO", 38.63, -90.20)
    routes = client.fetch_truck_routes(
        origin, dest, datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc), 35000.0
    )
    assert len(routes) == 1
    assert any("100 km" in n for n in routes[0].notices)


def test_ors_client_requests_alternatives_for_short_corridors():
    mock_session = MagicMock()
    dir_resp = MagicMock(status_code=200)
    dir_resp.json.return_value = {
        "features": [
            {
                "geometry": {"coordinates": [[-87.63, 41.88], [-87.90, 42.10]]},
                "properties": {"summary": {"distance": 40000.0, "duration": 2400.0}},
            },
            {
                "geometry": {"coordinates": [[-87.63, 41.88], [-87.85, 42.10]]},
                "properties": {"summary": {"distance": 43000.0, "duration": 2700.0}},
            },
        ]
    }
    mock_session.post.return_value = dir_resp

    client = OpenRouteServiceClient(api_key="test-ors-key", session=mock_session)
    origin = GeocodedLocation("A", "A", 41.88, -87.63)
    dest = GeocodedLocation("B", "B", 42.10, -87.90)
    routes = client.fetch_truck_routes(
        origin, dest, datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc), 20000.0
    )
    assert len(routes) == 2
    _, post_kwargs = mock_session.post.call_args
    assert post_kwargs["json"]["alternative_routes"]["target_count"] == 3


def test_provider_factory_selection(settings):
    settings.HERE_API_KEY = ""
    settings.ORS_API_KEY = ""
    settings.ROUTING_PROVIDER = "auto"

    with pytest.raises(RoutingConfigurationError):
        get_routing_provider("live")

    settings.ORS_API_KEY = "ors-key"
    assert get_routing_provider("live").provider_id == "ors"

    settings.HERE_API_KEY = "here-key"
    assert get_routing_provider("live").provider_id == "here"
    assert get_routing_provider("live", provider_preference="ors").provider_id == "ors"
    assert get_routing_provider("demo", demo_scenario_id="all_unsafe_blizzard").provider_id == "demo"


def test_here_client_raises_on_empty_geocode_or_empty_routes():
    mock_session = MagicMock()
    empty_geo = MagicMock(status_code=200)
    empty_geo.json.return_value = {"items": []}
    mock_session.get.return_value = empty_geo

    client = HereRoutingClient(api_key="test-key", session=mock_session)
    with pytest.raises(LocationNotFoundError):
        client.geocode("Nonexistent Nowhere Place")

    empty_routes = MagicMock(status_code=200)
    empty_routes.json.return_value = {"routes": []}
    mock_session.get.return_value = empty_routes
    origin = GeocodedLocation("A", "A", 41.0, -87.0)
    dest = GeocodedLocation("B", "B", 39.0, -104.0)
    with pytest.raises(NoRouteFoundError):
        client.fetch_truck_routes(origin, dest, datetime(2026, 12, 16, 14, 0, tzinfo=timezone.utc), 10000)


def test_demo_scenarios_exist_and_include_all_unsafe_blizzard():
    scenarios = list_demo_scenarios()
    assert len(scenarios) >= 4
    chi_den = get_demo_scenario("chicago_denver")
    assert len(chi_den.routes) == 3
    msp_kc = get_demo_scenario("minneapolis_kansas_city")
    assert len(msp_kc.routes) == 2
    blizzard = get_demo_scenario("all_unsafe_blizzard")
    assert len(blizzard.routes) == 2


def test_auto_provider_falls_back_from_here_error_to_ors(settings):
    from routing.factory import FallbackRoutingProvider
    from routing.models_types import RawRouteData, RoutingUpstreamError

    settings.HERE_API_KEY = "here-key"
    settings.ORS_API_KEY = "ors-key"
    settings.ROUTING_PROVIDER = "auto"
    settings.HTTP_TIMEOUT_SECONDS = 15.0

    provider = get_routing_provider("live", provider_preference="auto")
    assert isinstance(provider, FallbackRoutingProvider)
    assert provider.provider_id == "here"
    assert provider._providers[0].timeout_seconds <= 6.0  # strict per-provider budget

    # Simulate HERE timeout on geocode -> automatic fallback to ORS
    here_client, ors_client = provider._providers
    here_client.geocode = MagicMock(
        side_effect=RoutingUpstreamError("HERE timed out", status_code=502)
    )
    expected_origin = GeocodedLocation("Chicago, IL", "Chicago, IL, USA", 41.88, -87.63)
    expected_dest = GeocodedLocation("Denver, CO", "Denver, CO, USA", 39.74, -104.99)
    ors_client.geocode = MagicMock(side_effect=[expected_origin, expected_dest])
    ors_client.fetch_truck_routes = MagicMock(
        return_value=[
            RawRouteData(
                route_id="ors-1",
                name="ORS HGV Route 1 (Direct)",
                polyline_points=[(41.88, -87.63), (39.74, -104.99)],
                total_length_meters=1609344.0,
                total_duration_seconds=64800.0,
                notices=[],
                provider_id="ors",
            ),
            RawRouteData(
                route_id="ors-2",
                name="ORS HGV Route 2 (Northern Corridor)",
                polyline_points=[(41.88, -87.63), (42.5, -96.0), (39.74, -104.99)],
                total_length_meters=1750000.0,
                total_duration_seconds=72000.0,
                notices=[],
                provider_id="ors",
            ),
            RawRouteData(
                route_id="ors-3",
                name="ORS HGV Route 3 (Southern Corridor)",
                polyline_points=[(41.88, -87.63), (38.6, -96.0), (39.74, -104.99)],
                total_length_meters=1800000.0,
                total_duration_seconds=74000.0,
                notices=[],
                provider_id="ors",
            ),
        ]
    )

    origin = provider.geocode("Chicago, IL")
    dest = provider.geocode("Denver, CO")
    routes = provider.fetch_truck_routes(
        origin, dest, datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc), 36000.0
    )

    assert len(routes) == 3
    assert provider.provider_id == "ors"
    assert "Auto-Fallback" in provider.display_name
    assert any("fulfilled via OpenRouteService" in n for n in routes[0].notices)
    # After geocode failed over to ORS, dest did not waste budget retrying HERE
    assert here_client.geocode.call_count == 1
    assert ors_client.geocode.call_count == 2
