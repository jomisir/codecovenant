"""Development settings. Never use these to serve real personal data."""

from .base import *  # noqa: F401,F403
from .base import env_bool

DEBUG = True
ALLOWED_HOSTS = ["*"]
CORS_ALLOW_ALL_ORIGINS = True

# Keep the console reachable on a laptop with a changing IP.
CONSOLE_ALLOWLIST_FAIL_OPEN_WHEN_EMPTY = True

EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"

if env_bool("USE_SQLITE", False):
    from .base import BASE_DIR

    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "jebena-dev.sqlite3",
        }
    }
