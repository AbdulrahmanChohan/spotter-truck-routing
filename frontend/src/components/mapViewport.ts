import type { AnalyzeRoutesResponse, RouteAnalysis } from '../types/routing'

export const DEFAULT_MAP_CENTER: [number, number] = [40.5, -96.0]
export const DEFAULT_MAP_ZOOM = 4
export const FIT_BOUNDS_MAX_ZOOM = 10
export const FIT_BOUNDS_PADDING: [number, number] = [36, 36]

export interface ViewportTrackerState {
  fitKey: string | null
  resetNonce: number
  hadAnalysis: boolean
}

export type ViewportAction =
  | { type: 'fit-routes'; coords: [number, number][] }
  | { type: 'reset-default' }
  | { type: 'noop' }

/** Verify point is a finite WGS84 [lat, lng] pair suitable for Leaflet bounds. */
export function isValidLatLng(pt: unknown): pt is [number, number] {
  if (!Array.isArray(pt) || pt.length < 2) return false
  const lat = pt[0]
  const lng = pt[1]
  return (
    typeof lat === 'number' &&
    typeof lng === 'number' &&
    Number.isFinite(lat) &&
    Number.isFinite(lng) &&
    lat >= -90 &&
    lat <= 90 &&
    lng >= -180 &&
    lng <= 180
  )
}

/** Collect all valid [lat, lng] coordinates across all route geometries. */
export function extractValidatedRouteCoords(routes: RouteAnalysis[]): [number, number][] {
  const coords: [number, number][] = []
  for (const route of routes) {
    for (const seg of route.segments) {
      for (const pt of seg.coordinates) {
        if (isValidLatLng(pt)) {
          coords.push(pt)
        }
      }
    }
  }
  return coords
}

/**
 * Pure state machine deciding whether the map viewport should fit route bounds,
 * reset to the continental default view, or stay untouched.
 *
 * Guarantees:
 * - Route card selection or slider re-scoring (same analysis_id + resetNonce) returns 'noop'.
 * - Clearing results returns 'reset-default' so empty map does not retain stale zoom.
 * - Explicit Reset View increments resetNonce and deterministically refits all current routes
 *   (or resets default view if empty).
 * - Invalid/empty geometries return 'noop' so existing viewport is preserved.
 */
export function decideViewportAction(
  prev: ViewportTrackerState,
  analysis: AnalyzeRoutesResponse | null,
  resetNonce: number
): { action: ViewportAction; nextState: ViewportTrackerState } {
  const hasRoutes = Boolean(analysis && analysis.routes.length > 0)
  const resetRequested = resetNonce !== prev.resetNonce

  if (!hasRoutes || !analysis) {
    const shouldResetDefault = prev.hadAnalysis || resetRequested
    return {
      action: shouldResetDefault ? { type: 'reset-default' } : { type: 'noop' },
      nextState: {
        fitKey: null,
        resetNonce,
        hadAnalysis: false,
      },
    }
  }

  const nextFitKey = `${analysis.analysis_id}:${resetNonce}`
  if (prev.fitKey === nextFitKey) {
    return {
      action: { type: 'noop' },
      nextState: {
        fitKey: nextFitKey,
        resetNonce,
        hadAnalysis: true,
      },
    }
  }

  const coords = extractValidatedRouteCoords(analysis.routes)
  if (coords.length < 2) {
    return {
      action: { type: 'noop' },
      nextState: {
        fitKey: nextFitKey,
        resetNonce,
        hadAnalysis: true,
      },
    }
  }

  return {
    action: { type: 'fit-routes', coords },
    nextState: {
      fitKey: nextFitKey,
      resetNonce,
      hadAnalysis: true,
    },
  }
}
