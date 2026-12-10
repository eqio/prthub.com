"""R13 acceptance tests A17–A22, A26 and A28 (server side). Fixtures: reporting timezone UTC unless stated, consent
= measured unless stated, a patched clock where sessions depend on time, and the seeded public library."""
import csv
import datetime as dt
import io
import json
import uuid
from contextlib import contextmanager
from unittest import mock

import pytest
from django.test import Client as _Client
from django.test import override_settings
from django.utils import timezone

from apps.analytics import metrics
from apps.analytics.models import DailyMetric, EventLog, IngestHour, RequestLog, VisitSession
from apps.analytics.services import purge
from apps.library import services as lib
from apps.library.models import Item
from apps.manage.analytics_views import _status

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36"
pytestmark = pytest.mark.usefixtures("seeded")


def browser(**kw):
    return _Client(HTTP_USER_AGENT=UA, **kw)


@contextmanager
def clock(t):
    with mock.patch("django.utils.timezone.now", return_value=t):
        yield


def ev(name, at=None, search=None, flow=None, nav=None, id=None, **props):
    at = at or timezone.now()
    return {"id": id or uuid.uuid4().hex, "name": name, "ts": int(at.timestamp() * 1000), "search": search,
            "flow": flow, "nav": nav, "props": props}


def send(c, *events):
    r = c.post("/api/v1/events", json.dumps({"events": list(events)}), content_type="application/json",
               HTTP_ORIGIN="http://testserver")
    assert r.status_code == 200, r.content
    return r.json()


def raw_event(kind, at, visitor="v", traffic="human", **data):
    return EventLog.objects.create(event_id=uuid.uuid4().hex, schema=1, kind=kind, at=at, received_at=at,
                                   visitor_id=visitor, traffic=traffic, data=data,
                                   route="/:locale/" if kind == "page_view" else "")


def visit(c, path, at):
    """A page load and the page view its browser observer reports, at clock time `at`."""
    with clock(at):
        c.get(path)
        send(c, ev("page_view", at=at, path=path))


def local(day, h=12, m=0):
    return dt.datetime.combine(day, dt.time(h, m), tzinfo=metrics.tz())


# ---------- A17 ----------
def test_a17_pageviews_count_committed_navigations_only():
    c = browser()
    c.get("/en/search")
    c.get("/api/v1/suggest", {"q": "rs", "locale": "en"})        # autocomplete: a request, not a pageview
    item = Item.objects.public().first()
    navs = [ev("page_view", path="/en/search"),                  # initial
            ev("page_view", path="/en/search?q=rs-485"),         # committed list URL
            ev("page_view", path=f"/en/p/{item.pk}/"),           # detail
            ev("page_view", path="/en/search?q=rs-485"),         # Back: restored list
            ev("page_view", path="/en/search?q=rs-485")]         # reload
    send(c, *navs)
    out = send(c, navs[2])                                       # replayed navigation event
    assert out["duplicates"] == 1 and out["accepted"] == 0
    # a cancelled request never reaches the collector, so it has nothing to add
    p = metrics.Period(metrics.today(), metrics.today())
    t = metrics.totals(p)
    assert t["pageviews"] == 5
    assert RequestLog.objects.count() >= 3 and RequestLog.objects.filter(source="api").exists()  # reported apart
    assert EventLog.objects.get(kind="page_view", route="/:locale/p/:id").content_id == item.pk


# ---------- A18 ----------
@override_settings(ANALYTICS_TZ="UTC")
def test_a18_sessions_cross_midnight_and_split_after_30_idle_minutes():
    d1 = timezone.now().date() - dt.timedelta(days=2)
    d2 = d1 + dt.timedelta(days=1)
    a, b = browser(), browser()
    visit(a, "/en/", local(d1, 23, 55))
    visit(a, "/en/search", local(d2, 0, 5))     # same session across midnight
    visit(a, "/en/", local(d2, 0, 35))           # 30 idle minutes: a new session
    visit(b, "/en/", local(d2, 9, 0))
    with clock(local(d2 + dt.timedelta(days=1), 12)):
        both = metrics.totals(metrics.Period(d1, d2))
        day1 = metrics.totals(metrics.Period(d1, d1))
        day2 = metrics.totals(metrics.Period(d2, d2))
    assert (both["pageviews"], both["uv"], both["sessions"]) == (4, 2, 3)
    assert day1["sessions"] == 1 and day2["sessions"] == 2          # sessions count on their start date
    assert day1["uv"] + day2["uv"] == 3 != both["uv"]               # never summed: recomputed across the period
    assert VisitSession.objects.filter(visitor_id=VisitSession.objects.order_by("started_at").first().visitor_id).count() == 2


# ---------- A19 ----------
def test_a19_search_quality_and_copy_success():
    c = browser()
    c.get("/en/search")
    item = Item.objects.public().first()
    s1, s2 = uuid.uuid4().hex, uuid.uuid4().hex
    batch = [ev("search_completed", search=s1, results=7, qclass="identifier", page=1),
             ev("search_completed", search=s2, results=0, qclass="text", page=1),
             ev("copy_attempt", search=s1, placement="card", mode="template", content=item.pk, position=1),
             ev("copy_succeeded", search=s1, placement="card", mode="template", content=item.pk, position=1),
             ev("search_result_open", search=s1, content=item.pk, position=1),
             ev("copy_attempt", search=s1, placement="detail", mode="values", content=item.pk, position=1),
             ev("copy_succeeded", search=s1, placement="detail", mode="values", content=item.pk, position=1),
             ev("copy_attempt", placement="clipboard", mode="entry"),
             ev("copy_failed", placement="clipboard", mode="entry")]
    assert send(c, *batch)["accepted"] == 9
    assert send(c, *batch)["duplicates"] == 9            # replayed acknowledgements change nothing
    p = metrics.Period(metrics.today(), metrics.today())
    s, t = metrics.search(p), metrics.totals(p)
    assert (s["searches"], s["zero_rate"], s["used"], s["use_rate"]) == (2, 0.5, 1, 0.5)
    assert (t["copies"], t["copy_attempts"]) == (2, 3)
    assert {r["key"]: r["value"] for r in s["opens_by_rank"]}["1"] == 1
    f = {x["name"]: x for x in metrics.funnels(p)}
    assert [st["value"] for st in f["search_detail_copy"]["steps"]] == [2, 1, 1]


# ---------- A20 ----------
def test_a20_composer_completion_and_favorite_signin_funnel():
    c = browser()
    c.get("/en/composer/")
    t0 = timezone.now() - dt.timedelta(days=2)
    send(c, ev("composer_item_added", at=t0, draft=101, placement="composer"),
         ev("composer_item_added", at=t0, draft=102, placement="composer"),
         ev("copy_attempt", at=t0 + dt.timedelta(hours=1), placement="composer", mode="composition", draft=101),
         ev("copy_succeeded", at=t0 + dt.timedelta(hours=1), placement="composer", mode="composition", draft=101))
    raw_event("composer_saved", t0 + dt.timedelta(hours=2), draft=101, parts=1)      # saved after commit
    flow = uuid.uuid4().hex
    send(c, ev("signin_prompt", flow=flow, action="favorite"))                        # then cancelled
    send(c, ev("composer_item_added", draft=103, placement="composer"))               # window still open
    p = metrics.Period(t0.astimezone(metrics.tz()).date(), metrics.today())
    comp = metrics.composer(p)
    assert (comp["completed"], comp["started"], comp["rate"]) == (1, 2, 0.5)        # copy + save = one draft
    assert comp["in_progress"] == 1
    fav = {f["name"]: f for f in metrics.funnels(p)}["signin_favorite"]
    assert [s["value"] for s in fav["steps"]] == [1, 0, 0]


# ---------- A21 ----------
SECRETS = ("secret-text-123", "alice@example.com", "203.0.113.77", "PRIVATE CLIPBOARD 42", "VARVALUE", "SECRETREF",
           "PRIVATE BODY", "Private draft title")


def _stored():
    rows = [list(EventLog.objects.values()), list(RequestLog.objects.values()), list(VisitSession.objects.values()),
            list(DailyMetric.objects.values())]
    return json.dumps(rows, default=str)


def test_a21_forbidden_fields_never_persist_and_opt_out(alice, admin):
    c = browser(HTTP_REFERER="https://news.example.org/a?token=SECRETREF")
    c.get("/en/search", {"q": "secret-text-123", "email": "alice@example.com"})
    private = lib.create_item(alice, "prompt", "Private draft title", "PRIVATE BODY text", language="en", run_ai=False)
    send(c, ev("page_view", path="/en/search?q=secret-text-123&email=alice@example.com", email="alice@example.com",
               ip="203.0.113.77", clipboard="PRIVATE CLIPBOARD 42", values={"name": "VARVALUE"},
               ref="https://news.example.org/a?token=SECRETREF"),
         ev("copy_succeeded", placement="detail", mode="values", content=private.pk, text="PRIVATE BODY",
            output_locale="VARVALUE"),
         ev("evil", note="PRIVATE CLIPBOARD 42"))
    blob = _stored()
    for s in SECRETS:
        assert s not in blob, s
    assert private.pk not in json.dumps(list(EventLog.objects.values("content_id", "route", "data")))
    assert EventLog.objects.filter(kind="evil").count() == 0
    assert VisitSession.objects.get().ref_domain == "news.example.org"
    # reports and downloads
    a = browser()
    a.force_login(admin)
    for section in ("overview", "acquisition", "pages", "search", "health"):
        body = b"".join(a.get(f"/en/manage/analytics/{section}/export.csv?range=today").streaming_content).decode()
        body += a.get(f"/en/manage/analytics/{section}/?range=today").content.decode()
        for s in SECRETS:
            assert s not in body, (section, s)
    # opt-out: Global Privacy Control, the opt-out cookie and aggregate mode set no identifiers and store no events
    g = browser(HTTP_SEC_GPC="1")
    r = g.get("/en/")
    assert "prt_sid" not in r.cookies and "prt_vid" not in r.cookies
    assert send(g, ev("page_view", path="/en/"))["unmeasured"] == 1
    assert RequestLog.objects.filter(measured=False, session__isnull=True).exists()
    o = browser()
    o.get("/en/")
    o.post("/api/v1/analytics/optout")
    r = o.get("/en/")
    assert not r.cookies.get("prt_sid") or r.cookies["prt_sid"].value == ""
    with override_settings(ANALYTICS_MODE="aggregate"):
        r = browser().get("/en/")
        assert "prt_sid" not in r.cookies and "prt_vid" not in r.cookies
    # small cohorts: merged with a complementary cell so subtraction cannot recover them
    rows = metrics.suppress([{"key": "a", "value": 50, "browsers": 20}, {"key": "b", "value": 3, "browsers": 3},
                             {"key": "c", "value": 9, "browsers": 8}], k=5)
    assert [r["key"] for r in rows] == ["a", None] and rows[1]["value"] == 12
    # retention job
    now = timezone.now()
    raw_event("page_view", now - dt.timedelta(days=91))
    RequestLog.objects.create(at=now - dt.timedelta(days=8), method="GET", path="/", status=200, duration_ms=1)
    DailyMetric.objects.create(day=(now - dt.timedelta(days=400)).date(), metric="pageviews", value=1)
    out = purge()
    assert out["events"] >= 1 and out["requests"] >= 1 and out["aggregates"] == 1
    assert not EventLog.objects.filter(at__lt=now - dt.timedelta(days=90)).exists()


# ---------- A22 ----------
@override_settings(ANALYTICS_CAMPAIGNS=["spring"])
def test_a22_acquisition_traffic_classes_and_coverage_labels(admin):
    c = browser(HTTP_REFERER="https://news.example.org/post?id=1")
    c.get("/en/", {"utm_campaign": "spring"})                       # approved campaign landing (server page)
    send(c, ev("page_view", path="/en/", ref="news.example.org", utm_campaign="spring"))
    c.get("/en/search", HTTP_REFERER="https://www.google.com/")
    send(c, ev("page_view", path="/en/search", ref="www.google.com", utm_campaign="summer"))
    s = VisitSession.objects.get(pk=c.cookies["prt_sid"].value)
    assert (s.channel, s.ref_domain, s.campaign, s.landing_route) == ("campaign", "news.example.org", "spring",
                                                                      "/:locale/")
    # the web app: session created by a server render, acquisition from the first page view event only
    w = browser()
    w.cookies["prt_sid"] = "d" * 32
    w.get("/api/v1/meta", HTTP_X_PRTHUB_SSR="1")
    send(w, ev("page_view", path="/en/c/electronics/", ref="www.bing.com"))
    send(w, ev("page_view", path="/en/", ref="twitter.com"))
    assert VisitSession.objects.get(pk="d" * 32).channel == "organic_search"
    bot = _Client(HTTP_USER_AGENT="Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)")
    bot.get("/en/")
    send(bot, ev("page_view", path="/en/"))
    staff = browser()
    staff.force_login(admin)
    staff.get("/en/")
    send(staff, ev("page_view", path="/en/"))
    t = metrics.today()
    human = metrics.totals(metrics.Period(t, t))
    assert human["pageviews"] == 4 and human["sessions"] == 2
    assert metrics.totals(metrics.Period(t, t, ("bot",)))["pageviews"] == 1
    assert metrics.totals(metrics.Period(t, t, ("staff",)))["pageviews"] == 1
    # coverage: healthy zero vs. no coverage vs. unfinished
    raw_event("page_view", local(t - dt.timedelta(days=5)))
    for day, expected in ((t - dt.timedelta(days=3), "healthy_zero"), (t - dt.timedelta(days=10), "no_coverage"),
                          (t, "unfinished")):
        p = metrics.Period(day, day)
        assert _status(metrics.coverage(p), metrics.totals(p)) == expected, day


# ---------- A26 ----------
def test_a26_outage_replay_backfill_and_export(alice, admin):
    c = browser()
    c.force_login(alice)
    c.get("/en/")
    batch = [ev("page_view", path="/en/"), ev("copy_attempt", placement="card", mode="template"),
             ev("copy_succeeded", placement="card", mode="template")]
    with mock.patch("apps.analytics.services.EventLog.objects.bulk_create", side_effect=RuntimeError("db down")):
        r = c.post("/api/v1/events", json.dumps({"events": batch}), content_type="application/json",
                   HTTP_ORIGIN="http://testserver")
        assert r.status_code == 503                      # the browser keeps the batch
        item = Item.objects.public().first()
        token = c.get("/api/v1/meta").json()["csrf_token"]
        fav = c.post(f"/api/v1/items/{item.pk}/favorite", HTTP_X_CSRFTOKEN=token)
        assert fav.status_code == 200 and fav.json()["favorite"]   # product actions still work
    assert IngestHour.objects.get().failed == 3
    assert metrics.freshness()["ingest_failing"] and metrics.freshness()["stale"]
    assert send(c, *batch)["accepted"] == 3              # worker restored: the retry is stored once
    assert send(c, *batch)["duplicates"] == 3
    t = metrics.today()
    metrics.rollup_day(t)
    first = sorted(DailyMetric.objects.values_list("metric", "dim", "key", "traffic", "value"))
    metrics.rollup_day(t)                                # backfill replay: same rows, no double counting
    assert sorted(DailyMetric.objects.values_list("metric", "dim", "key", "traffic", "value")) == first
    assert DailyMetric.objects.get(day=t, metric="pageviews", dim="", traffic="human").value == 1
    # filtered export across a day boundary matches the screen
    y = t - dt.timedelta(days=1)
    raw_event("page_view", local(y, 23, 50), visitor="x1")
    raw_event("page_view", local(t, 0, 10), visitor="x1")
    raw_event("page_view", local(t, 0, 20), visitor="b1", traffic="bot")
    a = browser()
    a.force_login(admin)
    q = f"range=custom&from={y}&to={t}&traffic=human"
    shown = a.get(f"/en/manage/analytics/overview/?{q}").context["totals"]
    rows = list(csv.reader(io.StringIO(
        b"".join(a.get(f"/en/manage/analytics/overview/export.csv?{q}").streaming_content).decode())))
    meta = {r[0]: r[1] for r in rows if r and r[0].startswith("#")}
    values = {r[0]: r[1] for r in rows if len(r) == 3}
    assert meta["# timezone"] == str(metrics.tz()) and meta["# from"] == str(y) and meta["# traffic"] == "human"
    assert int(values["pageviews"]) == shown["pageviews"] == 3          # the bot row stays excluded
    from apps.core.models import AuditLog
    assert AuditLog.objects.filter(action="analytics.export").exists()
    assert browser().get(f"/en/manage/analytics/overview/export.csv?{q}").status_code in (302, 403)


# ---------- A28 ----------
def test_a28_d7_retention_online_window_and_consistency():
    t = metrics.today()
    d0 = t - dt.timedelta(days=10)
    for i in range(10):
        raw_event("copy_succeeded", local(d0, 9), visitor=f"u{i}", placement="card", mode="template")
        raw_event("page_view", local(d0, 9), visitor=f"u{i}")
    for i in range(4):
        raw_event("copy_succeeded", local(d0 + dt.timedelta(days=7), 9), visitor=f"u{i}", placement="card",
                  mode="template")
    for i in range(6):  # a younger cohort whose day 7 has not happened yet
        raw_event("copy_succeeded", local(t - dt.timedelta(days=3), 9), visitor=f"n{i}", placement="card",
                  mode="template")
    ret = metrics.retention(metrics.Period(d0, t))
    first = ret["cohorts"][0]
    assert first["day"] == d0 and first["size"] == 10 and first["d7"] == 0.4 and first["d1"] == 0
    assert first["d30"] is None                                    # immature
    young = [r for r in ret["cohorts"] if r["day"] == t - dt.timedelta(days=3)][0]
    assert young["d1"] == 0 and young["d7"] is None
    # online: activity within 5 minutes counts, older activity ages out
    now = timezone.now()
    raw_event("page_view", now - dt.timedelta(minutes=4), visitor="on")
    raw_event("page_view", now - dt.timedelta(minutes=6), visitor="off")
    assert metrics.online() == 1
    # cards, series and exports use the same definitions
    p = metrics.Period(d0, t)
    assert metrics.totals(p)["pageviews"] == sum(r["pageviews"] for r in metrics.series(p, "day"))
    assert metrics.totals(p)["pageviews"] == sum(r["pageviews"] for r in metrics.series(p, "week"))


def test_server_render_calls_carry_opt_out_and_synthetic_marker():
    """The web app's server render forwards Sec-GPC / DNT / X-Prthub-Synthetic: an opted-out render records no
    session, and a synthetic check reclassifies the session the render created."""
    g = browser()
    g.get("/api/v1/meta", HTTP_X_PRTHUB_SSR="1", HTTP_SEC_GPC="1")
    g.get("/api/v1/meta", HTTP_X_PRTHUB_SSR="1", HTTP_DNT="1")
    assert not VisitSession.objects.exists()
    s = browser()
    s.cookies["prt_sid"] = "e" * 32
    s.get("/api/v1/meta", HTTP_X_PRTHUB_SSR="1")
    assert VisitSession.objects.get(pk="e" * 32).traffic == "human"
    s.get("/api/v1/meta", HTTP_X_PRTHUB_SSR="1", HTTP_X_PRTHUB_SYNTHETIC="1")
    send(s, ev("page_view", path="/en/"))
    assert VisitSession.objects.get(pk="e" * 32).traffic == "synthetic"
    assert EventLog.objects.get(kind="page_view").traffic == "synthetic"
