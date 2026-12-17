from datetime import datetime, timedelta, timezone
import logging
from typing import Any, Optional

from django.conf import settings
from django.core.cache import cache

from recommendations.ranking import (
    build_timeline_and_advice,
    compute_advice_from_timeline,
    evaluate_routes_at_departure,
)
from risk_engine.scoring import classify_load_weight
from routing.demo_provider import get_demo_scenario
from routing.factory import get_routing_provider
from routing.geometry import generate_checkpoints_and_segments
from routing.models_types import RawRouteData, RoutingServiceError
from routing.providers import BaseRoutingProvider
from weather.demo_weather import build_demo_weather_series
from weather.models_types import HourlyWeatherSeries, WeatherForecastData
from weather.open_meteo_client import OpenMeteoClient

from .models import RouteAnalysisSnapshot
from .serializers import (
    serialize_departure_advice,
    serialize_geocoded_place,
    serialize_ranked_route,
    serialize_timeline_slot,
)

logger = logging.getLogger(__name__)

DEMO_DISCLAIMER = (
    "Using simulated US freight corridor geometry and deterministic 48-hour "
    "storm wave forecasts. Switch to Live API for real routing and Open-Meteo weather."
)


def _serialize_raw_routes(raw_routes: list[RawRouteData]) -> list[dict[str, Any]]:
    return [
        {
            "route_id": r.route_id,
            "name": r.name,
            "polyline_points": [[lat, lng] for lat, lng in r.polyline_points],
            "total_length_meters": r.total_length_meters,
            "total_duration_seconds": r.total_duration_seconds,
            "notices": r.notices,
            "section_spans": (
                [[float(a), float(b)] for a, b in r.section_spans]
                if r.section_spans
                else None
            ),
            "provider_id": r.provider_id,
            "supports_truck_profile": r.supports_truck_profile,
            "supports_weight_limits": r.supports_weight_limits,
        }
        for r in raw_routes
    ]


def _deserialize_raw_routes(items: list[dict[str, Any]]) -> list[RawRouteData]:
    return [
        RawRouteData(
            route_id=item["route_id"],
            name=item["name"],
            polyline_points=[(float(pt[0]), float(pt[1])) for pt in item["polyline_points"]],
            total_length_meters=float(item["total_length_meters"]),
            total_duration_seconds=float(item["total_duration_seconds"]),
            notices=list(item.get("notices") or []),
            section_spans=(
                [(float(a), float(b)) for a, b in item["section_spans"]]
                if item.get("section_spans")
                else None
            ),
            provider_id=item.get("provider_id", "unknown"),
            supports_truck_profile=bool(item.get("supports_truck_profile", True)),
            supports_weight_limits=bool(item.get("supports_weight_limits", True)),
        )
        for item in items
    ]


def _serialize_weather_map(
    weather_by_coord: dict[tuple[float, float], HourlyWeatherSeries]
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for (lat, lng), series in weather_by_coord.items():
        key = f"{lat:.2f},{lng:.2f}"
        out[key] = {
            "lat": series.lat,
            "lng": series.lng,
            "error_reason": series.error_reason,
            "forecast_range_start_utc": (
                series.forecast_range_start_utc.astimezone(timezone.utc).isoformat()
                if series.forecast_range_start_utc
                else None
            ),
            "forecast_range_end_utc": (
                series.forecast_range_end_utc.astimezone(timezone.utc).isoformat()
                if series.forecast_range_end_utc
                else None
            ),
            "hourly": {
                dt.astimezone(timezone.utc).isoformat(): {
                    "status": wx.status,
                    "forecast_time_utc": (
                        wx.forecast_time_utc.astimezone(timezone.utc).isoformat()
                        if wx.forecast_time_utc is not None
                        else None
                    ),
                    "wind_speed_mph": wx.wind_speed_mph,
                    "wind_gusts_mph": wx.wind_gusts_mph,
                    "rain_in_hr": wx.rain_in_hr,
                    "snow_in_hr": wx.snow_in_hr,
                    "precipitation_in_hr": wx.precipitation_in_hr,
                    "temperature_c": wx.temperature_c,
                    "weather_code": wx.weather_code,
                    "weather_summary": wx.weather_summary,
                    "is_interpolated": wx.is_interpolated,
                    "interpolation_note": wx.interpolation_note,
                    "reason": wx.reason,
                }
                for dt, wx in series.hourly_by_utc.items()
            },
        }
    return out


def _deserialize_weather_map(
    payload: dict[str, Any]
) -> dict[tuple[float, float], HourlyWeatherSeries]:
    result: dict[tuple[float, float], HourlyWeatherSeries] = {}
    for key_str, entry in payload.items():
        lat_str, lng_str = key_str.split(",")
        coord_key = (round(float(lat_str), 2), round(float(lng_str), 2))
        hourly_map: dict[datetime, WeatherForecastData] = {}
        for dt_str, wx_dict in (entry.get("hourly") or {}).items():
            dt = datetime.fromisoformat(dt_str).astimezone(timezone.utc)
            ft_str = wx_dict.get("forecast_time_utc")
            ft = datetime.fromisoformat(ft_str).astimezone(timezone.utc) if ft_str else None
            hourly_map[dt] = WeatherForecastData(
                status=wx_dict["status"],
                forecast_time_utc=ft,
                wind_speed_mph=wx_dict["wind_speed_mph"],
                wind_gusts_mph=wx_dict["wind_gusts_mph"],
                rain_in_hr=wx_dict.get("rain_in_hr"),
                snow_in_hr=wx_dict.get("snow_in_hr"),
                precipitation_in_hr=wx_dict.get("precipitation_in_hr"),
                temperature_c=wx_dict.get("temperature_c"),
                weather_code=wx_dict.get("weather_code"),
                weather_summary=wx_dict["weather_summary"],
                is_interpolated=bool(wx_dict.get("is_interpolated", False)),
                interpolation_note=wx_dict.get("interpolation_note"),
                reason=wx_dict.get("reason"),
            )
        rs = entry.get("forecast_range_start_utc")
        re_ = entry.get("forecast_range_end_utc")
        result[coord_key] = HourlyWeatherSeries(
            lat=float(entry["lat"]),
            lng=float(entry["lng"]),
            hourly_by_utc=hourly_map,
            forecast_range_start_utc=datetime.fromisoformat(rs).astimezone(timezone.utc) if rs else None,
            forecast_range_end_utc=datetime.fromisoformat(re_).astimezone(timezone.utc) if re_ else None,
            error_reason=entry.get("error_reason"),
        )
    return result


def _collect_checkpoint_coords(
    raw_routes: list[RawRouteData],
    base_departure_utc: datetime,
    checkpoint_interval_miles: int,
) -> tuple[list[tuple[float, float]], float]:
    coords: list[tuple[float, float]] = []
    max_duration = 0.0
    for route in raw_routes[:3]:
        max_duration = max(max_duration, route.total_duration_seconds)
        cps, _ = generate_checkpoints_and_segments(
            polyline_points=route.polyline_points,
            total_length_meters=route.total_length_meters,
            total_duration_seconds=route.total_duration_seconds,
            departure_utc=base_departure_utc,
            interval_miles=checkpoint_interval_miles,
            section_spans=route.section_spans,
        )
        for cp in cps:
            coords.append((cp.lat, cp.lng))
    return coords, max_duration


def _compute_forecast_range(
    weather_by_coord: dict[tuple[float, float], HourlyWeatherSeries]
) -> dict[str, Optional[str]]:
    starts = [
        s.forecast_range_start_utc
        for s in weather_by_coord.values()
        if s.forecast_range_start_utc is not None
    ]
    ends = [
        s.forecast_range_end_utc
        for s in weather_by_coord.values()
        if s.forecast_range_end_utc is not None
    ]
    return {
        "start": min(starts).astimezone(timezone.utc).isoformat() if starts else None,
        "end": max(ends).astimezone(timezone.utc).isoformat() if ends else None,
    }


def _provider_info_from_routes(
    mode: str,
    raw_routes: list[RawRouteData],
    provider: Optional[BaseRoutingProvider] = None,
) -> dict[str, Any]:
    if provider is not None:
        return {
            "provider_id": provider.provider_id,
            "display_name": provider.display_name,
            "supports_truck_profile": provider.supports_truck_profile,
            "supports_weight_limits": provider.supports_weight_limits,
        }
    first = raw_routes[0] if raw_routes else None
    pid = first.provider_id if first else ("demo" if mode == "demo" else "unknown")
    display_map = {
        "here": "HERE Routing API v8 (Truck Profile)",
        "ors": "OpenRouteService (driving-hgv)",
        "demo": "Simulated Demo Corridors (No Truck Restrictions Verified)",
    }
    return {
        "provider_id": pid,
        "display_name": display_map.get(pid, pid),
        "supports_truck_profile": first.supports_truck_profile if first else (mode != "demo"),
        "supports_weight_limits": first.supports_weight_limits if first else (mode != "demo"),
    }


def _build_response_payload(
    snapshot: RouteAnalysisSnapshot,
    raw_routes: list[RawRouteData],
    weather_by_coord: dict[tuple[float, float], HourlyWeatherSeries],
    offset_hours: int,
    provider: Optional[BaseRoutingProvider] = None,
) -> dict[str, Any]:
    base_dep = snapshot.base_departure_utc.astimezone(timezone.utc)
    effective_dep = base_dep + timedelta(hours=offset_hours)
    ranking_res = evaluate_routes_at_departure(
        raw_routes=raw_routes,
        weather_by_coord=weather_by_coord,
        departure_utc=effective_dep,
        checkpoint_interval_miles=snapshot.checkpoint_interval_miles,
        truck_load_weight_lbs=snapshot.truck_load_weight_lbs,
    )
    cache_key = f"analysis_timeline:{snapshot.id}"
    timeline = cache.get(cache_key)
    if isinstance(timeline, list) and len(timeline) == 49:
        advice = compute_advice_from_timeline(timeline, offset_hours)
    else:
        timeline, advice = build_timeline_and_advice(
            raw_routes=raw_routes,
            weather_by_coord=weather_by_coord,
            base_departure_utc=base_dep,
            current_offset_hours=offset_hours,
            checkpoint_interval_miles=snapshot.checkpoint_interval_miles,
            truck_load_weight_lbs=snapshot.truck_load_weight_lbs,
        )
        try:
            cache.set(cache_key, timeline, timeout=3600)
        except Exception:
            pass

    return {
        "analysis_id": str(snapshot.id),
        "mode": snapshot.mode,
        "is_demo": snapshot.mode == "demo",
        "data_source": snapshot.data_source,
        "demo_disclaimer": snapshot.demo_disclaimer,
        "provider_info": _provider_info_from_routes(snapshot.mode, raw_routes, provider),
        "origin": snapshot.origin_json,
        "destination": snapshot.destination_json,
        "base_departure_utc": base_dep.isoformat(),
        "effective_departure_utc": effective_dep.isoformat(),
        "forecast_offset_hours": offset_hours,
        "forecast_range_utc": _compute_forecast_range(weather_by_coord),
        "checkpoint_interval_miles": snapshot.checkpoint_interval_miles,
        "truck_load_weight_lbs": snapshot.truck_load_weight_lbs,
        "load_category": classify_load_weight(snapshot.truck_load_weight_lbs),
        "routes_count": len(ranking_res.routes),
        "no_safe_route_available": ranking_res.no_safe_route_available,
        "overall_recommendation": ranking_res.overall_recommendation,
        "routes": [serialize_ranked_route(r) for r in ranking_res.routes],
        "departure_advice": serialize_departure_advice(advice),
        "timeline_0_48h": [serialize_timeline_slot(slot) for slot in timeline],
    }


def analyze_routes(
    *,
    origin_query: str,
    destination_query: str,
    departure_utc: datetime,
    truck_load_weight_lbs: float,
    checkpoint_interval_miles: int,
    forecast_offset_hours: int,
    mode: str,
    provider_preference: str = "auto",
    demo_scenario_id: str = "chicago_denver",
    routing_provider: Optional[BaseRoutingProvider] = None,
    weather_client: Optional[OpenMeteoClient] = None,
) -> dict[str, Any]:
    provider = routing_provider or get_routing_provider(
        mode=mode,
        provider_preference=provider_preference,
        demo_scenario_id=demo_scenario_id,
    )

    if mode == "demo":
        scenario_key = demo_scenario_id or "chicago_denver"
        try:
            scenario = get_demo_scenario(scenario_key)
        except KeyError as exc:
            raise RoutingServiceError(str(exc), code="INVALID_DEMO_SCENARIO", status_code=400) from exc

        origin_loc = scenario.origin
        dest_loc = scenario.destination
        raw_routes = provider.fetch_truck_routes(
            origin=origin_loc,
            destination=dest_loc,
            departure_utc=departure_utc,
            truck_load_weight_lbs=truck_load_weight_lbs,
        )[:3]
        coords, max_dur_sec = _collect_checkpoint_coords(
            raw_routes, departure_utc, checkpoint_interval_miles
        )
        total_span_hours = int(max_dur_sec // 3600) + 54
        weather_by_coord = build_demo_weather_series(
            scenario_id=scenario.id,
            coordinates=coords,
            base_departure_utc=departure_utc,
            total_hours=max(72, total_span_hours),
        )
        data_source = f"demo_simulation:{scenario.id}"
        disclaimer: Optional[str] = DEMO_DISCLAIMER
    else:
        w_client = weather_client or OpenMeteoClient(
            base_url=settings.OPEN_METEO_BASE_URL,
            timeout_seconds=settings.HTTP_TIMEOUT_SECONDS,
        )
        origin_loc = provider.geocode(origin_query)
        dest_loc = provider.geocode(destination_query)
        raw_routes = provider.fetch_truck_routes(
            origin=origin_loc,
            destination=dest_loc,
            departure_utc=departure_utc,
            truck_load_weight_lbs=truck_load_weight_lbs,
        )[:3]
        coords, max_dur_sec = _collect_checkpoint_coords(
            raw_routes, departure_utc, checkpoint_interval_miles
        )
        window_start = departure_utc - timedelta(hours=1)
        window_end = departure_utc + timedelta(hours=49) + timedelta(seconds=max_dur_sec)
        weather_by_coord = w_client.fetch_hourly_forecasts(
            coordinates=coords,
            start_utc=window_start,
            end_utc=window_end,
        )
        data_source = f"{provider.provider_id}+open_meteo"
        disclaimer = None

    logger.info(
        "Route analysis created (mode=%s, provider=%s, routes=%d)",
        mode,
        provider.provider_id,
        len(raw_routes),
    )

    snapshot = RouteAnalysisSnapshot.objects.create(
        mode=mode,
        data_source=data_source,
        demo_disclaimer=disclaimer,
        origin_json=serialize_geocoded_place(origin_loc),
        destination_json=serialize_geocoded_place(dest_loc),
        base_departure_utc=departure_utc,
        checkpoint_interval_miles=checkpoint_interval_miles,
        truck_load_weight_lbs=truck_load_weight_lbs,
        routes_json=_serialize_raw_routes(raw_routes),
        weather_json=_serialize_weather_map(weather_by_coord),
    )

    return _build_response_payload(
        snapshot=snapshot,
        raw_routes=raw_routes,
        weather_by_coord=weather_by_coord,
        offset_hours=forecast_offset_hours,
        provider=provider,
    )


def re_evaluate_snapshot(
    snapshot: RouteAnalysisSnapshot,
    offset_hours: int,
) -> dict[str, Any]:
    raw_routes = _deserialize_raw_routes(snapshot.routes_json)
    weather_by_coord = _deserialize_weather_map(snapshot.weather_json)
    return _build_response_payload(
        snapshot=snapshot,
        raw_routes=raw_routes,
        weather_by_coord=weather_by_coord,
        offset_hours=offset_hours,
    )
