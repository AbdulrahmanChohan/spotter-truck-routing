from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import logging
import math
from typing import Any, Optional

import requests

from .geometry import haversine_miles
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

ORS_GEOCODE_URL = "https://api.heigit.org/pelias/v1/search"
ORS_HGV_DIRECTIONS_URL = "https://api.heigit.org/openrouteservice/v2/directions/driving-hgv/geojson"

TRACTOR_TRAILER_TARE_LBS = 35_000.0
LBS_TO_METRIC_TONS = 0.00045359237
# Public ORS hosted API restricts alternative_routes to <= 100 km (~62 mi).
ORS_FREE_ALTERNATIVES_MAX_MILES = 55.0


class OpenRouteServiceClient(BaseRoutingProvider):
    """
    OpenRouteService routing client using the heavy-goods-vehicle (`driving-hgv`)
    profile and Pelias geocoding.
    - For <= ~55 mi corridors, uses native ORS `alternative_routes`.
    - For longer corridors (>100 km), generates up to 2 additional real `driving-hgv`
      corridor alternatives via perpendicular midpoint waypoints without fabricating geometry.
    """

    provider_id = "ors"
    display_name = "OpenRouteService (driving-hgv)"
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
                "ORS_API_KEY is not configured. Set ORS_API_KEY or HERE_API_KEY in backend/.env "
                "for live truck routing, or switch to Demo Mode.",
                code="ORS_API_KEY_MISSING",
            )

    def geocode(self, query: str) -> GeocodedLocation:
        self._require_api_key()
        cleaned = query.strip()
        if not cleaned:
            raise LocationNotFoundError(query)

        logger.info("Geocoding location via OpenRouteService Pelias: %s", cleaned)
        try:
            resp = self.session.get(
                ORS_GEOCODE_URL,
                params={"api_key": self.api_key, "text": cleaned, "size": 1},
                timeout=self.timeout_seconds,
            )
        except requests.RequestException as exc:
            raise RoutingUpstreamError(
                f"Failed to connect to OpenRouteService Geocoding API: {exc.__class__.__name__}",
                code="ORS_UPSTREAM_ERROR",
            ) from exc

        self._check_http_response(resp, "OpenRouteService Geocoding")
        payload = resp.json()
        features = payload.get("features") or []
        if not features:
            raise LocationNotFoundError(cleaned)

        top = features[0]
        coords = (top.get("geometry") or {}).get("coordinates") or []
        if len(coords) < 2:
            raise RoutingUpstreamError(
                "OpenRouteService Geocoding returned invalid coordinates.",
                code="ORS_UPSTREAM_ERROR",
            )

        lng, lat = float(coords[0]), float(coords[1])
        props = top.get("properties") or {}
        label = props.get("label") or props.get("name") or cleaned
        return GeocodedLocation(query=cleaned, label=str(label), lat=lat, lng=lng)

    def fetch_truck_routes(
        self,
        origin: GeocodedLocation,
        destination: GeocodedLocation,
        departure_utc: datetime,
        truck_load_weight_lbs: float,
    ) -> list[RawRouteData]:
        self._require_api_key()
        gross_tons = round(
            (TRACTOR_TRAILER_TARE_LBS + max(0.0, truck_load_weight_lbs)) * LBS_TO_METRIC_TONS,
            2,
        )
        straight_miles = haversine_miles(origin.lat, origin.lng, destination.lat, destination.lng)

        base_body: dict[str, Any] = {
            "coordinates": [[origin.lng, origin.lat], [destination.lng, destination.lat]],
            "options": {
                "profile_params": {
                    "restrictions": {
                        "weight": gross_tons,
                    }
                }
            },
            "instructions": False,
        }

        headers = {
            "Authorization": self.api_key,
            "Content-Type": "application/json; charset=utf-8",
            "Accept": "application/geo+json, application/json",
        }

        # Short corridors (<= 55 mi) can use native ORS alternative_routes in a single request
        if straight_miles <= ORS_FREE_ALTERNATIVES_MAX_MILES:
            request_body = dict(base_body)
            request_body["alternative_routes"] = {
                "target_count": 3,
                "share_factor": 0.6,
                "weight_factor": 1.4,
            }
            logger.info(
                "Requesting ORS driving-hgv native alternatives (weight=%.2ft, straight_mi=%.1f)",
                gross_tons,
                straight_miles,
            )
            payload = self._post_directions(
                request_body=request_body,
                fallback_body=base_body,
                headers=headers,
            )
            features = payload.get("features") or []
            parsed_routes: list[RawRouteData] = []
            for idx, feat in enumerate(features[:3]):
                parsed = self._parse_geojson_feature(
                    feat,
                    route_id=f"ors-hgv-route-{idx + 1}",
                    name=f"ORS HGV Route {idx + 1}",
                    shared_notices=[],
                )
                if parsed is not None:
                    parsed_routes.append(parsed)
            if not parsed_routes:
                raise NoRouteFoundError(origin.label, destination.label)
            return parsed_routes

        # Long corridors (>100 km): direct route + up to 2 real perpendicular-waypoint corridors
        logger.info(
            "Requesting ORS driving-hgv direct + corridor alternatives (weight=%.2ft, straight_mi=%.1f)",
            gross_tons,
            straight_miles,
        )
        direct_payload = self._post_directions(
            request_body=base_body,
            fallback_body=None,
            headers=headers,
        )
        direct_features = direct_payload.get("features") or []
        if not direct_features:
            raise NoRouteFoundError(origin.label, destination.label)

        primary = self._parse_geojson_feature(
            direct_features[0],
            route_id="ors-hgv-route-1",
            name="ORS HGV Route 1 (Direct)",
            shared_notices=[],
        )
        if primary is None:
            raise NoRouteFoundError(origin.label, destination.label)

        routes: list[RawRouteData] = [primary]
        corridor_waypoints = self._build_perpendicular_corridor_waypoints(
            origin, destination, straight_miles
        )

        if corridor_waypoints:
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [
                    (
                        corridor_label,
                        pool.submit(
                            self._fetch_via_corridor_route,
                            origin,
                            via_lat,
                            via_lng,
                            destination,
                            gross_tons,
                            headers,
                            corridor_label,
                            idx + 2,
                        ),
                    )
                    for idx, (corridor_label, via_lat, via_lng) in enumerate(corridor_waypoints)
                ]
                for _, fut in futures:
                    alt = fut.result()
                    if alt is not None and not self._is_duplicate_route(alt, routes):
                        routes.append(alt)

        if len(routes) == 1:
            primary_with_notice = RawRouteData(
                route_id=primary.route_id,
                name=primary.name,
                polyline_points=primary.polyline_points,
                total_length_meters=primary.total_length_meters,
                total_duration_seconds=primary.total_duration_seconds,
                notices=[
                    "OpenRouteService public API limits native alternative_routes to <=100 km; "
                    "no distinct HGV corridor alternatives were viable for this pair."
                ],
                section_spans=primary.section_spans,
                provider_id=primary.provider_id,
                supports_truck_profile=primary.supports_truck_profile,
                supports_weight_limits=primary.supports_weight_limits,
            )
            return [primary_with_notice]

        return routes[:3]

    def _post_directions(
        self,
        request_body: dict[str, Any],
        fallback_body: Optional[dict[str, Any]],
        headers: dict[str, str],
    ) -> dict[str, Any]:
        try:
            resp = self.session.post(
                ORS_HGV_DIRECTIONS_URL,
                json=request_body,
                headers=headers,
                timeout=self.timeout_seconds,
            )
            if resp.status_code == 400 and fallback_body is not None:
                resp = self.session.post(
                    ORS_HGV_DIRECTIONS_URL,
                    json=fallback_body,
                    headers=headers,
                    timeout=self.timeout_seconds,
                )
        except requests.RequestException as exc:
            raise RoutingUpstreamError(
                f"Failed to connect to OpenRouteService Directions API: {exc.__class__.__name__}",
                code="ORS_UPSTREAM_ERROR",
            ) from exc

        self._check_http_response(resp, "OpenRouteService Directions")
        return resp.json()

    def _build_perpendicular_corridor_waypoints(
        self,
        origin: GeocodedLocation,
        destination: GeocodedLocation,
        straight_miles: float,
    ) -> list[tuple[str, float, float]]:
        mid_lat = (origin.lat + destination.lat) / 2.0
        mid_lng = (origin.lng + destination.lng) / 2.0
        cos_lat = max(0.2, math.cos(math.radians(mid_lat)))
        dx = (destination.lng - origin.lng) * 69.0 * cos_lat
        dy = (destination.lat - origin.lat) * 69.0
        norm = math.hypot(dx, dy)
        if norm <= 1.0:
            return []

        offset_mi = min(140.0, max(18.0, straight_miles * 0.14))
        ux, uy = -dy / norm, dx / norm

        candidates: list[tuple[str, float, float]] = []
        for sign in (1.0, -1.0):
            via_lat = max(-85.0, min(85.0, mid_lat + (sign * uy * offset_mi) / 69.0))
            via_lng = ((mid_lng + (sign * ux * offset_mi) / (69.0 * cos_lat) + 180.0) % 360.0) - 180.0
            d_lat = (via_lat - mid_lat) * 69.0
            d_lng = (via_lng - mid_lng) * 69.0 * cos_lat
            if abs(d_lat) >= abs(d_lng):
                label = "Northern Corridor" if d_lat >= 0 else "Southern Corridor"
            else:
                label = "Eastern Corridor" if d_lng >= 0 else "Western Corridor"
            candidates.append((label, round(via_lat, 5), round(via_lng, 5)))
        return candidates

    def _fetch_via_corridor_route(
        self,
        origin: GeocodedLocation,
        via_lat: float,
        via_lng: float,
        destination: GeocodedLocation,
        gross_tons: float,
        headers: dict[str, str],
        corridor_label: str,
        route_num: int,
    ) -> Optional[RawRouteData]:
        body: dict[str, Any] = {
            "coordinates": [
                [origin.lng, origin.lat],
                [via_lng, via_lat],
                [destination.lng, destination.lat],
            ],
            "radiuses": [5000, 50000, 5000],
            "options": {
                "profile_params": {
                    "restrictions": {
                        "weight": gross_tons,
                    }
                }
            },
            "instructions": False,
        }
        try:
            resp = self.session.post(
                ORS_HGV_DIRECTIONS_URL,
                json=body,
                headers=headers,
                timeout=self.timeout_seconds,
            )
            if resp.status_code != 200:
                logger.info(
                    "ORS corridor waypoint (%s) returned HTTP %s — skipping alternative.",
                    corridor_label,
                    resp.status_code,
                )
                return None
            features = resp.json().get("features") or []
            if not features:
                return None
            return self._parse_geojson_feature(
                features[0],
                route_id=f"ors-hgv-route-{route_num}",
                name=f"ORS HGV Route {route_num} ({corridor_label})",
                shared_notices=[
                    f"Real ORS driving-hgv {corridor_label.lower()} alternative via midpoint corridor routing."
                ],
            )
        except (requests.RequestException, ValueError):
            return None

    @staticmethod
    def _is_duplicate_route(candidate: RawRouteData, existing: list[RawRouteData]) -> bool:
        c_mid = candidate.polyline_points[len(candidate.polyline_points) // 2]
        for route in existing:
            r_mid = route.polyline_points[len(route.polyline_points) // 2]
            mid_sep_mi = haversine_miles(c_mid[0], c_mid[1], r_mid[0], r_mid[1])
            len_diff_ratio = abs(candidate.total_length_meters - route.total_length_meters) / max(
                1.0, route.total_length_meters
            )
            if mid_sep_mi < 5.0 and len_diff_ratio < 0.02:
                return True
        return False

    def _check_http_response(self, resp: requests.Response, service_name: str) -> None:
        if resp.status_code == 200:
            return
        if resp.status_code in (401, 403):
            raise RoutingUpstreamError(
                f"{service_name} rejected the configured API key (HTTP {resp.status_code}).",
                status_code=502,
                code="ORS_UPSTREAM_ERROR",
            )
        if resp.status_code == 429:
            raise RoutingUpstreamError(
                f"{service_name} rate limit exceeded (HTTP 429). Please retry shortly.",
                status_code=503,
                code="ORS_UPSTREAM_ERROR",
            )
        raise RoutingUpstreamError(
            f"{service_name} returned HTTP {resp.status_code}.",
            status_code=502,
            code="ORS_UPSTREAM_ERROR",
        )

    def _parse_geojson_feature(
        self,
        feature: dict[str, Any],
        route_id: str,
        name: str,
        shared_notices: list[str],
    ) -> Optional[RawRouteData]:
        coords_raw = (feature.get("geometry") or {}).get("coordinates") or []
        points = [(float(pt[1]), float(pt[0])) for pt in coords_raw if len(pt) >= 2]

        props = feature.get("properties") or {}
        summary = props.get("summary") or {}
        total_length = float(summary.get("distance", 0.0))
        total_duration = float(summary.get("duration", 0.0))

        section_spans: list[tuple[float, float]] = []
        for seg in props.get("segments") or []:
            d_m = float(seg.get("distance", 0.0))
            d_s = float(seg.get("duration", 0.0))
            if d_m > 0:
                section_spans.append((d_m, d_s))

        if len(points) < 2 or total_length <= 0:
            return None

        return RawRouteData(
            route_id=route_id,
            name=name,
            polyline_points=points,
            total_length_meters=total_length,
            total_duration_seconds=total_duration,
            notices=list(shared_notices),
            section_spans=section_spans if section_spans else None,
            provider_id=self.provider_id,
            supports_truck_profile=self.supports_truck_profile,
            supports_weight_limits=self.supports_weight_limits,
        )
