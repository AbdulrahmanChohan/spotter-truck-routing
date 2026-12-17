import { describe, expect, it } from 'vitest'

import {
  RISK_VISUALS,
  describeLoadOverrideRule,
  formatDuration,
  loadWeightBadgeLabel,
} from './riskTheme'

describe('riskTheme helpers', () => {
  it('describes exact Section 7 load-weight override boundaries', () => {
    expect(loadWeightBadgeLabel(30000)).toBe('STANDARD (<=30k lb)')
    expect(loadWeightBadgeLabel(30001)).toBe('ELEVATED (>30k lb)')
    expect(loadWeightBadgeLabel(40001)).toBe('HEAVY (>40k lb)')
    expect(describeLoadOverrideRule(35000)).toContain('45-54 mph')
    expect(describeLoadOverrideRule(45000)).toContain('35-44 mph')
  })

  it('formats durations cleanly in hours and minutes', () => {
    expect(formatDuration(2700)).toBe('45m')
    expect(formatDuration(54600)).toBe('15h 10m')
  })

  it('defines distinct visual tokens for every risk tier including UNKNOWN', () => {
    expect(RISK_VISUALS.NO_TRAVEL.dashArray).toBeDefined()
    expect(RISK_VISUALS.UNKNOWN.dashArray).toBeDefined()
    expect(RISK_VISUALS.LOW.strokeColor).not.toBe(RISK_VISUALS.UNKNOWN.strokeColor)
  })
})
