"""Per-session usage log: requests, record changes and client events, without content."""
import json

from django.core.management import call_command
from django.test import Client
from django.utils import timezone

from apps.analytics.models import EventLog, RequestLog, VisitSession
from apps.library.models import Item


def test_page_and_api_requests_share_a_session(seeded):
    c = Client()
    c.get("/en/")
    sid = c.cookies["prt_sid"].value
    c.get("/api/v1/items", {"locale": "en", "q": "rs-485"})
    s = VisitSession.objects.get(pk=sid)
    reqs = list(RequestLog.objects.filter(session=s).order_by("at", "pk"))
    assert [r.source for r in reqs] == ["page", "api"] and s.request_count == 2
    assert reqs[0].route == "library:home" and reqs[1].query == {"locale": "en", "q": "rs-485"}
    assert reqs[0].status == 200 and reqs[0].duration_ms >= 0 and s.landing_path == "/en/"


def test_idle_session_rotates_and_visitor_stays(seeded):
    c = Client()
    c.get("/en/")
    s1 = VisitSession.objects.get(pk=c.cookies["prt_sid"].value)
    VisitSession.objects.filter(pk=s1.pk).update(last_seen_at=timezone.now() - timezone.timedelta(minutes=31))
    c.get("/en/")
    s2 = VisitSession.objects.get(pk=c.cookies["prt_sid"].value)
    assert s2.pk != s1.pk and s2.visitor_id == s1.visitor_id


def test_ssr_calls_with_web_app_session_id(seeded):
    sid = "ab" * 16
    c = Client()
    c.cookies["prt_sid"] = sid
    c.get("/api/v1/meta", HTTP_X_PRTHUB_SSR="1", HTTP_X_PRTHUB_PAGE="/en/search?q=x")
    r = RequestLog.objects.get(session_id=sid)
    assert r.source == "ssr" and r.page == "/en/search?q=x"


def test_sensitive_query_keys_are_not_logged(seeded):
    c = Client()
    c.get("/en/", {"token": "abc", "password": "x", "q": "ok"})
    assert RequestLog.objects.get().query == {"q": "ok"}


def test_record_changes_are_attributed_to_the_session(seeded, alice):
    c = Client()
    c.force_login(alice)
    item = Item.objects.public().first()
    token = c.get("/api/v1/meta").json()["csrf_token"]
    c.post(f"/api/v1/items/{item.pk}/favorite", HTTP_X_CSRFTOKEN=token)
    sid = c.cookies["prt_sid"].value
    ev = EventLog.objects.get(kind="record.create", model="favorites.favorite")
    assert ev.session_id == sid and ev.user_id == alice.pk and ev.source == "web"
    assert VisitSession.objects.get(pk=sid).user_id == alice.pk


def test_client_events(seeded):
    c = Client()
    ok = c.post("/api/v1/events", json.dumps({"kind": "copy_with_values", "object_id": "abc", "data": {"chars": 120}}),
                content_type="application/json", HTTP_ORIGIN="http://testserver")
    assert ok.status_code == 200
    ev = EventLog.objects.get(kind="copy_with_values")
    assert ev.object_id == "abc" and ev.data == {"chars": 120} and ev.session_id == c.cookies["prt_sid"].value
    assert c.post("/api/v1/events", json.dumps({"kind": "evil"}), content_type="application/json").status_code == 400
    bad = c.post("/api/v1/events", json.dumps({"kind": "copy"}), content_type="application/json",
                 HTTP_ORIGIN="https://elsewhere.example")
    assert bad.status_code == 403


def test_export_and_admin_page(seeded, admin, tmp_path):
    c = Client()
    c.get("/en/")
    out = tmp_path / "s.jsonl"
    call_command("export_analytics", "--days", "1", "-o", str(out))
    rows = [json.loads(x) for x in out.read_text().splitlines()]
    assert rows and rows[0]["requests"][0]["path"] == "/en/"
    a = Client()
    a.force_login(admin)
    assert a.get("/en/manage/sessions/").status_code == 200
    assert a.get(f"/en/manage/sessions/{rows[0]['session']}/").status_code == 200
    assert b"/en/" in b"".join(a.get("/en/manage/sessions/export/?days=1").streaming_content)
    assert Client().get("/en/manage/sessions/").status_code in (302, 403)


def test_parallel_first_requests_with_the_same_new_session_id(seeded):
    """The web app's server render fires several API calls at once with an id it just issued. A request that does
    not see the row yet (lost race) must reuse it instead of failing on the primary key."""
    from unittest import mock

    from django.db.models.query import QuerySet
    sid = "c" * 32
    c = Client()
    c.cookies["prt_sid"] = sid
    assert c.get("/api/v1/meta", HTTP_X_PRTHUB_SSR="1").status_code == 200
    with mock.patch.object(QuerySet, "first", return_value=None):  # simulate the lost race
        assert c.get("/api/v1/meta", HTTP_X_PRTHUB_SSR="1").status_code == 200
    assert VisitSession.objects.filter(pk=sid).count() == 1
    assert RequestLog.objects.filter(session_id=sid).count() == 2
