import { useState } from 'react'
import { FlaskConical, Loader2, Navigation, Radio, Truck } from 'lucide-react'

import { describeLoadOverrideRule, loadWeightBadgeLabel } from '../services/riskTheme'
import type {
  AnalysisMode,
  AnalyzeRoutesRequest,
  CheckpointIntervalMiles,
  DemoScenarioSummary,
  HealthResponse,
  ProviderPreference,
} from '../types/routing'

interface RouteInputFormProps {
  health: HealthResponse | null
  scenarios: DemoScenarioSummary[]
  mode: AnalysisMode
  onModeChange: (mode: AnalysisMode) => void
  onScenarioChange?: () => void
  onSubmit: (request: AnalyzeRoutesRequest) => void
  isLoading: boolean
}

function defaultLocalDatetimeValue(): string {
  const now = new Date()
  now.setMinutes(0, 0, 0)
  const tzOffsetMs = now.getTimezoneOffset() * 60000
  return new Date(now.getTime() - tzOffsetMs).toISOString().slice(0, 16)
}

const INTERVAL_OPTIONS: CheckpointIntervalMiles[] = [10, 25, 50]
const LOAD_PRESETS = [
  { label: 'Standard (20k lb)', value: 20000 },
  { label: '>30k Override (36k lb)', value: 36000 },
  { label: '>40k Override (45k lb)', value: 45000 },
]

export function RouteInputForm({
  health,
  scenarios,
  mode,
  onModeChange,
  onScenarioChange,
  onSubmit,
  isLoading,
}: RouteInputFormProps) {
  const [scenarioId, setScenarioId] = useState<string>('chicago_denver')
  const [providerPref, setProviderPref] = useState<ProviderPreference>('auto')
  const [origin, setOrigin] = useState<string>('Chicago, IL')
  const [destination, setDestination] = useState<string>('Denver, CO')
  const [departureLocal, setDepartureLocal] = useState<string>(defaultLocalDatetimeValue)
  const [loadWeightLbs, setLoadWeightLbs] = useState<number>(36000)
  const [intervalMiles, setIntervalMiles] = useState<CheckpointIntervalMiles>(25)

  const numericWeight = Number.isFinite(loadWeightLbs) ? loadWeightLbs : 0

  const handleScenarioChange = (nextId: string) => {
    setScenarioId(nextId)
    onScenarioChange?.()
    const found = scenarios.find((s) => s.id === nextId)
    if (found) {
      setOrigin(found.origin)
      setDestination(found.destination)
      setLoadWeightLbs(found.recommended_load_weight_lbs)
    }
  }

  const handleModeSwitch = (nextMode: AnalysisMode) => {
    onModeChange(nextMode)
    if (nextMode === 'demo') {
      const found = scenarios.find((s) => s.id === scenarioId)
      if (found) {
        setOrigin(found.origin)
        setDestination(found.destination)
        setLoadWeightLbs(found.recommended_load_weight_lbs)
      }
    }
  }

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    const parsedDate = new Date(departureLocal)
    const departureIso = Number.isNaN(parsedDate.getTime())
      ? new Date().toISOString()
      : parsedDate.toISOString()

    onSubmit({
      origin: origin.trim(),
      destination: destination.trim(),
      departure_datetime: departureIso,
      truck_load_weight_lbs: Math.max(0, Math.min(80000, Number(loadWeightLbs) || 0)),
      checkpoint_interval_miles: intervalMiles,
      forecast_offset_hours: 0,
      mode,
      provider_preference: mode === 'live' ? providerPref : undefined,
      demo_scenario_id: mode === 'demo' ? scenarioId : undefined,
    })
  }

  const anyLiveKey = health ? health.here_api_configured || health.ors_api_configured : false

  return (
    <form
      onSubmit={handleSubmit}
      className="space-y-4 rounded-lg border border-slate-200 bg-white p-4 shadow-xs"
    >
      <div className="flex items-center justify-between border-b border-slate-100 pb-2.5">
        <div className="flex items-center gap-2">
          <Truck className="h-4 w-4 text-slate-700" aria-hidden="true" />
          <h2 className="text-sm font-semibold text-slate-900">Dispatch Parameters</h2>
        </div>
        <span className="text-xs text-slate-500">Up to 3 routes</span>
      </div>

      {/* Mode Switcher */}
      <fieldset>
        <legend className="mb-1.5 text-xs font-medium text-slate-700">Routing Source</legend>
        <div className="grid grid-cols-2 gap-2">
          <button
            type="button"
            onClick={() => handleModeSwitch('demo')}
            className={`flex items-center justify-center gap-1.5 rounded-md border px-2.5 py-2 text-xs font-medium transition ${
              mode === 'demo'
                ? 'border-amber-600 bg-amber-50 text-amber-950 ring-1 ring-amber-600'
                : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
            }`}
          >
            <FlaskConical className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Demo Mode</span>
          </button>
          <button
            type="button"
            onClick={() => handleModeSwitch('live')}
            className={`flex items-center justify-center gap-1.5 rounded-md border px-2.5 py-2 text-xs font-medium transition ${
              mode === 'live'
                ? 'border-slate-900 bg-slate-900 text-white'
                : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
            }`}
          >
            <Radio className="h-3.5 w-3.5" aria-hidden="true" />
            <span>
              Live API{health && !anyLiveKey ? ' (No Key)' : ''}
            </span>
          </button>
        </div>
      </fieldset>

      {mode === 'live' && (
        <div>
          <label
            htmlFor="live-provider"
            className="mb-1 block text-xs font-medium text-slate-700"
          >
            Live Truck Routing Provider
          </label>
          <select
            id="live-provider"
            value={providerPref}
            onChange={(e) => setProviderPref(e.target.value as ProviderPreference)}
            className="w-full rounded-md border border-slate-300 bg-white px-2.5 py-2 text-xs text-slate-900 focus:border-slate-800 focus:outline-none"
          >
            <option value="auto">
              {health?.here_api_configured && health?.ors_api_configured
                ? 'Auto (HERE v8 → OpenRouteService HGV Fallback)'
                : health?.ors_api_configured
                  ? 'Auto (OpenRouteService driving-hgv)'
                  : 'Auto (HERE v8 → OpenRouteService HGV)'}
            </option>
            <option value="here">
              HERE Routing v8 {health?.here_api_configured ? '(Key Configured)' : '(Key Missing)'}
            </option>
            <option value="ors">
              OpenRouteService driving-hgv {health?.ors_api_configured ? '(Key Configured)' : '(Key Missing)'}
            </option>
          </select>
        </div>
      )}

      {mode === 'demo' && scenarios.length > 0 && (
        <div>
          <label
            htmlFor="demo-scenario"
            className="mb-1 block text-xs font-medium text-slate-700"
          >
            Demo Corridor Scenario
          </label>
          <select
            id="demo-scenario"
            value={scenarioId}
            onChange={(e) => handleScenarioChange(e.target.value)}
            className="w-full rounded-md border border-slate-300 bg-white px-2.5 py-2 text-xs text-slate-900 focus:border-slate-800 focus:outline-none"
          >
            {scenarios.map((sc) => (
              <option key={sc.id} value={sc.id}>
                {sc.name} ({sc.routes_count} routes)
              </option>
            ))}
          </select>
          <p className="mt-1 text-[11px] leading-snug text-slate-500">
            {scenarios.find((s) => s.id === scenarioId)?.description}
          </p>
        </div>
      )}

      {/* Origin & Destination */}
      <div className="grid grid-cols-1 gap-3">
        <div>
          <label htmlFor="origin-input" className="mb-1 block text-xs font-medium text-slate-700">
            Origin
          </label>
          <input
            id="origin-input"
            type="text"
            required
            readOnly={mode === 'demo'}
            value={origin}
            onChange={(e) => setOrigin(e.target.value)}
            placeholder="e.g., Chicago, IL"
            className={`w-full rounded-md border px-3 py-2 text-sm focus:border-slate-800 focus:outline-none ${
              mode === 'demo'
                ? 'border-slate-200 bg-slate-50 text-slate-600'
                : 'border-slate-300 bg-white text-slate-900'
            }`}
          />
        </div>

        <div>
          <label
            htmlFor="destination-input"
            className="mb-1 block text-xs font-medium text-slate-700"
          >
            Destination
          </label>
          <input
            id="destination-input"
            type="text"
            required
            readOnly={mode === 'demo'}
            value={destination}
            onChange={(e) => setDestination(e.target.value)}
            placeholder="e.g., Denver, CO"
            className={`w-full rounded-md border px-3 py-2 text-sm focus:border-slate-800 focus:outline-none ${
              mode === 'demo'
                ? 'border-slate-200 bg-slate-50 text-slate-600'
                : 'border-slate-300 bg-white text-slate-900'
            }`}
          />
        </div>
      </div>

      {/* Departure Time */}
      <div>
        <label htmlFor="departure-input" className="mb-1 block text-xs font-medium text-slate-700">
          Departure Date &amp; Time (Local)
        </label>
        <input
          id="departure-input"
          type="datetime-local"
          required
          value={departureLocal}
          onChange={(e) => setDepartureLocal(e.target.value)}
          className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-slate-800 focus:outline-none"
        />
      </div>

      {/* Truck Load Weight */}
      <div>
        <div className="mb-1 flex items-center justify-between">
          <label htmlFor="load-weight-input" className="text-xs font-medium text-slate-700">
            Truck / Load Weight (lbs)
          </label>
          <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] font-semibold text-slate-800">
            {loadWeightBadgeLabel(numericWeight)}
          </span>
        </div>
        <input
          id="load-weight-input"
          type="number"
          min={0}
          max={80000}
          step={500}
          required
          value={loadWeightLbs}
          onChange={(e) => setLoadWeightLbs(Number(e.target.value))}
          className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-slate-800 focus:outline-none"
        />
        <div className="mt-1.5 flex flex-wrap gap-1.5">
          {LOAD_PRESETS.map((preset) => (
            <button
              key={preset.value}
              type="button"
              onClick={() => setLoadWeightLbs(preset.value)}
              className={`rounded border px-2 py-0.5 text-[11px] font-medium transition ${
                loadWeightLbs === preset.value
                  ? 'border-slate-800 bg-slate-800 text-white'
                  : 'border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100'
              }`}
            >
              {preset.label}
            </button>
          ))}
        </div>
        <p className="mt-1.5 text-[11px] leading-snug text-slate-600">
          {describeLoadOverrideRule(numericWeight)}
        </p>
      </div>

      {/* Checkpoint Spacing */}
      <fieldset>
        <legend className="mb-1.5 text-xs font-medium text-slate-700">
          Checkpoint Spacing Interval
        </legend>
        <div className="grid grid-cols-3 gap-2">
          {INTERVAL_OPTIONS.map((opt) => (
            <button
              key={opt}
              type="button"
              onClick={() => setIntervalMiles(opt)}
              aria-pressed={intervalMiles === opt}
              className={`rounded-md border py-1.5 text-xs font-semibold transition ${
                intervalMiles === opt
                  ? 'border-slate-900 bg-slate-900 text-white'
                  : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
              }`}
            >
              {opt} mi
            </button>
          ))}
        </div>
      </fieldset>

      <button
        type="submit"
        disabled={isLoading}
        className="flex w-full items-center justify-center gap-2 rounded-md bg-slate-900 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-60"
      >
        {isLoading ? (
          <>
            <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            <span>Evaluating Routes &amp; Weather...</span>
          </>
        ) : (
          <>
            <Navigation className="h-4 w-4" aria-hidden="true" />
            <span>Calculate Routes</span>
          </>
        )}
      </button>
    </form>
  )
}
