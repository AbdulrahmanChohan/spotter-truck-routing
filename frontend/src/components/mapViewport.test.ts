import { describe, expect, it } from 'vitest'

import type { AnalyzeRoutesResponse, RouteAnalysis } from '../types/routing'
import {
  type ViewportTrackerState,
  decideViewportAction,
  extractValidatedRouteCoords,
  isValidLatLng,
} from './mapViewport'

function makeRoute(routeId: string, coords: [number, number][]): RouteAnalysis {
  return {
    route_id: routeId,
    name: routeId,
    rank: 1,
    is_recommended: true,
    recommendation_status: 'RECOMMENDED',
    recommendation_reason: 'Test',
    load_category: 'MEDIUM',
    eta_method: 'uniform_duration_interpolation',
    summary: {
      total_miles: 100,
      duration_seconds: 3600,
      checkpoint_count: 2,
      low_miles: 100,
      moderate_miles: 0,
      high_miles: 0,
      severe_miles: 0,
      no_travel_miles: 0,
      unknown_miles: 0,
      average_risk: 5,
      max_risk_score: 5,
      max_checkpoint_risk: 'LOW',
      has_missing_weather: false,
    },
    notices: [],
    segments: [
      {
        index: 0,
        start_mile: 0,
        end_mile: 100,
        length_miles: 100,
        risk_level: 'LOW',
        overall_score: 5,
        coordinates: coords,
      },
    ],
    checkpoints: [],
  }
}

function makeAnalysis(analysisId: string, offsetHours: number, routes: RouteAnalysis[]): AnalyzeRoutesResponse {
  return {
    analysis_id: analysisId,
    mode: 'demo',
    is_demo: true,
    data_source: 'demo_simulation:test',
    demo_disclaimer: null,
    provider_info: {
      provider_id: 'demo',
      display_name: 'Demo',
      supports_truck_profile: false,
      supports_weight_limits: false,
    },
    origin: { query: 'A', label: 'A', lat: 41.88, lng: -87.63 },
    destination: { query: 'B', label: 'B', lat: 39.74, lng: -104.99 },
    base_departure_utc: '2026-12-16T12:00:00+00:00',
    effective_departure_utc: '2026-12-16T12:00:00+00:00',
    forecast_offset_hours: offsetHours,
    forecast_range_utc: { start: null, end: null },
    checkpoint_interval_miles: 50,
    truck_load_weight_lbs: 36000,
    load_category: 'MEDIUM',
    routes_count: routes.length,
    no_safe_route_available: false,
    overall_recommendation: 'Test',
    routes,
    departure_advice: {
      current_offset_hours: offsetHours,
      recommended_offset_hours: 0,
      recommended_departure_utc: null,
      message: 'Ok',
    },
    timeline_0_48h: [],
  }
}

describe('mapViewport helpers', () => {
  it('validates coordinate ranges and filters invalid/swapped tuples', () => {
    expect(isValidLatLng([41.88, -87.63])).toBe(true)
    expect(isValidLatLng([Number.NaN, -87.63])).toBe(false)
    expect(isValidLatLng([-105.0, 39.74])).toBe(false) // Swapped [lng, lat] violates lat -90..90
    expect(isValidLatLng([41.88, 190.0])).toBe(false)
    expect(isValidLatLng([41.88])).toBe(false)

    const cleaned = extractValidatedRouteCoords([
      makeRoute('r1', [
        [41.88, -87.63],
        [Number.NaN, -90.0],
        [-105.0, 40.0],
        [39.74, -104.99],
      ]),
    ])
    expect(cleaned).toEqual([
      [41.88, -87.63],
      [39.74, -104.99],
    ])
  })

  it('fits once on new calculation, ignores slider updates, honors Reset View, and resets empty map', () => {
    const initial: ViewportTrackerState = { fitKey: null, resetNonce: 0, hadAnalysis: false }
    const analysis0 = makeAnalysis('id-1', 0, [
      makeRoute('r1', [
        [41.88, -87.63],
        [39.74, -104.99],
      ]),
    ])

    // Empty initial state -> noop
    const emptyRes = decideViewportAction(initial, null, 0)
    expect(emptyRes.action.type).toBe('noop')

    // First calculation -> fit-routes
    const firstCalc = decideViewportAction(emptyRes.nextState, analysis0, 0)
    expect(firstCalc.action.type).toBe('fit-routes')

    // Slider +16h/+48h with same analysis_id -> noop (preserves zoom/pan)
    const analysis16 = makeAnalysis('id-1', 16, analysis0.routes)
    const sliderRes = decideViewportAction(firstCalc.nextState, analysis16, 0)
    expect(sliderRes.action.type).toBe('noop')

    // Explicit Reset View click -> deterministic fit-routes
    const resetClick = decideViewportAction(sliderRes.nextState, analysis16, 1)
    expect(resetClick.action.type).toBe('fit-routes')

    // Clearing results -> reset-default back to US overview
    const cleared = decideViewportAction(resetClick.nextState, null, 1)
    expect(cleared.action.type).toBe('reset-default')

    // Invalid/single coordinate analysis -> noop (preserve current valid viewport)
    const badAnalysis = makeAnalysis('id-bad', 0, [
      makeRoute('r-bad', [[Number.NaN, -87.63]]),
    ])
    const badRes = decideViewportAction(cleared.nextState, badAnalysis, 1)
    expect(badRes.action.type).toBe('noop')
  })
})
