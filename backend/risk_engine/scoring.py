from typing import Optional

from routing.models_types import CheckpointNode, RouteSegmentGeo
from weather.models_types import WeatherForecastData

from .models_types import (
    CheckpointRiskResult,
    LoadCategory,
    RiskLevel,
    RouteRiskSummary,
    ScoredCheckpoint,
    ScoredSegment,
)

# Severity order for known levels: Low < Moderate < High < Severe < No Travel
KNOWN_SEVERITY_ORDER: dict[RiskLevel, int] = {
    "LOW": 1,
    "MODERATE": 2,
    "HIGH": 3,
    "SEVERE": 4,
    "NO_TRAVEL": 5,
    "UNKNOWN": 0,
}

# Segment combination order: UNKNOWN ranks above LOW/MODERATE/HIGH so missing weather is never masked as safe
SEGMENT_PRIORITY_ORDER: dict[RiskLevel, int] = {
    "LOW": 1,
    "MODERATE": 2,
    "HIGH": 3,
    "UNKNOWN": 4,
    "SEVERE": 5,
    "NO_TRAVEL": 6,
}


def classify_load_weight(truck_load_weight_lbs: float) -> LoadCategory:
    """Classify cargo/load weight for display badges."""
    if truck_load_weight_lbs <= 30_000.0:
        return "LIGHT"
    if truck_load_weight_lbs > 40_000.0:
        return "HEAVY"
    return "MEDIUM"


def _scale_band(value: float, low: float, high: float, out_low: float, out_high: float) -> float:
    if high <= low:
        return out_low
    frac = max(0.0, min(1.0, (value - low) / (high - low)))
    return round(out_low + frac * (out_high - out_low), 1)


def assess_wind_risk(
    wind_speed_mph: Optional[float],
    truck_load_weight_lbs: float,
) -> tuple[RiskLevel, Optional[float], list[str]]:
    """
    Exact Section 7 Wind Speed Rules + Load-Weight Overrides:
      - Below 25 mph: Low
      - 25-34 mph (< 35): Moderate
      - 35-44 mph (< 45): High (Severe if load > 40,000 lb)
      - 45-54 mph (< 55): Severe (No Travel if load > 30,000 lb)
      - 55 mph or above: No Travel for every load
    """
    if wind_speed_mph is None:
        return ("UNKNOWN", None, ["Wind measurement missing — marked Unknown."])

    w = max(0.0, float(wind_speed_mph))
    rules: list[str] = []

    if w >= 55.0:
        score = _scale_band(w, 55.0, 75.0, 90.0, 100.0)
        rules.append(f"Wind {w:.1f} mph (>= 55 mph): No Travel for every load.")
        return ("NO_TRAVEL", score, rules)

    if w >= 45.0:
        if truck_load_weight_lbs > 30_000.0:
            score = _scale_band(w, 45.0, 55.0, 90.0, 98.0)
            rules.append(
                f"LOAD OVERRIDE: Wind {w:.1f} mph (45-54 mph) with load {truck_load_weight_lbs:,.0f} lb (> 30,000 lb) -> No Travel."
            )
            return ("NO_TRAVEL", score, rules)
        score = _scale_band(w, 45.0, 55.0, 75.0, 89.5)
        rules.append(f"Wind {w:.1f} mph (45-54 mph) -> Severe.")
        return ("SEVERE", score, rules)

    if w >= 35.0:
        if truck_load_weight_lbs > 40_000.0:
            score = _scale_band(w, 35.0, 45.0, 75.0, 89.0)
            rules.append(
                f"LOAD OVERRIDE: Wind {w:.1f} mph (35-44 mph) with load {truck_load_weight_lbs:,.0f} lb (> 40,000 lb) -> Severe."
            )
            return ("SEVERE", score, rules)
        score = _scale_band(w, 35.0, 45.0, 50.0, 74.5)
        rules.append(f"Wind {w:.1f} mph (35-44 mph) -> High.")
        return ("HIGH", score, rules)

    if w >= 25.0:
        score = _scale_band(w, 25.0, 35.0, 25.0, 49.5)
        rules.append(f"Wind {w:.1f} mph (25-34 mph) -> Moderate.")
        return ("MODERATE", score, rules)

    score = _scale_band(w, 0.0, 25.0, 0.0, 24.5)
    return ("LOW", score, rules)


def assess_rain_risk(rain_in_hr: Optional[float]) -> tuple[RiskLevel, Optional[float], list[str]]:
    """
    Exact Section 7 Rain Intensity Rules (in/hr):
      - Below 0.10: Low
      - 0.10 to below 0.25: Moderate
      - 0.25 to below 0.50: High
      - 0.50 to 1.00 inclusive: Severe
      - Above 1.00: No Travel
    """
    if rain_in_hr is None:
        return ("UNKNOWN", None, ["Rain measurement missing — marked Unknown."])

    r = max(0.0, float(rain_in_hr))
    rules: list[str] = []

    if r > 1.00:
        score = _scale_band(r, 1.00, 2.50, 90.0, 100.0)
        rules.append(f"Rain {r:.2f} in/hr (> 1.00 in/hr) -> No Travel.")
        return ("NO_TRAVEL", score, rules)

    if r >= 0.50:
        score = _scale_band(r, 0.50, 1.00, 75.0, 89.5)
        rules.append(f"Rain {r:.2f} in/hr (0.50-1.00 in/hr) -> Severe.")
        return ("SEVERE", score, rules)

    if r >= 0.25:
        score = _scale_band(r, 0.25, 0.50, 50.0, 74.5)
        rules.append(f"Rain {r:.2f} in/hr (0.25-<0.50 in/hr) -> High.")
        return ("HIGH", score, rules)

    if r >= 0.10:
        score = _scale_band(r, 0.10, 0.25, 25.0, 49.5)
        rules.append(f"Rain {r:.2f} in/hr (0.10-<0.25 in/hr) -> Moderate.")
        return ("MODERATE", score, rules)

    score = _scale_band(r, 0.0, 0.10, 0.0, 24.5)
    return ("LOW", score, rules)


def assess_snow_risk(snow_in_hr: Optional[float]) -> tuple[RiskLevel, Optional[float], list[str]]:
    """
    Exact Section 7 Snow Intensity Rules (in/hr):
      - Below 0.5: Low
      - 0.5 to below 1.0: Moderate
      - 1.0 to below 2.0: High
      - 2.0 to 3.0 inclusive: Severe
      - Above 3.0: No Travel
    """
    if snow_in_hr is None:
        return ("UNKNOWN", None, ["Snowfall measurement missing — marked Unknown."])

    s = max(0.0, float(snow_in_hr))
    rules: list[str] = []

    if s > 3.0:
        score = _scale_band(s, 3.0, 5.0, 90.0, 100.0)
        rules.append(f"Snowfall {s:.2f} in/hr (> 3.0 in/hr) -> No Travel.")
        return ("NO_TRAVEL", score, rules)

    if s >= 2.0:
        score = _scale_band(s, 2.0, 3.0, 75.0, 89.5)
        rules.append(f"Snowfall {s:.2f} in/hr (2.0-3.0 in/hr) -> Severe.")
        return ("SEVERE", score, rules)

    if s >= 1.0:
        score = _scale_band(s, 1.0, 2.0, 50.0, 74.5)
        rules.append(f"Snowfall {s:.2f} in/hr (1.0-<2.0 in/hr) -> High.")
        return ("HIGH", score, rules)

    if s >= 0.5:
        score = _scale_band(s, 0.5, 1.0, 25.0, 49.5)
        rules.append(f"Snowfall {s:.2f} in/hr (0.5-<1.0 in/hr) -> Moderate.")
        return ("MODERATE", score, rules)

    score = _scale_band(s, 0.0, 0.5, 0.0, 24.5)
    return ("LOW", score, rules)


def calculate_checkpoint_risk(
    weather: WeatherForecastData,
    truck_load_weight_lbs: float,
) -> CheckpointRiskResult:
    """
    Evaluate checkpoint risk as the highest risk across wind (with load overrides),
    rain, and snow. Missing required weather data results in UNKNOWN, never LOW.
    """
    if weather.status != "AVAILABLE":
        reason = weather.reason or "Weather data unavailable"
        return CheckpointRiskResult(
            wind_risk="UNKNOWN",
            rain_risk="UNKNOWN",
            snow_risk="UNKNOWN",
            wind_score=None,
            rain_score=None,
            snow_score=None,
            overall_score=None,
            risk_level="UNKNOWN",
            applied_rules=[f"Missing weather data ({reason}) — classified as UNKNOWN, never Low."],
        )

    wind_level, wind_score, wind_rules = assess_wind_risk(
        weather.wind_speed_mph, truck_load_weight_lbs
    )
    rain_level, rain_score, rain_rules = assess_rain_risk(weather.rain_in_hr)
    snow_level, snow_score, snow_rules = assess_snow_risk(weather.snow_in_hr)

    rules = [*wind_rules, *rain_rules, *snow_rules]

    component_levels = (wind_level, rain_level, snow_level)

    # Confirmed No Travel cannot be hidden even if another measurement is missing
    if "NO_TRAVEL" in component_levels:
        known_scores = [s for s in (wind_score, rain_score, snow_score) if s is not None]
        overall_score = round(max(known_scores), 1) if known_scores else 92.0
        return CheckpointRiskResult(
            wind_risk=wind_level,
            rain_risk=rain_level,
            snow_risk=snow_level,
            wind_score=wind_score,
            rain_score=rain_score,
            snow_score=snow_score,
            overall_score=overall_score,
            risk_level="NO_TRAVEL",
            applied_rules=rules,
        )

    # Missing required measurement -> Unknown overall risk (never treat missing as Low/safe)
    if "UNKNOWN" in component_levels:
        return CheckpointRiskResult(
            wind_risk=wind_level,
            rain_risk=rain_level,
            snow_risk=snow_level,
            wind_score=wind_score,
            rain_score=rain_score,
            snow_score=snow_score,
            overall_score=None,
            risk_level="UNKNOWN",
            applied_rules=rules,
        )

    overall_level = max(component_levels, key=lambda lvl: KNOWN_SEVERITY_ORDER[lvl])
    scores = [s for s in (wind_score, rain_score, snow_score) if s is not None]
    overall_score = round(max(scores), 1) if scores else 0.0

    if not rules:
        rules.append("All weather hazards within Low thresholds.")

    return CheckpointRiskResult(
        wind_risk=wind_level,
        rain_risk=rain_level,
        snow_risk=snow_level,
        wind_score=wind_score,
        rain_score=rain_score,
        snow_score=snow_score,
        overall_score=overall_score,
        risk_level=overall_level,
        applied_rules=rules,
    )


def combine_segment_risk(
    r1: CheckpointRiskResult,
    r2: CheckpointRiskResult,
) -> tuple[RiskLevel, Optional[float]]:
    """
    Combine consecutive checkpoints into a segment risk rating.
    A segment touching an UNKNOWN checkpoint stays UNKNOWN (unless confirmed NO_TRAVEL or SEVERE)
    so missing weather is never hidden as safe.
    """
    levels = (r1.risk_level, r2.risk_level)
    if "NO_TRAVEL" in levels:
        known_scores = [s for s in (r1.overall_score, r2.overall_score) if s is not None]
        return ("NO_TRAVEL", round(max(known_scores), 1) if known_scores else 92.0)

    if "SEVERE" in levels:
        known_scores = [s for s in (r1.overall_score, r2.overall_score) if s is not None]
        return ("SEVERE", round(max(known_scores), 1) if known_scores else 75.0)

    if "UNKNOWN" in levels:
        return ("UNKNOWN", None)

    worst_level = max(levels, key=lambda lvl: KNOWN_SEVERITY_ORDER[lvl])
    s1 = r1.overall_score if r1.overall_score is not None else 0.0
    s2 = r2.overall_score if r2.overall_score is not None else 0.0
    return (worst_level, round(max(s1, s2), 1))


def evaluate_route_risk(
    checkpoints: list[CheckpointNode],
    weathers: list[WeatherForecastData],
    segments_geo: list[RouteSegmentGeo],
    total_duration_seconds: float,
    truck_load_weight_lbs: float,
) -> tuple[list[ScoredCheckpoint], list[ScoredSegment], RouteRiskSummary]:
    if len(checkpoints) != len(weathers):
        raise ValueError("Checkpoints and weather snapshots must have identical length.")

    scored_checkpoints: list[ScoredCheckpoint] = []
    for cp, wx in zip(checkpoints, weathers):
        risk = calculate_checkpoint_risk(wx, truck_load_weight_lbs)
        scored_checkpoints.append(ScoredCheckpoint(checkpoint=cp, weather=wx, risk=risk))

    scored_segments: list[ScoredSegment] = []
    buckets: dict[RiskLevel, float] = {
        "LOW": 0.0,
        "MODERATE": 0.0,
        "HIGH": 0.0,
        "SEVERE": 0.0,
        "NO_TRAVEL": 0.0,
        "UNKNOWN": 0.0,
    }
    weighted_risk_sum = 0.0
    known_miles = 0.0
    max_score: Optional[float] = None

    for seg in segments_geo:
        r_start = scored_checkpoints[seg.index].risk
        r_end = scored_checkpoints[seg.index + 1].risk
        seg_level, seg_score = combine_segment_risk(r_start, r_end)

        buckets[seg_level] += seg.length_miles
        if seg_score is not None:
            weighted_risk_sum += seg_score * seg.length_miles
            known_miles += seg.length_miles
            if max_score is None or seg_score > max_score:
                max_score = seg_score

        scored_segments.append(
            ScoredSegment(
                index=seg.index,
                start_mile=seg.start_mile,
                end_mile=seg.end_mile,
                length_miles=seg.length_miles,
                risk_level=seg_level,
                overall_score=seg_score,
                coordinates=seg.coordinates,
            )
        )

    total_miles = round(sum(seg.length_miles for seg in segments_geo), 2)
    avg_risk = round(weighted_risk_sum / known_miles, 2) if known_miles > 0 else None
    has_missing = buckets["UNKNOWN"] > 0 or any(
        sc.risk.risk_level == "UNKNOWN" for sc in scored_checkpoints
    )

    # Max checkpoint risk across all checkpoints
    if any(sc.risk.risk_level == "NO_TRAVEL" for sc in scored_checkpoints):
        max_cp_risk: RiskLevel = "NO_TRAVEL"
    elif any(sc.risk.risk_level == "SEVERE" for sc in scored_checkpoints):
        max_cp_risk = "SEVERE"
    elif any(sc.risk.risk_level == "UNKNOWN" for sc in scored_checkpoints):
        max_cp_risk = "UNKNOWN"
    elif scored_checkpoints:
        max_cp_risk = max(
            (sc.risk.risk_level for sc in scored_checkpoints),
            key=lambda lvl: KNOWN_SEVERITY_ORDER[lvl],
        )
    else:
        max_cp_risk = "UNKNOWN"

    summary = RouteRiskSummary(
        total_miles=total_miles,
        duration_seconds=round(total_duration_seconds, 1),
        checkpoint_count=len(scored_checkpoints),
        low_miles=round(buckets["LOW"], 2),
        moderate_miles=round(buckets["MODERATE"], 2),
        high_miles=round(buckets["HIGH"], 2),
        severe_miles=round(buckets["SEVERE"], 2),
        no_travel_miles=round(buckets["NO_TRAVEL"], 2),
        unknown_miles=round(buckets["UNKNOWN"], 2),
        average_risk=avg_risk,
        max_risk_score=round(max_score, 1) if max_score is not None else None,
        max_checkpoint_risk=max_cp_risk,
        has_missing_weather=has_missing,
    )
    return scored_checkpoints, scored_segments, summary
