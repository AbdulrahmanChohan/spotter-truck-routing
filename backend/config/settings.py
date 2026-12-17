import os
from pathlib import Path
import sys
from typing import Any, Mapping

import dj_database_url
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

_DEV_FALLBACK_SECRET = "dev-insecure-local-key-change-in-prod-x9q2"


def _env_bool(env: Mapping[str, str], name: str, default: bool) -> bool:
    raw = env.get(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in ("true", "1", "yes")


def is_vercel_env(env: Mapping[str, str]) -> bool:
    return bool(env.get("VERCEL", "").strip())


def resolve_debug_and_secret(env: Mapping[str, str]) -> tuple[bool, str]:
    """
    Resolve DEBUG and SECRET_KEY from environment.
    Defaults DEBUG to False when running on Vercel/Render/production and strictly
    requires a non-placeholder DJANGO_SECRET_KEY whenever DEBUG is False.
    """
    in_hosted_prod = (
        is_vercel_env(env)
        or bool(env.get("RENDER", "").strip())
        or env.get("DJANGO_ENV", "").strip().lower() == "production"
    )
    debug = _env_bool(env, "DJANGO_DEBUG", default=not in_hosted_prod)
    secret_env = env.get("DJANGO_SECRET_KEY", "").strip()

    if not debug:
        if (
            not secret_env
            or secret_env.startswith("dev-insecure")
            or secret_env == "replace-with-secure-random-secret-key"
        ):
            raise ImproperlyConfigured(
                "DJANGO_SECRET_KEY must be configured with a strong non-default value when DJANGO_DEBUG is False."
            )
        return debug, secret_env

    return debug, secret_env or _DEV_FALLBACK_SECRET


def resolve_allowed_hosts(env: Mapping[str, str]) -> list[str]:
    raw_hosts = env.get("DJANGO_ALLOWED_HOSTS", "").strip()
    hosts = [h.strip() for h in raw_hosts.split(",") if h.strip()] if raw_hosts else ["localhost", "127.0.0.1", "[::1]"]
    if is_vercel_env(env) and ".vercel.app" not in hosts and "*" not in hosts:
        hosts.append(".vercel.app")
    return hosts


def resolve_databases(env: Mapping[str, str], base_dir: Path, debug: bool) -> dict[str, dict[str, Any]]:
    """
    Configure persistent Postgres from DATABASE_URL (serverless pooler-safe),
    falling back to local SQLite in dev or ephemeral /tmp/db.sqlite3 on Vercel.
    """
    db_url = env.get("DATABASE_URL", "").strip()
    if db_url:
        is_local_db = "localhost" in db_url or "127.0.0.1" in db_url
        db_cfg = dj_database_url.parse(
            db_url,
            conn_max_age=0,
            ssl_require=(not debug and not is_local_db),
        )
        if "postgresql" in db_cfg.get("ENGINE", "") or "postgis" in db_cfg.get("ENGINE", ""):
            db_cfg["DISABLE_SERVER_SIDE_CURSORS"] = True
            db_cfg["CONN_HEALTH_CHECKS"] = False
        return {"default": db_cfg}

    if is_vercel_env(env):
        # Ephemeral fallback only; persistent RouteAnalysisSnapshot history requires DATABASE_URL.
        return {
            "default": {
                "ENGINE": "django.db.backends.sqlite3",
                "NAME": Path("/tmp/db.sqlite3"),
            }
        }

    return {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": base_dir / "db.sqlite3",
        }
    }


def resolve_cors_and_csrf(
    env: Mapping[str, str], debug: bool
) -> tuple[list[str], list[str], list[str]]:
    cors_origins = [
        origin.strip().rstrip("/")
        for origin in env.get(
            "CORS_ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
        ).split(",")
        if origin.strip()
    ]

    default_regexes = (
        r"^https://[a-zA-Z0-9-]+\.vercel\.app$"
        if (is_vercel_env(env) or not debug)
        else ""
    )
    raw_regexes = env.get("CORS_ALLOWED_ORIGIN_REGEXES", default_regexes)
    cors_regexes = [r.strip() for r in raw_regexes.split(",") if r.strip()]

    default_csrf = (
        "https://*.vercel.app"
        if is_vercel_env(env)
        else "http://localhost:5173,http://127.0.0.1:5173"
    )
    csrf_origins = [
        origin.strip().rstrip("/")
        for origin in env.get("CSRF_TRUSTED_ORIGINS", default_csrf).split(",")
        if origin.strip()
    ]
    return cors_origins, cors_regexes, csrf_origins


IS_VERCEL = is_vercel_env(os.environ)
IS_RENDER = bool(os.environ.get("RENDER", "").strip())
RUNNING_TESTS = "pytest" in sys.modules or (len(sys.argv) > 1 and sys.argv[1] == "test")

DEBUG, SECRET_KEY = resolve_debug_and_secret(os.environ)
ALLOWED_HOSTS = resolve_allowed_hosts(os.environ)
DATABASES = resolve_databases(os.environ, BASE_DIR, DEBUG)
CORS_ALLOWED_ORIGINS, CORS_ALLOWED_ORIGIN_REGEXES, CSRF_TRUSTED_ORIGINS = resolve_cors_and_csrf(
    os.environ, DEBUG
)

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "django.contrib.staticfiles",
    "rest_framework",
    "corsheaders",
    "routing",
    "weather",
    "risk_engine",
    "recommendations",
    "api",
]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "spotter-weather-cache",
    }
}

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedStaticFilesStorage",
    },
}

# Reverse-proxy & HTTPS security settings for Vercel / Render edge termination
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
USE_X_FORWARDED_HOST = True
if not DEBUG:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    X_FRAME_OPTIONS = "DENY"
    SECURE_SSL_REDIRECT = _env_bool(
        os.environ,
        "DJANGO_SECURE_SSL_REDIRECT",
        default=(not RUNNING_TESTS and (IS_VERCEL or IS_RENDER)),
    )
    SECURE_HSTS_SECONDS = 31536000 if not RUNNING_TESTS else 0
    SECURE_HSTS_INCLUDE_SUBDOMAINS = not RUNNING_TESTS
else:
    SECURE_SSL_REDIRECT = False

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.AllowAny",
    ],
    "UNAUTHENTICATED_USER": None,
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {
            "format": "[%(asctime)s] %(levelname)s %(name)s: %(message)s",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "standard",
        },
    },
    "loggers": {
        "routing": {"handlers": ["console"], "level": "INFO"},
        "weather": {"handlers": ["console"], "level": "INFO"},
        "api": {"handlers": ["console"], "level": "INFO"},
    },
}

# External API Configuration (never hardcode keys)
ROUTING_PROVIDER = os.environ.get("ROUTING_PROVIDER", "auto").strip().lower()
HERE_API_KEY = os.environ.get("HERE_API_KEY", "").strip()
ORS_API_KEY = os.environ.get("ORS_API_KEY", "").strip()
OPEN_METEO_BASE_URL = os.environ.get(
    "OPEN_METEO_BASE_URL", "https://api.open-meteo.com/v1/forecast"
).strip()
HTTP_TIMEOUT_SECONDS = float(os.environ.get("HTTP_TIMEOUT_SECONDS", "15"))
WEATHER_CACHE_TTL_SECONDS = int(os.environ.get("WEATHER_CACHE_TTL_SECONDS", "900"))
