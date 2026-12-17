from datetime import datetime, timedelta
from typing import Optional

from risk_engine.models_types import RiskLevel, RouteRiskSummary
from risk_engine.scoring import classify_load_weight, evaluate_route_risk
from routing.geometry import generate_checkpoints_and_segments
from routing.models_types import RawRouteData
from weather.models_types import HourlyWeatherSeries
from weather.open_meteo_client import coord_cache_key, match_weather_for_eta

from .models_types import (
    DepartureAdvice,
    EvaluatedRouteInput,
    RankedRoute,
    RankingResult,
    RecommendationStatus,
    TimelineSlot,
)


def route_priority_sort_key(
    summary: RouteRiskSummary,
) -> tuple[int, float, float, float, int, float, float, float]:
    """
    Exact Section 9 lexicographical priority ordering:
      - Routes with No Travel conditions are excluded from safe ranking.
      - Among routes without No Travel:
          1. Fewest Severe-risk miles
          2. Fewest High-risk miles
          3. Verified complete weather ahead of Unknown-weather routes
          4. Lowest average risk (at 1-decimal display precision so displayed ties defer to travel time)
          5. Shortest travel time (final tie-breaker)
    """
    avg_for_sort = round(summary.average_risk, 1) if summary.average_risk is not None else 999.0
    return (
        1 if summary.no_travel_miles > 0 else 0,
        round(summary.no_travel_miles, 1),
        round(summary.severe_miles, 1),
        round(summary.high_miles, 1),
        1 if summary.has_missing_weather else 0,
        round(summary.unknown_miles, 1),
        avg_for_sort,
        round(summary.duration_seconds, 1),
    )


def _format_extra_duration(diff_seconds: float) -> str:
    total_min = round(diff_seconds / 60.0)
    if total_min <= 0:
        return "<1 min longer travel time"
    if total_min < 60:
        return f"+{total_min} min longer travel time"
    hours, mins = divmod(total_min, 60)
    return f"+{hours}h {mins:02d}m longer travel time"


def _derive_status_and_reason(
    route: EvaluatedRouteInput,
    rank: int,
    best_summary: RouteRiskSummary,
    all_unsafe: bool,
) -> tuple[bool, RecommendationStatus, str]:
    s = route.summary
    avg_disp = round(s.average_risk, 1) if s.average_risk is not None else None
    best_avg_disp = round(best_summary.average_risk, 1) if best_summary.average_risk is not None else None
    avg_str = f"{avg_disp:.1f}" if avg_disp is not None else "N/A"
    best_avg_str = f"{best_avg_disp:.1f}" if best_avg_disp is not None else "N/A"

    # Safety rules:
    # - Routes with No Travel conditions are NEVER recommended as safe.
    # - Routes with Unknown weather are NEVER marked safely recommended.
    if s.no_travel_miles > 0:
        status: RecommendationStatus = "DELAY_OR_AVOID"
        is_recommended = False
    elif s.has_missing_weather:
        status = "INCOMPLETE_DATA"
        is_recommended = False
    elif rank == 1:
        is_recommended = True
        status = (
            "CAUTION"
            if (s.severe_miles > 0 or s.high_miles > 0 or (s.average_risk is not None and s.average_risk >= 35.0))
            else "RECOMMENDED"
        )
    else:
        is_recommended = False
        has_elevated = (
            s.severe_miles > 0
            or s.high_miles > 0
            or (s.average_risk is not None and s.average_risk >= 35.0)
        )
        status = "CAUTION" if has_elevated else "ALTERNATIVE"

    if rank == 1:
        if all_unsafe or s.no_travel_miles > 0:
            reason = (
                f"Unsafe (No Travel: {s.no_travel_miles:.1f} mi, Severe: {s.severe_miles:.1f} mi) — "
                f"ranked #1 by least hazard exposure, but NOT safe for dispatch."
            )
        elif s.has_missing_weather:
            reason = (
                f"Lowest observed risk (#1) but has {s.unknown_miles:.1f} mi Unknown weather "
                f"(avg known risk {avg_str}/100) — cannot confirm safe travel."
            )
        elif s.severe_miles > 0 or s.high_miles > 0:
            reason = (
                f"Selected (#1): 0 No-Travel mi, fewest Severe ({s.severe_miles:.1f} mi) and "
                f"High-risk ({s.high_miles:.1f} mi) miles (avg risk {avg_str}/100)."
            )
        else:
            reason = (
                f"Recommended (#1): 0 Severe mi, 0 High mi, lowest average risk ({avg_str}/100)."
            )
    else:
        diffs: list[str] = []
        s_nt, b_nt = round(s.no_travel_miles, 1), round(best_summary.no_travel_miles, 1)
        s_sev, b_sev = round(s.severe_miles, 1), round(best_summary.severe_miles, 1)
        s_high, b_high = round(s.high_miles, 1), round(best_summary.high_miles, 1)
        s_unk, b_unk = round(s.unknown_miles, 1), round(best_summary.unknown_miles, 1)

        if s.no_travel_miles > 0 and best_summary.no_travel_miles == 0:
            diffs.append(f"excluded from safe recommendation ({s.no_travel_miles:.1f} No-Travel mi)")
        elif s_nt > b_nt:
            diffs.append(f"+{s_nt - b_nt:.1f} No-Travel mi")

        if s_sev > b_sev:
            diffs.append(f"+{s_sev - b_sev:.1f} Severe mi")
        if s_high > b_high:
            diffs.append(f"+{s_high - b_high:.1f} High-risk mi")
        if s.has_missing_weather and not best_summary.has_missing_weather:
            if s_unk > b_unk:
                diffs.append(f"+{s_unk - b_unk:.1f} Unknown-weather mi")
            else:
                diffs.append("incomplete weather coverage")
        elif s_unk > b_unk:
            diffs.append(f"+{s_unk - b_unk:.1f} Unknown-weather mi")

        if not diffs and avg_disp is not None and best_avg_disp is not None and avg_disp > best_avg_disp:
            diff_avg = round(avg_disp - best_avg_disp, 1)
            diffs.append(f"+{diff_avg:.1f} higher avg risk ({avg_str} vs {best_avg_str}/100)")

        if diffs:
            reason = f"Ranked #{rank}: " + ", ".join(diffs) + " vs Route #1."
        else:
            diff_sec = round(s.duration_seconds, 1) - round(best_summary.duration_seconds, 1)
            if diff_sec > 0:
                reason = f"Ranked #{rank}: {_format_extra_duration(diff_sec)} vs Route #1."
            else:
                reason = f"Ranked #{rank}: Tied on safety and travel time vs Route #1."

    return is_recommended, status, reason


def rank_routes(evaluated_routes: list[EvaluatedRouteInput]) -> RankingResult:
    if not evaluated_routes:
        return RankingResult(
            routes=[],
            no_safe_route_available=True,
            overall_recommendation="No routes available for evaluation.",
        )

    sorted_routes = sorted(
        evaluated_routes,
        key=lambda r: route_priority_sort_key(r.summary),
    )
    all_unsafe = all(r.summary.no_travel_miles > 0 for r in sorted_routes)
    best_summary = sorted_routes[0].summary
    ranked: list[RankedRoute] = []

    for idx, route in enumerate(sorted_routes, start=1):
        is_rec, status, reason = _derive_status_and_reason(
            route, idx, best_summary, all_unsafe
        )
        ranked.append(
            RankedRoute(
                route_id=route.route_id,
                name=route.name,
                rank=idx,
                is_recommended=is_rec,
                recommendation_status=status,
                recommendation_reason=reason,
                load_category=route.load_category,
                summary=route.summary,
                notices=route.notices,
                segments=route.segments,
                checkpoints=route.checkpoints,
                eta_method=route.eta_method,
            )
        )

    top = ranked[0]
    if all_unsafe:
        overall_msg = (
            "NO SAFE ROUTE AVAILABLE: All route alternatives contain No Travel conditions. "
            "Delay departure using the 0-48h forecast slider or suspend dispatch."
        )
    elif top.summary.has_missing_weather:
        overall_msg = (
            f"Incomplete Weather Coverage on {top.name}: {top.summary.unknown_miles:.1f} mi have Unknown "
            "weather data and cannot be verified as safe."
        )
    else:
        overall_msg = f"Recommended Route: {top.name} — {top.recommendation_reason}"

    return RankingResult(
        routes=ranked,
        no_safe_route_available=all_unsafe,
        overall_recommendation=overall_msg,
    )


def evaluate_routes_at_departure(
    raw_routes: list[RawRouteData],
    weather_by_coord: dict[tuple[float, float], HourlyWeatherSeries],
    departure_utc: datetime,
    checkpoint_interval_miles: int,
    truck_load_weight_lbs: float,
) -> RankingResult:
    """Generate checkpoints/ETAs, match cached hourly weather, score risk, and rank."""
    load_category = classify_load_weight(truck_load_weight_lbs)
    evaluated: list[EvaluatedRouteInput] = []

    for raw in raw_routes[:3]:
        checkpoints, segments_geo = generate_checkpoints_and_segments(
            polyline_points=raw.polyline_points,
            total_length_meters=raw.total_length_meters,
            total_duration_seconds=raw.total_duration_seconds,
            departure_utc=departure_utc,
            interval_miles=checkpoint_interval_miles,
            section_spans=raw.section_spans,
        )
        eta_method = checkpoints[0].eta_method if checkpoints else "uniform_duration_interpolation"
        weathers = [
            match_weather_for_eta(
                weather_by_coord.get(coord_cache_key(cp.lat, cp.lng)),
                cp.eta_utc,
            )
            for cp in checkpoints
        ]
        scored_cps, scored_segs, summary = evaluate_route_risk(
            checkpoints=checkpoints,
            weathers=weathers,
            segments_geo=segments_geo,
            total_duration_seconds=raw.total_duration_seconds,
            truck_load_weight_lbs=truck_load_weight_lbs,
        )
        evaluated.append(
            EvaluatedRouteInput(
                route_id=raw.route_id,
                name=raw.name,
                load_category=load_category,
                summary=summary,
                notices=raw.notices,
                segments=scored_segs,
                checkpoints=scored_cps,
                eta_method=eta_method,
            )
        )

    return rank_routes(evaluated)


def _worst_summary_level(summary: RouteRiskSummary) -> RiskLevel:
    if summary.no_travel_miles > 0:
        return "NO_TRAVEL"
    if summary.severe_miles > 0:
        return "SEVERE"
    if summary.unknown_miles > 0 and summary.high_miles == 0:
        return "UNKNOWN"
    if summary.high_miles > 0:
        return "HIGH"
    if summary.moderate_miles > 0:
        return "MODERATE"
    if summary.has_missing_weather:
        return "UNKNOWN"
    return "LOW"


def compute_advice_from_timeline(
    timeline: list[TimelineSlot],
    current_offset_hours: int,
) -> DepartureAdvice:
    """Derive departure recommendation advice for a chosen offset from precomputed 0-48h slots."""
    if not timeline:
        return DepartureAdvice(
            current_offset_hours=current_offset_hours,
            recommended_offset_hours=None,
            recommended_departure_utc=None,
            message="No departure window comparison available.",
        )

    current_slot = next((s for s in timeline if s.offset_hours == current_offset_hours), None)
    best_slot: Optional[TimelineSlot] = None
    best_sort_key: Optional[tuple[int, float, float, float, int, float, float, float]] = None

    for slot in timeline:
        slot_avg = slot.best_average_risk if slot.best_average_risk is not None else 999.0
        key = (
            1 if slot.best_no_travel_miles > 0 else 0,
            round(slot.best_no_travel_miles, 2),
            round(slot.best_severe_miles, 2),
            round(slot.best_high_miles, 2),
            1 if slot.best_unknown_miles > 0 else 0,
            round(slot.best_unknown_miles, 2),
            round(slot_avg, 2),
            0.0,
        )
        if best_sort_key is None or key < best_sort_key:
            best_sort_key = key
            best_slot = slot

    if current_slot is None or best_slot is None:
        return DepartureAdvice(
            current_offset_hours=current_offset_hours,
            recommended_offset_hours=None,
            recommended_departure_utc=None,
            message="No departure window comparison available.",
        )

    cur_no_travel = current_slot.best_no_travel_miles
    cur_sev = current_slot.best_severe_miles
    cur_high = current_slot.best_high_miles
    cur_avg = current_slot.best_average_risk if current_slot.best_average_risk is not None else 999.0
    best_avg = best_slot.best_average_risk if best_slot.best_average_risk is not None else 999.0

    improves_safety = (
        best_slot.best_no_travel_miles < cur_no_travel
        or best_slot.best_severe_miles < cur_sev
        or (best_slot.best_severe_miles == cur_sev and best_slot.best_high_miles < cur_high)
        or (cur_avg - best_avg) >= 5.0
    )

    if improves_safety and best_slot.offset_hours != current_offset_hours:
        msg = (
            f"Safer departure window at +{best_slot.offset_hours}h "
            f"({best_slot.departure_utc.strftime('%b %d %H:%M UTC')}): "
            f"{best_slot.best_route_name} drops to {best_slot.best_no_travel_miles:.1f} No-Travel mi, "
            f"{best_slot.best_severe_miles:.1f} Severe mi"
            + (f", avg risk {best_slot.best_average_risk:.1f}/100." if best_slot.best_average_risk is not None else ".")
        )
        return DepartureAdvice(
            current_offset_hours=current_offset_hours,
            recommended_offset_hours=best_slot.offset_hours,
            recommended_departure_utc=best_slot.departure_utc,
            message=msg,
        )

    return DepartureAdvice(
        current_offset_hours=current_offset_hours,
        recommended_offset_hours=current_offset_hours,
        recommended_departure_utc=current_slot.departure_utc,
        message=(
            f"Current departure (+{current_offset_hours}h) is optimal or tied for safest "
            f"within the 0-48h window."
        ),
    )


def build_timeline_and_advice(
    raw_routes: list[RawRouteData],
    weather_by_coord: dict[tuple[float, float], HourlyWeatherSeries],
    base_departure_utc: datetime,
    current_offset_hours: int,
    checkpoint_interval_miles: int,
    truck_load_weight_lbs: float,
) -> tuple[list[TimelineSlot], DepartureAdvice]:
    """Evaluate hours 0..48 to power the 0-48h forecast slider and departure advice."""
    timeline: list[TimelineSlot] = []

    for offset in range(0, 49):
        dep = base_departure_utc + timedelta(hours=offset)
        ranking_res = evaluate_routes_at_departure(
            raw_routes=raw_routes,
            weather_by_coord=weather_by_coord,
            departure_utc=dep,
            checkpoint_interval_miles=checkpoint_interval_miles,
            truck_load_weight_lbs=truck_load_weight_lbs,
        )
        top = ranking_res.routes[0]
        s = top.summary
        slot = TimelineSlot(
            offset_hours=offset,
            departure_utc=dep,
            best_route_id=top.route_id,
            best_route_name=top.name,
            best_risk_level=_worst_summary_level(s),
            best_no_travel_miles=s.no_travel_miles,
            best_severe_miles=s.severe_miles,
            best_high_miles=s.high_miles,
            best_unknown_miles=s.unknown_miles,
            best_average_risk=s.average_risk,
            no_safe_route_available=ranking_res.no_safe_route_available,
        )
        timeline.append(slot)

    return timeline, compute_advice_from_timeline(timeline, current_offset_hours)
