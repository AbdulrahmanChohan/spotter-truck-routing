import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import * as api from '../services/api'
import type { AnalyzeRoutesResponse } from '../types/routing'
import { DashboardPage } from './DashboardPage'

vi.mock('../components/RouteMap', () => ({
  RouteMap: ({
    selectedRoute,
    analysis,
  }: {
    selectedRoute: { name: string } | null
    analysis: AnalyzeRoutesResponse | null
  }) => (
    <div data-testid="mock-route-map">
      {analysis && selectedRoute
        ? `Map showing ${selectedRoute.name} (offset +${analysis.forecast_offset_hours}h)`
        : 'Map empty'}
    </div>
  ),
}))

const sampleResponse0h: AnalyzeRoutesResponse = {
  analysis_id: '11111111-1111-1111-1111-111111111111',
  mode: 'demo',
  is_demo: true,
  data_source: 'demo_simulation:chicago_denver',
  demo_disclaimer: 'DEMO MODE: Simulated scenario.',
  provider_info: {
    provider_id: 'demo',
    display_name: 'Simulated Demo Corridors',
    supports_truck_profile: false,
    supports_weight_limits: false,
  },
  origin: { query: 'Chicago, IL', label: 'Chicago, IL, USA', lat: 41.88, lng: -87.63 },
  destination: { query: 'Denver, CO', label: 'Denver, CO, USA', lat: 39.74, lng: -104.99 },
  base_departure_utc: '2026-12-16T12:00:00+00:00',
  effective_departure_utc: '2026-12-16T12:00:00+00:00',
  forecast_offset_hours: 0,
  forecast_range_utc: {
    start: '2026-12-16T11:00:00+00:00',
    end: '2026-12-19T12:00:00+00:00',
  },
  checkpoint_interval_miles: 25,
  truck_load_weight_lbs: 36000,
  load_category: 'MEDIUM',
  routes_count: 2,
  no_safe_route_available: false,
  overall_recommendation: 'Recommended Route: Route 2 (I-70 W)',
  routes: [
    {
      route_id: 'r-i70',
      name: 'Route 2 (I-70 W)',
      rank: 1,
      is_recommended: true,
      recommendation_status: 'RECOMMENDED',
      recommendation_reason: 'Recommended (#1): 0 Severe mi, 0 High mi.',
      load_category: 'MEDIUM',
      eta_method: 'uniform_duration_interpolation',
      summary: {
        total_miles: 1068,
        duration_seconds: 58500,
        checkpoint_count: 44,
        low_miles: 968,
        moderate_miles: 100,
        high_miles: 0,
        severe_miles: 0,
        no_travel_miles: 0,
        unknown_miles: 0,
        average_risk: 15.2,
        max_risk_score: 30.0,
        max_checkpoint_risk: 'MODERATE',
        has_missing_weather: false,
      },
      notices: [],
      segments: [],
      checkpoints: [
        {
          index: 0,
          lat: 41.88,
          lng: -87.63,
          distance_miles: 0,
          elapsed_seconds: 0,
          eta_utc: '2026-12-16T12:00:00+00:00',
          eta_method: 'uniform_duration_interpolation',
          weather: {
            status: 'AVAILABLE',
            forecast_time_utc: '2026-12-16T12:00:00+00:00',
            wind_speed_mph: 10,
            wind_gusts_mph: 15,
            rain_in_hr: 0.02,
            snow_in_hr: 0,
            precipitation_in_hr: 0.02,
            temperature_c: 4,
            weather_code: 2,
            weather_summary: 'Partly cloudy',
            is_interpolated: false,
          },
          risk: {
            wind_risk: 'LOW',
            rain_risk: 'LOW',
            snow_risk: 'LOW',
            wind_score: 10,
            rain_score: 4,
            snow_score: 0,
            overall_score: 10,
            risk_level: 'LOW',
            applied_rules: ['All weather hazards within Low thresholds.'],
          },
        },
      ],
    },
    {
      route_id: 'r-i80',
      name: 'Route 1 (I-80 W)',
      rank: 2,
      is_recommended: false,
      recommendation_status: 'DELAY_OR_AVOID',
      recommendation_reason: 'Ranked #2: excluded from safe recommendation (125.0 No-Travel mi).',
      load_category: 'MEDIUM',
      eta_method: 'uniform_duration_interpolation',
      summary: {
        total_miles: 1004,
        duration_seconds: 54600,
        checkpoint_count: 41,
        low_miles: 679,
        moderate_miles: 100,
        high_miles: 50,
        severe_miles: 50,
        no_travel_miles: 125,
        unknown_miles: 0,
        average_risk: 48.0,
        max_risk_score: 96.0,
        max_checkpoint_risk: 'NO_TRAVEL',
        has_missing_weather: false,
      },
      notices: [],
      segments: [],
      checkpoints: [],
    },
  ],
  departure_advice: {
    current_offset_hours: 0,
    recommended_offset_hours: 24,
    recommended_departure_utc: '2026-12-17T12:00:00+00:00',
    message: 'Safer departure window at +24h: Route 1 (I-80 W) drops to 0.0 No-Travel mi.',
  },
  timeline_0_48h: Array.from({ length: 49 }, (_, idx) => ({
    offset_hours: idx,
    departure_utc: '2026-12-16T12:00:00+00:00',
    best_route_id: 'r-i70',
    best_route_name: 'Route 2 (I-70 W)',
    best_risk_level: idx < 18 ? 'MODERATE' : 'LOW',
    best_no_travel_miles: 0,
    best_severe_miles: 0,
    best_high_miles: 0,
    best_unknown_miles: 0,
    best_average_risk: 15.2,
    no_safe_route_available: false,
  })),
}

describe('DashboardPage integration', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    vi.spyOn(api, 'fetchHealth').mockResolvedValue({
      status: 'ok',
      here_api_configured: false,
      ors_api_configured: false,
      active_live_provider: null,
      open_meteo_url: 'https://api.open-meteo.com/v1/forecast',
    })
    vi.spyOn(api, 'fetchDemoScenarios').mockResolvedValue([
      {
        id: 'chicago_denver',
        name: 'Chicago, IL -> Denver, CO',
        origin: 'Chicago, IL, USA',
        destination: 'Denver, CO, USA',
        description: 'Demo plains wind scenario',
        recommended_load_weight_lbs: 36000,
        routes_count: 3,
      },
    ])
  })

  it('submits demo analysis, displays route cards & checkpoint table, and shifts forecast offset', async () => {
    const analyzeSpy = vi
      .spyOn(api, 'analyzeRoutes')
      .mockResolvedValue(sampleResponse0h)
    const offsetSpy = vi
      .spyOn(api, 'fetchAnalysisAtOffset')
      .mockResolvedValue({
        ...sampleResponse0h,
        forecast_offset_hours: 24,
        effective_departure_utc: '2026-12-17T12:00:00+00:00',
      })

    render(<DashboardPage />)

    await waitFor(() => {
      expect(screen.getByText(/Routing API Keys Not Configured/i)).toBeInTheDocument()
      expect(screen.getByTestId('mock-route-map')).toHaveTextContent('Map empty')
    })

    fireEvent.click(screen.getByRole('button', { name: /Calculate Routes/i }))

    await waitFor(() => {
      expect(analyzeSpy).toHaveBeenCalledTimes(1)
      expect(screen.getByText('Route 2 (I-70 W)')).toBeInTheDocument()
      expect(screen.getByText('Route 1 (I-80 W)')).toBeInTheDocument()
      expect(screen.getByTestId('mock-route-map')).toHaveTextContent(
        'Map showing Route 2 (I-70 W) (offset +0h)'
      )
      expect(screen.getByText(/0.02 in\/h/i)).toBeInTheDocument()
    })

    fireEvent.click(screen.getByRole('button', { name: /Jump to \+24h Window/i }))

    await waitFor(() => {
      expect(offsetSpy).toHaveBeenCalledWith(
        '11111111-1111-1111-1111-111111111111',
        24,
        expect.any(AbortSignal)
      )
      expect(screen.getByTestId('mock-route-map')).toHaveTextContent('offset +24h')
    })
  })

  it('displays explicit error banner when API request fails and renders unsafe warning when all routes fail safety', async () => {
    vi.spyOn(api, 'analyzeRoutes')
      .mockRejectedValueOnce(new Error('No live routing API key configured'))
      .mockResolvedValueOnce({
        ...sampleResponse0h,
        no_safe_route_available: true,
        overall_recommendation: 'NO SAFE ROUTE AVAILABLE: All routes unsafe.',
      })

    render(<DashboardPage />)

    fireEvent.click(screen.getByRole('button', { name: /Calculate Routes/i }))

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('No live routing API key configured')
    })

    fireEvent.click(screen.getByRole('button', { name: /Calculate Routes/i }))

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('NO SAFE ROUTE AVAILABLE')
    })
  })

  it('clears stale analysis when switching modes or when a subsequent request fails', async () => {
    vi.spyOn(api, 'analyzeRoutes')
      .mockResolvedValueOnce(sampleResponse0h)
      .mockResolvedValueOnce(sampleResponse0h)
      .mockRejectedValueOnce(new Error('Upstream routing failed'))

    render(<DashboardPage />)

    // 1. Run initial Demo analysis
    fireEvent.click(screen.getByRole('button', { name: /Calculate Routes/i }))
    await waitFor(() => {
      expect(screen.getByTestId('mock-route-map')).toHaveTextContent(
        'Map showing Route 2 (I-70 W)'
      )
    })

    // 2. Switching Demo -> Live clears stale results immediately
    fireEvent.click(screen.getByRole('button', { name: /Live API/i }))
    expect(screen.getByTestId('mock-route-map')).toHaveTextContent('Map empty')
    expect(screen.queryByText('Route 2 (I-70 W)')).not.toBeInTheDocument()

    // 3. Re-populate results, then trigger a failed request -> stale analysis must clear
    fireEvent.click(screen.getByRole('button', { name: /Calculate Routes/i }))
    await waitFor(() => {
      expect(screen.getByTestId('mock-route-map')).toHaveTextContent(
        'Map showing Route 2 (I-70 W)'
      )
    })

    fireEvent.click(screen.getByRole('button', { name: /Calculate Routes/i }))
    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('Upstream routing failed')
      expect(screen.getByTestId('mock-route-map')).toHaveTextContent('Map empty')
      expect(screen.queryByText('Route 2 (I-70 W)')).not.toBeInTheDocument()
    })

    // 4. Switching back to Demo Mode clears the previous error banner
    fireEvent.click(screen.getByRole('button', { name: /Demo Mode/i }))
    expect(screen.queryByText('Upstream routing failed')).not.toBeInTheDocument()
  })

  it('reverts slider badge atomically to the last valid offset if +48h fails', async () => {
    vi.spyOn(api, 'analyzeRoutes').mockResolvedValueOnce(sampleResponse0h)
    vi.spyOn(api, 'fetchAnalysisAtOffset').mockRejectedValueOnce(
      new Error('Server error (HTTP 502).')
    )

    render(<DashboardPage />)

    fireEvent.click(screen.getByRole('button', { name: /Calculate Routes/i }))
    await waitFor(() => {
      expect(screen.getByText('+0h')).toBeInTheDocument()
    })

    // Slide to +48h -> backend fails -> error shows AND slider reverts back to +0h
    fireEvent.change(screen.getByLabelText(/Forecast departure offset hours/i), {
      target: { value: '48' },
    })

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('Server error (HTTP 502).')
      expect(screen.getByTestId('forecast-offset-badge')).toHaveTextContent('+0h')
      expect(
        (screen.getByLabelText(/Forecast departure offset hours/i) as HTMLInputElement).value
      ).toBe('0')
      expect(screen.getByTestId('mock-route-map')).toHaveTextContent('offset +0h')
    })
  })
})
