"""Settings used only while building the image (compilemessages / collectstatic)."""
from .base import *  # noqa: F401,F403

SECRET_KEY = "build-only"
