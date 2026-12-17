from datetime import datetime, timedelta
import math
from typing import Iterable, Optional

import flexpolyline

from .models_types import CheckpointNode, RouteSegmentGeo

EARTH_RADIUS_MILES = 3958.7613
METERS_PER_MILE = 1609.344
VALID_CHECKPOINT_INTERVALS = (10, 25, 50)


def haversine_miles(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Calculate great-circle distance in miles between two WGS84 coordinates."""
    if lat1 == lat2 and lng1 == lng2:
        return 0.0

    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)

    sin_half_phi = math.sin(d_phi / 2.0)
    sin_half_lambda = math.sin(d_lambda / 2.0)

    a = (
        sin_half_phi * sin_half_phi
        + math.cos(phi1) * math.cos(phi2) * sin_half_lambda * sin_half_lambda
    )
    a = max(0.0, min(1.0, a))
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return EARTH_RADIUS_MILES * c


def decode_here_polyline(encoded: str) -> list[tuple[float, float]]:
    """Decode a HERE Flexible Polyline string into (lat, lng) tuples."""
    if not encoded:
        raise ValueError("Encoded polyline cannot be empty.")
    decoded = flexpolyline.decode(encoded)
    return [(float(pt[0]), float(pt[1])) for pt in decoded]


def _dedupe_consecutive(points: Iterable[tuple[float, float]]) -> list[tuple[float, float]]:
    result: list[tuple[float, float]] = []
    for lat, lng in points:
        if not result or (
            abs(result[-1][0] - lat) > 1e-7 or abs(result[-1][1] - lng) > 1e-7
        ):
            result.append((lat, lng))
    return result


def _interpolate_point(
    p1: tuple[float, float],
    p2: tuple[float, float],
    fraction: float,
) -> tuple[float, float]:
    clamped = max(0.0, min(1.0, fraction))
    lat = p1[0] + (p2[0] - p1[0]) * clamped
    lng = p1[1] + (p2[1] - p1[1]) * clamped
    return (round(lat, 6), round(lng, 6))


def _point_at_distance(
    points: list[tuple[float, float]],
    cum_distances: list[float],
    target_mile: float,
) -> tuple[float, float]:
    if target_mile <= cum_distances[0]:
        return points[0]
    if target_mile >= cum_distances[-1]:
        return points[-1]

    for idx in range(len(points) - 1):
        d0 = cum_distances[idx]
        d1 = cum_distances[idx + 1]
        if d0 <= target_mile <= d1:
            span = d1 - d0
            if span <= 1e-9:
                return points[idx]
            fraction = (target_mile - d0) / span
            return _interpolate_point(points[idx], points[idx + 1], fraction)
    return points[-1]


def _compute_elapsed_seconds(
    mile: float,
    total_miles: float,
    total_duration_seconds: float,
    section_spans: Optional[list[tuple[float, float]]],
) -> tuple[float, str]:
    """
    Estimate elapsed travel time at a given cumulative milepost.
    Uses piecewise provider section durations when multiple section spans exist;
    otherwise falls back to documented uniform-speed interpolation over total duration.
    """
    if total_miles <= 0 or total_duration_seconds <= 0:
        return (0.0, "uniform_duration_interpolation")

    valid_spans = [
        (float(length_m), float(dur_s))
        for length_m, dur_s in (section_spans or [])
        if length_m > 0 and dur_s >= 0
    ]
    if len(valid_spans) >= 2:
        span_total_m = sum(length_m for length_m, _ in valid_spans)
        if span_total_m > 0:
            mile_scale = total_miles / (span_total_m / METERS_PER_MILE)
            cum_mi = 0.0
            cum_sec = 0.0
            for length_m, dur_s in valid_spans:
                seg_mi = (length_m / METERS_PER_MILE) * mile_scale
                next_mi = cum_mi + seg_mi
                if mile <= next_mi + 1e-6:
                    frac = max(0.0, min(1.0, (mile - cum_mi) / seg_mi)) if seg_mi > 0 else 0.0
                    return (cum_sec + frac * dur_s, "provider_section_durations")
                cum_mi = next_mi
                cum_sec += dur_s
            return (cum_sec, "provider_section_durations")

    fraction = max(0.0, min(1.0, mile / total_miles))
    return (fraction * total_duration_seconds, "uniform_duration_interpolation")


def generate_checkpoints_and_segments(
    polyline_points: list[tuple[float, float]],
    total_length_meters: float,
    total_duration_seconds: float,
    departure_utc: datetime,
    interval_miles: int,
    section_spans: Optional[list[tuple[float, float]]] = None,
) -> tuple[list[CheckpointNode], list[RouteSegmentGeo]]:
    """
    Sample route polyline at 10, 25, or 50 mile checkpoints and build contiguous
    route segments between consecutive checkpoints (including partial final segment).
    """
    if interval_miles not in VALID_CHECKPOINT_INTERVALS:
        raise ValueError(
            f"checkpoint_interval_miles must be one of {VALID_CHECKPOINT_INTERVALS}, got {interval_miles}."
        )
    cleaned_points = _dedupe_consecutive(polyline_points)
    if len(cleaned_points) < 2:
        raise ValueError("Route polyline must contain at least 2 distinct points.")
    if total_length_meters <= 0:
        raise ValueError("total_length_meters must be positive.")

    raw_cum: list[float] = [0.0]
    for i in range(len(cleaned_points) - 1):
        seg_mi = haversine_miles(
            cleaned_points[i][0],
            cleaned_points[i][1],
            cleaned_points[i + 1][0],
            cleaned_points[i + 1][1],
        )
        raw_cum.append(raw_cum[-1] + seg_mi)

    raw_total = raw_cum[-1]
    total_miles = total_length_meters / METERS_PER_MILE
    scale = (total_miles / raw_total) if raw_total > 0 else 1.0
    cum_miles = [d * scale for d in raw_cum]

    milestones: list[float] = [0.0]
    current = float(interval_miles)
    while current < total_miles - 0.5:
        milestones.append(current)
        current += float(interval_miles)
    milestones.append(total_miles)

    checkpoints: list[CheckpointNode] = []
    for idx, mile in enumerate(milestones):
        lat, lng = _point_at_distance(cleaned_points, cum_miles, mile)
        elapsed, eta_method = _compute_elapsed_seconds(
            mile=mile,
            total_miles=total_miles,
            total_duration_seconds=total_duration_seconds,
            section_spans=section_spans,
        )
        eta_utc = departure_utc + timedelta(seconds=elapsed)
        checkpoints.append(
            CheckpointNode(
                index=idx,
                lat=round(lat, 6),
                lng=round(lng, 6),
                distance_miles=round(mile, 2),
                elapsed_seconds=round(elapsed, 1),
                eta_utc=eta_utc,
                eta_method=eta_method,
            )
        )

    segments: list[RouteSegmentGeo] = []
    for idx in range(len(checkpoints) - 1):
        start_cp = checkpoints[idx]
        end_cp = checkpoints[idx + 1]
        start_m = milestones[idx]
        end_m = milestones[idx + 1]

        intermediate = [
            (round(cleaned_points[p_idx][0], 6), round(cleaned_points[p_idx][1], 6))
            for p_idx, d_m in enumerate(cum_miles)
            if start_m < d_m < end_m
        ]
        seg_coords = _dedupe_consecutive(
            [(start_cp.lat, start_cp.lng), *intermediate, (end_cp.lat, end_cp.lng)]
        )
        length_mi = round(max(0.0, end_cp.distance_miles - start_cp.distance_miles), 2)
        segments.append(
            RouteSegmentGeo(
                index=idx,
                start_mile=start_cp.distance_miles,
                end_mile=end_cp.distance_miles,
                length_miles=length_mi,
                coordinates=seg_coords,
            )
        )

    return checkpoints, segments
