import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import type { RouteAnalysis } from '../types/routing'
import { RouteCardList } from './RouteCardList'

const mockRoutes: RouteAnalysis[] = [
  {
    route_id: 'r1',
    name: 'Route 1 (I-70 W)',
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
      low_miles: 943,
      moderate_miles: 100,
      high_miles: 25,
      severe_miles: 0,
      no_travel_miles: 0,
      unknown_miles: 0,
      average_risk: 18.4,
      max_risk_score: 52.0,
      max_checkpoint_risk: 'HIGH',
      has_missing_weather: false,
    },
    notices: [],
    segments: [],
    checkpoints: [],
  },
  {
    route_id: 'r2',
    name: 'Route 2 (I-80 W)',
    rank: 2,
    is_recommended: false,
    recommendation_status: 'DELAY_OR_AVOID',
    recommendation_reason: 'Ranked #2: excluded from safe recommendation (150.0 No-Travel mi).',
    load_category: 'MEDIUM',
    eta_method: 'uniform_duration_interpolation',
    summary: {
      total_miles: 1004,
      duration_seconds: 54600,
      checkpoint_count: 41,
      low_miles: 479,
      moderate_miles: 200,
      high_miles: 100,
      severe_miles: 75,
      no_travel_miles: 150,
      unknown_miles: 0,
      average_risk: 44.2,
      max_risk_score: 96.0,
      max_checkpoint_risk: 'NO_TRAVEL',
      has_missing_weather: false,
    },
    notices: [],
    segments: [],
    checkpoints: [],
  },
]

describe('RouteCardList', () => {
  it('renders ranked route metrics and notifies selection changes', () => {
    const onSelect = vi.fn()
    render(
      <RouteCardList
        routes={mockRoutes}
        selectedRouteId="r1"
        onSelectRoute={onSelect}
      />
    )

    expect(screen.getByText('Route 1 (I-70 W)')).toBeInTheDocument()
    expect(screen.getByText('Route 2 (I-80 W)')).toBeInTheDocument()
    expect(screen.getByText('150.0 mi')).toBeInTheDocument()
    expect(screen.getByText('18.4')).toBeInTheDocument()
    expect(screen.getByText('44 checkpoints')).toBeInTheDocument()

    fireEvent.click(screen.getByText('Route 2 (I-80 W)'))
    expect(onSelect).toHaveBeenCalledWith('r2')
  })
})
