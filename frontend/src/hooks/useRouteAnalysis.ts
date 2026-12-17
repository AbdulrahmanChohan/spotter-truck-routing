import axios from 'axios'
import { useCallback, useEffect, useRef, useState } from 'react'

import {
  analyzeRoutes,
  extractApiErrorMessage,
  fetchAnalysisAtOffset,
  fetchDemoScenarios,
  fetchHealth,
} from '../services/api'
import type {
  AnalyzeRoutesRequest,
  AnalyzeRoutesResponse,
  DemoScenarioSummary,
  HealthResponse,
} from '../types/routing'

export function useRouteAnalysis() {
  const [health, setHealth] = useState<HealthResponse | null>(null)
  const [scenarios, setScenarios] = useState<DemoScenarioSummary[]>([])
  const [analysis, setAnalysis] = useState<AnalyzeRoutesResponse | null>(null)
  const [selectedRouteId, setSelectedRouteId] = useState<string | null>(null)
  const [offsetHours, setOffsetHours] = useState<number>(0)
  const [isLoading, setIsLoading] = useState<boolean>(false)
  const [isUpdatingOffset, setIsUpdatingOffset] = useState<boolean>(false)
  const [error, setError] = useState<string | null>(null)

  const debounceRef = useRef<number | null>(null)
  const abortRef = useRef<AbortController | null>(null)
  const latestOffsetReqIdRef = useRef<number>(0)

  useEffect(() => {
    let active = true
    Promise.allSettled([fetchHealth(), fetchDemoScenarios()]).then(([healthRes, scenariosRes]) => {
      if (!active) return
      if (healthRes.status === 'fulfilled') {
        setHealth(healthRes.value)
      }
      if (scenariosRes.status === 'fulfilled') {
        setScenarios(scenariosRes.value)
      }
    })
    return () => {
      active = false
      if (debounceRef.current !== null) {
        window.clearTimeout(debounceRef.current)
      }
      abortRef.current?.abort()
    }
  }, [])

  const resetAnalysis = useCallback(() => {
    if (debounceRef.current !== null) {
      window.clearTimeout(debounceRef.current)
      debounceRef.current = null
    }
    abortRef.current?.abort()
    setAnalysis(null)
    setSelectedRouteId(null)
    setOffsetHours(0)
    setIsUpdatingOffset(false)
    setError(null)
  }, [])

  const submitAnalysis = useCallback(async (request: AnalyzeRoutesRequest) => {
    if (debounceRef.current !== null) {
      window.clearTimeout(debounceRef.current)
      debounceRef.current = null
    }
    abortRef.current?.abort()

    setIsLoading(true)
    setError(null)
    try {
      const result = await analyzeRoutes(request)
      setAnalysis(result)
      setOffsetHours(result.forecast_offset_hours)
      setSelectedRouteId(result.routes[0]?.route_id ?? null)
    } catch (err) {
      setAnalysis(null)
      setSelectedRouteId(null)
      setOffsetHours(0)
      setError(extractApiErrorMessage(err))
    } finally {
      setIsLoading(false)
    }
  }, [])

  const changeForecastOffset = useCallback(
    (nextOffset: number) => {
      if (!analysis) return

      const clamped = Math.max(0, Math.min(48, Math.round(nextOffset)))
      const lastCommittedOffset = analysis.forecast_offset_hours
      const analysisId = analysis.analysis_id
      const reqId = ++latestOffsetReqIdRef.current

      setOffsetHours(clamped)
      setError(null)

      if (debounceRef.current !== null) {
        window.clearTimeout(debounceRef.current)
      }

      debounceRef.current = window.setTimeout(async () => {
        abortRef.current?.abort()
        const controller = new AbortController()
        abortRef.current = controller
        setIsUpdatingOffset(true)

        try {
          const updated = await fetchAnalysisAtOffset(
            analysisId,
            clamped,
            controller.signal
          )
          if (reqId !== latestOffsetReqIdRef.current) return
          setAnalysis(updated)
          setOffsetHours(updated.forecast_offset_hours)
          setSelectedRouteId((prev) =>
            updated.routes.some((r) => r.route_id === prev)
              ? prev
              : (updated.routes[0]?.route_id ?? null)
          )
        } catch (err) {
          if (axios.isCancel(err) || reqId !== latestOffsetReqIdRef.current) return
          // Revert slider badge & controls atomically to match the displayed analysis
          setOffsetHours(lastCommittedOffset)
          setError(extractApiErrorMessage(err))
        } finally {
          if (reqId === latestOffsetReqIdRef.current) {
            setIsUpdatingOffset(false)
          }
        }
      }, 80)
    },
    [analysis]
  )

  const selectedRoute =
    analysis?.routes.find((r) => r.route_id === selectedRouteId) ??
    analysis?.routes[0] ??
    null

  return {
    health,
    scenarios,
    analysis,
    selectedRoute,
    selectedRouteId: selectedRoute?.route_id ?? null,
    setSelectedRouteId,
    offsetHours,
    changeForecastOffset,
    submitAnalysis,
    resetAnalysis,
    isLoading,
    isUpdatingOffset,
    error,
    clearError: () => setError(null),
  }
}
