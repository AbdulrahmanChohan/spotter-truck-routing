# Weather-Aware Truck Routing — V1 Specification

## Objective
Build a demonstrable full-stack MVP that evaluates up to 3 actual alternative truck routes for weather-related operational risk, accounting for departure time, truck load weight, checkpoint spacing (10, 25, or 50 miles), and a 0–48-hour forecast offset slider.

## External Integrations & Data Integrity
- **HERE Geocoding API v1** (`https://geocode.search.hereapi.com/v1/geocode`): Converts origin/destination queries to coordinates.
- **HERE Routing API v8** (`https://router.hereapi.com/v8/routes`): Generates up to 3 actual truck routes (`transportMode=truck`, `alternatives=2`, `vehicle[grossWeight]`). Never fabricates routes if fewer than 3 exist.
- **Open-Meteo Forecast API** (`https://api.open-meteo.com/v1/forecast`): Retrieves hourly `wind_speed_10m`, `wind_gusts_10m`, `rain`, `snowfall`, `precipitation`, `weather_code`, `temperature_2m` in UTC (`wind_speed_unit=mph`).
- **Missing Weather Rule**: Missing, null, or out-of-horizon weather values MUST be classified as `UNKNOWN` (`risk_score = None`), never silently coerced to `0` or `LOW`.
- **Demo Mode Separation**: When `HERE_API_KEY` is unavailable or user selects Demo Mode, a separate explicitly labeled Demo Provider (`mode="demo"`, `is_demo=True`) serves deterministic multi-route highway corridors and 48-hour weather scenarios.

## Architecture
- `backend/routing/` — HERE client, polyline decoding, checkpoint generation (10/25/50 mi), ETA interpolation, demo corridors.
- `backend/weather/` — Open-Meteo batched client, hourly ETA matching, missing-data validation, demo weather scenarios.
- `backend/risk_engine/` — Wind/rain/snow risk scoring (`0–100`), truck load-weight rules (Light `<15,000 lbs`, Medium `15,000–34,999 lbs`, Heavy `>=35,000 lbs`), segment risk aggregation, mileage summary (`no_travel_miles`, `severe_miles`, `high_miles`, `moderate_miles`, `low_miles`, `unknown_miles`, `average_risk`).
- `backend/recommendations/` — Safety-first priority ranking (`no_travel_miles`, `severe_miles`, `high_miles`, `unknown_miles`, `average_risk`, `duration_seconds`), 0–48h departure timeline and safer-window advice.
- `backend/api/` — DRF serializers, views, snapshot cache (`RouteAnalysisSnapshot`), validation, error handling.
- `frontend/src/` — `types/`, `services/`, `hooks/`, `components/`, `pages/`.
