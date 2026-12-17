# Spotter AI — Weather-Aware Truck Routing

- **Hosted app:** https://spotter-truck-routing-opal.vercel.app
- **Loom walkthrough:** https://www.loom.com/share/008969aecabf495db47b589df165978b

Full-stack logistics dispatch application that evaluates up to **3 actual alternative commercial truck routes** against hourly weather forecasts at estimated checkpoint arrival times (`10`, `25`, or `50` miles), enforces exact wind/rain/snow and load-weight risk overrides, recommends the safest route via lexicographical safety priorities, and provides an interactive **weather-risk heatmap** and **0–48-hour forecast slider**.

---

## Architecture Overview

### Backend (`backend/` — Python, Django, Django REST Framework)
- **`routing/`**:
  - `providers.py` — `BaseRoutingProvider` abstraction (`geocode`, `fetch_truck_routes`, capability flags `supports_truck_profile`, `supports_weight_limits`).
  - `here_client.py` — HERE Geocoding API v1 + HERE Routing API v8 (`transportMode=truck`, `alternatives=2`, `vehicle[grossWeight]`, Flexible Polyline decoding via `flexpolyline`, provider section durations).
  - `ors_client.py` — OpenRouteService Pelias Geocoding + `driving-hgv` heavy-vehicle routing (`options.profile_params.restrictions.weight` in metric tons); uses native `alternative_routes` for `<= 55 mi` and parallel perpendicular midpoint `driving-hgv` corridor queries (`Northern`, `Southern`, etc.) for long hauls instead of fabricating routes.
  - `factory.py` — `FallbackRoutingProvider` selecting `HERE` → `OpenRouteService` (`Auto`) with strict per-provider timeouts and automatic failover on upstream error/timeout.
  - `geometry.py` — Haversine cumulative distances, `10 / 25 / 50`-mile checkpoint sampling with partial final segments, and ETA calculation (piecewise provider section durations or documented uniform-duration interpolation).
  - `demo_provider.py` — Clearly labeled simulated US freight corridor scenarios (`chicago_denver`, `seattle_salt_lake`, `minneapolis_kansas_city`, `all_unsafe_blizzard`) with `supports_truck_profile=False`.
- **`weather/`**:
  - `open_meteo_client.py` — Batched Open-Meteo Forecast API client (`wind_speed_10m`, `wind_gusts_10m`, `rain`, `snowfall`, `precipitation`, `weather_code`, `temperature_2m` in UTC), strict coordinate validation, explicit unit normalization (`mph`, `mm/hr → in/hr`, `cm/hr → in/hr`), 15-minute response caching (`django.core.cache`), linear hourly interpolation (labeled `is_interpolated=True`), and strict missing-data preservation (`status="MISSING"`, never coerced to `0`).
  - `demo_weather.py` — Deterministic 84-hour storm progression scenarios using normalized `mph` and `in/hr` units.
- **`risk_engine/`**:
  - `scoring.py` — Deterministic checkpoint scoring, segment risk aggregation, and distance-weighted route summaries (`low_miles`, `moderate_miles`, `high_miles`, `severe_miles`, `no_travel_miles`, `unknown_miles`, `average_risk`, `max_checkpoint_risk`, `checkpoint_count`).
- **`recommendations/`**:
  - `ranking.py` — Lexicographical safety ranking, exclusion of `No Travel` routes from safe recommendations, `no_safe_route_available` detection, Unknown weather safety warnings, and 49-hour (`0–48h`) timeline & optimal departure advice.
- **`api/`**:
  - `models.py` (`RouteAnalysisSnapshot`), `serializers.py`, `services.py`, `views.py`, `urls.py`:
    - `GET /api/health/`
    - `GET /api/demo-scenarios/`
    - `POST /api/routes/analyze/`
    - `GET /api/analyses/<uuid>/?offset_hours=0..48`
    - `POST /api/weather/check/`

### Frontend (`frontend/` — React 19, TypeScript, Vite, Tailwind CSS v4, React Leaflet v5, Axios)
- `src/types/routing.ts` — Shared TypeScript contracts.
- `src/services/api.ts` & `src/services/riskTheme.ts` — Axios client, risk color tokens, load rule descriptions.
- `src/hooks/useRouteAnalysis.ts` — Request lifecycle and debounced/abortable 0–48h slider updates.
- `src/components/`:
  - `RouteInputForm.tsx` — Origin, destination, departure datetime, load weight (`lbs`), checkpoint interval (`10/25/50`), Live provider selector, Demo scenario selector.
  - `RouteMap.tsx` & `WeatherHeatmapLayer.tsx` — React Leaflet map with distinct route alternative outlines, risk-colored segments, clickable checkpoint popups (`mph`, `in/hr`, rules, ETA), and custom HTML5 `<canvas>` radial **Weather Risk Heatmap** overlay.
  - `ForecastSlider.tsx` — 0–48h slider, clickable 49-hour timeline strip, optimal departure jump button, and provider forecast horizon indicator.
  - `RouteCardList.tsx`, `CheckpointTable.tsx`, `DemoModeBanner.tsx`.
- `src/pages/DashboardPage.tsx`.

---

## Risk Calculation Methodology

### Exact Thresholds (Wind `mph`, Rain `in/hr`, Snow `in/hr`)
| Hazard | Low | Moderate | High | Severe | No Travel |
|---|---|---|---|---|---|
| **Wind Speed** | `< 25 mph` | `25–34 mph` | `35–44 mph` | `45–54 mph` | `>= 55 mph` |
| **Rain Intensity** | `< 0.10 in/hr` | `0.10 to < 0.25` | `0.25 to < 0.50` | `0.50 to 1.00` (incl.) | `> 1.00 in/hr` |
| **Snow Intensity** | `< 0.5 in/hr` | `0.5 to < 1.0` | `1.0 to < 2.0` | `2.0 to 3.0` (incl.) | `> 3.0 in/hr` |

### Load-Weight Overrides
- Wind `>= 55 mph` → **No Travel** for every load.
- Wind `45–54 mph` with load `> 30,000 lb` → **No Travel**.
- Wind `35–44 mph` with load `> 40,000 lb` → **Severe**.

### Checkpoint, Segment & Route Summary Rules
- Overall checkpoint risk = `max(wind_risk, rain_risk, snow_risk)` using `Low < Moderate < High < Severe < No Travel`.
- Any missing required measurement (`wind`, `rain`, or `snow`) sets that component to `Unknown`, and overall risk remains `Unknown` (unless a confirmed `No Travel` hazard is already present) — **missing data is never classified as Low/safe**.
- **Checkpoints & Segments:** Route polylines are sampled at `0, step, 2*step, ...` miles (`step ∈ {10, 25, 50}`) plus the final destination, producing contiguous segments `[C_k, C_{k+1}]` including the partial final segment so segment miles sum to `total_miles`.
- **Segment Risk & Distance-Weighted Average:** Each segment inherits the worse risk of its two bounding checkpoints (`Unknown` stays `Unknown` unless a bounding endpoint is `Severe` or `No Travel`). `average_risk` is the distance-weighted mean of known segment scores (`0–100`).
- **Recommendation Priority (Lexicographical):**
  1. Exclude routes containing `No Travel` miles from safe recommendations.
  2. Fewest `Severe` miles.
  3. Fewest `High` miles.
  4. Verified complete weather ahead of `Unknown`-weather routes.
  5. Lowest `average_risk`.
  6. Shortest travel time (final tie-breaker).

---

## Local Setup Instructions

### 1. Backend Setup
```powershell
cd backend
copy .env.example .env
# Optional for Live Mode: add HERE_API_KEY=... or ORS_API_KEY=... in backend/.env
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

### 2. Frontend Setup
```powershell
cd frontend
copy .env.example .env
npm install
npm run dev
```

Open `http://127.0.0.1:5173`.

---

## API Key Configuration
- **Open-Meteo Weather API:** No API key required (`https://api.open-meteo.com/v1/forecast`).
- **HERE Platform (`HERE_API_KEY`):** Supports full continental US/global commercial truck routing (`transportMode=truck`, `vehicle[grossWeight]`, up to 3 alternatives). Set `HERE_API_KEY` in `backend/.env`.
- **OpenRouteService (`ORS_API_KEY`):** Free signup tier supports heavy-vehicle routing (`driving-hgv`, metric ton weight restriction). Set `ORS_API_KEY` in `backend/.env`.
- **Without Routing Keys:** Live Mode explicitly returns `503 ROUTING_API_KEY_MISSING`, while **Demo Mode** lets you test all corridors, load overrides, heatmaps, and the 0–48h forecast slider safely.

---

## Testing Instructions
```powershell
# Backend checks & unit/integration tests (72 tests)
cd backend
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe -m pytest -v

# Frontend lint (oxlint), tests (6 files / 12 tests) & production build
cd frontend
npm run lint
npm test
npm run build
```

---

## Free Deployment Instructions (No Card Required)

### Primary Deployment: Vercel Frontend + Vercel Django Backend + Free Serverless Postgres (Neon / Supabase)

Deploying both services on Vercel Hobby with a free managed Postgres database requires no credit card and preserves persistent `RouteAnalysisSnapshot` history for the 0–48h forecast slider across serverless cold starts.

#### 1. Create a Free Postgres Database (Neon or Supabase)
1. Create a free project in **Neon** or **Supabase** (no card required).
2. Copy the pooled connection URI (`postgresql://...` with `?sslmode=require`) as your **`DATABASE_URL`**.

#### 2. Push Code to GitHub
Ensure `backend/.env` and `backend/db.sqlite3` remain excluded by [`.gitignore`](.gitignore), then push the repository to GitHub.

#### 3. Run Database Migrations Against Production `DATABASE_URL`
Vercel's serverless filesystem is ephemeral/read-only at runtime. Run Django migrations from your local machine against your Neon/Supabase `DATABASE_URL` (one time before or right after first deploy — never per request):

```powershell
cd backend
$env:DATABASE_URL="postgresql://<user>:<password>@<host>/<db>?sslmode=require"
.\.venv\Scripts\python.exe manage.py migrate --noinput
Remove-Item Env:DATABASE_URL
```

*(Note: If your Vercel Django preset allows overriding the Build Command and `DATABASE_URL` is reachable during builds, you may optionally set the Build Command to `python manage.py migrate --noinput && python manage.py collectstatic --noinput`.)*

#### 4. Deploy Backend Project on Vercel (`spotter-truck-routing-api`)
1. In Vercel → **Add New Project** → import your GitHub repo.
2. Set **Root Directory** to `backend` (Vercel auto-detects **Django** and uses Install Command `pip install -r requirements.txt`; [`backend/vercel.json`](backend/vercel.json) raises the function `maxDuration` to 60s for live multi-corridor routing + Open-Meteo calls).
3. Add **Environment Variables** on `spotter-truck-routing-api`:
   - `DJANGO_DEBUG` = `False`
   - `DJANGO_SECRET_KEY` = strong random 50+ char key
   - `DATABASE_URL` = your Neon/Supabase Postgres URI
   - `ROUTING_PROVIDER` = `auto`
   - `ORS_API_KEY` = your OpenRouteService key (and optionally `HERE_API_KEY`)
   - `DJANGO_ALLOWED_HOSTS` = `.vercel.app` (already included automatically whenever `VERCEL` env is present)
   - `CORS_ALLOWED_ORIGINS` = `https://<your-frontend-project>.vercel.app` *(update & redeploy after Step 5)*
4. Deploy and verify `https://<your-api-project>.vercel.app/api/health/` returns HTTP `200` (`"status": "ok"`).

#### 5. Deploy Frontend Project on Vercel (`spotter-truck-routing-web`)
1. In Vercel → **Add New Project** → import the same GitHub repo.
2. Set **Root Directory** to `frontend` (Framework Preset: **Vite**; [`frontend/vercel.json`](frontend/vercel.json) configures SPA routing).
3. Set **Environment Variable**:
   - `VITE_API_BASE_URL` = `https://<your-api-project>.vercel.app/api` *(no trailing slash)*
4. Deploy, copy your final frontend `https://...vercel.app` origin, set it in `CORS_ALLOWED_ORIGINS` on `spotter-truck-routing-api`, and **Redeploy** the backend if needed (preview `.vercel.app` origins are also supported cleanly via `CORS_ALLOWED_ORIGIN_REGEXES`).

---

### Alternative Hosting Options (Render Blueprint / Docker)

- **Render Blueprint ([`render.yaml`](render.yaml)):** Supported as an alternative (`spotter-truck-routing-api` + `spotter-truck-routing-web`); note Render free web services sleep after inactivity and may require card verification depending on account status, and SQLite disk is ephemeral unless attached to Render/Neon Postgres.
- **Containers ([`backend/Dockerfile`](backend/Dockerfile), [`frontend/Dockerfile`](frontend/Dockerfile)):** Suitable for Docker hosts such as Hugging Face Spaces or Railway.

---

## Known Limitations
1. **Live Routing Credentials Required:** Neither `HERE_API_KEY` nor `ORS_API_KEY` is bundled in the repository. Live Mode requires configuring at least one key in `backend/.env`.
2. **OpenRouteService Free-Tier Distance Cap on Alternatives:** Public ORS limits native `alternative_routes` to corridors `<= 100 km` (`~62 mi`). For longer hauls (`> 55 mi`), the backend queries perpendicular midpoint `driving-hgv` corridor alternatives (`Direct`, `Northern Corridor`, `Southern Corridor`) and deduplicates near-identical geometries rather than claiming they are native provider `alternative_routes`.
3. **Demo Mode Truck Restrictions:** Demo scenarios provide realistic interstate coordinates and storm progressions for evaluation, **not** legal bridge clearance, axle weight, or hazmat road-network checks (`supports_truck_profile: false`).
4. **Open-Meteo Forecast Horizon:** Open-Meteo provides hourly forecasts up to ~16 days ahead; ETAs beyond the returned range are flagged `Unknown` rather than extrapolated.
5. **Linear Weather Interpolation:** When checkpoint ETAs fall between integer UTC hours, hourly weather variables are linearly interpolated between bounding Open-Meteo hours and labeled `is_interpolated: true`.
