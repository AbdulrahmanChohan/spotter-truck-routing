import { RISK_VISUALS, formatLocalTimestamp, formatUtcTimestamp } from '../services/riskTheme'
import type { RouteAnalysis } from '../types/routing'

interface CheckpointTableProps {
  route: RouteAnalysis | null
}

export function CheckpointTable({ route }: CheckpointTableProps) {
  if (!route) return null

  return (
    <section
      aria-label="Selected route checkpoints breakdown"
      className="min-w-0 w-full overflow-hidden rounded-lg border border-slate-200 bg-white shadow-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-4 py-2.5">
        <h2 className="text-sm font-semibold text-slate-900">
          Checkpoints — {route.name} ({route.checkpoints.length} checkpoints)
        </h2>
        <div className="flex items-center gap-3 text-xs text-slate-500">
          <span>
            ETA method: <span className="font-medium text-slate-700">{route.eta_method}</span>
          </span>
        </div>
      </div>

      <div className="max-h-80 overflow-x-auto overflow-y-auto">
        <table className="w-full table-auto divide-y divide-slate-200 text-left text-xs">
          <thead className="sticky top-0 z-20 bg-slate-50 text-[11px] font-semibold uppercase text-slate-600">
            <tr>
              <th className="sticky left-0 z-30 bg-slate-50 px-2 py-2">Mile</th>
              <th className="px-2 py-2">ETA</th>
              <th className="px-2 py-2">Weather</th>
              <th className="px-2 py-2">Wind</th>
              <th className="px-2 py-2">Rain / Snow</th>
              <th className="px-2 py-2">Risk</th>
              <th className="px-2 py-2">Applied Rules &amp; Overrides</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 bg-white">
            {route.checkpoints.map((cp) => {
              const token = RISK_VISUALS[cp.risk.risk_level]
              return (
                <tr key={cp.index} className="group align-top hover:bg-slate-50">
                  <td className="sticky left-0 z-10 whitespace-nowrap bg-white px-2 py-2 font-mono font-medium text-slate-900 group-hover:bg-slate-50">
                    {cp.distance_miles.toFixed(1)} mi
                  </td>
                  <td className="whitespace-nowrap px-2 py-2 text-slate-700">
                    <div>{formatLocalTimestamp(cp.eta_utc)}</div>
                    <div className="text-[10px] text-slate-400">
                      {formatUtcTimestamp(cp.eta_utc)}
                    </div>
                  </td>
                  <td className="whitespace-normal px-2 py-2 text-slate-700">
                    {cp.weather.status === 'AVAILABLE' ? (
                      <div className="flex flex-wrap items-center gap-1">
                        <span>
                          {cp.weather.weather_summary} ({cp.weather.temperature_c ?? '—'}°C)
                        </span>
                        {cp.weather.is_interpolated && (
                          <span className="rounded bg-amber-100 px-1 py-0.5 text-[10px] font-medium text-amber-800">
                            Interp
                          </span>
                        )}
                      </div>
                    ) : (
                      <span className="font-medium text-slate-500">Unavailable</span>
                    )}
                  </td>
                  <td className="whitespace-nowrap px-2 py-2 text-slate-700 tabular-nums">
                    {cp.weather.status === 'AVAILABLE'
                      ? `${cp.weather.wind_speed_mph} mph`
                      : '—'}
                  </td>
                  <td className="whitespace-nowrap px-2 py-2 text-[11px] text-slate-700 tabular-nums">
                    {cp.weather.status === 'AVAILABLE' ? (
                      <>
                        <div>{cp.weather.rain_in_hr ?? 0} in/h rain</div>
                        <div className="text-slate-500">
                          {cp.weather.snow_in_hr ?? 0} in/h snow
                        </div>
                      </>
                    ) : (
                      '—'
                    )}
                  </td>
                  <td className="whitespace-nowrap px-2 py-2">
                    <span
                      className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[11px] font-semibold ${token.badgeClass}`}
                    >
                      {token.shortLabel}
                      {cp.risk.overall_score !== null
                        ? ` (${cp.risk.overall_score.toFixed(0)})`
                        : ''}
                    </span>
                  </td>
                  <td className="whitespace-normal break-words px-2 py-2 text-[11px] leading-snug text-slate-600">
                    {cp.risk.applied_rules.join(' ')}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </section>
  )
}
