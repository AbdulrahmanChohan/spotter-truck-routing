from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from django.test import override_settings
import pytest
from rest_framework.test import APIClient

from config.settings import (
    resolve_allowed_hosts,
    resolve_cors_and_csrf,
    resolve_databases,
    resolve_debug_and_secret,
)


def test_settings_database_resolution_postgres_sqlite_and_vercel_tmp():
    base_dir = Path("/app/backend")

    # 1. Local dev without DATABASE_URL uses repo db.sqlite3
    local_db = resolve_databases({}, base_dir=base_dir, debug=True)
    assert local_db["default"]["ENGINE"] == "django.db.backends.sqlite3"
    assert local_db["default"]["NAME"] == base_dir / "db.sqlite3"

    # 2. Vercel without DATABASE_URL falls back cleanly to ephemeral /tmp/db.sqlite3
    vercel_tmp = resolve_databases({"VERCEL": "1"}, base_dir=base_dir, debug=False)
    assert vercel_tmp["default"]["ENGINE"] == "django.db.backends.sqlite3"
    assert vercel_tmp["default"]["NAME"] == Path("/tmp/db.sqlite3")

    # 3. Serverless Postgres DATABASE_URL sets conn_max_age=0, sslmode=require, pooler-safe cursors
    pg = resolve_databases(
        {"DATABASE_URL": "postgresql://user:pass@ep-demo.us-east-2.aws.neon.tech/neondb?sslmode=require"},
        base_dir=base_dir,
        debug=False,
    )
    assert pg["default"]["ENGINE"] == "django.db.backends.postgresql"
    assert pg["default"]["CONN_MAX_AGE"] == 0
    assert pg["default"]["DISABLE_SERVER_SIDE_CURSORS"] is True
    assert pg["default"]["OPTIONS"]["sslmode"] == "require"


def test_settings_debug_secret_hosts_and_cors_for_vercel():
    # Vercel defaults DEBUG to False and rejects missing or placeholder SECRET_KEY
    with pytest.raises(ImproperlyConfigured):
        resolve_debug_and_secret({"VERCEL": "1"})

    with pytest.raises(ImproperlyConfigured):
        resolve_debug_and_secret(
            {"DJANGO_DEBUG": "False", "DJANGO_SECRET_KEY": "replace-with-secure-random-secret-key"}
        )

    debug, secret = resolve_debug_and_secret(
        {"VERCEL": "1", "DJANGO_SECRET_KEY": "strong-production-secret-key-example"}
    )
    assert debug is False
    assert secret == "strong-production-secret-key-example"

    hosts = resolve_allowed_hosts({"VERCEL": "1"})
    assert ".vercel.app" in hosts

    cors_origins, cors_regexes, csrf_origins = resolve_cors_and_csrf(
        {"VERCEL": "1", "CORS_ALLOWED_ORIGINS": "https://spotter-web.vercel.app/"},
        debug=False,
    )
    assert cors_origins == ["https://spotter-web.vercel.app"]
    assert any("vercel" in rx for rx in cors_regexes)
    assert "https://*.vercel.app" in csrf_origins


@pytest.mark.django_db
@override_settings(DEBUG=False, ALLOWED_HOSTS=["testserver", ".vercel.app"])
def test_api_endpoints_work_in_production_debug_false_mode():
    client = APIClient()

    root_health = client.get("/")
    assert root_health.status_code == 200
    assert root_health.json()["status"] == "ok"

    health = client.get("/api/health/")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    scenarios = client.get("/api/demo-scenarios/")
    assert scenarios.status_code == 200
    assert len(scenarios.json()["scenarios"]) >= 4

    created = client.post(
        "/api/routes/analyze/",
        {
            "departure_datetime": "2026-12-16T12:00:00Z",
            "truck_load_weight_lbs": 36000,
            "checkpoint_interval_miles": 50,
            "forecast_offset_hours": 0,
            "mode": "demo",
            "demo_scenario_id": "seattle_salt_lake",
        },
        format="json",
    )
    assert created.status_code == 200
    analysis_id = created.json()["analysis_id"]

    shifted_48 = client.get(f"/api/analyses/{analysis_id}/?offset_hours=48")
    assert shifted_48.status_code == 200
    assert shifted_48.json()["forecast_offset_hours"] == 48
