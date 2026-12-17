from dataclasses import dataclass
from typing import Literal, Optional

from routing.models_types import CheckpointNode
from weather.models_types import WeatherForecastData

RiskLevel = Literal[
    "LOW",
    "MODERATE",
    "HIGH",
    "SEVERE",
    "NO_TRAVEL",
    "UNKNOWN",
]

LoadCategory = Literal["LIGHT", "MEDIUM", "HEAVY"]


@dataclass(frozen=True)
class CheckpointRiskResult:
    wind_risk: RiskLevel
    rain_risk: RiskLevel
    snow_risk: RiskLevel
    wind_score: Optional[float]
    rain_score: Optional[float]
    snow_score: Optional[float]
    overall_score: Optional[float]
    risk_level: RiskLevel
    applied_rules: list[str]


@dataclass(frozen=True)
class ScoredCheckpoint:
    checkpoint: CheckpointNode
    weather: WeatherForecastData
    risk: CheckpointRiskResult


@dataclass(frozen=True)
class ScoredSegment:
    index: int
    start_mile: float
    end_mile: float
    length_miles: float
    risk_level: RiskLevel
    overall_score: Optional[float]
    coordinates: list[tuple[float, float]]


@dataclass(frozen=True)
class RouteRiskSummary:
    total_miles: float
    duration_seconds: float
    checkpoint_count: int
    low_miles: float
    moderate_miles: float
    high_miles: float
    severe_miles: float
    no_travel_miles: float
    unknown_miles: float
    average_risk: Optional[float]
    max_risk_score: Optional[float]
    max_checkpoint_risk: RiskLevel
    has_missing_weather: bool
