from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


class RoutingServiceError(Exception):
    """Base error raised by the routing module with structured HTTP semantics."""

    def __init__(
        self,
        message: str,
        code: str = "ROUTING_ERROR",
        status_code: int = 500,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code


class RoutingConfigurationError(RoutingServiceError):
    """Raised when required external routing credentials are not configured."""

    def __init__(self, message: str, code: str = "ROUTING_API_KEY_MISSING") -> None:
        super().__init__(message, code=code, status_code=503)


class LocationNotFoundError(RoutingServiceError):
    """Raised when origin or destination cannot be geocoded."""

    def __init__(self, query: str) -> None:
        super().__init__(
            f"Could not geocode location: '{query}'. Try a more specific city, state, or address.",
            code="LOCATION_NOT_FOUND",
            status_code=400,
        )


class NoRouteFoundError(RoutingServiceError):
    """Raised when the routing provider returns zero viable truck routes."""

    def __init__(self, origin_label: str, destination_label: str) -> None:
        super().__init__(
            f"No viable truck routes found between '{origin_label}' and '{destination_label}'.",
            code="NO_TRUCK_ROUTE_FOUND",
            status_code=404,
        )


class RoutingUpstreamError(RoutingServiceError):
    """Raised when a routing API returns an error or times out."""

    def __init__(self, message: str, status_code: int = 502, code: str = "ROUTING_UPSTREAM_ERROR") -> None:
        super().__init__(message, code=code, status_code=status_code)


@dataclass(frozen=True)
class GeocodedLocation:
    query: str
    label: str
    lat: float
    lng: float


@dataclass(frozen=True)
class CheckpointNode:
    index: int
    lat: float
    lng: float
    distance_miles: float
    elapsed_seconds: float
    eta_utc: datetime
    eta_method: str = "uniform_duration_interpolation"


@dataclass(frozen=True)
class RouteSegmentGeo:
    index: int
    start_mile: float
    end_mile: float
    length_miles: float
    coordinates: list[tuple[float, float]]


@dataclass(frozen=True)
class RawRouteData:
    route_id: str
    name: str
    polyline_points: list[tuple[float, float]]
    total_length_meters: float
    total_duration_seconds: float
    notices: list[str] = field(default_factory=list)
    section_spans: Optional[list[tuple[float, float]]] = None
    provider_id: str = "unknown"
    supports_truck_profile: bool = True
    supports_weight_limits: bool = True
