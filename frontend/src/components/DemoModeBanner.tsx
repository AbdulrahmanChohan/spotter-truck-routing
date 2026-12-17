import { AlertTriangle, FlaskConical, Radio } from 'lucide-react'

import type { AnalyzeRoutesResponse, HealthResponse } from '../types/routing'

interface DemoModeBannerProps {
  health: HealthResponse | null
  analysis: AnalyzeRoutesResponse | null
  activeMode: 'live' | 'demo'
}

export function DemoModeBanner({ health, analysis, activeMode }: DemoModeBannerProps) {
  if (analysis?.is_demo) {
    return (
      <div
        role="status"
        className="flex flex-wrap items-center justify-between gap-3 border-b border-amber-300 bg-amber-50 px-4 py-2 text-xs text-amber-950"
      >
        <div className="flex items-start gap-2">
          <FlaskConical className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" aria-hidden="true" />
          <div>
            <span className="font-semibold">DEMO MODE — Simulated Corridor &amp; Weather Scenario: </span>
            <span>{analysis.demo_disclaimer}</span>
          </div>
        </div>
        <span className="rounded border border-amber-300 bg-amber-100 px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wide text-amber-900">
          {analysis.data_source}
        </span>
      </div>
    )
  }

  const anyLiveKeyConfigured =
    health && (health.here_api_configured || health.ors_api_configured)

  if (health && !anyLiveKeyConfigured) {
    return (
      <div
        role="status"
        className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-300 bg-slate-100 px-4 py-2 text-xs text-slate-800"
      >
        <div className="flex items-center gap-2">
          <AlertTriangle className="h-4 w-4 shrink-0 text-amber-600" aria-hidden="true" />
          <span>
            <strong>Routing API Keys Not Configured:</strong> Live routing requires{' '}
            <code className="rounded bg-slate-200 px-1 py-0.5 font-mono">HERE_API_KEY</code> or{' '}
            <code className="rounded bg-slate-200 px-1 py-0.5 font-mono">ORS_API_KEY</code> in{' '}
            <code className="rounded bg-slate-200 px-1 py-0.5 font-mono">backend/.env</code>.{' '}
            {activeMode === 'demo'
              ? 'Demo Mode is active with clearly labeled simulated routes & storm scenarios.'
              : 'Switch to Demo Mode to explore simulated multi-route storm scenarios.'}
          </span>
        </div>
      </div>
    )
  }

  if (analysis && !analysis.is_demo) {
    return (
      <div
        role="status"
        className="flex flex-wrap items-center justify-between gap-2 border-b border-emerald-200 bg-emerald-50 px-4 py-2 text-xs text-emerald-900"
      >
        <div className="flex items-center gap-2">
          <Radio className="h-3.5 w-3.5 text-emerald-600" aria-hidden="true" />
          <span>
            <strong>LIVE MODE ({analysis.provider_info.display_name}):</strong>{' '}
            {analysis.provider_info.supports_truck_profile
              ? 'Heavy-vehicle / truck profile active with Open-Meteo hourly forecasts.'
              : 'No truck restrictions verified — standard routing profile with Open-Meteo forecasts.'}
          </span>
        </div>
      </div>
    )
  }

  return null
}
