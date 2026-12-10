"""R13 metric definitions — the single place every report card, series, breakdown, rollup and export is computed.

All timestamps are stored in UTC; periods are calendar days in the reporting timezone (ANALYTICS_TZ). Exact unique
browsers and retention need raw events, so they are only available inside the raw retention window; daily rollups
keep additive totals longer and never sum daily uniques.
"""
import datetime as dt
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import connection, transaction
from django.db.models import (BooleanField, Count, Exists, ExpressionWrapper, IntegerField, Max, Min, OuterRef, Q,
                              Sum)
from django.db.models.fields.json import KT
from django.db.models.functions import Cast, TruncDate
from django.utils import timezone

from . import schema
from .models import DailyMetric, EventLog, IngestHour, RequestLog, RollupRun, VisitSession

TRAFFIC = (schema.HUMAN, schema.BOT, schema.STAFF, schema.SYNTHETIC, schema.INTERNAL)
USE = ("copy_succeeded", "composer_item_added", "composer_saved", "favorite_added")  # a successful use
ONLINE_MINUTES = 5
ENGAGED_MS = 10_000
COMPOSER_WINDOW = dt.timedelta(hours=24)
DEFINITIONS = f"v{schema.SCHEMA_VERSION}.1"


def tz():
    return ZoneInfo(getattr(settings, "ANALYTICS_TZ", "UTC"))


def today():
    return timezone.now().astimezone(tz()).date()


@dataclass
class Period:
    first: dt.date            # inclusive, reporting timezone
    last: dt.date             # inclusive
    traffic: tuple = (schema.HUMAN,)
    filters: dict = field(default_factory=dict)   # optional: ui_locale, channel, audience

    @property
    def start(self):
        return dt.datetime.combine(self.first, dt.time.min, tzinfo=tz())

    @property
    def end(self):
        return dt.datetime.combine(self.last + dt.timedelta(days=1), dt.time.min, tzinfo=tz())

    @property
    def days(self):
        return (self.last - self.first).days + 1

    def previous(self):
        n = dt.timedelta(days=self.days)
        return Period(self.first - n, self.last - n, self.traffic, self.filters)

    def label(self):
        return {"from": self.first.isoformat(), "to": self.last.isoformat(), "timezone": str(tz()),
                "traffic": ",".join(self.traffic), **{k: v for k, v in self.filters.items() if v}}


def period_for(range_="7d", first=None, last=None, traffic=None, **filters):
    t = today()
    if range_ == "today":
        a, b = t, t
    elif range_ == "yesterday":
        a = b = t - dt.timedelta(days=1)
    elif range_ == "custom" and first and last:
        a, b = (first, last) if first <= last else (last, first)
        b = min(b, t)
        a = max(a, t - dt.timedelta(days=int(settings.ANALYTICS_AGGREGATE_RETENTION_DAYS)))
    else:
        n = {"7d": 7, "30d": 30, "90d": 90}.get(range_, 7)
        a, b = t - dt.timedelta(days=n - 1), t
    tr = tuple(x for x in (traffic or [schema.HUMAN]) if x in TRAFFIC) or (schema.HUMAN,)
    return Period(a, b, tr, {k: v for k, v in filters.items() if v})


# ---------- availability ----------
def data_since():
    """First day with schema-v1 collection (in the reporting timezone), or None."""
    first = EventLog.objects.filter(schema__gte=1).aggregate(m=Min("at"))["m"]
    return first.astimezone(tz()).date() if first else None


def raw_since():
    return (timezone.now() - dt.timedelta(days=int(settings.ANALYTICS_RETENTION_DAYS))).astimezone(tz()).date() + \
        dt.timedelta(days=1)


def is_raw(p):
    return p.first >= raw_since()


def coverage(p):
    """`unfinished` (the period includes today), `none` (no day collected), `partial` (some days before collection
    started or after raw data expired without a rollup) or `complete`. A zero inside a complete period is a healthy
    zero; the dashboard labels the three cases differently."""
    since, t, rsince = data_since(), today(), raw_since()
    rolled = set(RollupRun.objects.filter(day__gte=p.first, day__lte=p.last).values_list("day", flat=True))
    missing = []
    d = p.first
    while d <= p.last:
        if since is None or d < since or (d < rsince and d not in rolled):
            missing.append(d)
        d += dt.timedelta(days=1)
    state = "none" if len(missing) == p.days else "partial" if missing else "complete"
    return {"state": state, "unfinished": p.last >= t, "missing_days": [m.isoformat() for m in missing],
            "data_since": since.isoformat() if since else None, "raw_since": rsince.isoformat()}


def freshness():
    """Stale-data signals: last rollup, last accepted event, and page traffic arriving without any events."""
    now = timezone.now()
    last_roll = RollupRun.objects.order_by("-computed_at").values_list("computed_at", flat=True).first()
    last_event = EventLog.objects.filter(schema__gte=1).order_by("-received_at").values_list("received_at", flat=True).first()
    window = now - dt.timedelta(minutes=30)
    pages = RequestLog.objects.filter(at__gte=window, traffic=schema.HUMAN, measured=True,
                                      source__in=("page", "ssr"), status__lt=400).count()
    events = EventLog.objects.filter(received_at__gte=window, schema__gte=1).count()
    hour = IngestHour.objects.filter(hour__gte=now - dt.timedelta(hours=1)).aggregate(
        failed=Sum("failed"), accepted=Sum("accepted"))
    stalled = pages >= 3 and events == 0
    failing = (hour["failed"] or 0) > 0 and not (hour["accepted"] or 0)
    stale_rollup = last_roll is None or now - last_roll > dt.timedelta(hours=3)
    return {"last_rollup": last_roll, "last_event": last_event, "collection_stalled": stalled,
            "ingest_failing": failing, "stale_rollup": stale_rollup,
            "stale": stalled or failing or stale_rollup}


# ---------- base querysets ----------
def events(p, *kinds):
    qs = EventLog.objects.filter(at__gte=p.start, at__lt=p.end, traffic__in=p.traffic, schema__gte=1)
    if kinds:
        qs = qs.filter(kind__in=kinds)
    f = p.filters
    if f.get("ui_locale"):
        qs = qs.filter(ui_locale=f["ui_locale"])
    if f.get("channel"):
        qs = qs.filter(session__channel=f["channel"])
    if f.get("audience") == "signed_in":
        qs = qs.filter(user_id__isnull=False)
    elif f.get("audience") == "guest":
        qs = qs.filter(user_id__isnull=True)
    return qs


def sessions(p):
    """Eligible sessions: started in the period (sessions count on their start date) with at least one page view."""
    pv = EventLog.objects.filter(session_id=OuterRef("pk"), kind="page_view")
    qs = VisitSession.objects.filter(started_at__gte=p.start, started_at__lt=p.end, traffic__in=p.traffic).filter(
        Exists(pv))
    f = p.filters
    if f.get("ui_locale"):
        qs = qs.filter(locale=f["ui_locale"])
    if f.get("channel"):
        qs = qs.filter(channel=f["channel"])
    if f.get("audience") == "signed_in":
        qs = qs.filter(user__isnull=False)
    elif f.get("audience") == "guest":
        qs = qs.filter(user__isnull=True)
    return qs


def _rate(num, den):
    return None if not den else num / den


# ---------- overview ----------
def engaged_sessions(p):
    ids = list(sessions(p).values_list("pk", flat=True))
    if not ids:
        return 0, 0
    pvs = Counter(dict(EventLog.objects.filter(session_id__in=ids, kind="page_view").values("session_id")
                       .annotate(n=Count("pk")).values_list("session_id", "n")))
    ms = dict(EventLog.objects.filter(session_id__in=ids, kind="page_engagement").values("session_id")
              .annotate(ms=Sum(Cast(KT("data__ms"), IntegerField()))).values_list("session_id", "ms"))
    core = set(EventLog.objects.filter(session_id__in=ids, kind__in=USE).values_list("session_id", flat=True))
    engaged = sum(1 for s in ids if pvs.get(s, 0) >= 2 or (ms.get(s) or 0) >= ENGAGED_MS or s in core)
    return len(ids), engaged


def totals(p, *, raw=None):
    """Headline numbers for a period. `uv` and `accounts` are None when exact identities are unavailable."""
    raw = is_raw(p) if raw is None else raw
    if not raw:
        return rollup_totals(p)
    ev = events(p)
    c = dict(ev.values("kind").annotate(n=Count("pk")).values_list("kind", "n"))
    n_sess, engaged = engaged_sessions(p)
    searches = events(p, "search_completed")
    return {
        "pageviews": c.get("page_view", 0),
        "uv": ev.filter(kind="page_view").exclude(visitor_id="").values("visitor_id").distinct().count(),
        "accounts": ev.filter(user_id__isnull=False).values("user_id").distinct().count(),
        "sessions": n_sess, "engaged_sessions": engaged,
        "bounce_rate": _rate(n_sess - engaged, n_sess),
        "copies": c.get("copy_succeeded", 0), "copy_attempts": c.get("copy_attempt", 0),
        "copy_failed": c.get("copy_failed", 0),
        "copy_success_rate": _rate(c.get("copy_succeeded", 0), c.get("copy_attempt", 0)),
        "composer_adds": c.get("composer_item_added", 0), "favorites_added": c.get("favorite_added", 0),
        "signups": c.get("signup_completed", 0),
        "searches": searches.count(),
        "zero_result_searches": searches.filter(data__results=0).count(),
        "searches_used": searches_used(p),
    }


def online(traffic=(schema.HUMAN,)):
    since = timezone.now() - dt.timedelta(minutes=ONLINE_MINUTES)
    return (EventLog.objects.filter(at__gte=since, traffic__in=traffic, kind__in=schema.CLIENT_EVENTS)
            .exclude(visitor_id="").values("visitor_id").distinct().count())


def series(p, gran="day"):
    """Pageviews, sessions and copies per bucket (hour/day/week/month in the reporting timezone). Unique browsers per
    bucket are shown separately and are never added up."""
    z = tz()
    buckets = []
    if gran == "hour":
        t = p.start
        while t < p.end:
            buckets.append((t, t + dt.timedelta(hours=1)))
            t += dt.timedelta(hours=1)
    else:
        d = p.first
        while d <= p.last:
            if gran == "week":
                nxt = min(d + dt.timedelta(days=7 - d.weekday()), p.last + dt.timedelta(days=1))
            elif gran == "month":
                nxt = min((d.replace(day=1) + dt.timedelta(days=32)).replace(day=1), p.last + dt.timedelta(days=1))
            else:
                nxt = d + dt.timedelta(days=1)
            buckets.append((dt.datetime.combine(d, dt.time.min, tzinfo=z), dt.datetime.combine(nxt, dt.time.min, tzinfo=z)))
            d = nxt
    raw = is_raw(p)
    out = []
    for a, b in buckets:
        if raw:
            sub = Period(a.date(), (b - dt.timedelta(seconds=1)).astimezone(z).date(), p.traffic, p.filters)
            ev = events(sub).filter(at__gte=a, at__lt=b)
            c = dict(ev.filter(kind__in=("page_view", "copy_succeeded")).values("kind").annotate(n=Count("pk"))
                     .values_list("kind", "n"))
            sess = sessions(sub).filter(started_at__gte=a, started_at__lt=b).count()
            uv = ev.filter(kind="page_view").exclude(visitor_id="").values("visitor_id").distinct().count()
            out.append({"at": a, "pageviews": c.get("page_view", 0), "sessions": sess,
                        "copies": c.get("copy_succeeded", 0), "uv": uv})
        else:
            q = DailyMetric.objects.filter(day__gte=a.date(), day__lt=b.astimezone(z).date(), traffic__in=p.traffic,
                                           dim="")
            v = dict(q.values("metric").annotate(s=Sum("value")).values_list("metric", "s"))
            out.append({"at": a, "pageviews": int(v.get("pageviews", 0)), "sessions": int(v.get("sessions", 0)),
                        "copies": int(v.get("copies", 0)), "uv": None})
    return out


# ---------- breakdowns ----------
def suppress(rows, k=None):
    """Small-cell suppression with complementary suppression: rows whose distinct-browser count is below the threshold
    are merged into one 'small groups' row; if that row would hold a single group, the next smallest joins it, so
    no suppressed value can be recovered by subtraction."""
    k = int(settings.ANALYTICS_MIN_COHORT) if k is None else k
    rows = sorted(rows, key=lambda r: (-r["value"], str(r["key"])))
    keep = [r for r in rows if r.get("browsers", r["value"]) >= k]
    small = [r for r in rows if r.get("browsers", r["value"]) < k]
    if len(small) == 1 and keep:
        small.append(keep.pop())
    if small:
        keep.append({"key": None, "label": "small", "value": sum(r["value"] for r in small),
                     "browsers": None, "groups": len(small), "suppressed": True})
    return keep


def _session_dim(p, dim):
    qs = sessions(p)
    if dim == "audience":
        rows = [{"key": "signed_in" if u else "guest", "value": n, "browsers": b} for u, n, b in
                qs.annotate(signed=ExpressionWrapper(Q(user__isnull=False), output_field=BooleanField())).values("signed")
                .annotate(n=Count("pk"), b=Count("visitor_id", distinct=True)).values_list("signed", "n", "b")]
        return rows
    return [{"key": k or "", "value": n, "browsers": b} for k, n, b in
            qs.values(dim).annotate(n=Count("pk"), b=Count("visitor_id", distinct=True)).values_list(dim, "n", "b")]


SESSION_DIMS = ("channel", "ref_domain", "campaign", "landing_route", "device", "browser", "os", "country", "locale",
                "audience")


def acquisition(p, dim):
    if not is_raw(p):
        return suppress(rollup_dim(p, "sessions", dim))
    if dim == "exit_route":
        ids = sessions(p).values("pk")
        last = {}
        for sid, route, vid in (EventLog.objects.filter(session_id__in=ids, kind="page_view").order_by("at", "pk")
                                .values_list("session_id", "route", "visitor_id")):
            last[sid] = (route, vid)
        n, b = Counter(), defaultdict(set)
        for route, vid in last.values():
            n[route] += 1
            b[route].add(vid)
        return suppress([{"key": k, "value": v, "browsers": len(b[k])} for k, v in n.items()])
    return suppress(_session_dim(p, dim))


def pages(p, limit=50):
    """Page routes by pageviews and unique browsers."""
    if not is_raw(p):
        return suppress(rollup_dim(p, "pageviews", "route"))[:limit]
    rows = (events(p, "page_view").values("route")
            .annotate(n=Count("pk"), b=Count("visitor_id", distinct=True)).values_list("route", "n", "b"))
    return suppress([{"key": r, "value": n, "browsers": b} for r, n, b in rows])[:limit]


def content(p, limit=50):
    """Public items by views, unique browsers, successful copies, favorites added and Composer additions."""
    ev = events(p, "page_view", "copy_succeeded", "favorite_added", "composer_item_added").exclude(content_id="")
    agg = defaultdict(lambda: {"views": 0, "copies": 0, "favorites": 0, "adds": 0, "b": set()})
    col = {"page_view": "views", "copy_succeeded": "copies", "favorite_added": "favorites", "composer_item_added": "adds"}
    for cid, kind, vid in ev.values_list("content_id", "kind", "visitor_id").iterator(chunk_size=2000):
        a = agg[cid]
        a[col[kind]] += 1
        a["b"].add(vid)
    from apps.library.models import Item
    meta = {i.pk: i for i in Item.objects.public().filter(pk__in=list(agg)).select_related("published_revision")}
    rows = []
    for cid, a in agg.items():
        if cid not in meta:  # withdrawn since: no longer shown as a public content dimension
            continue
        it = meta[cid]
        rows.append({"key": cid, "title": it.published_revision.title if it.published_revision else cid,
                     "kind": it.kind, "lang": it.published_revision.language if it.published_revision else "",
                     "value": a["views"], "copies": a["copies"], "favorites": a["favorites"], "adds": a["adds"],
                     "browsers": len(a["b"])})
    rows.sort(key=lambda r: (-(r["value"] + r["copies"]), r["key"]))
    k = int(settings.ANALYTICS_MIN_COHORT)
    shown = [r for r in rows if r["browsers"] >= k]
    hidden = [r for r in rows if r["browsers"] < k]
    return shown[:limit], {"small_items": len(hidden)}


def locales(p):
    """Copies by interface locale vs. the content's actual locale (mismatch diagnosis)."""
    rows = Counter()
    for ui, data in events(p, "copy_succeeded").values_list("ui_locale", "data"):
        rows[(ui or "?", (data or {}).get("content_locale") or "?")] += 1
    return [{"ui": a, "content": b, "value": n} for (a, b), n in rows.most_common()]


# ---------- search ----------
def searches_used(p):
    ids = set(events(p, "search_completed").exclude(search_id="").values_list("search_id", flat=True))
    if not ids:
        return 0
    used = set(EventLog.objects.filter(search_id__in=ids, kind__in=("copy_succeeded", "composer_item_added"),
                                       traffic__in=p.traffic).values_list("search_id", flat=True))
    return len(used)


def search(p):
    s = events(p, "search_completed")
    n = s.count()
    zero = s.filter(data__results=0).count()
    used = searches_used(p)
    by = lambda key: [{"key": k if k not in (None, "") else "", "value": v, "zero": z} for k, v, z in  # noqa: E731
                      s.values(f"data__{key}").annotate(v=Count("pk"), z=Count("pk", filter=Q(data__results=0)))
                      .values_list(f"data__{key}", "v", "z")]
    opens = Counter()
    for pos in events(p, "search_result_open").values_list("data__position", flat=True):
        pos = pos or 0
        opens["1" if pos == 1 else "2" if pos == 2 else "3" if pos == 3 else "4–10" if pos <= 10 else "11+"] += 1
    return {"searches": n, "zero": zero, "zero_rate": _rate(zero, n), "used": used, "use_rate": _rate(used, n),
            "opens": sum(opens.values()), "opens_by_rank": [{"key": k, "value": opens.get(k, 0)}
                                                           for k in ("1", "2", "3", "4–10", "11+")],
            "by_class": by("qclass"), "by_category": by("category"), "by_language": [
                {"key": k or "", "value": v, "zero": z} for k, v, z in
                s.values("ui_locale").annotate(v=Count("pk"), z=Count("pk", filter=Q(data__results=0)))
                .values_list("ui_locale", "v", "z")],
            "all_languages": by("all_langs")}


# ---------- funnels ----------
def funnels(p):
    out = []
    sids = set(events(p, "search_completed").exclude(search_id="").values_list("search_id", flat=True))
    rel = EventLog.objects.filter(search_id__in=sids, traffic__in=p.traffic)
    list_copy = set(rel.filter(kind="copy_succeeded", data__placement__in=["card", "preview"])
                    .values_list("search_id", flat=True))
    opened = set(rel.filter(kind="search_result_open").values_list("search_id", flat=True))
    detail_copy = set(rel.filter(kind="copy_succeeded", data__placement="detail").values_list("search_id", flat=True))
    out.append({"name": "search_list_copy", "steps": [("searches", len(sids)), ("list_copy", len(list_copy))]})
    out.append({"name": "search_detail_copy", "steps": [("searches", len(sids)), ("opened", len(opened)),
                                                        ("detail_copy", len(opened & detail_copy))]})
    c = composer(p)
    out.append({"name": "composer", "steps": [("started", c["started"]), ("composed", c["composed"]),
                                              ("copied_or_saved", c["completed"])],
                "in_progress": c["in_progress"]})
    for action in ("favorite", "save", "clipboard", "composer"):
        prompts = list(events(p, "signin_prompt").filter(data__action=action).values_list("flow_id", "session_id", "at"))
        if not prompts:
            continue
        flows = {f for f, _, _ in prompts}
        signed = sum(1 for f, s, at in prompts if EventLog.objects.filter(
            session_id=s, kind__in=("signin_completed", "signup_completed"), at__gte=at).exists())
        done = set(EventLog.objects.filter(flow_id__in=flows, kind="flow_completed").values_list("flow_id", flat=True))
        out.append({"name": f"signin_{action}", "steps": [("prompts", len(flows)), ("signed_in", signed),
                                                           ("completed", len(done))]})
    created = (events(p, "clipboard_action").filter(data__action="create", user_id__isnull=False)
               .values("user_id").annotate(first=Min("at")))
    reused = sum(1 for r in created if EventLog.objects.filter(
        user_id=r["user_id"], at__gt=r["first"]).filter(
        Q(kind="copy_succeeded", data__placement="clipboard") | Q(kind="clipboard_action", data__action__in=["copy", "insert"])
        | Q(kind="composer_insert")).exists())
    out.append({"name": "clipboard_reuse", "steps": [("savers", len(created)), ("reused", reused)]})
    for f in out:
        f["steps"] = [{"key": k, "value": v, "rate": _rate(v, f["steps"][0][1]) if i else None,
                       "drop": (f["steps"][i - 1][1] - v) if i else None}
                      for i, (k, v) in enumerate(f["steps"])]
    return out


def composer(p):
    """Drafts first given input in the period; completed = a successful copy or save of that draft within 24 hours.
    Drafts whose 24-hour window has not closed yet are reported as in progress and left out of the rate."""
    inputs = (EventLog.objects.filter(kind__in=("composer_item_added", "composer_text_added"), traffic__in=p.traffic,
                                      data__has_key="draft")
              .values("data__draft").annotate(first=Min("at"), n=Count("pk")))
    now = timezone.now()
    started = [r for r in inputs if p.start <= r["first"] < p.end]
    mature = [r for r in started if r["first"] + COMPOSER_WINDOW <= now]
    done = 0
    for r in mature:
        d = r["data__draft"]
        if EventLog.objects.filter(data__draft=d, at__gte=r["first"], at__lte=r["first"] + COMPOSER_WINDOW).filter(
                Q(kind="copy_succeeded", data__placement__in=["composer", "fused"]) | Q(kind="composer_saved")).exists():
            done += 1
    return {"started": len(mature), "composed": sum(1 for r in mature if r["n"] >= 2), "completed": done,
            "rate": _rate(done, len(mature)), "in_progress": len(started) - len(mature)}


# ---------- retention ----------
def retention(p, subject="browser", days=(1, 7, 30)):
    """Cohorts by the day of the first observed successful use (copy, Composer add, save, favorite). Day N = members
    with another successful use on calendar day N in the reporting timezone. Immature cohorts are labelled."""
    if not is_raw(p):
        return {"available": False}
    key = "visitor_id" if subject == "browser" else "user_id"
    base = EventLog.objects.filter(kind__in=USE, traffic__in=p.traffic, schema__gte=1)
    base = base.exclude(visitor_id="") if key == "visitor_id" else base.filter(user_id__isnull=False)
    activity = defaultdict(set)
    for who, day in base.annotate(d=TruncDate("at", tzinfo=tz())).values_list(key, "d").distinct():
        activity[who].add(day)
    t, k = today(), int(settings.ANALYTICS_MIN_COHORT)
    cohorts = defaultdict(list)
    for who, ds in activity.items():
        first = min(ds)
        if p.first <= first <= p.last:
            cohorts[first].append(who)
    rows, agg = [], {n: [0, 0] for n in days}
    for day in sorted(cohorts):
        members = cohorts[day]
        row = {"day": day, "size": len(members), "suppressed": len(members) < k}
        for n in days:
            target = day + dt.timedelta(days=n)
            if target >= t:
                row[f"d{n}"] = None  # immature
                continue
            back = sum(1 for m in members if target in activity[m])
            row[f"d{n}"] = back / len(members)
            agg[n][0] += back
            agg[n][1] += len(members)
        rows.append(row)
    return {"available": True, "subject": subject, "cohorts": rows,
            "overall": {f"d{n}": _rate(a, b) for n, (a, b) in agg.items()},
            "eligible": {f"d{n}": b for n, (a, b) in agg.items()}}


# ---------- request health ----------
def _pct(sql, params):
    with connection.cursor() as c:
        c.execute(sql, params)
        return c.fetchone()


def health(p):
    start = max(p.start, timezone.now() - dt.timedelta(days=int(settings.ANALYTICS_REQUEST_RETENTION_DAYS)))
    rq = RequestLog.objects.filter(at__gte=start, at__lt=p.end)
    by_traffic = dict(rq.values("traffic").annotate(n=Count("pk")).values_list("traffic", "n"))
    rqh = rq.filter(traffic__in=p.traffic)
    classes = Counter()
    for st, n in rqh.values("status").annotate(n=Count("pk")).values_list("status", "n"):
        classes[f"{st // 100}xx"] += n
    total = sum(classes.values())
    p50, p95 = _pct("SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY duration_ms), "
                    "percentile_cont(0.95) WITHIN GROUP (ORDER BY duration_ms) FROM analytics_requestlog "
                    "WHERE at >= %s AND at < %s AND traffic = ANY(%s)", [start, p.end, list(p.traffic)])
    by_source = []
    for src, n in rqh.values("source").annotate(n=Count("pk")).values_list("source", "n"):
        a, b = _pct("SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY duration_ms), "
                    "percentile_cont(0.95) WITHIN GROUP (ORDER BY duration_ms) FROM analytics_requestlog "
                    "WHERE at >= %s AND at < %s AND traffic = ANY(%s) AND source = %s",
                    [start, p.end, list(p.traffic), src])
        by_source.append({"key": src, "value": n, "p50": a, "p95": b})
    d50, d95 = _pct("SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM received_at - at)), "
                    "percentile_cont(0.95) WITHIN GROUP (ORDER BY extract(epoch FROM received_at - at)) "
                    "FROM analytics_eventlog WHERE at >= %s AND at < %s AND schema >= 1 AND event_id IS NOT NULL",
                    [p.start, p.end])
    ing = IngestHour.objects.filter(hour__gte=p.start, hour__lt=p.end).aggregate(
        accepted=Sum("accepted"), duplicates=Sum("duplicates"), rejected=Sum("rejected"), failed=Sum("failed"))
    top = lambda q: [{"key": k, "value": n} for k, n in  # noqa: E731
                     q.values("path").annotate(n=Count("pk")).order_by("-n", "path").values_list("path", "n")[:15]]
    return {"since": start, "requests": total, "classes": dict(sorted(classes.items())),
            "rate_5xx": _rate(classes.get("5xx", 0), total), "p50": p50, "p95": p95, "by_source": by_source,
            "top_404": top(rqh.filter(status=404)), "top_5xx": top(rqh.filter(status__gte=500)),
            "by_traffic": by_traffic, "unmeasured": rq.filter(measured=False).count(),
            "ingest": {k: v or 0 for k, v in ing.items()}, "delay_p50_s": d50, "delay_p95_s": d95}


def recent_requests(limit=200):
    since = timezone.now() - dt.timedelta(days=int(settings.ANALYTICS_REQUEST_RETENTION_DAYS))
    return (RequestLog.objects.filter(at__gte=since).order_by("-at")
            .values("at", "method", "path", "status", "duration_ms", "source", "traffic", "request_id")[:limit])


# ---------- daily rollups ----------
ROLLUP_DIMS = {"sessions": SESSION_DIMS, "pageviews": ("route",)}


def rollup_day(day, traffic_classes=TRAFFIC):
    """(Re)compute one day's additive totals for every traffic class. Replay-safe: the day's rows are replaced."""
    rows = []
    for tr in traffic_classes:
        p = Period(day, day, (tr,))
        t = totals(p, raw=True)
        for m in ("pageviews", "sessions", "engaged_sessions", "copies", "copy_attempts", "copy_failed",
                  "composer_adds", "favorites_added", "signups", "searches", "zero_result_searches", "searches_used"):
            rows.append(DailyMetric(day=day, metric=m, traffic=tr, value=t[m] or 0))
        rows.append(DailyMetric(day=day, metric="uv_day", traffic=tr, value=t["uv"] or 0))  # never summed
        for dim in SESSION_DIMS:
            for r in _session_dim(p, dim):
                rows.append(DailyMetric(day=day, metric="sessions", dim=dim, key=str(r["key"])[:120], traffic=tr,
                                        value=r["value"]))
                rows.append(DailyMetric(day=day, metric="session_browsers", dim=dim, key=str(r["key"])[:120],
                                        traffic=tr, value=r["browsers"]))
        for route, n in (events(p, "page_view").values("route").annotate(n=Count("pk")).values_list("route", "n")):
            rows.append(DailyMetric(day=day, metric="pageviews", dim="route", key=route[:120], traffic=tr, value=n))
    p = Period(day, day, TRAFFIC)
    with transaction.atomic():
        DailyMetric.objects.filter(day=day).delete()
        DailyMetric.objects.bulk_create(rows)
        RollupRun.objects.update_or_create(day=day, defaults={
            "tz": str(tz()), "definitions": DEFINITIONS, "computed_at": timezone.now(),
            "raw_events": events(p).count(),
            "raw_requests": RequestLog.objects.filter(at__gte=p.start, at__lt=p.end).count()})
    return len(rows)


def rollup_totals(p):
    v = dict(DailyMetric.objects.filter(day__gte=p.first, day__lte=p.last, traffic__in=p.traffic, dim="")
             .exclude(metric="uv_day").values("metric").annotate(s=Sum("value")).values_list("metric", "s"))
    g = lambda k: int(v.get(k, 0))  # noqa: E731
    return {"pageviews": g("pageviews"), "uv": None, "accounts": None, "sessions": g("sessions"),
            "engaged_sessions": g("engaged_sessions"), "bounce_rate": _rate(g("sessions") - g("engaged_sessions"),
                                                                            g("sessions")),
            "copies": g("copies"), "copy_attempts": g("copy_attempts"), "copy_failed": g("copy_failed"),
            "copy_success_rate": _rate(g("copies"), g("copy_attempts")), "composer_adds": g("composer_adds"),
            "favorites_added": g("favorites_added"), "signups": g("signups"), "searches": g("searches"),
            "zero_result_searches": g("zero_result_searches"), "searches_used": g("searches_used")}


def rollup_dim(p, metric, dim):
    q = DailyMetric.objects.filter(day__gte=p.first, day__lte=p.last, traffic__in=p.traffic, dim=dim)
    vals = dict(q.filter(metric=metric).values("key").annotate(s=Sum("value")).values_list("key", "s"))
    # distinct browsers cannot be added across days: the largest single day is a lower bound for suppression
    br = dict(q.filter(metric="session_browsers").values("key").annotate(m=Max("value")).values_list("key", "m"))
    return [{"key": k, "value": int(n), "browsers": int(br.get(k, n))} for k, n in vals.items()]


def report(p, gran="day"):
    """Everything the Overview shows, for one period, with its previous-period comparison."""
    cur, prev = totals(p), totals(p.previous())
    return {"period": p.label(), "coverage": coverage(p), "fresh": freshness(), "totals": cur, "previous": prev,
            "online": online(p.traffic), "series": series(p, gran), "raw": is_raw(p), "definitions": DEFINITIONS}
