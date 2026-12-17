from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import logging
import math
from typing import Any, Optional

from django.conf import settings
from django.core.cache import cache
import requests

from .models_types import HourlyWeatherSeries, WeatherForecastData

logger = logging.getLogger(__name__)

DEFAULT_OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
HOURLY_VARIABLES = (
    "wind_speed_10m",
    "wind_gusts_10m",
    "rain",
    "snowfall",
    "precipitation",
    "weather_code",
    "temperature_2m",
)

MM_PER_INCH = 25.4
CM_PER_INCH = 2.54

WMO_CODE_DESCRIPTIONS: dict[int, str] = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Depositing rime fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    56: "Light freezing drizzle",
    57: "Dense freezing drizzle",
    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",
    66: "Light freezing rain",
    67: "Heavy freezing rain",
    71: "Slight snowfall",
    73: "Moderate snowfall",
    75: "Heavy snowfall",
    77: "Snow grains",
    80: "Slight rain showers",
    81: "Moderate rain showers",
    82: "Violent rain showers",
    85: "Slight snow showers",
    86: "Heavy snow showers",
    95: "Thunderstorm",
    96: "Thunderstorm with slight hail",
    99: "Thunderstorm with heavy hail",
}


def mm_to_inches(mm: float) -> float:
    """Convert liquid precipitation rate from mm/hr to inches/hr."""
    return round(mm / MM_PER_INCH, 4)


def cm_to_inches(cm: float) -> float:
    """Convert snowfall rate from cm/hr to inches/hr."""
    return round(cm / CM_PER_INCH, 4)


def is_valid_coordinate(lat: float, lng: float) -> bool:
    return (
        math.isfinite(lat)
        and math.isfinite(lng)
        and -90.0 <= lat <= 90.0
        and -180.0 <= lng <= 180.0
    )


def describe_wmo_code(code: Optional[int]) -> str:
    if code is None:
        return "Unknown conditions"
    return WMO_CODE_DESCRIPTIONS.get(int(code), f"Weather code {code}")


def coord_cache_key(lat: float, lng: float) -> tuple[float, float]:
    """Round coordinates to ~0.7 mile precision to deduplicate nearby route queries."""
    return (round(float(lat), 2), round(float(lng), 2))


def make_missing_weather(
    reason: str,
    target_time_utc: Optional[datetime] = None,
) -> WeatherForecastData:
    return WeatherForecastData(
        status="MISSING",
        forecast_time_utc=target_time_utc,
        wind_speed_mph=None,
        wind_gusts_mph=None,
        rain_in_hr=None,
        snow_in_hr=None,
        precipitation_in_hr=None,
        temperature_c=None,
        weather_code=None,
        weather_summary="Weather data unavailable",
        is_interpolated=False,
        interpolation_note=None,
        reason=reason,
    )


def _interpolate_optional(a: Optional[float], b: Optional[float], frac: float, decimals: int) -> Optional[float]:
    if a is None or b is None:
        return a if a is not None else b
    return round(a + (b - a) * frac, decimals)


def match_weather_for_eta(
    series: Optional[HourlyWeatherSeries],
    eta_utc: datetime,
) -> WeatherForecastData:
    """
    Match checkpoint ETA against the returned hourly Open-Meteo slots.
    - Uses exact UTC hour if minute == 0.
    - Linearly interpolates between bracketing AVAILABLE hourly slots when ETA falls
      between two hours (documented & labeled with is_interpolated=True).
    - Never extrapolates past the provider's returned forecast range; ETAs outside
      the available range (or hitting MISSING slots) return status='MISSING'.
    """
    eta_norm = eta_utc.astimezone(timezone.utc)
    if series is None:
        return make_missing_weather("No forecast series fetched for checkpoint coordinate.", eta_norm)
    if series.error_reason and not series.hourly_by_utc:
        return make_missing_weather(series.error_reason, eta_norm)
    if not series.hourly_by_utc:
        return make_missing_weather("Empty hourly forecast series.", eta_norm)

    sorted_times = sorted(series.hourly_by_utc.keys())
    min_slot = sorted_times[0]
    max_slot = sorted_times[-1]

    # Exact slot match
    exact_hour = eta_norm.replace(minute=0, second=0, microsecond=0)
    if eta_norm.minute == 0 and eta_norm.second == 0 and exact_hour in series.hourly_by_utc:
        return series.hourly_by_utc[exact_hour]

    # Check if outside actual forecast bounds (allow <=30m at edges without extrapolating beyond max_slot+30m)
    if eta_norm < min_slot - timedelta(minutes=30) or eta_norm > max_slot + timedelta(minutes=30):
        return make_missing_weather(
            f"ETA {eta_norm.strftime('%Y-%m-%dT%H:%MZ')} is outside Open-Meteo's returned forecast range "
            f"({min_slot.strftime('%Y-%m-%dT%H:%MZ')} to {max_slot.strftime('%Y-%m-%dT%H:%MZ')}).",
            eta_norm,
        )

    # Edge match within 30 minutes of start/end
    if eta_norm <= min_slot:
        return series.hourly_by_utc[min_slot]
    if eta_norm >= max_slot:
        return series.hourly_by_utc[max_slot]

    # Find bracketing hours t0 <= eta_norm <= t1
    t0 = exact_hour
    t1 = t0 + timedelta(hours=1)
    s0 = series.hourly_by_utc.get(t0)
    s1 = series.hourly_by_utc.get(t1)

    if s0 is not None and s1 is not None:
        if s0.status != "AVAILABLE" or s1.status != "AVAILABLE":
            # Missing slot in either bracket -> do NOT silently treat missing hour as safe
            bad_reason = s0.reason if s0.status != "AVAILABLE" else s1.reason
            return make_missing_weather(
                bad_reason or "Incomplete bracketing hourly forecast data.",
                eta_norm,
            )
        frac = (eta_norm - t0).total_seconds() / 3600.0
        if frac <= 1e-4:
            return s0
        if frac >= 0.9999:
            return s1
        return WeatherForecastData(
            status="AVAILABLE",
            forecast_time_utc=eta_norm,
            wind_speed_mph=_interpolate_optional(s0.wind_speed_mph, s1.wind_speed_mph, frac, 1),
            wind_gusts_mph=_interpolate_optional(s0.wind_gusts_mph, s1.wind_gusts_mph, frac, 1),
            rain_in_hr=_interpolate_optional(s0.rain_in_hr, s1.rain_in_hr, frac, 4),
            snow_in_hr=_interpolate_optional(s0.snow_in_hr, s1.snow_in_hr, frac, 4),
            precipitation_in_hr=_interpolate_optional(s0.precipitation_in_hr, s1.precipitation_in_hr, frac, 4),
            temperature_c=_interpolate_optional(s0.temperature_c, s1.temperature_c, frac, 1),
            weather_code=s1.weather_code if frac >= 0.5 else s0.weather_code,
            weather_summary=s1.weather_summary if frac >= 0.5 else s0.weather_summary,
            is_interpolated=True,
            interpolation_note=(
                f"Linearly interpolated between {t0.strftime('%H:%M')} and {t1.strftime('%H:%M UTC')} Open-Meteo slots."
            ),
            reason=None,
        )

    # Fallback nearest slot strictly within <= 60 minutes if gap exists
    nearest_dt = min(sorted_times, key=lambda dt: abs(dt - eta_norm))
    if abs(nearest_dt - eta_norm) <= timedelta(minutes=60):
        return series.hourly_by_utc[nearest_dt]

    return make_missing_weather(
        f"No hourly forecast slot available near {eta_norm.strftime('%Y-%m-%dT%H:%MZ')}.",
        eta_norm,
    )


class OpenMeteoClient:
    """Batched Open-Meteo hourly forecast client with unit normalization and TTL caching."""

    def __init__(
        self,
        base_url: str = DEFAULT_OPEN_METEO_URL,
        timeout_seconds: float = 15.0,
        chunk_size: int = 25,
        cache_ttl_seconds: Optional[int] = None,
        use_cache: bool = True,
        session: Optional[requests.Session] = None,
    ) -> None:
        self.base_url = base_url
        self.timeout_seconds = timeout_seconds
        self.chunk_size = max(1, chunk_size)
        self.cache_ttl_seconds = (
            cache_ttl_seconds
            if cache_ttl_seconds is not None
            else int(getattr(settings, "WEATHER_CACHE_TTL_SECONDS", 900))
        )
        self.use_cache = use_cache
        self.session = session or requests.Session()

    def fetch_hourly_forecasts(
        self,
        coordinates: list[tuple[float, float]],
        start_utc: datetime,
        end_utc: datetime,
    ) -> dict[tuple[float, float], HourlyWeatherSeries]:
        results: dict[tuple[float, float], HourlyWeatherSeries] = {}
        valid_unique_keys: list[tuple[float, float]] = []

        for lat, lng in coordinates:
            if not is_valid_coordinate(lat, lng):
                bad_key = (lat, lng)
                results[bad_key] = HourlyWeatherSeries(
                    lat=lat,
                    lng=lng,
                    error_reason=f"Invalid geographic coordinates ({lat}, {lng}).",
                )
                continue
            ckey = coord_cache_key(lat, lng)
            if ckey not in valid_unique_keys and ckey not in results:
                valid_unique_keys.append(ckey)

        if not valid_unique_keys:
            return results

        start_hour = start_utc.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)
        end_hour = end_utc.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        start_iso = start_hour.strftime("%Y-%m-%dT%H:00")
        end_iso = end_hour.strftime("%Y-%m-%dT%H:00")

        uncached_keys: list[tuple[float, float]] = []
        for key in valid_unique_keys:
            cached_series = self._get_cached_series(key, start_iso, end_iso)
            if cached_series is not None:
                results[key] = cached_series
            else:
                uncached_keys.append(key)

        if uncached_keys:
            logger.info(
                "Fetching Open-Meteo forecasts for %d coordinates (%d cache hits)",
                len(uncached_keys),
                len(valid_unique_keys) - len(uncached_keys),
            )
            chunks = [
                uncached_keys[i : i + self.chunk_size]
                for i in range(0, len(uncached_keys), self.chunk_size)
            ]
            if len(chunks) == 1:
                chunk_results = [self._fetch_chunk(chunks[0], start_iso, end_iso)]
            else:
                with ThreadPoolExecutor(max_workers=min(4, len(chunks))) as pool:
                    chunk_results = list(
                        pool.map(lambda ch: self._fetch_chunk(ch, start_iso, end_iso), chunks)
                    )
            for chunk_result in chunk_results:
                for key, series in chunk_result.items():
                    results[key] = series
                    if not series.error_reason and series.hourly_by_utc:
                        self._set_cached_series(key, start_iso, end_iso, series)

        return results

    def _cache_key_str(self, key: tuple[float, float], start_iso: str, end_iso: str) -> str:
        return f"open_meteo:{key[0]:.2f}:{key[1]:.2f}:{start_iso}:{end_iso}"

    def _get_cached_series(
        self, key: tuple[float, float], start_iso: str, end_iso: str
    ) -> Optional[HourlyWeatherSeries]:
        if not self.use_cache or self.cache_ttl_seconds <= 0:
            return None
        try:
            cached = cache.get(self._cache_key_str(key, start_iso, end_iso))
            if isinstance(cached, HourlyWeatherSeries):
                return HourlyWeatherSeries(
                    lat=cached.lat,
                    lng=cached.lng,
                    hourly_by_utc=cached.hourly_by_utc,
                    forecast_range_start_utc=cached.forecast_range_start_utc,
                    forecast_range_end_utc=cached.forecast_range_end_utc,
                    error_reason=cached.error_reason,
                    from_cache=True,
                )
        except Exception:
            return None
        return None

    def _set_cached_series(
        self,
        key: tuple[float, float],
        start_iso: str,
        end_iso: str,
        series: HourlyWeatherSeries,
    ) -> None:
        if not self.use_cache or self.cache_ttl_seconds <= 0:
            return
        try:
            cache.set(
                self._cache_key_str(key, start_iso, end_iso),
                series,
                timeout=self.cache_ttl_seconds,
            )
        except Exception:
            pass

    def _fetch_chunk(
        self,
        chunk: list[tuple[float, float]],
        start_iso: str,
        end_iso: str,
    ) -> dict[tuple[float, float], HourlyWeatherSeries]:
        params = {
            "latitude": ",".join(f"{lat:.4f}" for lat, _ in chunk),
            "longitude": ",".join(f"{lng:.4f}" for _, lng in chunk),
            "hourly": ",".join(HOURLY_VARIABLES),
            "wind_speed_unit": "mph",
            "timezone": "UTC",
            "start_hour": start_iso,
            "end_hour": end_iso,
        }

        try:
            resp = self.session.get(self.base_url, params=params, timeout=self.timeout_seconds)
        except requests.RequestException as exc:
            err = f"Open-Meteo request failed: {exc.__class__.__name__}"
            logger.warning("%s", err)
            return {
                key: HourlyWeatherSeries(lat=key[0], lng=key[1], error_reason=err)
                for key in chunk
            }

        if resp.status_code != 200:
            err = f"Open-Meteo returned HTTP {resp.status_code}"
            logger.warning("%s", err)
            return {
                key: HourlyWeatherSeries(lat=key[0], lng=key[1], error_reason=err)
                for key in chunk
            }

        try:
            payload = resp.json()
        except ValueError:
            err = "Open-Meteo returned invalid JSON"
            return {
                key: HourlyWeatherSeries(lat=key[0], lng=key[1], error_reason=err)
                for key in chunk
            }

        if isinstance(payload, dict):
            entries = [payload]
        elif isinstance(payload, list):
            entries = payload
        else:
            err = "Unexpected Open-Meteo payload format"
            return {
                key: HourlyWeatherSeries(lat=key[0], lng=key[1], error_reason=err)
                for key in chunk
            }

        series_map: dict[tuple[float, float], HourlyWeatherSeries] = {}
        for idx, key in enumerate(chunk):
            if idx >= len(entries) or not isinstance(entries[idx], dict):
                series_map[key] = HourlyWeatherSeries(
                    lat=key[0],
                    lng=key[1],
                    error_reason="Coordinate missing from Open-Meteo batch response.",
                )
                continue
            series_map[key] = self._parse_location_entry(key[0], key[1], entries[idx])
        return series_map

    def _parse_location_entry(
        self,
        lat: float,
        lng: float,
        entry: dict[str, Any],
    ) -> HourlyWeatherSeries:
        hourly = entry.get("hourly")
        if not isinstance(hourly, dict):
            return HourlyWeatherSeries(
                lat=lat,
                lng=lng,
                error_reason="Open-Meteo response missing 'hourly' block.",
            )

        times = hourly.get("time") or []
        wind_speeds = hourly.get("wind_speed_10m") or []
        wind_gusts = hourly.get("wind_gusts_10m") or []
        rains = hourly.get("rain") or []
        snowfalls = hourly.get("snowfall") or []
        precips = hourly.get("precipitation") or []
        codes = hourly.get("weather_code") or []
        temps = hourly.get("temperature_2m") or []

        parsed: dict[datetime, WeatherForecastData] = {}
        available_times: list[datetime] = []

        for i, time_str in enumerate(times):
            dt = self._parse_utc_hour(time_str)
            if dt is None:
                continue

            ws = self._safe_float(wind_speeds, i)
            wg = self._safe_float(wind_gusts, i)
            rn_mm = self._safe_float(rains, i)
            sn_cm = self._safe_float(snowfalls, i)
            pr_mm = self._safe_float(precips, i)
            tm = self._safe_float(temps, i)
            wc = self._safe_int(codes, i)

            # Strictly require core hazard metrics (wind, rain, snowfall); NEVER default None to 0.0
            if ws is None or rn_mm is None or sn_cm is None:
                parsed[dt] = make_missing_weather(
                    "One or more core weather measurements (wind, rain, snowfall) are null.",
                    target_time_utc=dt,
                )
                continue

            rain_in = mm_to_inches(rn_mm)
            snow_in = cm_to_inches(sn_cm)
            precip_in = (
                mm_to_inches(pr_mm)
                if pr_mm is not None
                else round(rain_in + snow_in, 4)
            )
            available_times.append(dt)

            parsed[dt] = WeatherForecastData(
                status="AVAILABLE",
                forecast_time_utc=dt,
                wind_speed_mph=round(ws, 1),
                wind_gusts_mph=round(wg, 1) if wg is not None else round(ws, 1),
                rain_in_hr=rain_in,
                snow_in_hr=snow_in,
                precipitation_in_hr=precip_in,
                temperature_c=round(tm, 1) if tm is not None else None,
                weather_code=wc,
                weather_summary=describe_wmo_code(wc),
                is_interpolated=False,
                interpolation_note=None,
                reason=None,
            )

        return HourlyWeatherSeries(
            lat=lat,
            lng=lng,
            hourly_by_utc=parsed,
            forecast_range_start_utc=min(available_times) if available_times else None,
            forecast_range_end_utc=max(available_times) if available_times else None,
        )

    @staticmethod
    def _parse_utc_hour(value: Any) -> Optional[datetime]:
        if not isinstance(value, str):
            return None
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                return dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
        except ValueError:
            return None

    @staticmethod
    def _safe_float(arr: list[Any], idx: int) -> Optional[float]:
        if idx >= len(arr) or arr[idx] is None:
            return None
        try:
            val = float(arr[idx])
            return val if math.isfinite(val) else None
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _safe_int(arr: list[Any], idx: int) -> Optional[int]:
        if idx >= len(arr) or arr[idx] is None:
            return None
        try:
            return int(arr[idx])
        except (TypeError, ValueError):
            return None
