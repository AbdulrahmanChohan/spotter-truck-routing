import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import type { TimelineSlot } from '../types/routing'
import { ForecastSlider } from './ForecastSlider'

const timeline: TimelineSlot[] = Array.from({ length: 49 }, (_, idx) => ({
  offset_hours: idx,
  departure_utc: '2026-12-16T12:00:00+00:00',
  best_route_id: 'r1',
  best_route_name: 'Route 1',
  best_risk_level: idx < 12 ? 'SEVERE' : 'LOW',
  best_no_travel_miles: 0,
  best_severe_miles: idx < 12 ? 50 : 0,
  best_high_miles: 0,
  best_unknown_miles: 0,
  best_average_risk: idx < 12 ? 55 : 15,
  no_safe_route_available: false,
}))

describe('ForecastSlider', () => {
  it('renders 49 hourly risk bars, range control, and fires offset callbacks', () => {
    const onChange = vi.fn()
    render(
      <ForecastSlider
        offsetHours={0}
        effectiveDepartureUtc="2026-12-16T12:00:00+00:00"
        baseDepartureUtc="2026-12-16T12:00:00+00:00"
        forecastRangeUtc={{
          start: '2026-12-16T11:00:00+00:00',
          end: '2026-12-19T12:00:00+00:00',
        }}
        timeline={timeline}
        advice={{
          current_offset_hours: 0,
          recommended_offset_hours: 12,
          recommended_departure_utc: '2026-12-17T00:00:00+00:00',
          message: 'Safer departure window at +12h.',
        }}
        isUpdating={false}
        onChangeOffset={onChange}
      />
    )

    fireEvent.click(screen.getByRole('button', { name: /Select \+15 hours offset/i }))
    expect(onChange).toHaveBeenCalledWith(15)

    fireEvent.change(screen.getByLabelText(/Forecast departure offset hours/i), {
      target: { value: '24' },
    })
    expect(onChange).toHaveBeenCalledWith(24)
  })
})
