import { useEffect, useMemo, useRef, useState } from 'react'
import { CircleMarker, MapContainer, Polyline, Popup, TileLayer, Tooltip, useMap } from 'react-leaflet'
import L from 'leaflet'

import {
  RISK_VISUALS,
  ROUTE_ALTERNATIVE_COLORS,
  formatDuration,
  formatLocalTimestamp,
  formatUtcTimestamp,
} from '../services/riskTheme'
import type { AnalyzeRoutesResponse, RiskLevel, RouteAnalysis } from '../types/routing'
import { WeatherHeatmapLayer } from './WeatherHeatmapLayer'
import {
  DEFAULT_MAP_CENTER,
  DEFAULT_MAP_ZOOM,
  FIT_BOUNDS_MAX_ZOOM,
  FIT_BOUNDS_PADDING,
  type ViewportTrackerState,
  decideViewportAction,
  isValidLatLng,
} from './mapViewport'

interface RouteMapProps {
  analysis: AnalyzeRoutesResponse | null
  selectedRoute: RouteAnalysis | null
  onSelectRoute: (routeId: string) => void
}

function FitBoundsController({
  analysis,
  resetNonce,
}: {
  analysis: AnalyzeRoutesResponse | null
  resetNonce: number
}) {
  const map = useMap()
  const trackerRef = useRef<ViewportTrackerState>({
    fitKey: null,
    resetNonce: 0,
    hadAnalysis: false,
  })

  useEffect(() => {
    const { action, nextState } = decideViewportAction(trackerRef.current, analysis, resetNonce)
    trackerRef.current = nextState

    if (action.type === 'reset-default') {
      map.invalidateSize?.({ pan: false, animate: false })
      map.setView(DEFAULT_MAP_CENTER, DEFAULT_MAP_ZOOM, { animate: false })
      return
    }
    if (action.type === 'fit-routes') {
      const bounds = L.latLngBounds(action.coords)
      if (bounds.isValid()) {
        map.invalidateSize?.({ pan: false, animate: false })
        map.fitBounds(bounds, {
          padding: FIT_BOUNDS_PADDING,
          maxZoom: FIT_BOUNDS_MAX_ZOOM,
          animate: false,
        })
      }
    }
  }, [map, analysis, resetNonce])

  return null
}

function CtrlWheelZoomController() {
  const map = useMap()

  useEffect(() => {
    const container = map.getContainer?.()
    if (!container) return

    const handleWheel = (e: WheelEvent) => {
      if (!(e.ctrlKey || e.metaKey)) return
      e.preventDefault()
      e.stopPropagation()
      if (e.deltaY < 0) {
        map.zoomIn?.()
      } else if (e.deltaY > 0) {
        map.zoomOut?.()
      }
    }

    container.addEventListener('wheel', handleWheel, { passive: false })
    return () => {
      container.removeEventListener('wheel', handleWheel)
    }
  }, [map])

  return null
}

const LEGEND_ORDER: RiskLevel[] = [
  'LOW',
  'MODERATE',
  'HIGH',
  'SEVERE',
  'NO_TRAVEL',
  'UNKNOWN',
]

export function RouteMap({ analysis, selectedRoute, onSelectRoute }: RouteMapProps) {
  const [showHeatmap, setShowHeatmap] = useState<boolean>(true)
  const [showRiskSegments, setShowRiskSegments] = useState<boolean>(true)
  const [resetNonce, setResetNonce] = useState<number>(0)

  const inactiveRoutes = useMemo(
    () =>
      (analysis?.routes ?? []).filter(
        (r) => r.route_id !== selectedRoute?.route_id
      ),
    [analysis, selectedRoute]
  )

  const allCheckpoints = useMemo(
    () =>
      (analysis?.routes ?? []).flatMap((r) => r.checkpoints),
    [analysis]
  )

  return (
    <div className="relative h-[440px] w-full overflow-hidden rounded-lg border border-slate-200 bg-slate-100 shadow-xs lg:h-[520px]">
      <MapContainer
        center={DEFAULT_MAP_CENTER}
        zoom={DEFAULT_MAP_ZOOM}
        scrollWheelZoom={false}
        className="h-full w-full"
      >
        <TileLayer
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
          url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
        />

        <FitBoundsController analysis={analysis} resetNonce={resetNonce} />
        <CtrlWheelZoomController />

        {/* Weather-Risk Heatmap Overlay across evaluated checkpoints */}
        <WeatherHeatmapLayer checkpoints={allCheckpoints} visible={showHeatmap} />

        {/* Active / Recommended Route Highlight */}
        {selectedRoute?.segments.map((seg) => {
          const validPositions = seg.coordinates.filter(isValidLatLng)
          if (validPositions.length < 2) return null
          const token = RISK_VISUALS[seg.risk_level]
          const routeIdx =
            analysis?.routes.findIndex((r) => r.route_id === selectedRoute.route_id) ?? 0
          const corridorColor = ROUTE_ALTERNATIVE_COLORS[routeIdx % ROUTE_ALTERNATIVE_COLORS.length]

          return (
            <Polyline
              key={`${selectedRoute.route_id}-seg-${seg.index}`}
              positions={validPositions}
              pathOptions={{
                color: showRiskSegments ? token.strokeColor : corridorColor,
                weight: selectedRoute.is_recommended ? 6.5 : 6,
                opacity: 0.92,
                dashArray: showRiskSegments ? token.dashArray : undefined,
              }}
            >
              <Tooltip sticky>
                <div className="text-xs">
                  <strong>{selectedRoute.name}</strong>{' '}
                  {selectedRoute.is_recommended ? '(Recommended)' : ''}
                  <br />
                  {selectedRoute.summary.total_miles.toFixed(1)} mi ·{' '}
                  {formatDuration(selectedRoute.summary.duration_seconds)}
                  <br />
                  Segment {seg.start_mile.toFixed(1)}–{seg.end_mile.toFixed(1)} mi ({seg.length_miles.toFixed(1)} mi):{' '}
                  <strong>{token.label}</strong>
                  {seg.overall_score !== null ? ` (${seg.overall_score.toFixed(1)}/100)` : ''}
                </div>
              </Tooltip>
            </Polyline>
          )
        })}

        {/* Inactive alternative routes drawn above edge overlaps so branches remain clickable */}
        {inactiveRoutes.map((route) => {
          const routeIdx = analysis?.routes.findIndex((r) => r.route_id === route.route_id) ?? 1
          const altColor = ROUTE_ALTERNATIVE_COLORS[routeIdx % ROUTE_ALTERNATIVE_COLORS.length]
          return route.segments.map((seg) => {
            const validPositions = seg.coordinates.filter(isValidLatLng)
            if (validPositions.length < 2) return null
            const token = RISK_VISUALS[seg.risk_level]
            return (
              <Polyline
                key={`${route.route_id}-inactive-vis-${seg.index}`}
                positions={validPositions}
                pathOptions={{
                  color: showRiskSegments ? token.strokeColor : altColor,
                  weight: 4,
                  opacity: 0.72,
                  dashArray: token.dashArray ?? '6, 6',
                  className: 'cursor-pointer',
                }}
                eventHandlers={{
                  click: (e) => {
                    L.DomEvent.stopPropagation(e.originalEvent)
                    onSelectRoute(route.route_id)
                  },
                }}
              />
            )
          })
        })}

        {/* Tight hit-area click targets (10px prevents cross-corridor interception) */}
        {inactiveRoutes.map((route) => {
          return route.segments.map((seg) => {
            const validPositions = seg.coordinates.filter(isValidLatLng)
            if (validPositions.length < 2) return null
            const token = RISK_VISUALS[seg.risk_level]
            return (
              <Polyline
                key={`${route.route_id}-inactive-hit-${seg.index}`}
                positions={validPositions}
                pathOptions={{
                  color: '#000000',
                  weight: 10,
                  opacity: 0.01,
                  className: 'cursor-pointer',
                }}
                eventHandlers={{
                  click: (e) => {
                    L.DomEvent.stopPropagation(e.originalEvent)
                    onSelectRoute(route.route_id)
                  },
                }}
              >
                <Tooltip sticky>
                  <div className="text-xs">
                    <strong>{route.name}</strong> (Rank #{route.rank}) — Click to inspect
                    <br />
                    {route.summary.total_miles.toFixed(1)} mi ·{' '}
                    {formatDuration(route.summary.duration_seconds)}
                    <br />
                    Miles {seg.start_mile.toFixed(0)}–{seg.end_mile.toFixed(0)}: {token.label}
                  </div>
                </Tooltip>
              </Polyline>
            )
          })
        })}

        {/* Checkpoints along the active route */}
        {selectedRoute?.checkpoints
          .filter((cp) => isValidLatLng([cp.lat, cp.lng]))
          .map((cp) => {
          const token = RISK_VISUALS[cp.risk.risk_level]
          const isEndpoint =
            cp.index === 0 || cp.index === selectedRoute.checkpoints.length - 1

          return (
            <CircleMarker
              key={`${selectedRoute.route_id}-cp-${cp.index}`}
              center={[cp.lat, cp.lng]}
              radius={isEndpoint ? 7 : 5}
              pathOptions={{
                color: '#0f172a',
                weight: isEndpoint ? 2 : 1.5,
                fillColor: token.fillColor,
                fillOpacity: 0.95,
              }}
            >
              <Popup minWidth={260} autoPan={false}>
                <div className="space-y-1.5 text-xs text-slate-800">
                  <div className="flex items-center justify-between gap-2 border-b border-slate-200 pb-1">
                    <strong>
                      {cp.index === 0
                        ? 'Origin (Mile 0)'
                        : cp.index === selectedRoute.checkpoints.length - 1
                          ? `Destination (Mile ${cp.distance_miles.toFixed(1)})`
                          : `Checkpoint #${cp.index} (Mile ${cp.distance_miles.toFixed(1)})`}
                    </strong>
                    <span
                      className={`rounded border px-1.5 py-0.5 text-[10px] font-bold ${token.badgeClass}`}
                    >
                      {token.shortLabel}
                    </span>
                  </div>

                  <div>
                    <div>
                      <strong>ETA:</strong> {formatLocalTimestamp(cp.eta_utc)}
                    </div>
                    <div className="text-[11px] text-slate-500">
                      {formatUtcTimestamp(cp.eta_utc)}
                    </div>
                  </div>

                  {cp.weather.status === 'AVAILABLE' ? (
                    <>
                      <div className="rounded bg-slate-50 p-1.5">
                        <div>
                          <strong>Conditions:</strong> {cp.weather.weather_summary} (
                          {cp.weather.temperature_c ?? '—'}°C)
                        </div>
                        <div>
                          <strong>Wind:</strong> {cp.weather.wind_speed_mph} mph (
                          {cp.risk.wind_risk})
                        </div>
                        <div>
                          <strong>Rain / Snow:</strong> {cp.weather.rain_in_hr ?? 0} in/hr (
                          {cp.risk.rain_risk}) · {cp.weather.snow_in_hr ?? 0} in/hr (
                          {cp.risk.snow_risk})
                        </div>
                        {cp.weather.is_interpolated && cp.weather.interpolation_note && (
                          <div className="mt-1 text-[10px] text-amber-800">
                            {cp.weather.interpolation_note}
                          </div>
                        )}
                      </div>
                      <div className="grid grid-cols-4 gap-1 text-center text-[11px]">
                        <div className="rounded bg-slate-100 p-1">
                          <div className="text-slate-500">Wind</div>
                          <div className="font-semibold">{cp.risk.wind_score ?? '—'}</div>
                        </div>
                        <div className="rounded bg-slate-100 p-1">
                          <div className="text-slate-500">Rain</div>
                          <div className="font-semibold">{cp.risk.rain_score ?? '—'}</div>
                        </div>
                        <div className="rounded bg-slate-100 p-1">
                          <div className="text-slate-500">Snow</div>
                          <div className="font-semibold">{cp.risk.snow_score ?? '—'}</div>
                        </div>
                        <div className="rounded bg-slate-900 p-1 text-white">
                          <div className="text-slate-300">Total</div>
                          <div className="font-bold">{cp.risk.overall_score ?? '—'}</div>
                        </div>
                      </div>
                    </>
                  ) : (
                    <div className="rounded border border-slate-300 bg-slate-100 p-1.5 text-slate-700">
                      <strong>Weather Unavailable:</strong>{' '}
                      {cp.weather.reason ?? 'Missing forecast data — marked Unknown.'}
                    </div>
                  )}

                  {cp.risk.applied_rules.length > 0 && (
                    <ul className="list-disc space-y-0.5 pl-4 text-[11px] text-slate-600">
                      {cp.risk.applied_rules.map((rule, idx) => (
                        <li key={idx}>{rule}</li>
                      ))}
                    </ul>
                  )}
                </div>
              </Popup>
            </CircleMarker>
          )
        })}
      </MapContainer>

      {/* Map Layer Toggles & Viewport Control */}
      <div className="absolute right-3 top-3 z-[400] flex flex-col gap-1.5 rounded-md border border-slate-200 bg-white/95 p-2 text-xs shadow-sm">
        {analysis && (
          <>
            <label className="flex cursor-pointer items-center gap-1.5 font-medium text-slate-800">
              <input
                type="checkbox"
                checked={showHeatmap}
                onChange={(e) => setShowHeatmap(e.target.checked)}
                className="accent-slate-900"
              />
              <span>Weather Heatmap</span>
            </label>
            <label className="flex cursor-pointer items-center gap-1.5 font-medium text-slate-800">
              <input
                type="checkbox"
                checked={showRiskSegments}
                onChange={(e) => setShowRiskSegments(e.target.checked)}
                className="accent-slate-900"
              />
              <span>Risk Segments</span>
            </label>
          </>
        )}
        <button
          type="button"
          onClick={() => setResetNonce((n) => n + 1)}
          className="rounded border border-slate-200 bg-slate-50 px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-100"
        >
          Reset View
        </button>
      </div>

      {/* Empty Map Overlay */}
      {!analysis && (
        <div className="pointer-events-none absolute inset-0 z-[400] flex items-center justify-center bg-slate-900/10">
          <div className="rounded-lg border border-slate-200 bg-white/95 px-5 py-4 text-center shadow-md">
            <p className="text-sm font-semibold text-slate-900">
              Enter dispatch parameters or select a Demo Scenario
            </p>
            <p className="mt-1 text-xs text-slate-600">
              Up to 3 route alternatives, weather heatmap, colored risk segments, and checkpoints will display here.
            </p>
          </div>
        </div>
      )}

      {/* Legend & Zoom Hint */}
      <div className="absolute bottom-3 left-3 z-[400] rounded-md border border-slate-200 bg-white/95 px-3 py-2 shadow-sm">
        <div className="mb-1 flex items-center justify-between gap-3">
          <span className="text-[10px] font-bold uppercase tracking-wider text-slate-500">
            Weather Risk &amp; Heatmap Legend
          </span>
          <span className="text-[10px] text-slate-400">
            +/− or Ctrl+Scroll to zoom
          </span>
        </div>
        <div className="grid grid-cols-2 gap-x-3 gap-y-1 text-[11px] text-slate-700 sm:grid-cols-3">
          {LEGEND_ORDER.map((level) => {
            const token = RISK_VISUALS[level]
            return (
              <div key={level} className="flex items-center gap-1.5">
                <span
                  className="inline-block h-1.5 w-4 rounded-full"
                  style={{
                    backgroundColor: token.strokeColor,
                    borderBottom: token.dashArray ? '2px dashed #fff' : undefined,
                  }}
                />
                <span>{token.shortLabel}</span>
              </div>
            )
          })}
        </div>
      </div>
    </div>
  )
}
