import type { RecommendationStatus, RiskLevel } from '../types/routing'

export interface RiskVisualToken {
  label: string
  shortLabel: string
  strokeColor: string
  fillColor: string
  dashArray?: string
  badgeClass: string
  dotClass: string
  barClass: string
}

export const RISK_VISUALS: Record<RiskLevel, RiskVisualToken> = {
  LOW: {
    label: 'Low Risk',
    shortLabel: 'Low',
    strokeColor: '#16a34a',
    fillColor: '#22c55e',
    badgeClass: 'bg-emerald-50 text-emerald-800 border-emerald-200',
    dotClass: 'bg-emerald-600',
    barClass: 'bg-emerald-500',
  },
  MODERATE: {
    label: 'Moderate Risk',
    shortLabel: 'Moderate',
    strokeColor: '#d97706',
    fillColor: '#f59e0b',
    badgeClass: 'bg-amber-50 text-amber-800 border-amber-200',
    dotClass: 'bg-amber-500',
    barClass: 'bg-amber-500',
  },
  HIGH: {
    label: 'High Risk',
    shortLabel: 'High',
    strokeColor: '#ea580c',
    fillColor: '#f97316',
    badgeClass: 'bg-orange-50 text-orange-800 border-orange-200',
    dotClass: 'bg-orange-600',
    barClass: 'bg-orange-500',
  },
  SEVERE: {
    label: 'Severe Risk',
    shortLabel: 'Severe',
    strokeColor: '#dc2626',
    fillColor: '#ef4444',
    badgeClass: 'bg-red-50 text-red-800 border-red-200',
    dotClass: 'bg-red-600',
    barClass: 'bg-red-600',
  },
  NO_TRAVEL: {
    label: 'No Travel',
    shortLabel: 'No Travel',
    strokeColor: '#7f1d1d',
    fillColor: '#991b1b',
    dashArray: '10, 6',
    badgeClass: 'bg-rose-950 text-rose-50 border-rose-900',
    dotClass: 'bg-rose-900',
    barClass: 'bg-rose-900',
  },
  UNKNOWN: {
    label: 'Unknown (Missing Weather)',
    shortLabel: 'Unknown',
    strokeColor: '#64748b',
    fillColor: '#94a3b8',
    dashArray: '4, 6',
    badgeClass: 'bg-slate-100 text-slate-700 border-slate-300',
    dotClass: 'bg-slate-500',
    barClass: 'bg-slate-400',
  },
}

// Distinct outline colors per route alternative (Rank 1, Rank 2, Rank 3)
export const ROUTE_ALTERNATIVE_COLORS = ['#0f172a', '#0284c7', '#7c3aed']

export const RECOMMENDATION_BADGES: Record<
  RecommendationStatus,
  { label: string; badgeClass: string }
> = {
  RECOMMENDED: {
    label: 'Recommended',
    badgeClass: 'bg-emerald-100 text-emerald-900 border-emerald-300',
  },
  ALTERNATIVE: {
    label: 'Safe Alternative',
    badgeClass: 'bg-sky-50 text-sky-900 border-sky-200',
  },
  CAUTION: {
    label: 'Caution',
    badgeClass: 'bg-amber-100 text-amber-900 border-amber-300',
  },
  DELAY_OR_AVOID: {
    label: 'No Travel / Unsafe',
    badgeClass: 'bg-rose-100 text-rose-900 border-rose-300',
  },
  INCOMPLETE_DATA: {
    label: 'Incomplete Weather Data',
    badgeClass: 'bg-slate-200 text-slate-800 border-slate-400',
  },
}

export function describeLoadOverrideRule(lbs: number): string {
  if (lbs > 40000) {
    return '>40,000 lb: 35-44 mph wind -> Severe; 45-54 mph -> No Travel (>30k lb rule); >=55 mph -> No Travel'
  }
  if (lbs > 30000) {
    return '>30,000 lb: 45-54 mph wind -> No Travel; >=55 mph -> No Travel'
  }
  return '<=30,000 lb: Standard wind thresholds (45-54 mph -> Severe; >=55 mph -> No Travel)'
}

export function loadWeightBadgeLabel(lbs: number): string {
  if (lbs > 40000) return 'HEAVY (>40k lb)'
  if (lbs > 30000) return 'ELEVATED (>30k lb)'
  return 'STANDARD (<=30k lb)'
}

export function formatDuration(seconds: number): string {
  const totalMinutes = Math.round(seconds / 60)
  const hours = Math.floor(totalMinutes / 60)
  const minutes = totalMinutes % 60
  if (hours === 0) return `${minutes}m`
  return `${hours}h ${minutes.toString().padStart(2, '0')}m`
}

export function formatUtcTimestamp(iso: string): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toISOString().replace('T', ' ').slice(0, 16) + ' UTC'
}

export function formatLocalTimestamp(iso: string): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}
