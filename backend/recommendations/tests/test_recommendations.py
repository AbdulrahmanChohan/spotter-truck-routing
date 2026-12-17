from datetime import datetime, timezone

from recommendations.models_types import EvaluatedRouteInput
from recommendations.ranking import (
    build_timeline_and_advice,
    evaluate_routes_at_departure,
    rank_routes,
)
from risk_engine.models_types import RiskLevel, RouteRiskSummary
from routing.demo_provider import get_demo_scenario
from routing.geometry import generate_checkpoints_and_segments
from weather.demo_weather import build_demo_weather_series


def _summary(
    no_travel: float = 0.0,
    severe: float = 0.0,
    high: float = 0.0,
    unknown: float = 0.0,
    avg: float | None = 20.0,
    duration: float = 36000.0,
    max_risk: RiskLevel = "LOW",
) -> RouteRiskSummary:
    return RouteRiskSummary(
        total_miles=500.0,
        duration_seconds=duration,
        checkpoint_count=21,
        low_miles=max(0.0, 400.0 - no_travel - severe - high - unknown),
        moderate_miles=100.0,
        high_miles=high,
        severe_miles=severe,
        no_travel_miles=no_travel,
        unknown_miles=unknown,
        average_risk=avg,
        max_risk_score=avg,
        max_checkpoint_risk=max_risk,
        has_missing_weather=unknown > 0,
    )


def _evaluated(route_id: str, summary: RouteRiskSummary) -> EvaluatedRouteInput:
    return EvaluatedRouteInput(
        route_id=route_id,
        name=route_id,
        load_category="MEDIUM",
        summary=summary,
        notices=[],
        segments=[],
        checkpoints=[],
    )


def test_lexicographical_priority_severe_then_high_then_avg_then_time():
    # 1. Severe miles take priority over High, Avg, and Duration
    r_more_severe = _evaluated("more-severe", _summary(severe=25.0, high=0.0, avg=5.0, duration=1000.0))
    # 2. High miles take priority after Severe miles
    r_more_high = _evaluated("more-high", _summary(severe=0.0, high=30.0, avg=5.0, duration=1000.0))
    # 3. Average risk takes priority after High miles (even if slower!)
    r_higher_avg = _evaluated("higher-avg", _summary(severe=0.0, high=0.0, avg=32.0, duration=1000.0))
    # 4. Travel time is final tie-breaker
    r_slower = _evaluated("slower-tie", _summary(severe=0.0, high=0.0, avg=15.0, duration=40000.0))
    r_best = _evaluated("best-fast", _summary(severe=0.0, high=0.0, avg=15.0, duration=30000.0))

    res = rank_routes([r_more_severe, r_more_high, r_higher_avg, r_slower, r_best])
    assert res.no_safe_route_available is False
    assert [r.route_id for r in res.routes] == [
        "best-fast",
        "slower-tie",
        "higher-avg",
        "more-high",
        "more-severe",
    ]
    assert res.routes[0].is_recommended is True
    assert res.routes[0].recommendation_status == "RECOMMENDED"
    assert "avg risk" in res.routes[2].recommendation_reason.lower() or "longer travel" in res.routes[1].recommendation_reason.lower()


def test_no_travel_route_is_excluded_even_with_zero_other_severe_miles():
    r_no_travel = _evaluated("has-no-travel", _summary(no_travel=10.0, severe=0.0, high=0.0, avg=5.0, duration=1000.0))
    r_safe = _evaluated("safe-alt", _summary(no_travel=0.0, severe=25.0, high=0.0, avg=40.0, duration=50000.0))

    res = rank_routes([r_no_travel, r_safe])
    assert res.no_safe_route_available is False
    assert res.routes[0].route_id == "safe-alt"
    assert res.routes[0].is_recommended is True
    assert res.routes[1].route_id == "has-no-travel"
    assert res.routes[1].is_recommended is False
    assert res.routes[1].recommendation_status == "DELAY_OR_AVOID"


def test_all_routes_unsafe_reports_no_safe_route_available():
    r1 = _evaluated("r1", _summary(no_travel=50.0, severe=25.0))
    r2 = _evaluated("r2", _summary(no_travel=100.0, severe=0.0))

    res = rank_routes([r1, r2])
    assert res.no_safe_route_available is True
    assert "NO SAFE ROUTE AVAILABLE" in res.overall_recommendation
    assert all(not r.is_recommended for r in res.routes)
    assert all(r.recommendation_status == "DELAY_OR_AVOID" for r in res.routes)


def test_unknown_weather_route_is_visible_and_not_marked_safe():
    r_unknown = _evaluated("unknown-wx", _summary(unknown=100.0, avg=5.0, duration=1000.0))
    r_verified = _evaluated("verified", _summary(unknown=0.0, avg=22.0, duration=36000.0))

    res = rank_routes([r_unknown, r_verified])
    assert res.routes[0].route_id == "verified"
    assert res.routes[0].is_recommended is True
    assert res.routes[1].route_id == "unknown-wx"
    assert res.routes[1].is_recommended is False
    assert res.routes[1].recommendation_status == "INCOMPLETE_DATA"

    # If ONLY unknown route exists, it still must NOT be marked safely recommended
    res_only_unknown = rank_routes([r_unknown])
    assert res_only_unknown.routes[0].is_recommended is False
    assert res_only_unknown.routes[0].recommendation_status == "INCOMPLETE_DATA"


def test_demo_chicago_denver_and_all_unsafe_blizzard_timelines():
    scenario = get_demo_scenario("chicago_denver")
    base_dep = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)
    coords = []
    for route in scenario.routes:
        cps, _ = generate_checkpoints_and_segments(
            route.polyline_points,
            route.total_length_meters,
            route.total_duration_seconds,
            base_dep,
            25,
        )
        coords.extend((cp.lat, cp.lng) for cp in cps)
    wx_map = build_demo_weather_series("chicago_denver", coords, base_dep)

    # 36,000 lb load triggers >30k lb No-Travel override on I-80 at +0h -> I-70 recommended
    res_0h = evaluate_routes_at_departure(
        raw_routes=scenario.routes,
        weather_by_coord=wx_map,
        departure_utc=base_dep,
        checkpoint_interval_miles=25,
        truck_load_weight_lbs=36000.0,
    )
    assert res_0h.no_safe_route_available is False
    assert res_0h.routes[0].route_id == "demo-chi-den-i70"

    timeline, advice = build_timeline_and_advice(
        raw_routes=scenario.routes,
        weather_by_coord=wx_map,
        base_departure_utc=base_dep,
        current_offset_hours=0,
        checkpoint_interval_miles=25,
        truck_load_weight_lbs=36000.0,
    )
    assert len(timeline) == 49
    assert advice.recommended_offset_hours is not None

    # All-unsafe blizzard at +0h -> no safe route; clears by +20h
    blizzard = get_demo_scenario("all_unsafe_blizzard")
    b_coords = []
    for route in blizzard.routes:
        cps, _ = generate_checkpoints_and_segments(
            route.polyline_points,
            route.total_length_meters,
            route.total_duration_seconds,
            base_dep,
            25,
        )
        b_coords.extend((cp.lat, cp.lng) for cp in cps)
    b_wx = build_demo_weather_series("all_unsafe_blizzard", b_coords, base_dep)
    res_bliz = evaluate_routes_at_departure(
        raw_routes=blizzard.routes,
        weather_by_coord=b_wx,
        departure_utc=base_dep,
        checkpoint_interval_miles=25,
        truck_load_weight_lbs=35000.0,
    )
    assert res_bliz.no_safe_route_available is True


def test_equal_displayed_avg_risk_defers_to_shorter_duration_and_never_prints_plus_0_min():
    # Direct (19h 07m) = 68820s, avg = 7.33 -> displays 7.3
    # Northern (20h 49m) = 74940s (+1h 42m), avg = 7.28 -> ALSO displays 7.3
    # Within 1-decimal card precision they tie on safety, so Direct MUST rank #1 and explain real +1h 42m diff.
    r_northern = _evaluated("northern", _summary(avg=7.28, duration=74940.0))
    r_direct = _evaluated("direct", _summary(avg=7.33, duration=68820.0))
    r_southern = _evaluated("southern", _summary(avg=8.5, duration=75720.0))

    res = rank_routes([r_northern, r_southern, r_direct])
    assert [r.route_id for r in res.routes] == ["direct", "northern", "southern"]
    assert res.routes[0].is_recommended is True
    assert "+1h 42m longer travel time" in res.routes[1].recommendation_reason
    assert "+0 min longer" not in res.routes[1].recommendation_reason
    assert "higher avg risk (8.5 vs 7.3/100)" in res.routes[2].recommendation_reason
