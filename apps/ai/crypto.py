"""AES-256-GCM encryption for provider keys. The master key lives only in the environment."""
import base64
import hashlib
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


def _master():
    raw = settings.PRTHUB_MASTER_KEY
    if not raw:
        raise ImproperlyConfigured("PRTHUB_MASTER_KEY is not set; provider keys cannot be stored.")
    key = base64.urlsafe_b64decode(raw)
    if len(key) != 32:
        raise ImproperlyConfigured("PRTHUB_MASTER_KEY must decode to 32 bytes.")
    return key


def encrypt(secret, aad):
    nonce = os.urandom(12)
    ct = AESGCM(_master()).encrypt(nonce, secret.encode("utf-8"), aad.encode("utf-8"))
    return ct, nonce


def decrypt(ciphertext, nonce, aad):
    return AESGCM(_master()).decrypt(bytes(nonce), bytes(ciphertext), aad.encode("utf-8")).decode("utf-8")


def key_fingerprint(secret):
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()[:12]
