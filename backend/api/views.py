from datetime import timedelta
from typing import Any

from django.conf import settings
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from risk_engine.scoring import calculate_checkpoint_risk
from routing.demo_provider import list_demo_scenarios
from routing.models_types import RoutingServiceError
from weather.open_meteo_client import OpenMeteoClient, coord_cache_key, match_weather_for_eta

from .models import RouteAnalysisSnapshot
from .serializers import AnalyzeRoutesRequestSerializer, WeatherPointCheckSerializer
from .services import analyze_routes, re_evaluate_snapshot


def _error_response(
    code: str,
    message: str,
    http_status: int,
    details: Any = None,
) -> Response:
    payload: dict[str, Any] = {
        "error": {
            "code": code,
            "message": message,
        }
    }
    if details is not None:
        payload["error"]["details"] = details
    return Response(payload, status=http_status)


class HealthView(APIView):
    def get(self, request: Request) -> Response:
        here_configured = bool(getattr(settings, "HERE_API_KEY", "").strip())
        ors_configured = bool(getattr(settings, "ORS_API_KEY", "").strip())
        active_provider = (
            "here" if here_configured else ("ors" if ors_configured else None)
        )
        return Response(
            {
                "status": "ok",
                "here_api_configured": here_configured,
                "ors_api_configured": ors_configured,
                "active_live_provider": active_provider,
                "open_meteo_url": settings.OPEN_METEO_BASE_URL,
            }
        )


class DemoScenariosView(APIView):
    def get(self, request: Request) -> Response:
        scenarios = [
            {
                "id": s.id,
                "name": s.name,
                "origin": s.origin.label,
                "destination": s.destination.label,
                "description": s.description,
                "recommended_load_weight_lbs": s.recommended_load_weight_lbs,
                "routes_count": len(s.routes),
            }
            for s in list_demo_scenarios()
        ]
        return Response({"scenarios": scenarios})


class AnalyzeRoutesView(APIView):
    def post(self, request: Request) -> Response:
        serializer = AnalyzeRoutesRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return _error_response(
                code="VALIDATION_ERROR",
                message="Invalid route analysis request parameters.",
                http_status=status.HTTP_400_BAD_REQUEST,
                details=serializer.errors,
            )

        data = serializer.validated_data
        try:
            result = analyze_routes(
                origin_query=data["origin"],
                destination_query=data["destination"],
                departure_utc=data["departure_datetime"],
                truck_load_weight_lbs=data["truck_load_weight_lbs"],
                checkpoint_interval_miles=int(data["checkpoint_interval_miles"]),
                forecast_offset_hours=int(data["forecast_offset_hours"]),
                mode=data["mode"],
                provider_preference=data.get("provider_preference") or "auto",
                demo_scenario_id=data.get("demo_scenario_id") or "chicago_denver",
            )
        except RoutingServiceError as exc:
            return _error_response(
                code=exc.code,
                message=exc.message,
                http_status=exc.status_code,
            )

        return Response(result, status=status.HTTP_200_OK)


class AnalysisDetailView(APIView):
    def get(self, request: Request, analysis_id: str) -> Response:
        offset_raw = request.query_params.get("offset_hours", "0")
        try:
            offset_hours = int(offset_raw)
        except ValueError:
            return _error_response(
                code="VALIDATION_ERROR",
                message="offset_hours must be an integer between 0 and 48.",
                http_status=status.HTTP_400_BAD_REQUEST,
            )

        if offset_hours < 0 or offset_hours > 48:
            return _error_response(
                code="VALIDATION_ERROR",
                message="offset_hours must be between 0 and 48.",
                http_status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            snapshot = RouteAnalysisSnapshot.objects.get(id=analysis_id)
        except RouteAnalysisSnapshot.DoesNotExist:
            return _error_response(
                code="ANALYSIS_NOT_FOUND",
                message="Route analysis snapshot was not found.",
                http_status=status.HTTP_404_NOT_FOUND,
            )

        result = re_evaluate_snapshot(snapshot, offset_hours=offset_hours)
        return Response(result, status=status.HTTP_200_OK)


class WeatherPointCheckView(APIView):
    """Retrieve Open-Meteo normalized weather and exact checkpoint risk for a coordinate + ETA."""

    def post(self, request: Request) -> Response:
        serializer = WeatherPointCheckSerializer(data=request.data)
        if not serializer.is_valid():
            return _error_response(
                code="VALIDATION_ERROR",
                message="Invalid weather check request parameters.",
                http_status=status.HTTP_400_BAD_REQUEST,
                details=serializer.errors,
            )

        data = serializer.validated_data
        lat = float(data["lat"])
        lng = float(data["lng"])
        eta_utc = data["eta_datetime"]
        weight_lbs = float(data["truck_load_weight_lbs"])

        client = OpenMeteoClient(
            base_url=settings.OPEN_METEO_BASE_URL,
            timeout_seconds=settings.HTTP_TIMEOUT_SECONDS,
        )
        series_map = client.fetch_hourly_forecasts(
            [(lat, lng)],
            start_utc=eta_utc - timedelta(hours=1),
            end_utc=eta_utc + timedelta(hours=2),
        )
        wx = match_weather_for_eta(series_map.get(coord_cache_key(lat, lng)), eta_utc)
        risk = calculate_checkpoint_risk(wx, weight_lbs)

        return Response(
            {
                "lat": lat,
                "lng": lng,
                "eta_utc": eta_utc.isoformat(),
                "truck_load_weight_lbs": weight_lbs,
                "weather": {
                    "status": wx.status,
                    "forecast_time_utc": wx.forecast_time_utc.isoformat() if wx.forecast_time_utc else None,
                    "wind_speed_mph": wx.wind_speed_mph,
                    "wind_gusts_mph": wx.wind_gusts_mph,
                    "rain_in_hr": wx.rain_in_hr,
                    "snow_in_hr": wx.snow_in_hr,
                    "precipitation_in_hr": wx.precipitation_in_hr,
                    "temperature_c": wx.temperature_c,
                    "weather_summary": wx.weather_summary,
                    "is_interpolated": wx.is_interpolated,
                    "interpolation_note": wx.interpolation_note,
                    "reason": wx.reason,
                },
                "risk": {
                    "wind_risk": risk.wind_risk,
                    "rain_risk": risk.rain_risk,
                    "snow_risk": risk.snow_risk,
                    "overall_score": risk.overall_score,
                    "risk_level": risk.risk_level,
                    "applied_rules": risk.applied_rules,
                },
            }
        )
