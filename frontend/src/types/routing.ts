export type RiskLevel =
  | 'LOW'
  | 'MODERATE'
  | 'HIGH'
  | 'SEVERE'
  | 'NO_TRAVEL'
  | 'UNKNOWN'

export type LoadCategory = 'LIGHT' | 'MEDIUM' | 'HEAVY'
export type AnalysisMode = 'live' | 'demo'
export type ProviderPreference = 'auto' | 'here' | 'ors'
export type CheckpointIntervalMiles = 10 | 25 | 50

export interface GeocodedPlace {
  query: string
  label: string
  lat: number
  lng: number
}

export interface WeatherSnapshot {
  status: 'AVAILABLE' | 'MISSING'
  forecast_time_utc: string | null
  wind_speed_mph: number | null
  wind_gusts_mph: number | null
  rain_in_hr: number | null
  snow_in_hr: number | null
  precipitation_in_hr: number | null
  temperature_c: number | null
  weather_code: number | null
  weather_summary: string
  is_interpolated: boolean
  interpolation_note?: string | null
  reason?: string | null
}

export interface CheckpointRisk {
  wind_risk: RiskLevel
  rain_risk: RiskLevel
  snow_risk: RiskLevel
  wind_score: number | null
  rain_score: number | null
  snow_score: number | null
  overall_score: number | null
  risk_level: RiskLevel
  applied_rules: string[]
}

export interface Checkpoint {
  index: number
  lat: number
  lng: number
  distance_miles: number
  elapsed_seconds: number
  eta_utc: string
  eta_method: string
  weather: WeatherSnapshot
  risk: CheckpointRisk
}

export interface RouteSegment {
  index: number
  start_mile: number
  end_mile: number
  length_miles: number
  risk_level: RiskLevel
  overall_score: number | null
  coordinates: [number, number][]
}

export interface RouteSummaryMetrics {
  total_miles: number
  duration_seconds: number
  checkpoint_count: number
  low_miles: number
  moderate_miles: number
  high_miles: number
  severe_miles: number
  no_travel_miles: number
  unknown_miles: number
  average_risk: number | null
  max_risk_score: number | null
  max_checkpoint_risk: RiskLevel
  has_missing_weather: boolean
}

export type RecommendationStatus =
  | 'RECOMMENDED'
  | 'ALTERNATIVE'
  | 'CAUTION'
  | 'DELAY_OR_AVOID'
  | 'INCOMPLETE_DATA'

export interface RouteAnalysis {
  route_id: string
  name: string
  rank: number
  is_recommended: boolean
  recommendation_status: RecommendationStatus
  recommendation_reason: string
  load_category: LoadCategory
  eta_method: string
  summary: RouteSummaryMetrics
  notices: string[]
  segments: RouteSegment[]
  checkpoints: Checkpoint[]
}

export interface TimelineSlot {
  offset_hours: number
  departure_utc: string
  best_route_id: string
  best_route_name: string
  best_risk_level: RiskLevel
  best_no_travel_miles: number
  best_severe_miles: number
  best_high_miles: number
  best_unknown_miles: number
  best_average_risk: number | null
  no_safe_route_available: boolean
}

export interface DepartureAdvice {
  current_offset_hours: number
  recommended_offset_hours: number | null
  recommended_departure_utc: string | null
  message: string
}

export interface ProviderInfo {
  provider_id: string
  display_name: string
  supports_truck_profile: boolean
  supports_weight_limits: boolean
}

export interface ForecastRangeUtc {
  start: string | null
  end: string | null
}

export interface AnalyzeRoutesRequest {
  origin: string
  destination: string
  departure_datetime: string
  truck_load_weight_lbs: number
  checkpoint_interval_miles: CheckpointIntervalMiles
  forecast_offset_hours: number
  mode: AnalysisMode
  provider_preference?: ProviderPreference
  demo_scenario_id?: string
}

export interface AnalyzeRoutesResponse {
  analysis_id: string
  mode: AnalysisMode
  is_demo: boolean
  data_source: string
  demo_disclaimer: string | null
  provider_info: ProviderInfo
  origin: GeocodedPlace
  destination: GeocodedPlace
  base_departure_utc: string
  effective_departure_utc: string
  forecast_offset_hours: number
  forecast_range_utc: ForecastRangeUtc
  checkpoint_interval_miles: CheckpointIntervalMiles
  truck_load_weight_lbs: number
  load_category: LoadCategory
  routes_count: number
  no_safe_route_available: boolean
  overall_recommendation: string
  routes: RouteAnalysis[]
  departure_advice: DepartureAdvice
  timeline_0_48h: TimelineSlot[]
}

export interface DemoScenarioSummary {
  id: string
  name: string
  origin: string
  destination: string
  description: string
  recommended_load_weight_lbs: number
  routes_count: number
}

export interface HealthResponse {
  status: 'ok'
  here_api_configured: boolean
  ors_api_configured: boolean
  active_live_provider: string | null
  open_meteo_url: string
}

export interface ApiErrorResponse {
  error: {
    code: string
    message: string
    details?: unknown
  }
}
