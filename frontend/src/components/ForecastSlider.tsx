import { ChevronLeft, ChevronRight, Clock, Sparkles } from 'lucide-react'

import { RISK_VISUALS, formatLocalTimestamp, formatUtcTimestamp } from '../services/riskTheme'
import type { DepartureAdvice, ForecastRangeUtc, TimelineSlot } from '../types/routing'

interface ForecastSliderProps {
  offsetHours: number
  effectiveDepartureUtc: string
  baseDepartureUtc: string
  forecastRangeUtc: ForecastRangeUtc
  timeline: TimelineSlot[]
  advice: DepartureAdvice
  isUpdating: boolean
  onChangeOffset: (offsetHours: number) => void
}

export function ForecastSlider({
  offsetHours,
  effectiveDepartureUtc,
  baseDepartureUtc,
  forecastRangeUtc,
  timeline,
  advice,
  isUpdating,
  onChangeOffset,
}: ForecastSliderProps) {
  const showJumpButton =
    advice.recommended_offset_hours !== null &&
    advice.recommended_offset_hours !== offsetHours

  const activeSlot = timeline.find((s) => s.offset_hours === offsetHours)

  return (
    <section
      aria-label="0 to 48 hour forecast departure slider"
      className="min-w-0 w-full overflow-hidden rounded-lg border border-slate-200 bg-white p-3.5 shadow-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Clock className="h-4 w-4 text-slate-700" aria-hidden="true" />
          <h2 className="text-sm font-semibold text-slate-900">
            0–48h Forecast &amp; Departure Slider
          </h2>
          <span
            data-testid="forecast-offset-badge"
            className="rounded bg-slate-900 px-2 py-0.5 text-xs font-bold text-white"
          >
            +{offsetHours}h
          </span>
          {isUpdating && (
            <span className="text-xs text-slate-500" aria-live="polite">
              Re-scoring...
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs text-slate-600">
          <span>
            Selected Departure:{' '}
            <strong className="text-slate-900">{formatLocalTimestamp(effectiveDepartureUtc)}</strong>{' '}
            <span className="text-slate-400">({formatUtcTimestamp(effectiveDepartureUtc)})</span>
          </span>
          {showJumpButton && advice.recommended_offset_hours !== null && (
            <button
              type="button"
              onClick={() => onChangeOffset(advice.recommended_offset_hours!)}
              className="inline-flex items-center gap-1 rounded border border-emerald-300 bg-emerald-50 px-2 py-1 text-xs font-semibold text-emerald-900 transition hover:bg-emerald-100"
            >
              <Sparkles className="h-3 w-3" aria-hidden="true" />
              <span>Jump to +{advice.recommended_offset_hours}h Window</span>
            </button>
          )}
        </div>
      </div>

      {/* 49-hour interactive color bar */}
      <div className="mt-3">
        <div
          className="grid grid-cols-[repeat(49,minmax(0,1fr))] gap-px overflow-hidden rounded border border-slate-200 bg-slate-200"
          role="group"
          aria-label="Hourly risk overview from +0h to +48h"
        >
          {timeline.map((slot) => {
            const token = RISK_VISUALS[slot.best_risk_level]
            const isSelected = slot.offset_hours === offsetHours
            return (
              <button
                key={slot.offset_hours}
                type="button"
                onClick={() => onChangeOffset(slot.offset_hours)}
                title={`+${slot.offset_hours}h: ${token.shortLabel} (${slot.best_no_travel_miles} no-travel mi, ${slot.best_severe_miles} severe mi)`}
                aria-label={`Select +${slot.offset_hours} hours offset, ${token.label}`}
                className={`h-4 w-full transition ${token.barClass} ${
                  isSelected ? 'ring-2 ring-slate-950 ring-offset-1 z-10' : 'opacity-80 hover:opacity-100'
                }`}
              />
            )
          })}
        </div>

        <div className="mt-2 flex items-center gap-2">
          <button
            type="button"
            onClick={() => onChangeOffset(offsetHours - 1)}
            disabled={offsetHours <= 0}
            aria-label="Decrease departure offset by 1 hour"
            className="rounded border border-slate-200 p-1 text-slate-700 hover:bg-slate-100 disabled:opacity-40"
          >
            <ChevronLeft className="h-4 w-4" />
          </button>

          <input
            id="forecast-offset-slider"
            type="range"
            min={0}
            max={48}
            step={1}
            value={offsetHours}
            aria-label="Forecast departure offset hours"
            onChange={(e) => onChangeOffset(Number(e.target.value))}
            className="h-2 w-full cursor-pointer accent-slate-900"
          />

          <button
            type="button"
            onClick={() => onChangeOffset(offsetHours + 1)}
            disabled={offsetHours >= 48}
            aria-label="Increase departure offset by 1 hour"
            className="rounded border border-slate-200 p-1 text-slate-700 hover:bg-slate-100 disabled:opacity-40"
          >
            <ChevronRight className="h-4 w-4" />
          </button>
        </div>

        <div className="mt-1 flex items-center justify-between text-[11px] text-slate-500">
          <span>+0h ({formatLocalTimestamp(baseDepartureUtc)})</span>
          <span>+12h</span>
          <span>+24h</span>
          <span>+36h</span>
          <span>+48h</span>
        </div>
      </div>

      <div className="mt-2 flex flex-wrap items-center justify-between gap-2 rounded bg-slate-50 px-2.5 py-1.5 text-xs text-slate-700">
        <span>{advice.message}</span>
        {forecastRangeUtc.end && (
          <span className="text-[11px] text-slate-500">
            Provider forecast range through {formatUtcTimestamp(forecastRangeUtc.end)}
            {activeSlot && activeSlot.best_unknown_miles > 0
              ? ' (ETAs past range marked Unknown)'
              : ''}
          </span>
        )}
      </div>
    </section>
  )
}
