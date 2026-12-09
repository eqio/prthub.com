"""Explicit test configuration: the only place the AI test double is enabled."""
from .dev import *  # noqa: F401,F403

DEBUG = False
PRTHUB_AI_TEST_DOUBLE = True
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
PRTHUB_MASTER_KEY = "dGVzdC1tYXN0ZXIta2V5LTMyLWJ5dGVzLWxvbmctISE="  # test-only
