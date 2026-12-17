from abc import ABC, abstractmethod
from datetime import datetime

from .models_types import GeocodedLocation, RawRouteData


class BaseRoutingProvider(ABC):
    """Abstract interface for commercial truck routing & geocoding providers."""

    provider_id: str
    display_name: str
    supports_truck_profile: bool
    supports_weight_limits: bool

    @abstractmethod
    def geocode(self, query: str) -> GeocodedLocation:
        """Convert free-form place/address text into a GeocodedLocation."""

    @abstractmethod
    def fetch_truck_routes(
        self,
        origin: GeocodedLocation,
        destination: GeocodedLocation,
        departure_utc: datetime,
        truck_load_weight_lbs: float,
    ) -> list[RawRouteData]:
        """Return up to 3 actual truck route alternatives without fabricating routes."""
