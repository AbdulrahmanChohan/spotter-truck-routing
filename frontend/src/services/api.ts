import axios from 'axios'

import type {
  AnalyzeRoutesRequest,
  AnalyzeRoutesResponse,
  ApiErrorResponse,
  DemoScenarioSummary,
  HealthResponse,
} from '../types/routing'

const rawBaseURL = (import.meta.env.VITE_API_BASE_URL || '/api').trim().replace(/\/+$/, '')
const baseURL = rawBaseURL || '/api'

export const apiClient = axios.create({
  baseURL,
  timeout: 30000,
  headers: {
    'Content-Type': 'application/json',
  },
})

export async function fetchHealth(): Promise<HealthResponse> {
  const response = await apiClient.get<HealthResponse>('/health/')
  return response.data
}

export async function fetchDemoScenarios(): Promise<DemoScenarioSummary[]> {
  const response = await apiClient.get<{ scenarios: DemoScenarioSummary[] }>('/demo-scenarios/')
  return response.data.scenarios
}

export async function analyzeRoutes(
  payload: AnalyzeRoutesRequest
): Promise<AnalyzeRoutesResponse> {
  const response = await apiClient.post<AnalyzeRoutesResponse>('/routes/analyze/', payload, {
    timeout: 60000,
  })
  return response.data
}

export async function fetchAnalysisAtOffset(
  analysisId: string,
  offsetHours: number,
  signal?: AbortSignal
): Promise<AnalyzeRoutesResponse> {
  const response = await apiClient.get<AnalyzeRoutesResponse>(`/analyses/${analysisId}/`, {
    params: { offset_hours: offsetHours },
    signal,
  })
  return response.data
}

export function extractApiErrorMessage(err: unknown): string {
  if (axios.isAxiosError(err)) {
    const data = err.response?.data as Partial<ApiErrorResponse> | undefined
    if (data?.error?.message) {
      return data.error.message
    }
    if (err.code === 'ECONNABORTED') {
      return 'Request timed out while contacting the routing/weather backend.'
    }
    if (!err.response) {
      return 'Could not reach the backend API server. Verify Django is running on port 8000.'
    }
    return `Server error (HTTP ${err.response.status}).`
  }
  if (err instanceof Error) {
    return err.message
  }
  return 'An unexpected error occurred.'
}
