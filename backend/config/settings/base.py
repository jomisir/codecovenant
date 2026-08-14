"""
Jebena Link — base Django settings.

REGULATORY BOUNDARY (read before editing anything in this project)
------------------------------------------------------------------
Jebena Link runs two tracks that are deliberately kept apart in the data model,
in the permission matrix, and in the money flow:

  Track A — Investor introductions (NO MONEY).
      Accredited/self-attested investors discover startups through standardised
      disclosure and request an introduction. The platform never holds, routes,
      escrows, pools, or transfers investor capital, and never allocates equity.
      Everything financial happens off-platform between the two parties.
      Rationale: holding or routing investment capital, or intermediating
      securities, falls inside the Ethiopian Capital Market Authority perimeter
      (Capital Market Proclamation No. 1248/2021; Directive No. 1009/2024 names
      "Crowdfunding Intermediary" as a licensed category).

  Track B — Community crowdfunding (MONEY IS HELD).
      Members of the public contribute small amounts in ETB through Chapa to a
      published campaign. Contributions are collected into a platform-controlled
      account, held against the campaign, and disbursed to the beneficiary
      startup after an explicit admin approval. This track is REWARD/DONATION
      based: a contribution buys no share, no equity, no dividend, no profit
      share and no repayment right. That constraint is enforced in the schema
      (apps/campaigns/models.py) and in the rules engine (apps/scoring).

  Track B holds third-party funds and therefore requires, at minimum, an NBE
  payment-instrument-issuer/agent relationship through the licensed PSP (Chapa)
  and — depending on how ECMA reads the campaign — a crowdfunding intermediary
  licence. This build carries the boundary in code (no equity, no returns, no
  investor money) and documents the outstanding licences in docs/COMPLIANCE.md.
  Do not remove that document and do not add equity, dividends, profit-share or
  repayment to a campaign without licence sign-off.

Personal data is governed by Proclamation No. 1321/2024. Consent is per purpose
and withdrawable (apps/accounts.ConsentRecord); access to personal data is
audited (apps/security.AuditLog).
"""

from __future__ import annotations

import os
from datetime import timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent
PROJECT_ROOT = BASE_DIR.parent


def _load_dotenv() -> None:
    """Load .env from the repo root without requiring python-dotenv at runtime."""
    for candidate in (PROJECT_ROOT / ".env", BASE_DIR / ".env"):
        if not candidate.exists():
            continue
        for raw in candidate.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()


def env(key: str, default: str = "") -> str:
    return os.environ.get(key, default)


def env_bool(key: str, default: bool = False) -> bool:
    return env(key, str(default)).lower() in {"1", "true", "yes", "on"}


def env_list(key: str, default: str = "") -> list[str]:
    return [item.strip() for item in env(key, default).split(",") if item.strip()]


# --------------------------------------------------------------------------
# Core
# --------------------------------------------------------------------------
SECRET_KEY = env("DJANGO_SECRET_KEY", "dev-insecure-change-me-before-production")
DEBUG = env_bool("DJANGO_DEBUG", True)
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,0.0.0.0,testserver")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    # third party
    "rest_framework",
    "rest_framework_simplejwt",
    "corsheaders",
    "django_filters",
    # ------------------------------------------------------------------
    # Control plane — identity, tenancy and authorisation.
    #
    # These four apps are the security boundary and are loaded before any
    # feature app, because every feature app's permissions resolve through
    # them. Their tables live in `public`; per-organisation private schemas
    # are provisioned by apps.organisations.schemas and hold only the models
    # in apps/organisations/workspace.py.
    # ------------------------------------------------------------------
    "apps.identity",
    "apps.organisations",
    "apps.authorisation",
    "apps.verification",
    "apps.administration",
    "apps.audit",
    # ------------------------------------------------------------------
    # Feature plane.
    # ------------------------------------------------------------------
    "apps.accounts",
    "apps.tenancy",
    "apps.security",
    "apps.catalog",
    "apps.startups",
    "apps.disclosure",
    "apps.investors",
    "apps.intros",
    "apps.signals",
    "apps.moderation",
    "apps.campaigns",
    "apps.payments",
    "apps.scoring",
]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    # Jebena: order matters. Client IP is resolved first, then blocklist, then
    # rate limits, then the console allowlist, then tenant resolution.
    "apps.security.middleware.ClientIPMiddleware",
    "apps.security.middleware.IPBlocklistMiddleware",
    "apps.security.middleware.RateLimitMiddleware",
    "apps.security.middleware.ConsoleIPAllowlistMiddleware",
    "apps.tenancy.middleware.TenantMiddleware",
    # Resolves the ActorContext. Must run after authentication (it needs
    # request.user) and before any view, since every authorisation decision
    # downstream reads request.actor and nothing else.
    "apps.authorisation.middleware.ContextMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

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
            ],
        },
    },
]

# --------------------------------------------------------------------------
# Database — PostgreSQL. Data localisation gap is documented in COMPLIANCE.md.
# --------------------------------------------------------------------------
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env("POSTGRES_DB", "jebena"),
        "USER": env("POSTGRES_USER", "jebena"),
        "PASSWORD": env("POSTGRES_PASSWORD", "jebena_dev"),
        "HOST": env("POSTGRES_HOST", "127.0.0.1"),
        "PORT": env("POSTGRES_PORT", "5432"),
        "CONN_MAX_AGE": int(env("POSTGRES_CONN_MAX_AGE", "60")),
    }
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "accounts.User"

# Rate limiting and the IP-rule caches live here. LocMemCache is per-process, so
# a multi-worker deployment must point this at Redis or the limits are counted
# per worker rather than per cluster.
CACHES = {
    "default": (
        {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": env("REDIS_URL"),
        }
        if env("REDIS_URL")
        else {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "jebena-local",
        }
    )
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
     "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# --------------------------------------------------------------------------
# i18n — bilingual at the type level, not as a bolted-on translation layer.
# Timestamps are always UTC in the database; the UI renders Ethiopian calendar.
# --------------------------------------------------------------------------
LANGUAGE_CODE = "en"
LANGUAGES = [("en", "English"), ("am", "አማርኛ")]
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "media/"
MEDIA_ROOT = Path(env("MEDIA_ROOT", str(BASE_DIR / "media")))

# --------------------------------------------------------------------------
# DRF
# --------------------------------------------------------------------------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": ("rest_framework.permissions.IsAuthenticated",),
    "DEFAULT_FILTER_BACKENDS": (
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ),
    "DEFAULT_PAGINATION_CLASS": "apps.accounts.pagination.JebenaPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_RENDERER_CLASSES": ("rest_framework.renderers.JSONRenderer",),
    "EXCEPTION_HANDLER": "apps.accounts.exceptions.jebena_exception_handler",
    "DEFAULT_THROTTLE_RATES": {
        "anon": env("THROTTLE_ANON", "120/min"),
        "user": env("THROTTLE_USER", "600/min"),
        "signal": env("THROTTLE_SIGNAL", "30/min"),
        "intro": env("THROTTLE_INTRO", "20/hour"),
        "contribution": env("THROTTLE_CONTRIBUTION", "20/hour"),
    },
}

if DEBUG:
    REST_FRAMEWORK["DEFAULT_RENDERER_CLASSES"] = (
        "rest_framework.renderers.JSONRenderer",
        "rest_framework.renderers.BrowsableAPIRenderer",
    )

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=int(env("JWT_ACCESS_MINUTES", "60"))),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=int(env("JWT_REFRESH_DAYS", "7"))),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": False,
    "UPDATE_LAST_LOGIN": True,
    "AUTH_HEADER_TYPES": ("Bearer",),
    "TOKEN_OBTAIN_SERIALIZER": "apps.accounts.serializers.JebenaTokenObtainPairSerializer",
}

# --------------------------------------------------------------------------
# CORS — the Next.js BFF is the only browser-facing origin in production.
# --------------------------------------------------------------------------
CORS_ALLOWED_ORIGINS = env_list(
    "CORS_ALLOWED_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
)
CORS_ALLOW_CREDENTIALS = True
CSRF_TRUSTED_ORIGINS = env_list(
    "CSRF_TRUSTED_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
)

# --------------------------------------------------------------------------
# Security / IP access control
# --------------------------------------------------------------------------
# Number of reverse proxies in front of Django. The client IP is taken from
# X-Forwarded-For counting this many hops back from the right. Getting this
# wrong lets a caller spoof their IP past the allowlist, so it is explicit.
TRUSTED_PROXY_HOPS = int(env("TRUSTED_PROXY_HOPS", "1"))

# When True (default) a console role with NO allowlist entries at all is let
# through, so a fresh install is not locked out of its own admin. Set to False
# once the first allowlist entry exists — the rules engine warns about this.
CONSOLE_ALLOWLIST_FAIL_OPEN_WHEN_EMPTY = env_bool("CONSOLE_ALLOWLIST_FAIL_OPEN", True)

# Path prefixes that only console roles (superadmin/admin/moderator) may reach.
CONSOLE_PATH_PREFIXES = ["/api/v1/console/", "/django-admin/"]

LOGIN_FAILURE_BLOCK_THRESHOLD = int(env("LOGIN_FAILURE_BLOCK_THRESHOLD", "8"))
LOGIN_FAILURE_WINDOW_MINUTES = int(env("LOGIN_FAILURE_WINDOW_MINUTES", "15"))
LOGIN_FAILURE_BLOCK_MINUTES = int(env("LOGIN_FAILURE_BLOCK_MINUTES", "60"))

GEO_RESOLVER = env("GEO_RESOLVER", "apps.security.geo.StaticRangeGeoResolver")

SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"

# --------------------------------------------------------------------------
# Jebena domain configuration
# --------------------------------------------------------------------------
JEBENA = {
    # Track A — introductions. Hard off switch for anything money-shaped on the
    # investor side. The serializers assert on this; do not flip it to True.
    "INVESTOR_TRACK_HOLDS_FUNDS": False,
    # Track B — community crowdfunding.
    "CROWDFUNDING_ENABLED": env_bool("CROWDFUNDING_ENABLED", True),
    # A contribution buys no security. Enforced in campaigns/models.py.
    "CROWDFUNDING_MODEL": "reward_donation",
    # Investment (equity) crowdfunding. Off, and not a switch to flip casually.
    #
    # The conceptual architecture names investment crowdfunding as the eventual
    # model and excludes donation, reward and pre-order modes from product
    # scope. This build ships the opposite as the *operating* mode, because
    # equity crowdfunding in Ethiopia requires a Crowdfunding Intermediary
    # licence under Directive No. 1009/2024, which this platform does not hold.
    #
    # So the investment mode is present, representable and reviewable, and
    # refused at three layers until the licence exists: this flag, a check in
    # Campaign.clean(), and a CHECK constraint requiring every equity row to
    # name its authorisation. Read docs/COMPLIANCE.md before changing it.
    "INVESTMENT_CROWDFUNDING_ENABLED": env_bool("INVESTMENT_CROWDFUNDING_ENABLED", False),
    "CONTRIBUTION_MIN_BIRR": env("CONTRIBUTION_MIN_BIRR", "10.00"),
    "CONTRIBUTION_MAX_BIRR": env("CONTRIBUTION_MAX_BIRR", "50000.00"),
    "CAMPAIGN_MAX_TARGET_BIRR": env("CAMPAIGN_MAX_TARGET_BIRR", "5000000.00"),
    "PLATFORM_FEE_PERCENT": env("PLATFORM_FEE_PERCENT", "3.5"),
    # A campaign may only be disbursed by an admin, never automatically.
    "DISBURSEMENT_REQUIRES_ADMIN_APPROVAL": True,
    "READINESS_PUBLISH_THRESHOLD": int(env("READINESS_PUBLISH_THRESHOLD", "45")),
    "READINESS_CAMPAIGN_THRESHOLD": int(env("READINESS_CAMPAIGN_THRESHOLD", "70")),
    "POLICY_VERSION": env("POLICY_VERSION", "2026-08-13.v1"),
}

# --------------------------------------------------------------------------
# Chapa (licensed Ethiopian PSP) — Track B only.
# --------------------------------------------------------------------------
CHAPA = {
    "SECRET_KEY": env("CHAPA_SECRET_KEY", ""),
    "PUBLIC_KEY": env("CHAPA_PUBLIC_KEY", ""),
    "WEBHOOK_SECRET": env("CHAPA_WEBHOOK_SECRET", ""),
    "BASE_URL": env("CHAPA_BASE_URL", "https://api.chapa.co/v1"),
    "CURRENCY": "ETB",
    "CALLBACK_URL": env("CHAPA_CALLBACK_URL", "http://localhost:8000/api/v1/payments/chapa/webhook/"),
    "RETURN_URL": env("CHAPA_RETURN_URL", "http://localhost:3000/campaigns/thank-you"),
    "TIMEOUT_SECONDS": int(env("CHAPA_TIMEOUT_SECONDS", "20")),
    # With no secret key configured the client runs in sandbox mode: it produces
    # deterministic fake references so the whole flow is demonstrable offline.
    # It never silently fakes a payment when a real key IS present.
    "SANDBOX": env_bool("CHAPA_SANDBOX", not bool(env("CHAPA_SECRET_KEY", ""))),
}

FRONTEND_BASE_URL = env("FRONTEND_BASE_URL", "http://localhost:3000")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "jebena": {"format": "[{asctime}] {levelname} {name}: {message}", "style": "{"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "jebena"},
    },
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", "INFO")},
    "loggers": {
        "jebena.audit": {"handlers": ["console"], "level": "INFO", "propagate": False},
        "jebena.payments": {"handlers": ["console"], "level": "INFO", "propagate": False},
        "jebena.security": {"handlers": ["console"], "level": "INFO", "propagate": False},
    },
}
