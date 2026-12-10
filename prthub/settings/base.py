import os
from pathlib import Path
from urllib.parse import urlparse

from prthub import launch

BASE_DIR = Path(__file__).resolve().parent.parent.parent


def env(name, default=None):
    return os.environ.get(name, default)


def env_bool(name, default=False):
    return str(env(name, default)).lower() in {"1", "true", "yes", "on"}


SECRET_KEY = env("DJANGO_SECRET_KEY", "dev-only-insecure-key-change-me")
DEBUG = env_bool("DJANGO_DEBUG", False)
ALLOWED_HOSTS = [h.strip() for h in env("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()]
CSRF_TRUSTED_ORIGINS = [o.strip() for o in env("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if o.strip()]
SITE_URL = env("PRTHUB_SITE_URL", "http://localhost:8000").rstrip("/")

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    "django.contrib.sitemaps",
    "django_htmx",
    "procrastinate.contrib.django",
    "apps.core",
    "apps.accounts",
    "apps.taxonomy",
    "apps.library",
    "apps.favorites",
    "apps.composer",
    "apps.clipboard",
    "apps.search",
    "apps.ai",
    "apps.jobs",
    "apps.publishing",
    "apps.manage",
    "apps.api",
    "apps.analytics",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "apps.core.middleware.SecurityHeadersMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.analytics.middleware.AnalyticsMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django_htmx.middleware.HtmxMiddleware",
    "apps.core.middleware.PrivateCacheMiddleware",
]

ROOT_URLCONF = "prthub.urls"
WSGI_APPLICATION = "prthub.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.core.context_processors.prthub",
            ],
        },
    }
]


def _db_from_url(url):
    u = urlparse(url)
    return {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": u.path.lstrip("/"),
        "USER": u.username or "",
        "PASSWORD": u.password or "",
        "HOST": u.hostname or "",
        "PORT": str(u.port or 5432),
        "CONN_MAX_AGE": 60,
        "CONN_HEALTH_CHECKS": True,
    }


DATABASES = {"default": _db_from_url(env("DATABASE_URL", "postgres://prthub:prthub@127.0.0.1:5433/prthub"))}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "accounts.User"

CACHES = {
    "default": {"BACKEND": "django.core.cache.backends.db.DatabaseCache", "LOCATION": "prthub_cache"}
}

PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "library:home"
LOGOUT_REDIRECT_URL = "library:home"

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = 60 * 60 * 24 * 14
CSRF_COOKIE_SAMESITE = "Lax"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
X_FRAME_OPTIONS = "DENY"

LANGUAGE_CODE = launch.DEFAULT_LOCALE
LANGUAGES = [(code, name) for _, code, name, _ in launch.LAUNCH_LOCALES]
LANGUAGES_BIDI = sorted(launch.RTL_LOCALES)
LOCALE_PATHS = [BASE_DIR / "locale"]
USE_I18N = True
USE_TZ = True
TIME_ZONE = "UTC"

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

EMAIL_BACKEND = env("DJANGO_EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")
DEFAULT_FROM_EMAIL = env("DJANGO_DEFAULT_FROM_EMAIL", "PRTHub <no-reply@prthub.com>")

# Provider-key encryption master key (32 bytes, urlsafe base64). Never stored in the database.
PRTHUB_MASTER_KEY = env("PRTHUB_MASTER_KEY", "")
# Optional: provider key supplied by the deployment environment instead of the admin form.
OPENAI_API_KEY_ENV = env("OPENAI_API_KEY", "")
OPENAI_BASE_URL = env("OPENAI_BASE_URL", "https://api.openai.com/v1")
# Explicit test double switch; only honoured by prthub.settings.test.
PRTHUB_AI_TEST_DOUBLE = False

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {"redact": {"()": "apps.core.logging.RedactingFilter"}},
    "formatters": {"plain": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "filters": ["redact"], "formatter": "plain"}},
    "root": {"handlers": ["console"], "level": env("PRTHUB_LOG_LEVEL", "INFO")},
    "loggers": {"httpx": {"level": "WARNING"}, "openai": {"level": "WARNING"},
                "procrastinate": {"level": "WARNING"}},
}

# Per-session usage log (apps.analytics): requests, record changes, client events. No content is stored.
ANALYTICS_ENABLED = env_bool("PRTHUB_ANALYTICS", True)
ANALYTICS_SESSION_IDLE_MINUTES = 30
# R13 measurement. MODE: "full" (pseudonymous sessions + product events), "aggregate" (no browser ids or events,
# only service counters) or "off". Visitors who send Global Privacy Control (or DNT when honoured) or opt out are
# measured as "aggregate".
ANALYTICS_MODE = env("PRTHUB_ANALYTICS_MODE", "full")
ANALYTICS_HONOR_DNT = env_bool("PRTHUB_ANALYTICS_HONOR_DNT", True)
ANALYTICS_TZ = env("PRTHUB_ANALYTICS_TZ", "Asia/Shanghai")          # IANA reporting timezone
ANALYTICS_RETENTION_DAYS = int(env("PRTHUB_ANALYTICS_RETENTION_DAYS", "90"))        # pseudonymous events/sessions
ANALYTICS_REQUEST_RETENTION_DAYS = int(env("PRTHUB_ANALYTICS_REQUEST_RETENTION_DAYS", "7"))  # request samples
ANALYTICS_AGGREGATE_RETENTION_DAYS = int(env("PRTHUB_ANALYTICS_AGGREGATE_RETENTION_DAYS", "396"))  # ~13 months
ANALYTICS_MIN_COHORT = int(env("PRTHUB_ANALYTICS_MIN_COHORT", "5"))  # small-cell suppression in breakdowns
ANALYTICS_CAMPAIGNS = [c for c in env("PRTHUB_ANALYTICS_CAMPAIGNS", "").lower().split(",") if c]
ANALYTICS_INTERNAL_NETS = [n for n in env("PRTHUB_ANALYTICS_INTERNAL_NETS", "").split(",") if n]
ANALYTICS_SITE_HOST = env("PRTHUB_ANALYTICS_SITE_HOST", "prthub.com")
ANALYTICS_TRUST_PROXY = env_bool("DJANGO_BEHIND_PROXY", False)
