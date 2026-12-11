import os
from pathlib import Path

import dj_database_url

BASE_DIR = Path(__file__).resolve().parent.parent
DEBUG = os.getenv("DJANGO_DEBUG", "false").lower() == "true"
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY")
if not SECRET_KEY:
    if not DEBUG:
        raise RuntimeError("DJANGO_SECRET_KEY must be configured when DJANGO_DEBUG is false.")
    SECRET_KEY = "local-development-only-insecure-key"
ALLOWED_HOSTS = [
    host.strip()
    for host in os.getenv("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
    if host.strip()
]
SOCIAL_TOKEN_ENCRYPTION_KEY = os.getenv("SOCIAL_TOKEN_ENCRYPTION_KEY", "")
if not DEBUG:
    if len(SECRET_KEY) < 50 or SECRET_KEY == "local-development-only-insecure-key":
        raise RuntimeError("Configure a unique DJANGO_SECRET_KEY of at least 50 characters in production.")
    if not SOCIAL_TOKEN_ENCRYPTION_KEY.strip():
        raise RuntimeError("SOCIAL_TOKEN_ENCRYPTION_KEY must be configured in production.")

INSTALLED_APPS = [
    "django.contrib.admin", "django.contrib.auth", "django.contrib.contenttypes",
    "django.contrib.sessions", "django.contrib.messages", "django.contrib.staticfiles",
    "rest_framework", "corsheaders", "core",
    "social_apps.accounts.apps.AccountsConfig",
    "social_apps.publishing.apps.PublishingConfig",
    "social_apps.media_library.apps.MediaLibraryConfig",
    "social_apps.inbox.apps.InboxConfig",
    "social_apps.analytics.apps.AnalyticsConfig",
    "social_apps.agent.apps.AgentConfig",
    "platforms.facebook.apps.FacebookConfig",
    "platforms.instagram.apps.InstagramConfig",
    "platforms.linkedin.apps.LinkedinConfig",
    "platforms.youtube.apps.YoutubeConfig",
    "platforms.x.apps.XConfig",
    "platforms.tiktok.apps.TiktokConfig",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware", "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware", "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware", "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware", "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "social_agent.urls"
TEMPLATES = [{"BACKEND": "django.template.backends.django.DjangoTemplates","DIRS":[],"APP_DIRS":True,"OPTIONS":{"context_processors":["django.template.context_processors.request","django.contrib.auth.context_processors.auth","django.contrib.messages.context_processors.messages"]}}]
WSGI_APPLICATION = "social_agent.wsgi.application"
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
if not DEBUG and not DATABASE_URL:
    raise RuntimeError("DATABASE_URL must point to PostgreSQL in production.")
DATABASES = {
    "default": dj_database_url.parse(
        DATABASE_URL or f"sqlite:///{BASE_DIR / 'db.sqlite3'}",
    )
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME":"django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME":"django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME":"django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME":"django.contrib.auth.password_validation.NumericPasswordValidator"},
]
LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True
STATIC_URL="/static/"
MEDIA_URL="/media/"
MEDIA_ROOT=BASE_DIR / "media"
DEFAULT_AUTO_FIELD="django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": "60/hour",
        "user": "1200/hour",
        "login": "5/minute",
        "agent": "20/minute",
        "analytics": "10/minute",
        "publication": "20/minute",
    },
}
CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CSRF_TRUSTED_ORIGINS",
        "http://localhost" if DEBUG else "",
    ).split(",")
    if origin.strip()
]
CORS_ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ALLOWED_ORIGINS",
        "http://localhost" if DEBUG else "",
    ).split(",")
    if origin.strip()
]
if not DEBUG:
    if not os.getenv("DJANGO_ALLOWED_HOSTS", "").strip():
        raise RuntimeError("Set explicit DJANGO_ALLOWED_HOSTS values in production.")
    if DATABASES["default"]["ENGINE"] != "django.db.backends.postgresql":
        raise RuntimeError("DATABASE_URL must use PostgreSQL in production.")
    if not DATABASES["default"]["PASSWORD"] or DATABASES["default"]["PASSWORD"] in {
        "local-only",
        "change-me-for-local-only",
    }:
        raise RuntimeError("Configure a non-placeholder PostgreSQL password in production.")
    if not ALLOWED_HOSTS or "*" in ALLOWED_HOSTS:
        raise RuntimeError("Set explicit DJANGO_ALLOWED_HOSTS values in production.")
    if not CSRF_TRUSTED_ORIGINS or any(
        not origin.startswith("https://") for origin in CSRF_TRUSTED_ORIGINS
    ):
        raise RuntimeError("Set HTTPS-only CSRF_TRUSTED_ORIGINS values in production.")
    if any(not origin.startswith("https://") for origin in CORS_ALLOWED_ORIGINS):
        raise RuntimeError("CORS_ALLOWED_ORIGINS must use HTTPS in production.")
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
SECURE_SSL_REDIRECT = not DEBUG
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_HSTS_SECONDS = 0 if DEBUG else 31_536_000
SECURE_HSTS_INCLUDE_SUBDOMAINS = (
    os.getenv("DJANGO_HSTS_INCLUDE_SUBDOMAINS", "false").lower() == "true"
)
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"

CACHE_URL = os.getenv("CACHE_URL", "").strip()
if CACHE_URL:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": CACHE_URL,
        }
    }
elif not DEBUG:
    raise RuntimeError("CACHE_URL must point to Redis in production for shared rate limits.")

CELERY_BROKER_URL = os.getenv("CELERY_BROKER_URL", "redis://localhost:6379/0")
CELERY_RESULT_BACKEND = os.getenv("CELERY_RESULT_BACKEND", "redis://localhost:6379/0")
CELERY_TIMEZONE = "UTC"
CELERY_TASK_TRACK_STARTED = True
INTEGRATION_RETURN_URL = os.getenv("INTEGRATION_RETURN_URL", "http://localhost:8081/")
META_GRAPH_VERSION = os.getenv("META_GRAPH_VERSION", "v27.0")
LINKEDIN_API_VERSION = os.getenv("LINKEDIN_API_VERSION", "202611")

if os.getenv("SENTRY_DSN"):
    from urllib.parse import urlsplit, urlunsplit

    import sentry_sdk
    from sentry_sdk.integrations.celery import CeleryIntegration
    from sentry_sdk.integrations.django import DjangoIntegration

    def scrub_sensitive_request_data(event, hint):
        request = event.get("request", {})
        url = request.get("url", "") if isinstance(request, dict) else ""
        if isinstance(request, dict):
            if isinstance(url, str):
                parts = urlsplit(url)
                request["url"] = urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))
            request.pop("query_string", None)
            request.pop("data", None)
            request.pop("cookies", None)
            headers = request.get("headers")
            if isinstance(headers, dict):
                for key in list(headers):
                    if key.lower() in {"authorization", "cookie", "x-csrftoken"}:
                        headers.pop(key, None)
        return event

    sentry_sdk.init(
        dsn=os.environ["SENTRY_DSN"],
        traces_sample_rate=float(os.getenv("SENTRY_TRACES_SAMPLE_RATE", "0.1")),
        auto_enabling_integrations=False,
        integrations=[DjangoIntegration(), CeleryIntegration()],
        before_send=scrub_sensitive_request_data,
        send_default_pii=False,
    )