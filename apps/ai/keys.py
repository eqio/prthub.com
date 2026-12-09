from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.core.audit import audit

from . import crypto
from .models import ProviderKey


def _aad(provider, key_id):
    return f"prthub:provider-key:{provider}:{key_id}"


@transaction.atomic
def store_key(provider, label, secret, user, activate=True, rotated_from=None, request=None):
    secret = secret.strip()
    if len(secret) < 8:
        raise ValueError("Key too short")
    pk = ProviderKey.objects.create(provider=provider, label=label, ciphertext=b"", nonce=b"",
                                    last4=secret[-4:], fingerprint=crypto.key_fingerprint(secret),
                                    created_by=user, rotated_from=rotated_from, enabled=True)
    ct, nonce = crypto.encrypt(secret, _aad(provider, pk.pk))
    pk.ciphertext, pk.nonce = ct, nonce
    pk.save(update_fields=["ciphertext", "nonce"])
    if activate:
        select_key(pk, user, request=request, _audit=False)
    audit(user, "provider_key.store", pk, request=request, provider=provider, masked=pk.masked,
          activated=activate)
    return pk


@transaction.atomic
def rotate_key(old, new_secret, user, request=None):
    new = store_key(old.provider, old.label, new_secret, user, activate=True, rotated_from=old, request=request)
    ProviderKey.objects.filter(pk=old.pk).update(enabled=False, is_active=False)
    audit(user, "provider_key.rotate", new, request=request, old=old.masked, new=new.masked)
    return new


@transaction.atomic
def select_key(key, user, request=None, _audit=True):
    ProviderKey.objects.filter(provider=key.provider).update(is_active=False)
    ProviderKey.objects.filter(pk=key.pk).update(is_active=True, enabled=True)
    if _audit:
        audit(user, "provider_key.select", key, request=request, masked=key.masked)


def set_enabled(key, enabled, user, request=None):
    ProviderKey.objects.filter(pk=key.pk).update(enabled=enabled, is_active=key.is_active and enabled)
    audit(user, "provider_key.enable" if enabled else "provider_key.disable", key, request=request,
          masked=key.masked)


def active_secret(provider="openai"):
    """The selected, enabled key; falls back to the deployment environment."""
    key = ProviderKey.objects.filter(provider=provider, is_active=True, enabled=True).first()
    if key is not None:
        return crypto.decrypt(key.ciphertext, key.nonce, _aad(provider, key.pk))
    if provider == "openai" and settings.OPENAI_API_KEY_ENV:
        return settings.OPENAI_API_KEY_ENV
    return None


def secret_for(key):
    return crypto.decrypt(key.ciphertext, key.nonce, _aad(key.provider, key.pk))


def record_test(key, ok, message):
    ProviderKey.objects.filter(pk=key.pk).update(last_test_at=timezone.now(), last_test_ok=ok,
                                                 last_test_message=message[:200])
