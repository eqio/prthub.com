from .base import *  # noqa: F401,F403
from .base import env, env_bool

DEBUG = False
if SECRET_KEY.startswith("dev-only"):  # noqa: F405
    raise RuntimeError("Set DJANGO_SECRET_KEY for production settings")
SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", True)
SESSION_COOKIE_SECURE = env_bool("DJANGO_SECURE_COOKIES", True)
CSRF_COOKIE_SECURE = env_bool("DJANGO_SECURE_COOKIES", True)
SECURE_HSTS_SECONDS = int(env("DJANGO_HSTS_SECONDS", "31536000"))
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = False
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https") if env_bool("DJANGO_BEHIND_PROXY", False) else None
# The Next.js server calls the API on 127.0.0.1:8001; Node's fetch cannot override Host, so it sends
# X-Forwarded-Host instead. nginx overwrites that header for outside requests; ALLOWED_HOSTS still validates it.
USE_X_FORWARDED_HOST = env_bool("DJANGO_BEHIND_PROXY", False)
