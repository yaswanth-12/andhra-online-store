"""Django settings for the Andhra Online Store.

All secrets and environment-specific values come from environment variables
(see .env.example). Defaults are safe for local development only.
"""
from pathlib import Path
import os

import dj_database_url
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def env_bool(name, default=False):
    return os.environ.get(name, str(default)).lower() in ("1", "true", "yes", "on")


SECRET_KEY = os.environ.get("SECRET_KEY", "dev-insecure-change-me")
DEBUG = env_bool("DEBUG", True)
if not DEBUG and SECRET_KEY in ("dev-insecure-change-me", "change-me-to-a-long-random-string", ""):
    from django.core.exceptions import ImproperlyConfigured

    raise ImproperlyConfigured("Set SECRET_KEY in .env to a long random value before running with DEBUG=false.")
ALLOWED_HOSTS = [h.strip() for h in os.environ.get("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()]
CSRF_TRUSTED_ORIGINS = [o.strip() for o in os.environ.get("CSRF_TRUSTED_ORIGINS", "").split(",") if o.strip()]
SITE_URL = os.environ.get("SITE_URL", "http://localhost:8000").rstrip("/")

INSTALLED_APPS = [
    "django.forms",  # lets templates/ override form widget templates (see FORM_RENDERER)
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "core",
    "locations",
    "catalog",
    "accounts",
    "orders",
    "logistics",
    "content",
    "backoffice",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "core.middleware.SecurityHeadersMiddleware",
    "core.middleware.AuditUserMiddleware",
]

ROOT_URLCONF = "config.urls"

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
                "core.context_processors.store",
                "core.context_processors.csp",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# PostgreSQL in production via DATABASE_URL; SQLite fallback for quick local runs.
# The SQLite fallback is set as a path, not a URL, so Windows drive letters work.
if os.environ.get("DATABASE_URL"):
    DATABASES = {"default": dj_database_url.config(conn_max_age=600)}
else:
    # SQLite has no row locks: IMMEDIATE makes each transaction take the write lock at its start,
    # so two checkouts for the last units still take turns. Use PostgreSQL in production.
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3",
                             "OPTIONS": {"transaction_mode": "IMMEDIATE", "timeout": 20}}}

AUTH_USER_MODEL = "accounts.User"
AUTHENTICATION_BACKENDS = [
    "accounts.backends.EmailOrPhoneBackend",
]
LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "accounts:dashboard"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-in"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "media/"
MEDIA_ROOT = Path(os.environ.get("MEDIA_ROOT", BASE_DIR / "media"))
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"
        if not DEBUG
        else "django.contrib.staticfiles.storage.StaticFilesStorage"
    },
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Sessions last 30 days so the chosen PIN code survives between visits.
SESSION_COOKIE_AGE = 60 * 60 * 24 * 30

# --- Email (transactional provider via SMTP in production) ---
EMAIL_BACKEND = os.environ.get("EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")
EMAIL_HOST = os.environ.get("EMAIL_HOST", "")
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", True)
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "Andhra Online Store <orders@example.com>")

# --- SMS for phone OTP (optional; "console" logs the code in development) ---
SMS_BACKEND = os.environ.get("SMS_BACKEND", "console")

# --- Payment gateway ---
# "mock" runs a local simulated gateway (development and tests only).
# "razorpay" uses Razorpay Checkout + webhooks (requires keys below).
PAYMENT_GATEWAY = os.environ.get("PAYMENT_GATEWAY", "mock")
RAZORPAY_KEY_ID = os.environ.get("RAZORPAY_KEY_ID", "")
RAZORPAY_KEY_SECRET = os.environ.get("RAZORPAY_KEY_SECRET", "")
RAZORPAY_WEBHOOK_SECRET = os.environ.get("RAZORPAY_WEBHOOK_SECRET", "")
MOCK_WEBHOOK_SECRET = os.environ.get("MOCK_WEBHOOK_SECRET", "mock-webhook-secret")

# Send only our origin (never the page path) to other sites. Map tile servers such as
# OpenStreetMap's require a Referer, and Django's default "same-origin" sends none.
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"

# Map background tiles (open item 8). The provider is chosen in back-office Settings;
# keyed providers read their key from here so it stays out of the database.
MAP_TILES_API_KEY = os.environ.get("MAP_TILES_API_KEY", "")

# --- Security hardening (C3) ---
# Always on, including local development:
SESSION_COOKIE_HTTPONLY = True      # page scripts cannot read the session cookie
SESSION_COOKIE_SAMESITE = "Lax"     # not sent on cross-site POSTs, so other sites cannot act as the customer
CSRF_COOKIE_HTTPONLY = True         # scripts read the token from the page (<meta name="csrf-token">), not the cookie
CSRF_COOKIE_SAMESITE = "Lax"
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"

# "Secure" cookies need HTTPS. They are on whenever DEBUG is off; set COOKIE_SECURE=false only to test a
# production-style build over plain http on your own machine.
_secure = env_bool("COOKIE_SECURE", not DEBUG)
SESSION_COOKIE_SECURE = _secure
CSRF_COOKIE_SECURE = _secure

if not DEBUG:
    SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", True)
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_HSTS_SECONDS = int(os.environ.get("SECURE_HSTS_SECONDS", 60 * 60 * 24 * 365))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True

# Content-Security-Policy: "enforce" (default), "report-only" (log violations, block nothing) or "off".
CSP_MODE = os.environ.get("CSP_MODE", "enforce").lower()

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": os.environ.get("LOG_LEVEL", "INFO")},
    # Django's own messages go to the console once (by default they also reach the root logger,
    # which printed every warning twice).
    "loggers": {"django": {"handlers": ["console"], "level": os.environ.get("LOG_LEVEL", "INFO"), "propagate": False}},
}

# Widget templates can be overridden from the project templates folder (used for the password field in Staff and roles).
FORM_RENDERER = "django.forms.renderers.TemplatesSetting"
