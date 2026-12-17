import { AlertOctagon, CheckCircle2, Info, ShieldAlert } from 'lucide-react'

import {
  RECOMMENDATION_BADGES,
  RISK_VISUALS,
  ROUTE_ALTERNATIVE_COLORS,
  formatDuration,
} from '../services/riskTheme'
import type { RouteAnalysis } from '../types/routing'

interface RouteCardListProps {
  routes: RouteAnalysis[]
  selectedRouteId: string | null
  onSelectRoute: (routeId: string) => void
}

export function RouteCardList({
  routes,
  selectedRouteId,
  onSelectRoute,
}: RouteCardListProps) {
  if (routes.length === 0) {
    return null
  }

  return (
    <section aria-label="Ranked truck route alternatives" className="space-y-3">
      <div className="flex items-center justify-between px-0.5">
        <h2 className="text-sm font-semibold text-slate-900">
          Route Alternatives ({routes.length})
        </h2>
        <span className="text-[11px] text-slate-500">
          Severe → High → Avg Risk → Time
        </span>
      </div>

      <div className="space-y-2.5">
        {routes.map((route, idx) => {
          const isSelected = route.route_id === selectedRouteId
          const recBadge = RECOMMENDATION_BADGES[route.recommendation_status]
          const s = route.summary
          const total = Math.max(s.total_miles, 0.01)
          const routeColor = ROUTE_ALTERNATIVE_COLORS[idx % ROUTE_ALTERNATIVE_COLORS.length]

          const barSegments: Array<{ key: keyof typeof RISK_VISUALS; miles: number }> = [
            { key: 'LOW', miles: s.low_miles },
            { key: 'MODERATE', miles: s.moderate_miles },
            { key: 'HIGH', miles: s.high_miles },
            { key: 'SEVERE', miles: s.severe_miles },
            { key: 'NO_TRAVEL', miles: s.no_travel_miles },
            { key: 'UNKNOWN', miles: s.unknown_miles },
          ]

          return (
            <button
              key={route.route_id}
              type="button"
              onClick={() => onSelectRoute(route.route_id)}
              aria-pressed={isSelected}
              className={`w-full rounded-lg border p-3.5 text-left transition ${
                isSelected
                  ? 'border-slate-900 bg-white ring-2 ring-slate-900/15 shadow-sm'
                  : 'border-slate-200 bg-white hover:border-slate-300 hover:bg-slate-50/70'
              }`}
            >
              {/* Header */}
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-start gap-2">
                  <span
                    className={`inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs font-bold ${
                      route.is_recommended
                        ? 'bg-emerald-700 text-white'
                        : route.rank === 1
                          ? 'bg-slate-900 text-white'
                          : 'bg-slate-200 text-slate-800'
                    }`}
                  >
                    #{route.rank}
                  </span>
                  <div>
                    <div className="flex items-center gap-1.5">
                      <span
                        className="inline-block h-2.5 w-2.5 shrink-0 rounded-full"
                        style={{ backgroundColor: routeColor }}
                        aria-hidden="true"
                      />
                      <h3 className="text-sm font-semibold leading-tight text-slate-900">
                        {route.name}
                      </h3>
                    </div>
                    <div className="mt-1 flex flex-wrap items-center gap-1.5 text-xs text-slate-600">
                      <span className="rounded bg-slate-100 px-1.5 py-0.5 font-medium text-slate-700">
                        {s.total_miles.toFixed(1)} mi
                      </span>
                      <span className="rounded bg-slate-100 px-1.5 py-0.5 font-medium text-slate-700">
                        {formatDuration(s.duration_seconds)}
                      </span>
                      <span className="rounded bg-slate-100 px-1.5 py-0.5 font-medium text-slate-700">
                        {s.checkpoint_count} checkpoints
                      </span>
                    </div>
                  </div>
                </div>

                <span
                  className={`inline-flex shrink-0 items-center gap-1 rounded border px-2 py-0.5 text-[11px] font-semibold ${recBadge.badgeClass}`}
                >
                  {(route.recommendation_status === 'RECOMMENDED' ||
                    route.recommendation_status === 'ALTERNATIVE') && (
                    <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
                  )}
                  {route.recommendation_status === 'DELAY_OR_AVOID' && (
                    <AlertOctagon className="h-3 w-3" aria-hidden="true" />
                  )}
                  {route.recommendation_status === 'CAUTION' && (
                    <ShieldAlert className="h-3 w-3" aria-hidden="true" />
                  )}
                  {route.recommendation_status === 'INCOMPLETE_DATA' && (
                    <Info className="h-3 w-3" aria-hidden="true" />
                  )}
                  {recBadge.label}
                </span>
              </div>

              {/* Metrics Grid */}
              <div className="mt-3 grid grid-cols-4 gap-1.5 rounded-md bg-slate-50 p-2 text-center">
                <div>
                  <div className="text-[10px] font-medium uppercase text-slate-500">
                    Severe
                  </div>
                  <div
                    className={`text-xs font-bold ${
                      s.severe_miles > 0 ? 'text-red-700' : 'text-slate-900'
                    }`}
                  >
                    {s.severe_miles.toFixed(1)} mi
                  </div>
                </div>
                <div>
                  <div className="text-[10px] font-medium uppercase text-slate-500">High</div>
                  <div
                    className={`text-xs font-bold ${
                      s.high_miles > 0 ? 'text-orange-700' : 'text-slate-900'
                    }`}
                  >
                    {s.high_miles.toFixed(1)} mi
                  </div>
                </div>
                <div>
                  <div className="text-[10px] font-medium uppercase text-slate-500">
                    No-Travel
                  </div>
                  <div
                    className={`text-xs font-bold ${
                      s.no_travel_miles > 0 ? 'text-rose-900' : 'text-slate-900'
                    }`}
                  >
                    {s.no_travel_miles.toFixed(1)} mi
                  </div>
                </div>
                <div>
                  <div className="text-[10px] font-medium uppercase text-slate-500">Avg Risk</div>
                  <div className="text-xs font-bold text-slate-900">
                    {s.average_risk !== null ? `${s.average_risk.toFixed(1)}` : 'N/A'}
                  </div>
                </div>
              </div>

              {/* Mileage Breakdown Bar */}
              <div
                className="mt-2.5 flex h-2 w-full overflow-hidden rounded-full bg-slate-100"
                aria-label="Route mileage risk distribution"
              >
                {barSegments.map(({ key, miles }) => {
                  if (miles <= 0) return null
                  const pct = (miles / total) * 100
                  return (
                    <div
                      key={key}
                      style={{ width: `${pct}%` }}
                      title={`${RISK_VISUALS[key].label}: ${miles.toFixed(1)} mi`}
                      className={RISK_VISUALS[key].barClass}
                    />
                  )
                })}
              </div>

              {s.has_missing_weather && (
                <div className="mt-2 rounded border border-slate-300 bg-slate-100 px-2 py-1 text-[11px] font-medium text-slate-700">
                  Unknown weather on {s.unknown_miles.toFixed(1)} mi (never treated as safe/Low).
                </div>
              )}

              <p className="mt-2 text-xs leading-snug text-slate-600">
                {route.recommendation_reason}
              </p>

              {route.notices.length > 0 && (
                <p className="mt-1 text-[11px] text-slate-500">
                  {route.notices[0]}
                </p>
              )}
            </button>
          )
        })}
      </div>
    </section>
  )
}
