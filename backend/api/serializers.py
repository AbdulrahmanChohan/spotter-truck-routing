from datetime import datetime, timezone
from typing import Any

from rest_framework import serializers

from recommendations.models_types import DepartureAdvice, RankedRoute, TimelineSlot
from routing.models_types import GeocodedLocation


class WeatherPointCheckSerializer(serializers.Serializer):
    lat = serializers.FloatField(min_value=-90.0, max_value=90.0)
    lng = serializers.FloatField(min_value=-180.0, max_value=180.0)
    eta_datetime = serializers.DateTimeField(required=True)
    truck_load_weight_lbs = serializers.FloatField(min_value=0.0, max_value=80000.0, default=25000.0)

    def validate_eta_datetime(self, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class AnalyzeRoutesRequestSerializer(serializers.Serializer):
    origin = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")
    destination = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")
    departure_datetime = serializers.DateTimeField(required=True)
    truck_load_weight_lbs = serializers.FloatField(min_value=0.0, max_value=80000.0)
    checkpoint_interval_miles = serializers.ChoiceField(choices=[10, 25, 50], default=25)
    forecast_offset_hours = serializers.IntegerField(min_value=0, max_value=48, default=0)
    mode = serializers.ChoiceField(choices=["live", "demo"], default="live")
    provider_preference = serializers.ChoiceField(
        choices=["auto", "here", "ors"], required=False, default="auto"
    )
    demo_scenario_id = serializers.CharField(max_length=64, required=False, allow_blank=True, default="chicago_denver")

    def validate_departure_datetime(self, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        mode = attrs.get("mode", "live")
        origin = (attrs.get("origin") or "").strip()
        destination = (attrs.get("destination") or "").strip()

        if mode == "live":
            if not origin:
                raise serializers.ValidationError({"origin": "Origin is required in live mode."})
            if not destination:
                raise serializers.ValidationError({"destination": "Destination is required in live mode."})

        attrs["origin"] = origin
        attrs["destination"] = destination
        return attrs


def serialize_geocoded_place(loc: GeocodedLocation) -> dict[str, Any]:
    return {
        "query": loc.query,
        "label": loc.label,
        "lat": loc.lat,
        "lng": loc.lng,
    }


def serialize_ranked_route(route: RankedRoute) -> dict[str, Any]:
    s = route.summary
    return {
        "route_id": route.route_id,
        "name": route.name,
        "rank": route.rank,
        "is_recommended": route.is_recommended,
        "recommendation_status": route.recommendation_status,
        "recommendation_reason": route.recommendation_reason,
        "load_category": route.load_category,
        "eta_method": route.eta_method,
        "summary": {
            "total_miles": s.total_miles,
            "duration_seconds": s.duration_seconds,
            "checkpoint_count": s.checkpoint_count,
            "low_miles": s.low_miles,
            "moderate_miles": s.moderate_miles,
            "high_miles": s.high_miles,
            "severe_miles": s.severe_miles,
            "no_travel_miles": s.no_travel_miles,
            "unknown_miles": s.unknown_miles,
            "average_risk": s.average_risk,
            "max_risk_score": s.max_risk_score,
            "max_checkpoint_risk": s.max_checkpoint_risk,
            "has_missing_weather": s.has_missing_weather,
        },
        "notices": route.notices,
        "segments": [
            {
                "index": seg.index,
                "start_mile": seg.start_mile,
                "end_mile": seg.end_mile,
                "length_miles": seg.length_miles,
                "risk_level": seg.risk_level,
                "overall_score": seg.overall_score,
                "coordinates": [[lat, lng] for lat, lng in seg.coordinates],
            }
            for seg in route.segments
        ],
        "checkpoints": [
            {
                "index": sc.checkpoint.index,
                "lat": sc.checkpoint.lat,
                "lng": sc.checkpoint.lng,
                "distance_miles": sc.checkpoint.distance_miles,
                "elapsed_seconds": sc.checkpoint.elapsed_seconds,
                "eta_utc": sc.checkpoint.eta_utc.astimezone(timezone.utc).isoformat(),
                "eta_method": sc.checkpoint.eta_method,
                "weather": {
                    "status": sc.weather.status,
                    "forecast_time_utc": (
                        sc.weather.forecast_time_utc.astimezone(timezone.utc).isoformat()
                        if sc.weather.forecast_time_utc is not None
                        else None
                    ),
                    "wind_speed_mph": sc.weather.wind_speed_mph,
                    "wind_gusts_mph": sc.weather.wind_gusts_mph,
                    "rain_in_hr": sc.weather.rain_in_hr,
                    "snow_in_hr": sc.weather.snow_in_hr,
                    "precipitation_in_hr": sc.weather.precipitation_in_hr,
                    "temperature_c": sc.weather.temperature_c,
                    "weather_code": sc.weather.weather_code,
                    "weather_summary": sc.weather.weather_summary,
                    "is_interpolated": sc.weather.is_interpolated,
                    "interpolation_note": sc.weather.interpolation_note,
                    "reason": sc.weather.reason,
                },
                "risk": {
                    "wind_risk": sc.risk.wind_risk,
                    "rain_risk": sc.risk.rain_risk,
                    "snow_risk": sc.risk.snow_risk,
                    "wind_score": sc.risk.wind_score,
                    "rain_score": sc.risk.rain_score,
                    "snow_score": sc.risk.snow_score,
                    "overall_score": sc.risk.overall_score,
                    "risk_level": sc.risk.risk_level,
                    "applied_rules": sc.risk.applied_rules,
                },
            }
            for sc in route.checkpoints
        ],
    }


def serialize_timeline_slot(slot: TimelineSlot) -> dict[str, Any]:
    return {
        "offset_hours": slot.offset_hours,
        "departure_utc": slot.departure_utc.astimezone(timezone.utc).isoformat(),
        "best_route_id": slot.best_route_id,
        "best_route_name": slot.best_route_name,
        "best_risk_level": slot.best_risk_level,
        "best_no_travel_miles": slot.best_no_travel_miles,
        "best_severe_miles": slot.best_severe_miles,
        "best_high_miles": slot.best_high_miles,
        "best_unknown_miles": slot.best_unknown_miles,
        "best_average_risk": slot.best_average_risk,
        "no_safe_route_available": slot.no_safe_route_available,
    }


def serialize_departure_advice(advice: DepartureAdvice) -> dict[str, Any]:
    return {
        "current_offset_hours": advice.current_offset_hours,
        "recommended_offset_hours": advice.recommended_offset_hours,
        "recommended_departure_utc": (
            advice.recommended_departure_utc.astimezone(timezone.utc).isoformat()
            if advice.recommended_departure_utc is not None
            else None
        ),
        "message": advice.message,
    }
