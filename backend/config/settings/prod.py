"""
Production settings.

Data localisation (Proclamation No. 1321/2024) requires personal data collected
in Ethiopia to be stored on servers in Ethiopia. Point POSTGRES_HOST and the
media storage at Ethiopian-hosted infrastructure before serving real users; see
docs/COMPLIANCE.md for the disclosed gap and remediation plan.
"""

from .base import *  # noqa: F401,F403
from .base import env, env_bool, env_list

DEBUG = False
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS")

SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", True)
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_HSTS_SECONDS = int(env("SECURE_HSTS_SECONDS", "31536000"))
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True

# In production an empty allowlist must lock the console, not open it.
CONSOLE_ALLOWLIST_FAIL_OPEN_WHEN_EMPTY = env_bool("CONSOLE_ALLOWLIST_FAIL_OPEN", False)

if SECRET_KEY.startswith("dev-insecure"):  # noqa: F405
    raise RuntimeError("DJANGO_SECRET_KEY must be set to a real secret in production.")
