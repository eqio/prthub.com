import hashlib
import secrets

from django.utils import translation
from django.urls import reverse

ALPHABET = "23456789abcdefghjkmnpqrstuvwxyz"


def new_public_id(length=10):
    return "".join(secrets.choice(ALPHABET) for _ in range(length))


def sha256(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def fingerprint(*parts):
    h = hashlib.sha256()
    for p in parts:
        h.update(repr(p).encode("utf-8"))
        h.update(b"\x1f")
    return h.hexdigest()


def locale_reverse(name, locale, *args, **kwargs):
    with translation.override(locale):
        return reverse(name, args=args, kwargs=kwargs or None)


def first_line_title(text, limit=80):
    for line in (text or "").splitlines():
        s = line.strip()
        if s:
            return s[:limit]
    return ""
