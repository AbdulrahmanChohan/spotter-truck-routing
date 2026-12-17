from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, Optional

WeatherStatus = Literal["AVAILABLE", "MISSING"]


@dataclass(frozen=True)
class WeatherForecastData:
    status: WeatherStatus
    forecast_time_utc: Optional[datetime]
    wind_speed_mph: Optional[float]
    wind_gusts_mph: Optional[float]
    rain_in_hr: Optional[float]
    snow_in_hr: Optional[float]
    precipitation_in_hr: Optional[float]
    temperature_c: Optional[float]
    weather_code: Optional[int]
    weather_summary: str
    is_interpolated: bool = False
    interpolation_note: Optional[str] = None
    reason: Optional[str] = None


@dataclass
class HourlyWeatherSeries:
    lat: float
    lng: float
    hourly_by_utc: dict[datetime, WeatherForecastData] = field(default_factory=dict)
    forecast_range_start_utc: Optional[datetime] = None
    forecast_range_end_utc: Optional[datetime] = None
    error_reason: Optional[str] = None
    from_cache: bool = False
