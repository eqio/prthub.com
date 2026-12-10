"""Composer API (web app): guest + signed-in flows, CSRF on every write, access gates, bilingual fusion."""
import json

import pytest
from django.test import Client

from apps.ai import testing as fake
from apps.ai.routes import ensure_defaults
from apps.composer.models import ComposerDraft, FusionRun
from apps.jobs.models import JobRecord
from apps.jobs.runner import run
from apps.library import services as lib
from apps.library.models import Item


@pytest.fixture
def fake_ai(db):
    fake.reset_fake()
    ensure_defaults()
    yield
    fake.reset_fake()


def csrf_client(user=None):
    c = Client(enforce_csrf_checks=True, HTTP_HOST="localhost")
    if user:
        c.force_login(user)
    token = c.get("/api/v1/meta").json()["csrf_token"]
    return c, token


def send(c, token, method, path, data=None):
    fn = getattr(c, method)
    kw = {"HTTP_X_CSRFTOKEN": token}
    if data is not None:
        kw.update(data=json.dumps(data), content_type="application/json")
    return fn(f"/api/v1{path}", **kw)


def test_guest_builds_a_fuser_and_every_write_needs_csrf(seeded):
    item = Item.objects.public().first()
    c, token = csrf_client()
    assert c.get("/api/v1/composer").json()["draft"] is None
    assert c.post("/api/v1/composer/text", json.dumps({"text": "x"}), content_type="application/json").status_code == 403
    assert send(c, token, "post", f"/composer/add/{item.pk}").status_code == 200
    s = send(c, token, "post", "/composer/text", {"text": "Answer in a table."}).json()
    assert [p["kind"] for p in s["parts"]] == ["fragment", "text"] and s["fusers"] == [] and not s["signed_in"]
    own = s["parts"][1]["id"]
    s = send(c, token, "post", f"/composer/parts/{own}/move", {"direction": "up"}).json()
    assert s["parts"][0]["id"] == own and s["assembled"].startswith("Answer in a table.")
    s = send(c, token, "patch", f"/composer/parts/{own}", {"text": "Answer as JSON.", "keep_verbatim": True}).json()
    assert s["parts"][0]["text"] == "Answer as JSON." and s["parts"][0]["keep_verbatim"]
    s = send(c, token, "put", "/composer/settings",
             {"title": "T", "goal": "Review it", "variables": [{"name": "{{board}}", "description": "Board"},
                                                              {"name": "board"}]}).json()
    assert s["draft"]["variables"] == [{"name": "board", "description": "Board"}]
    assert s["assembled"].startswith("Review it")
    ids = [p["id"] for p in s["parts"]][::-1]
    assert [p["id"] for p in send(c, token, "post", "/composer/reorder", {"ids": ids}).json()["parts"]] == ids
    assert send(c, token, "post", "/composer/reorder", {"ids": ids[:1]}).status_code == 404
    s = send(c, token, "delete", f"/composer/parts/{own}").json()
    assert len(s["parts"]) == 1
    # guests cannot save, switch or share
    assert send(c, token, "post", "/composer/save", {"use": "assembly"}).status_code == 401


def test_private_fragments_and_other_peoples_fusers_stay_private(seeded, alice, bob):
    priv = lib.create_item(alice, "fragment", "Alice secret", "alice private body", language="en", run_ai=False)
    c, token = csrf_client(bob)
    assert send(c, token, "post", f"/composer/add/{priv.pk}").status_code == 404
    other = ComposerDraft.objects.create(owner=alice, title="Alice fuser")
    for path in (f"/composer/fusers/{other.pk}/switch", f"/composer/fusers/{other.pk}/favorite"):
        assert send(c, token, "post", path).status_code == 404
    assert send(c, token, "post", f"/composer/fusers/{other.pk}/share", {"on": True}).status_code == 404
    found = c.get("/api/v1/composer/find", {"q": "alice private", "locale": "en"}).json()
    assert all(i["id"] != priv.pk for i in found["items"])
    a, atok = csrf_client(alice)
    assert any(i["id"] == priv.pk for i in a.get("/api/v1/composer/find", {"q": "secret", "locale": "en"}).json()["items"])
    send(a, atok, "post", f"/composer/add/{priv.pk}")
    mine = ComposerDraft.objects.filter(owner=alice).exclude(pk=other.pk).get()
    s = send(a, atok, "post", f"/composer/fusers/{mine.pk}/share", {"on": True}).json()
    assert s["draft"]["share_url"] == "" and "not public" in s["notice"]


def test_fusers_switch_favorite_new_and_save(seeded, alice):
    item = Item.objects.public().first()
    c, token = csrf_client(alice)
    send(c, token, "post", f"/composer/add/{item.pk}")
    first = c.get("/api/v1/composer").json()["draft"]["id"]
    s = send(c, token, "post", "/composer/new").json()
    assert s["draft"]["id"] != first and s["parts"] == [] and len(s["fusers"]) == 2
    s = send(c, token, "post", f"/composer/fusers/{first}/favorite").json()
    assert s["fusers"][0]["id"] == first and s["fusers"][0]["favorite"]
    s = send(c, token, "post", f"/composer/fusers/{first}/switch").json()
    assert s["draft"]["id"] == first and len(s["parts"]) == 1
    s = send(c, token, "post", f"/composer/fusers/{first}/share", {"on": True}, ).json()
    assert s["draft"]["share_url"].startswith("/en/composer/s/")
    r = send(c, token, "post", "/composer/save", {"use": "assembly", "title": "My combo"})
    saved = Item.objects.get(pk=r.json()["id"])
    assert saved.kind == Item.COMPOSITION and saved.owner == alice and saved.state == "private"


def test_fuse_via_api_is_bilingual_and_refusals_are_translated(db, fake_ai, alice):
    a = lib.create_item(alice, "fragment", "Ref", "Every issue must name the component reference, e.g. R17.",
                        language="en", run_ai=False)
    c, token = csrf_client(alice)
    assert send(c, token, "post", "/composer/fuse?locale=zh-hans", {}).status_code == 404  # no fuser yet
    send(c, token, "post", "/composer/new")
    empty = send(c, token, "post", "/composer/fuse?locale=zh-hans", {}).json()
    assert empty["notice"] and empty["notice"] != "Add at least one fragment first."  # translated
    send(c, token, "post", f"/composer/add/{a.pk}")
    s = send(c, token, "post", "/composer/fuse?locale=zh-hans", {}).json()
    assert s["run"]["state"] == FusionRun.QUEUED and s["run"]["languages"] == ["zh-hans", "en"]
    for j in JobRecord.objects.filter(kind="fuse", state="queued"):
        run(j.pk)
    s = c.get("/api/v1/composer", {"locale": "zh-hans"}).json()
    assert s["run"]["state"] == FusionRun.READY and s["run"]["validation"]["ok"]
    assert s["run"]["result_text"].startswith("### 简体中文") and "### English" in s["run"]["result_text"]
    again = send(c, token, "post", "/composer/fuse?locale=zh-hans", {}).json()
    assert again["run"]["id"] == s["run"]["id"] and again["notice"]  # same request is not charged twice
    acc = send(c, token, "post", "/composer/accept?locale=en", {"text": "no reference here"}).json()
    assert "flagged" in acc["notice"]
    assert send(c, token, "post", "/composer/save", {"use": "fused"}).status_code == 409
    assert send(c, token, "post", "/composer/save", {"use": "fused", "confirm_flagged": True}).status_code == 200
