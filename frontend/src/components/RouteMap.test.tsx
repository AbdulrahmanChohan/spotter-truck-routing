import { fireEvent, render, screen } from '@testing-library/react'
import type { ReactNode } from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { AnalyzeRoutesResponse, RouteAnalysis } from '../types/routing'
import { DEFAULT_MAP_CENTER, DEFAULT_MAP_ZOOM } from './mapViewport'
import { RouteMap } from './RouteMap'

const mapSpies = {
  fitBounds: vi.fn(),
  setView: vi.fn(),
  invalidateSize: vi.fn(),
  zoomIn: vi.fn(),
  zoomOut: vi.fn(),
  getContainer: vi.fn(() => document.createElement('div')),
  on: vi.fn(),
  off: vi.fn(),
  getPanes: vi.fn(() => ({ overlayPane: document.createElement('div') })),
  getSize: vi.fn(() => ({ x: 800, y: 500 })),
  containerPointToLayerPoint: vi.fn(() => ({ x: 0, y: 0 })),
  getZoom: vi.fn(() => 6),
  latLngToContainerPoint: vi.fn(() => ({ x: 100, y: 100 })),
  removeLayer: vi.fn(),
}

vi.mock('react-leaflet', () => ({
  MapContainer: ({
    children,
    scrollWheelZoom,
  }: {
    children: ReactNode
    scrollWheelZoom?: boolean
  }) => (
    <div data-testid="leaflet-map" data-scroll-wheel-zoom={String(scrollWheelZoom)}>
      {children}
    </div>
  ),
  TileLayer: () => null,
  useMap: () => mapSpies,
  Tooltip: ({ children }: { children: ReactNode }) => <div>{children}</div>,
  Popup: ({
    children,
    autoPan,
  }: {
    children: ReactNode
    autoPan?: boolean
  }) => (
    <div data-testid="cp-popup" data-auto-pan={String(autoPan)}>
      {children}
    </div>
  ),
  Polyline: ({
    eventHandlers,
    pathOptions,
    children,
  }: {
    eventHandlers?: { click?: (e: { originalEvent: Event }) => void }
    pathOptions?: { weight?: number; opacity?: number }
    children?: ReactNode
  }) => (
    <button
      type="button"
      data-testid={`polyline-w${pathOptions?.weight ?? 4}`}
      onClick={() => eventHandlers?.click?.({ originalEvent: new MouseEvent('click') })}
    >
      {children}
    </button>
  ),
  CircleMarker: ({ children }: { children: ReactNode }) => (
    <div data-testid="checkpoint-marker">{children}</div>
  ),
}))

vi.mock('./WeatherHeatmapLayer', () => ({
  WeatherHeatmapLayer: () => null,
}))

function buildRoute(routeId: string, name: string, isRecommended: boolean): RouteAnalysis {
  return {
    route_id: routeId,
    name,
    rank: isRecommended ? 1 : 2,
    is_recommended: isRecommended,
    recommendation_status: isRecommended ? 'RECOMMENDED' : 'ALTERNATIVE',
    recommendation_reason: 'Reason',
    load_category: 'MEDIUM',
    eta_method: 'uniform_duration_interpolation',
    summary: {
      total_miles: 120,
      duration_seconds: 7200,
      checkpoint_count: 2,
      low_miles: 120,
      moderate_miles: 0,
      high_miles: 0,
      severe_miles: 0,
      no_travel_miles: 0,
      unknown_miles: 0,
      average_risk: 8,
      max_risk_score: 10,
      max_checkpoint_risk: 'LOW',
      has_missing_weather: false,
    },
    notices: [],
    segments: [
      {
        index: 0,
        start_mile: 0,
        end_mile: 120,
        length_miles: 120,
        risk_level: 'LOW',
        overall_score: 8,
        coordinates: [
          [47.6, -122.3],
          [45.5, -118.0],
        ],
      },
    ],
    checkpoints: [
      {
        index: 0,
        lat: 47.6,
        lng: -122.3,
        distance_miles: 0,
        elapsed_seconds: 0,
        eta_utc: '2026-12-16T12:00:00+00:00',
        eta_method: 'uniform_duration_interpolation',
        weather: {
          status: 'AVAILABLE',
          forecast_time_utc: '2026-12-16T12:00:00+00:00',
          wind_speed_mph: 10,
          wind_gusts_mph: 14,
          rain_in_hr: 0,
          snow_in_hr: 0,
          precipitation_in_hr: 0,
          temperature_c: 4,
          weather_code: 0,
          weather_summary: 'Clear sky',
          is_interpolated: false,
          interpolation_note: null,
          reason: null,
        },
        risk: {
          wind_risk: 'LOW',
          rain_risk: 'LOW',
          snow_risk: 'LOW',
          wind_score: 10,
          rain_score: 0,
          snow_score: 0,
          overall_score: 10,
          risk_level: 'LOW',
          applied_rules: ['All weather hazards within Low thresholds.'],
        },
      },
    ],
  }
}

const sampleAnalysis: AnalyzeRoutesResponse = {
  analysis_id: 'map-test-id',
  mode: 'demo',
  is_demo: true,
  data_source: 'demo_simulation:seattle_salt_lake',
  demo_disclaimer: null,
  provider_info: {
    provider_id: 'demo',
    display_name: 'Demo',
    supports_truck_profile: false,
    supports_weight_limits: false,
  },
  origin: { query: 'Seattle', label: 'Seattle, WA', lat: 47.6, lng: -122.3 },
  destination: { query: 'SLC', label: 'Salt Lake City, UT', lat: 40.76, lng: -111.89 },
  base_departure_utc: '2026-12-16T12:00:00+00:00',
  effective_departure_utc: '2026-12-16T12:00:00+00:00',
  forecast_offset_hours: 0,
  forecast_range_utc: { start: null, end: null },
  checkpoint_interval_miles: 50,
  truck_load_weight_lbs: 36000,
  load_category: 'MEDIUM',
  routes_count: 2,
  no_safe_route_available: false,
  overall_recommendation: 'Recommended',
  routes: [
    buildRoute('route-1', 'Route 1 (I-90 E)', true),
    buildRoute('route-2', 'Route 2 (Northern Alt)', false),
  ],
  departure_advice: {
    current_offset_hours: 0,
    recommended_offset_hours: 0,
    recommended_departure_utc: null,
    message: 'Ok',
  },
  timeline_0_48h: [],
}

describe('RouteMap interaction and viewport stability', () => {
  beforeEach(() => {
    mapSpies.fitBounds.mockClear()
    mapSpies.setView.mockClear()
    mapSpies.invalidateSize.mockClear()
  })

  it('does not re-fit viewport on route selection or slider changes, disables unintended wheel/popup panning, selects alternative polylines, and resets empty map', () => {
    const onSelect = vi.fn()
    const { rerender } = render(
      <RouteMap
        analysis={sampleAnalysis}
        selectedRoute={sampleAnalysis.routes[0]}
        onSelectRoute={onSelect}
      />
    )

    expect(screen.getByTestId('leaflet-map')).toHaveAttribute('data-scroll-wheel-zoom', 'false')
    expect(screen.getByTestId('cp-popup')).toHaveAttribute('data-auto-pan', 'false')
    expect(mapSpies.invalidateSize).toHaveBeenCalledTimes(1)
    expect(mapSpies.fitBounds).toHaveBeenCalledTimes(1)

    // Clicking tight 10px hit-target polyline selects the inactive alternative route
    const hitLines = screen.getAllByTestId('polyline-w10')
    expect(hitLines.length).toBeGreaterThan(0)
    fireEvent.click(hitLines[0])
    expect(onSelect).toHaveBeenCalledWith('route-2')

    // Re-rendering with selectedRoute = route-2 and updated +16h slider must NOT call fitBounds
    rerender(
      <RouteMap
        analysis={{ ...sampleAnalysis, forecast_offset_hours: 16 }}
        selectedRoute={sampleAnalysis.routes[1]}
        onSelectRoute={onSelect}
      />
    )
    expect(mapSpies.fitBounds).toHaveBeenCalledTimes(1)

    // Clicking Reset View repeatedly triggers fitBounds deterministically
    fireEvent.click(screen.getByRole('button', { name: /Reset View/i }))
    expect(mapSpies.fitBounds).toHaveBeenCalledTimes(2)
    fireEvent.click(screen.getByRole('button', { name: /Reset View/i }))
    expect(mapSpies.fitBounds).toHaveBeenCalledTimes(3)

    // Clearing analysis resets empty map view back to DEFAULT_MAP_CENTER & DEFAULT_MAP_ZOOM
    rerender(<RouteMap analysis={null} selectedRoute={null} onSelectRoute={onSelect} />)
    expect(mapSpies.setView).toHaveBeenCalledWith(DEFAULT_MAP_CENTER, DEFAULT_MAP_ZOOM, {
      animate: false,
    })
  })
})
