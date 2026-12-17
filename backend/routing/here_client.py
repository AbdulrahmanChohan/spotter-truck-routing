from datetime import datetime, timezone
import logging
from typing import Any, Optional

import requests

from .geometry import decode_here_polyline
from .models_types import (
    GeocodedLocation,
    LocationNotFoundError,
    NoRouteFoundError,
    RawRouteData,
    RoutingConfigurationError,
    RoutingUpstreamError,
)
from .providers import BaseRoutingProvider

logger = logging.getLogger(__name__)

HERE_GEOCODE_URL = "https://geocode.search.hereapi.com/v1/geocode"
HERE_ROUTING_URL = "https://router.hereapi.com/v8/routes"

# Standard tractor + 53ft dry van tare weight in lbs before payload
TRACTOR_TRAILER_TARE_LBS = 35_000.0
LBS_TO_KG = 0.45359237


class HereRoutingClient(BaseRoutingProvider):
    """Client for HERE Geocoding API v1 and HERE Routing API v8 (truck mode)."""

    provider_id = "here"
    display_name = "HERE Routing API v8 (Truck Profile)"
    supports_truck_profile = True
    supports_weight_limits = True

    def __init__(
        self,
        api_key: str,
        timeout_seconds: float = 15.0,
        session: Optional[requests.Session] = None,
    ) -> None:
        self.api_key = (api_key or "").strip()
        self.timeout_seconds = timeout_seconds
        self.session = session or requests.Session()

    def _require_api_key(self) -> None:
        if not self.api_key:
            raise RoutingConfigurationError(
                "HERE_API_KEY is not configured. Set HERE_API_KEY in backend/.env to use HERE truck routing, "
                "configure ORS_API_KEY for OpenRouteService, or switch to Demo Mode.",
                code="HERE_API_KEY_MISSING",
            )

    def geocode(self, query: str) -> GeocodedLocation:
        """Resolve free-form origin or destination string via HERE Geocoding v1."""
        self._require_api_key()
        cleaned = query.strip()
        if not cleaned:
            raise LocationNotFoundError(query)

        logger.info("Geocoding location via HERE v1: %s", cleaned)
        try:
            resp = self.session.get(
                HERE_GEOCODE_URL,
                params={"q": cleaned, "limit": 1, "apiKey": self.api_key},
                timeout=self.timeout_seconds,
            )
        except requests.RequestException as exc:
            raise RoutingUpstreamError(
                f"Failed to connect to HERE Geocoding API: {exc.__class__.__name__}"
            ) from exc

        self._check_http_response(resp, "HERE Geocoding API")
        payload = resp.json()
        items = payload.get("items") or []
        if not items:
            raise LocationNotFoundError(cleaned)

        top = items[0]
        position = top.get("position") or {}
        if "lat" not in position or "lng" not in position:
            raise RoutingUpstreamError("HERE Geocoding API returned an item without coordinates.")

        label = (
            (top.get("address") or {}).get("label")
            or top.get("title")
            or cleaned
        )
        return GeocodedLocation(
            query=cleaned,
            label=str(label),
            lat=float(position["lat"]),
            lng=float(position["lng"]),
        )

    def fetch_truck_routes(
        self,
        origin: GeocodedLocation,
        destination: GeocodedLocation,
        departure_utc: datetime,
        truck_load_weight_lbs: float,
    ) -> list[RawRouteData]:
        """
        Query HERE Routing API v8 for up to 3 actual truck routes (1 optimal + up to 2 alternatives).
        Never fabricates routes if fewer than 3 exist.
        """
        self._require_api_key()
        dep_utc = departure_utc.astimezone(timezone.utc)
        gross_weight_kg = int(round((TRACTOR_TRAILER_TARE_LBS + max(0.0, truck_load_weight_lbs)) * LBS_TO_KG))

        params = {
            "origin": f"{origin.lat},{origin.lng}",
            "destination": f"{destination.lat},{destination.lng}",
            "transportMode": "truck",
            "alternatives": 2,
            "departureTime": dep_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "return": "polyline,summary,travelSummary,routeLabels,notices",
            "vehicle[grossWeight]": gross_weight_kg,
            "apiKey": self.api_key,
        }

        logger.info(
            "Requesting HERE Routing v8 truck routes (grossWeight=%dkg, alternatives=2)",
            gross_weight_kg,
        )
        try:
            resp = self.session.get(
                HERE_ROUTING_URL,
                params=params,
                timeout=self.timeout_seconds,
            )
        except requests.RequestException as exc:
            raise RoutingUpstreamError(
                f"Failed to connect to HERE Routing API v8: {exc.__class__.__name__}"
            ) from exc

        self._check_http_response(resp, "HERE Routing API v8")
        payload = resp.json()
        raw_routes = payload.get("routes") or []
        if not raw_routes:
            raise NoRouteFoundError(origin.label, destination.label)

        parsed_routes: list[RawRouteData] = []
        for idx, route in enumerate(raw_routes[:3]):
            parsed = self._parse_route(route, idx)
            if parsed is not None:
                parsed_routes.append(parsed)

        if not parsed_routes:
            raise NoRouteFoundError(origin.label, destination.label)

        return parsed_routes

    def _check_http_response(self, resp: requests.Response, service_name: str) -> None:
        if resp.status_code == 200:
            return
        if resp.status_code in (401, 403):
            raise RoutingUpstreamError(
                f"{service_name} rejected the configured API key (HTTP {resp.status_code}).",
                status_code=502,
            )
        if resp.status_code == 429:
            raise RoutingUpstreamError(
                f"{service_name} rate limit exceeded (HTTP 429). Please retry shortly.",
                status_code=503,
            )
        raise RoutingUpstreamError(
            f"{service_name} returned HTTP {resp.status_code}.",
            status_code=502,
        )

    def _parse_route(self, route: dict[str, Any], index: int) -> Optional[RawRouteData]:
        sections = route.get("sections") or []
        if not sections:
            return None

        all_points: list[tuple[float, float]] = []
        total_length = 0.0
        total_duration = 0.0
        section_spans: list[tuple[float, float]] = []
        notices: list[str] = []
        labels: list[str] = []

        for section in sections:
            encoded_poly = section.get("polyline")
            if encoded_poly:
                pts = decode_here_polyline(encoded_poly)
                if all_points and pts and all_points[-1] == pts[0]:
                    all_points.extend(pts[1:])
                else:
                    all_points.extend(pts)

            summary = section.get("summary") or section.get("travelSummary") or {}
            sec_len = float(summary.get("length", 0.0))
            sec_dur = float(summary.get("duration", 0.0))
            total_length += sec_len
            total_duration += sec_dur
            if sec_len > 0:
                section_spans.append((sec_len, sec_dur))

            for notice in section.get("notices") or []:
                title = notice.get("title") or notice.get("code")
                if title:
                    notices.append(str(title))

        for label_obj in route.get("routeLabels") or []:
            if isinstance(label_obj, dict) and label_obj.get("name"):
                labels.append(str(label_obj["name"]))
            elif isinstance(label_obj, str):
                labels.append(label_obj)

        if len(all_points) < 2 or total_length <= 0:
            return None

        route_name = f"Route {index + 1}"
        if labels:
            route_name = f"Route {index + 1} ({', '.join(labels[:2])})"

        return RawRouteData(
            route_id=str(route.get("id") or f"here-route-{index + 1}"),
            name=route_name,
            polyline_points=all_points,
            total_length_meters=total_length,
            total_duration_seconds=total_duration,
            notices=list(dict.fromkeys(notices)),
            section_spans=section_spans if section_spans else None,
            provider_id=self.provider_id,
            supports_truck_profile=self.supports_truck_profile,
            supports_weight_limits=self.supports_weight_limits,
        )
