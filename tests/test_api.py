"""API v1: public reads respect access gates and language; writes need session + CSRF."""
import json

import pytest
from django.test import Client

from apps.library import services as lib
from apps.library.models import Item


def test_meta_lists_18_locales_and_sets_csrf(seeded):
    c = Client()
    r = c.get("/api/v1/meta")
    d = r.json()
    assert r.status_code == 200 and len(d["locales"]) == 18 and d["user"] is None
    assert "csrftoken" in r.cookies and any(l["rtl"] for l in d["locales"])


def test_items_public_only_and_selected_language(seeded, alice):
    priv = lib.create_item(alice, "prompt", "Secret zebra plan", "zebra private body", language="en", run_ai=False)
    c = Client()
    d = c.get("/api/v1/items", {"locale": "en"}).json()
    assert d["count"] >= 1 and all(not r["fallback"] and r["lang"] == "en" for r in d["results"])
    assert priv.pk not in {r["id"] for r in d["results"]}
    s = c.get("/api/v1/items", {"locale": "en", "q": "zebra"}).json()
    assert priv.pk not in {r["id"] for r in s["results"]}
    assert c.get(f"/api/v1/items/{priv.pk}").status_code == 404
    c.force_login(alice)
    assert c.get(f"/api/v1/items/{priv.pk}").json()["title"] == "Secret zebra plan"


def test_item_detail_and_category_filter(seeded):
    c = Client()
    item = Item.objects.public().filter(primary_category__isnull=False).first()
    d = c.get(f"/api/v1/items/{item.pk}", {"locale": "en"}).json()
    assert d["id"] == item.pk and d["languages"] and "variables" in d
    tree = c.get("/api/v1/categories", {"locale": "en"}).json()
    assert tree and tree[0]["name"]
    assert c.get("/api/v1/items", {"category": "nope-nope"}).status_code == 404


def test_writes_require_login_and_csrf(seeded, alice):
    item = Item.objects.public().first()
    c = Client(enforce_csrf_checks=True)
    assert c.post(f"/api/v1/items/{item.pk}/favorite").status_code == 403  # no CSRF token
    anon_token = c.get("/api/v1/meta").json()["csrf_token"]
    assert c.post(f"/api/v1/items/{item.pk}/favorite", HTTP_X_CSRFTOKEN=anon_token).status_code == 401
    c.force_login(alice)
    assert c.post(f"/api/v1/items/{item.pk}/favorite").status_code == 403  # no CSRF token
    token = c.get("/api/v1/meta").json()["csrf_token"]
    r = c.post(f"/api/v1/items/{item.pk}/favorite", HTTP_X_CSRFTOKEN=token)
    assert r.status_code == 200 and r.json()["favorite"] is True


def test_login_and_clipboard_roundtrip(seeded, alice):
    c = Client(enforce_csrf_checks=True)
    token = c.get("/api/v1/meta").json()["csrf_token"]
    bad = c.post("/api/v1/auth/login", json.dumps({"username": "alice", "password": "nope"}),
                 content_type="application/json", HTTP_X_CSRFTOKEN=token)
    assert bad.status_code == 400
    ok = c.post("/api/v1/auth/login", json.dumps({"username": "alice", "password": "pw-12345-x"}),
                content_type="application/json", HTTP_X_CSRFTOKEN=token)
    assert ok.status_code == 200
    token = c.get("/api/v1/meta").json()["csrf_token"]
    body = "line1\n\tindented"
    r = c.post("/api/v1/clipboard", json.dumps({"body": body}), content_type="application/json",
               HTTP_X_CSRFTOKEN=token)
    assert r.status_code == 200 and r.json()["body"] == body
    assert [x["body"] for x in c.get("/api/v1/clipboard").json()] == [body]
    other = Client()
    assert other.get("/api/v1/clipboard").status_code == 401


def test_composer_add_needs_csrf_and_respects_access(seeded, alice):
    public = Item.objects.public().first()
    priv = lib.create_item(alice, "prompt", "Private part", "private body", language="en", run_ai=False)
    c = Client(enforce_csrf_checks=True)
    token = c.get("/api/v1/meta").json()["csrf_token"]
    assert c.post(f"/api/v1/composer/add/{public.pk}").status_code == 403
    r = c.post(f"/api/v1/composer/add/{public.pk}", HTTP_X_CSRFTOKEN=token)
    assert r.status_code == 200 and r.json()["parts"] == 1
    assert c.post(f"/api/v1/composer/add/{priv.pk}", HTTP_X_CSRFTOKEN=token).status_code == 404
