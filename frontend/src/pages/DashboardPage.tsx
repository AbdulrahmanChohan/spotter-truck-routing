import { useState } from 'react'
import { AlertCircle, AlertOctagon, CheckCircle2, CloudLightning, X } from 'lucide-react'

import { CheckpointTable } from '../components/CheckpointTable'
import { DemoModeBanner } from '../components/DemoModeBanner'
import { ForecastSlider } from '../components/ForecastSlider'
import { RouteCardList } from '../components/RouteCardList'
import { RouteInputForm } from '../components/RouteInputForm'
import { RouteMap } from '../components/RouteMap'
import { useRouteAnalysis } from '../hooks/useRouteAnalysis'
import { loadWeightBadgeLabel } from '../services/riskTheme'
import type { AnalysisMode } from '../types/routing'

export function DashboardPage() {
  const {
    health,
    scenarios,
    analysis,
    selectedRoute,
    selectedRouteId,
    setSelectedRouteId,
    offsetHours,
    changeForecastOffset,
    submitAnalysis,
    resetAnalysis,
    isLoading,
    isUpdatingOffset,
    error,
    clearError,
  } = useRouteAnalysis()

  const [userModeOverride, setUserModeOverride] = useState<AnalysisMode | null>(null)
  const defaultMode: AnalysisMode =
    health && (health.here_api_configured || health.ors_api_configured) ? 'live' : 'demo'
  const mode: AnalysisMode = userModeOverride ?? defaultMode

  const handleModeChange = (nextMode: AnalysisMode) => {
    if (nextMode !== mode) {
      resetAnalysis()
    }
    setUserModeOverride(nextMode)
  }

  return (
    <div className="flex min-h-screen flex-col bg-slate-50">
      {/* Header */}
      <header className="border-b border-slate-200 bg-white px-4 py-3">
        <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-md bg-slate-900 text-white">
              <CloudLightning className="h-4 w-4" aria-hidden="true" />
            </div>
            <div>
              <h1 className="text-base font-bold tracking-tight text-slate-900">
                Spotter Weather-Aware Truck Routing
              </h1>
              <p className="text-xs text-slate-500">
                Commercial Freight Weather Risk Engine, Heatmap &amp; 48h Forecast Planner
              </p>
            </div>
          </div>

          {analysis && (
            <div className="text-right text-xs text-slate-600">
              <div className="font-medium text-slate-900">
                {analysis.origin.label} → {analysis.destination.label}
              </div>
              <div>
                Load: {analysis.truck_load_weight_lbs.toLocaleString()} lbs (
                {loadWeightBadgeLabel(analysis.truck_load_weight_lbs)}) ·{' '}
                {analysis.checkpoint_interval_miles}-mi checkpoints ·{' '}
                {analysis.provider_info.display_name}
              </div>
            </div>
          )}
        </div>
      </header>

      <DemoModeBanner health={health} analysis={analysis} activeMode={mode} />

      {/* Error Alert */}
      {error && (
        <div
          role="alert"
          className="mx-auto mt-3 flex w-full max-w-[1440px] items-start justify-between gap-3 px-4"
        >
          <div className="flex w-full items-start justify-between gap-3 rounded-lg border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-900">
            <div className="flex items-start gap-2">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-700" aria-hidden="true" />
              <span>{error}</span>
            </div>
            <button
              type="button"
              onClick={clearError}
              aria-label="Dismiss error"
              className="rounded p-0.5 text-red-700 hover:bg-red-100"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>
      )}

      {/* Overall Recommendation / No Safe Route Banner */}
      {analysis && (
        <div className="mx-auto mt-3 w-full max-w-[1440px] px-4">
          <div
            role={analysis.no_safe_route_available ? 'alert' : 'status'}
            className={`flex items-center gap-2.5 rounded-lg border px-4 py-2.5 text-sm font-medium ${
              analysis.no_safe_route_available
                ? 'border-rose-300 bg-rose-50 text-rose-950'
                : analysis.routes[0]?.is_recommended
                  ? 'border-emerald-200 bg-emerald-50 text-emerald-950'
                  : 'border-amber-300 bg-amber-50 text-amber-950'
            }`}
          >
            {analysis.no_safe_route_available ? (
              <AlertOctagon className="h-4 w-4 shrink-0 text-rose-700" aria-hidden="true" />
            ) : (
              <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-700" aria-hidden="true" />
            )}
            <span>{analysis.overall_recommendation}</span>
          </div>
        </div>
      )}

      {/* Main Content */}
      <main className="mx-auto grid w-full max-w-[1440px] flex-1 grid-cols-1 gap-4 p-4 lg:grid-cols-[400px_minmax(0,1fr)]">
        {/* Left Sidebar */}
        <aside className="min-w-0 space-y-4">
          <RouteInputForm
            health={health}
            scenarios={scenarios}
            mode={mode}
            onModeChange={handleModeChange}
            onScenarioChange={resetAnalysis}
            onSubmit={submitAnalysis}
            isLoading={isLoading}
          />

          {analysis && (
            <RouteCardList
              routes={analysis.routes}
              selectedRouteId={selectedRouteId}
              onSelectRoute={setSelectedRouteId}
            />
          )}
        </aside>

        {/* Right Workspace */}
        <section
          aria-label="Interactive route map and forecast controls"
          className="min-w-0 space-y-4"
        >
          {analysis && (
            <ForecastSlider
              offsetHours={offsetHours}
              effectiveDepartureUtc={analysis.effective_departure_utc}
              baseDepartureUtc={analysis.base_departure_utc}
              forecastRangeUtc={analysis.forecast_range_utc}
              timeline={analysis.timeline_0_48h}
              advice={analysis.departure_advice}
              isUpdating={isUpdatingOffset}
              onChangeOffset={changeForecastOffset}
            />
          )}

          <RouteMap
            analysis={analysis}
            selectedRoute={selectedRoute}
            onSelectRoute={setSelectedRouteId}
          />

          <CheckpointTable route={selectedRoute} />
        </section>
      </main>
    </div>
  )
}
