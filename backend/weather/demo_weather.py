from datetime import datetime, timedelta, timezone
import math

from .models_types import HourlyWeatherSeries, WeatherForecastData
from .open_meteo_client import coord_cache_key, describe_wmo_code


def _generate_scenario_slot(
    scenario_id: str,
    lat: float,
    lng: float,
    hour_dt: datetime,
    base_utc: datetime,
) -> WeatherForecastData:
    """
    Deterministic 84-hour storm progression for Demo Mode using normalized
    imperial units (wind mph, rain in/hr, snow in/hr) matching Section 7 thresholds.
    """
    hours_from_base = (hour_dt - base_utc).total_seconds() / 3600.0
    wave = max(0.0, math.cos(max(0.0, min(hours_from_base, 36.0)) / 36.0 * math.pi * 0.65))

    wind_speed = 11.0
    wind_gusts = 16.0
    rain_in_hr = 0.0
    snow_in_hr = 0.0
    temp_c = 4.0
    wmo = 2

    if scenario_id == "chicago_denver":
        # Plains / Wyoming crosswind + squall along I-80 (40.2..41.8, -105.2..-94.8)
        if 40.2 <= lat <= 41.8 and -105.2 <= lng <= -94.8:
            if hours_from_base <= 18.0:
                storm_factor = 0.85 + 0.15 * math.sin(max(0.0, hours_from_base) / 18.0 * math.pi)
            else:
                storm_factor = max(0.0, 0.85 - (hours_from_base - 18.0) / 12.0)
            wyoming_boost = 1.08 if lng < -101.5 else 1.0
            # Sustained wind reaches 45-50 mph early -> Severe baseline, No Travel for >30k lb loads
            wind_speed = 14.0 + 34.0 * storm_factor * wyoming_boost
            wind_gusts = wind_speed + 8.0 * storm_factor
            snow_in_hr = round(max(0.0, 1.3 * storm_factor - 0.15), 3)
            temp_c = -3.5 if storm_factor > 0.35 else 2.5
            wmo = 73 if snow_in_hr >= 0.8 else (3 if storm_factor > 0.2 else 1)
        elif lat > 42.0 and lng <= -89.5:
            storm_factor = max(0.0, 1.0 - max(0.0, hours_from_base - 10.0) / 22.0)
            wind_speed = 16.0 + 22.0 * storm_factor
            wind_gusts = wind_speed + 7.0 * storm_factor
            snow_in_hr = round(2.4 * storm_factor, 3)  # Severe snow (2.0-3.0 in/hr)
            temp_c = -6.0
            wmo = 75 if snow_in_hr >= 2.0 else (71 if snow_in_hr > 0.2 else 2)
        elif lat < 39.8 and -104.5 <= lng <= -91.0:
            late_front = (
                max(0.0, math.sin((hours_from_base - 32.0) / 14.0 * math.pi))
                if 32.0 <= hours_from_base <= 46.0
                else 0.0
            )
            wind_speed = 10.0 + 18.0 * late_front + 3.0 * wave
            wind_gusts = wind_speed + 5.0
            rain_in_hr = round(0.04 * wave + 0.35 * late_front, 3)
            temp_c = 6.0
            wmo = 63 if rain_in_hr >= 0.2 else (61 if rain_in_hr >= 0.05 else 1)

    elif scenario_id == "seattle_salt_lake":
        if lat >= 46.5 and -122.0 <= lng <= -119.0:
            storm_factor = max(0.0, 1.0 - max(0.0, hours_from_base - 4.0) / 20.0)
            wind_speed = 16.0 + 26.0 * storm_factor
            wind_gusts = wind_speed + 8.0 * storm_factor
            snow_in_hr = round(2.3 * storm_factor, 3)
            rain_in_hr = round(0.28 * (1.0 - storm_factor) * wave, 3)
            temp_c = -2.0 if storm_factor > 0.4 else 3.0
            wmo = 75 if snow_in_hr >= 1.5 else (63 if rain_in_hr >= 0.2 else 2)
        elif lat >= 44.5 and lng > -117.5:
            storm_factor = max(0.15, 1.0 - max(0.0, hours_from_base - 10.0) / 28.0)
            wind_speed = 20.0 + 28.0 * storm_factor
            wind_gusts = wind_speed + 9.0 * storm_factor
            snow_in_hr = round(2.6 * storm_factor, 3)
            temp_c = -5.0
            wmo = 75 if snow_in_hr >= 2.0 else 71
        elif 44.0 <= lat <= 46.2 and -123.0 <= lng <= -118.0:
            gorge_factor = max(0.0, 1.0 - max(0.0, hours_from_base - 2.0) / 16.0)
            wind_speed = 18.0 + 18.0 * gorge_factor
            wind_gusts = wind_speed + 7.0 * gorge_factor
            rain_in_hr = round(0.32 * gorge_factor, 3)
            temp_c = 5.0
            wmo = 63 if rain_in_hr >= 0.2 else 3

    elif scenario_id == "minneapolis_kansas_city":
        if 42.0 <= lat <= 44.2:
            storm_factor = max(0.0, 1.0 - max(0.0, hours_from_base - 2.0) / 14.0)
            corridor_scale = 0.65 if lng > -93.0 else 1.0
            wind_speed = 15.0 + 24.0 * storm_factor * corridor_scale
            wind_gusts = wind_speed + 8.0
            rain_in_hr = round(0.45 * storm_factor * corridor_scale, 3)
            temp_c = 0.5 if storm_factor > 0.45 else 4.0
            wmo = 65 if rain_in_hr >= 0.3 else (61 if rain_in_hr >= 0.1 else 2)
        else:
            wind_speed = 10.0 + 6.0 * wave
            wind_gusts = wind_speed + 4.0
            rain_in_hr = round(0.05 * wave, 3)
            temp_c = 3.0
            wmo = 3 if wave > 0.3 else 1

    elif scenario_id == "all_unsafe_blizzard":
        # Extreme plains blizzard across ALL routes from +0h..+12h, clearing after +16h
        if hours_from_base <= 13.0:
            storm_factor = 1.0
        else:
            storm_factor = max(0.0, 1.0 - (hours_from_base - 13.0) / 4.0)
        wind_speed = 14.0 + 44.0 * storm_factor  # 58 mph -> No Travel for every load
        wind_gusts = wind_speed + 10.0 * storm_factor
        snow_in_hr = round(3.3 * storm_factor, 3)  # >3.0 in/hr -> No Travel
        temp_c = -12.0 if storm_factor > 0.3 else -2.0
        wmo = 75 if snow_in_hr >= 1.5 else 2

    return WeatherForecastData(
        status="AVAILABLE",
        forecast_time_utc=hour_dt,
        wind_speed_mph=round(wind_speed, 1),
        wind_gusts_mph=round(wind_gusts, 1),
        rain_in_hr=round(rain_in_hr, 3),
        snow_in_hr=round(snow_in_hr, 3),
        precipitation_in_hr=round(rain_in_hr + snow_in_hr, 3),
        temperature_c=round(temp_c, 1),
        weather_code=wmo,
        weather_summary=describe_wmo_code(wmo),
        is_interpolated=False,
        interpolation_note=None,
        reason=None,
    )


def build_demo_weather_series(
    scenario_id: str,
    coordinates: list[tuple[float, float]],
    base_departure_utc: datetime,
    total_hours: int = 84,
) -> dict[tuple[float, float], HourlyWeatherSeries]:
    base_hour = base_departure_utc.astimezone(timezone.utc).replace(
        minute=0, second=0, microsecond=0
    )
    unique_keys = list(dict.fromkeys(coord_cache_key(lat, lng) for lat, lng in coordinates))
    result: dict[tuple[float, float], HourlyWeatherSeries] = {}

    start_range = base_hour - timedelta(hours=1)
    end_range = base_hour + timedelta(hours=total_hours)

    for key in unique_keys:
        hourly_map: dict[datetime, WeatherForecastData] = {}
        for h in range(-1, total_hours + 1):
            slot_dt = base_hour + timedelta(hours=h)
            hourly_map[slot_dt] = _generate_scenario_slot(
                scenario_id=scenario_id,
                lat=key[0],
                lng=key[1],
                hour_dt=slot_dt,
                base_utc=base_hour,
            )
        result[key] = HourlyWeatherSeries(
            lat=key[0],
            lng=key[1],
            hourly_by_utc=hourly_map,
            forecast_range_start_utc=start_range,
            forecast_range_end_utc=end_range,
        )
    return result
