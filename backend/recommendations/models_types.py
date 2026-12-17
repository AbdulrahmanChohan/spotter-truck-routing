from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Optional

from risk_engine.models_types import (
    LoadCategory,
    RiskLevel,
    RouteRiskSummary,
    ScoredCheckpoint,
    ScoredSegment,
)

RecommendationStatus = Literal[
    "RECOMMENDED",
    "ALTERNATIVE",
    "CAUTION",
    "DELAY_OR_AVOID",
    "INCOMPLETE_DATA",
]


@dataclass(frozen=True)
class EvaluatedRouteInput:
    route_id: str
    name: str
    load_category: LoadCategory
    summary: RouteRiskSummary
    notices: list[str]
    segments: list[ScoredSegment]
    checkpoints: list[ScoredCheckpoint]
    eta_method: str = "uniform_duration_interpolation"


@dataclass(frozen=True)
class RankedRoute:
    route_id: str
    name: str
    rank: int
    is_recommended: bool
    recommendation_status: RecommendationStatus
    recommendation_reason: str
    load_category: LoadCategory
    summary: RouteRiskSummary
    notices: list[str]
    segments: list[ScoredSegment]
    checkpoints: list[ScoredCheckpoint]
    eta_method: str = "uniform_duration_interpolation"


@dataclass(frozen=True)
class RankingResult:
    routes: list[RankedRoute]
    no_safe_route_available: bool
    overall_recommendation: str


@dataclass(frozen=True)
class TimelineSlot:
    offset_hours: int
    departure_utc: datetime
    best_route_id: str
    best_route_name: str
    best_risk_level: RiskLevel
    best_no_travel_miles: float
    best_severe_miles: float
    best_high_miles: float
    best_unknown_miles: float
    best_average_risk: Optional[float]
    no_safe_route_available: bool


@dataclass(frozen=True)
class DepartureAdvice:
    current_offset_hours: int
    recommended_offset_hours: Optional[int]
    recommended_departure_utc: Optional[datetime]
    message: str
