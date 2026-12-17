import logging
import threading
from typing import Optional

from django.conf import settings

from .demo_provider import DemoRoutingProvider
from .here_client import HereRoutingClient
from .models_types import (
    GeocodedLocation,
    RawRouteData,
    RoutingConfigurationError,
    RoutingServiceError,
    RoutingUpstreamError,
)
from .ors_client import OpenRouteServiceClient
from .providers import BaseRoutingProvider

logger = logging.getLogger(__name__)


class FallbackRoutingProvider(BaseRoutingProvider):
    """
    Resilient routing wrapper that tries ordered live providers with strict
    per-provider timeouts and falls back automatically on upstream failures,
    timeouts, or rejected credentials.
    """

    def __init__(self, providers: list[BaseRoutingProvider]) -> None:
        if not providers:
            raise ValueError("FallbackRoutingProvider requires at least one provider.")
        self._providers = providers
        self._active_idx = 0
        self._fallback_notice: Optional[str] = None
        self._lock = threading.Lock()

    @property
    def _current(self) -> BaseRoutingProvider:
        return self._providers[self._active_idx]

    @property
    def provider_id(self) -> str:  # type: ignore[override]
        return self._current.provider_id

    @property
    def display_name(self) -> str:  # type: ignore[override]
        base = self._current.display_name
        if self._fallback_notice and self._active_idx > 0:
            return f"{base} [Auto-Fallback]"
        return base

    @property
    def supports_truck_profile(self) -> bool:  # type: ignore[override]
        return self._current.supports_truck_profile

    @property
    def supports_weight_limits(self) -> bool:  # type: ignore[override]
        return self._current.supports_weight_limits

    def _run_with_fallback(self, step_name: str, call_fn):
        with self._lock:
            start_idx = self._active_idx
        last_exc: Optional[RoutingServiceError] = None
        for idx in range(start_idx, len(self._providers)):
            candidate = self._providers[idx]
            try:
                result = call_fn(candidate)
                with self._lock:
                    if idx > self._active_idx:
                        prev_name = self._providers[self._active_idx].display_name
                        self._fallback_notice = (
                            f"Primary provider {prev_name} unavailable/timed out; "
                            f"automatically fulfilled via {candidate.display_name}."
                        )
                        self._active_idx = idx
                    fallback_notice = self._fallback_notice
                return result, fallback_notice
            except (RoutingUpstreamError, RoutingConfigurationError) as exc:
                logger.warning(
                    "Routing provider %s failed during %s (%s); checking fallback.",
                    candidate.provider_id,
                    step_name,
                    exc.message,
                )
                last_exc = exc
        if last_exc is not None:
            raise last_exc
        raise RoutingUpstreamError(f"All configured routing providers failed during {step_name}.")

    def geocode(self, query: str) -> GeocodedLocation:
        loc, _ = self._run_with_fallback("geocode", lambda p: p.geocode(query))
        return loc

    def fetch_truck_routes(
        self,
        origin: GeocodedLocation,
        destination: GeocodedLocation,
        departure_utc,
        truck_load_weight_lbs: float,
    ) -> list[RawRouteData]:
        routes, fallback_notice = self._run_with_fallback(
            "route fetch",
            lambda p: p.fetch_truck_routes(
                origin=origin,
                destination=destination,
                departure_utc=departure_utc,
                truck_load_weight_lbs=truck_load_weight_lbs,
            ),
        )
        if fallback_notice:
            return [
                RawRouteData(
                    route_id=r.route_id,
                    name=r.name,
                    polyline_points=r.polyline_points,
                    total_length_meters=r.total_length_meters,
                    total_duration_seconds=r.total_duration_seconds,
                    notices=[fallback_notice, *r.notices],
                    section_spans=r.section_spans,
                    provider_id=r.provider_id,
                    supports_truck_profile=r.supports_truck_profile,
                    supports_weight_limits=r.supports_weight_limits,
                )
                for r in routes
            ]
        return routes


def get_routing_provider(
    mode: str,
    provider_preference: str = "auto",
    demo_scenario_id: str = "chicago_denver",
) -> BaseRoutingProvider:
    """
    Resolve the active routing provider based on mode, user preference, and configured API keys.
    In "auto" mode:
      - Uses HERE Routing v8 + automatic fallback to OpenRouteService (driving-hgv)
        when both keys exist, with strict per-provider timeouts so one hung provider
        cannot stall the request.
      - Uses whichever single live provider is configured when only one key exists.
    """
    if mode == "demo":
        try:
            return DemoRoutingProvider(scenario_id=demo_scenario_id or "chicago_denver")
        except KeyError as exc:
            raise RoutingServiceError(str(exc), code="INVALID_DEMO_SCENARIO", status_code=400) from exc

    pref = (provider_preference or getattr(settings, "ROUTING_PROVIDER", "auto")).strip().lower()
    here_key = getattr(settings, "HERE_API_KEY", "").strip()
    ors_key = getattr(settings, "ORS_API_KEY", "").strip()
    timeout = float(getattr(settings, "HTTP_TIMEOUT_SECONDS", 15.0))

    if pref == "here":
        if not here_key:
            raise RoutingConfigurationError(
                "HERE_API_KEY is not configured. Set HERE_API_KEY in backend/.env or switch provider/mode.",
                code="HERE_API_KEY_MISSING",
            )
        return HereRoutingClient(api_key=here_key, timeout_seconds=timeout)

    if pref == "ors":
        if not ors_key:
            raise RoutingConfigurationError(
                "ORS_API_KEY is not configured. Set ORS_API_KEY in backend/.env or switch provider/mode.",
                code="ORS_API_KEY_MISSING",
            )
        return OpenRouteServiceClient(api_key=ors_key, timeout_seconds=min(timeout, 12.0))

    # Auto-resolution with strict per-provider timeout + automatic fallback
    if here_key and ors_key:
        here_budget = min(timeout, 6.0)
        ors_budget = min(timeout, 12.0)
        return FallbackRoutingProvider(
            [
                HereRoutingClient(api_key=here_key, timeout_seconds=here_budget),
                OpenRouteServiceClient(api_key=ors_key, timeout_seconds=ors_budget),
            ]
        )
    if here_key:
        return HereRoutingClient(api_key=here_key, timeout_seconds=timeout)
    if ors_key:
        return OpenRouteServiceClient(api_key=ors_key, timeout_seconds=min(timeout, 12.0))

    raise RoutingConfigurationError(
        "No live routing API key configured (neither HERE_API_KEY nor ORS_API_KEY is set). "
        "Add a key to backend/.env or use Demo Mode.",
        code="ROUTING_API_KEY_MISSING",
    )
