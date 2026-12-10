"""Event ingestion (schema v1), server-side product events, export and retention."""
import datetime as dt
import logging
import re
import uuid

from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from . import schema
from .context import current
from .models import DailyMetric, EventLog, IngestHour, RequestLog, VisitSession

log = logging.getLogger("prthub.analytics")
EVENT_ID = re.compile(r"^[0-9a-f]{8}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{12}$|^[0-9a-f]{32}$")
SHORT_ID = re.compile(r"^[0-9a-f-]{8,36}$")
MAX_BATCH = 25
MAX_SKEW = timezone.timedelta(hours=72)   # late events are accepted up to this age; older ones are rejected
# Pre-R13 client events (cached pages may still send them): mapped onto schema v1 names.
LEGACY = {"copy": ("copy_succeeded", {"mode": "plain"}), "copy_with_values": ("copy_succeeded", {"mode": "values"}),
          "copy_template": ("copy_succeeded", {"mode": "template"}), "copy_preview": ("copy_succeeded", {"placement": "preview"}),
          "copy_ordered": ("copy_succeeded", {"placement": "composer", "mode": "composition"}),
          "copy_fused": ("copy_succeeded", {"placement": "fused", "mode": "ai_result"}),
          "insert": ("composer_insert", {})}


def _hour(now):
    return now.replace(minute=0, second=0, microsecond=0)


def _bump(**counts):
    try:
        now = timezone.now()
        row, _ = IngestHour.objects.get_or_create(hour=_hour(now))
        IngestHour.objects.filter(pk=row.pk).update(**{k: F(k) + v for k, v in counts.items() if v})
    except Exception:  # health counters must never block ingestion
        log.exception("ingest counter failed")


def _when(ts, now):
    """Client time (ms since epoch), bounded: no future times, nothing older than MAX_SKEW."""
    if not isinstance(ts, (int, float)) or isinstance(ts, bool):
        return now
    try:
        at = dt.datetime.fromtimestamp(ts / 1000, tz=dt.timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None
    if at > now + timezone.timedelta(minutes=2):
        return now
    return at if now - at <= MAX_SKEW else None


def ingest(request, events):
    """Store a batch of client events. Returns counts. Unknown names or fields are dropped before persistence;
    duplicate event ids are ignored, so a retried or replayed batch counts once."""
    sess = getattr(request, "analytics_session", None)
    if sess is None:  # opted out / aggregate mode: no behavioural collection
        return {"accepted": 0, "duplicates": 0, "rejected": 0, "unmeasured": len(events)}
    user = getattr(request, "user", None)
    uid = user.pk if user is not None and user.is_authenticated else None
    now = timezone.now()
    rows, rejected = [], 0
    for ev in events[:MAX_BATCH]:
        if not isinstance(ev, dict):
            rejected += 1
            continue
        name, props = ev.get("name"), ev.get("props") or {}
        if name in LEGACY:  # old shape: {kind, object_id, data}
            name, extra = LEGACY[name]
            props = {**extra, "content": ev.get("object_id", "")}
        eid = str(ev.get("id") or "")
        at = _when(ev.get("ts"), now)
        if name not in schema.CLIENT_EVENTS or not EVENT_ID.match(eid) or at is None or not isinstance(props, dict):
            rejected += 1
            continue
        if name == "clipboard_action" and props.get("action") not in schema.CLIENT_ONLY_CLIPBOARD:
            rejected += 1  # the server records the other clipboard actions itself
            continue
        clean, content = schema.clean_props(name, props)
        route, loc = "", ""
        if name == "page_view":
            route, loc, kind, ident = schema.normalize_path(clean.pop("path", ""))
            if kind == "item":
                content = ident
            elif kind in ("category", "tag"):
                clean[kind] = ident[:64]
        rows.append(EventLog(
            event_id=eid.replace("-", "")[:36], schema=schema.SCHEMA_VERSION, session=sess, visitor_id=sess.visitor_id,
            user_id=uid, at=at, received_at=now, kind=name, content_id=content, route=route,
            ui_locale=(loc or sess.locale)[:16],
            nav_id=_short(ev.get("nav")), search_id=_short(ev.get("search")), flow_id=_short(ev.get("flow")),
            traffic=sess.traffic, data=clean))
    rejected += max(0, len(events) - MAX_BATCH)
    public = schema.public_ids({r.content_id for r in rows})
    for r in rows:
        if r.content_id not in public:
            r.content_id = ""  # private or unknown ids never become a content dimension
    accepted = 0
    if rows:
        try:
            with transaction.atomic():
                EventLog.objects.bulk_create(rows, ignore_conflicts=True)
            accepted = EventLog.objects.filter(event_id__in=[r.event_id for r in rows], received_at=now).count()
        except Exception:
            log.exception("event batch failed")
            _bump(failed=len(rows))
            raise
        _after_ingest(sess, rows, accepted)
    _bump(accepted=accepted, duplicates=len(rows) - accepted, rejected=rejected)
    return {"accepted": accepted, "duplicates": len(rows) - accepted, "rejected": rejected}


def _short(v):
    v = str(v or "")
    return v.replace("-", "")[:36] if SHORT_ID.match(v) else ""


def _after_ingest(sess, rows, accepted):
    upd = {"event_count": F("event_count") + accepted, "last_seen_at": timezone.now()}
    if not sess.acquired:  # the first page view of the session fixes its acquisition (never reassigned)
        pv = next((r for r in sorted(rows, key=lambda r: r.at) if r.kind == "page_view"), None)
        if pv is not None:
            dom = pv.data.get("ref", "")
            camp = pv.data.get("utm_campaign") or pv.data.get("utm_source", "")
            upd.update(acquired=True, ref_domain=dom, campaign=camp, channel=schema.channel_for(dom, camp),
                       landing_route=pv.route)
            VisitSession.objects.filter(pk=sess.pk, acquired=False).update(**upd)
            return
    VisitSession.objects.filter(pk=sess.pk).update(**upd)


def server_event(name, request=None, *, user=None, content="", **props):
    """A persisted action, recorded by the server once the surrounding transaction commits."""
    if getattr(settings, "ANALYTICS_MODE", "full") != "full" or name not in schema.EVENTS:
        return
    sess = getattr(request, "analytics_session", None) if request is not None else None
    if request is not None and sess is None:
        return  # the visitor is not measured
    if sess is None and request is None:
        ctx = current.get()
        sess = VisitSession.objects.filter(pk=ctx[0]).first() if ctx else None
    u = user or (getattr(request, "user", None) if request is not None else None)
    uid = u.pk if u is not None and getattr(u, "is_authenticated", False) else None
    clean, _ = schema.clean_props(name, props)

    def write():
        try:
            now = timezone.now()
            cid = content if content and content in schema.public_ids({content}) else ""
            EventLog.objects.create(
                event_id=uuid.uuid4().hex, schema=schema.SCHEMA_VERSION, session=sess,
                visitor_id=sess.visitor_id if sess else "", user_id=uid, at=now, received_at=now, kind=name,
                content_id=cid, traffic=sess.traffic if sess else "human", source="web" if sess else "worker",
                data=clean)
            if sess is not None:
                VisitSession.objects.filter(pk=sess.pk).update(event_count=F("event_count") + 1)
        except Exception:  # never fail a product action on analytics
            log.exception("server event failed")
    transaction.on_commit(write)


def export_rows(since, until=None, traffic=("human",)):
    """Yield one dict per session (requests and events), oldest first. Pseudonymous; no free text anywhere."""
    qs = VisitSession.objects.filter(started_at__gte=since).order_by("started_at")
    if until is not None:
        qs = qs.filter(started_at__lt=until)
    if traffic:
        qs = qs.filter(traffic__in=traffic)
    for s in qs.iterator(chunk_size=200):
        yield {
            "session": s.pk, "visitor": s.visitor_id, "user_id": s.user_id, "started_at": s.started_at.isoformat(),
            "last_seen_at": s.last_seen_at.isoformat(), "locale": s.locale, "traffic": s.traffic,
            "device": s.device, "browser": s.browser, "os": s.os, "country": s.country, "channel": s.channel,
            "ref_domain": s.ref_domain, "campaign": s.campaign, "landing_route": s.landing_route,
            "requests": [
                {"at": r.at.isoformat(), "method": r.method, "route_pattern": r.path, "view": r.route, "query": r.query,
                 "status": r.status, "ms": r.duration_ms, "source": r.source, "page": r.page, "locale": r.locale}
                for r in RequestLog.objects.filter(session=s).order_by("at", "pk")],
            "events": [
                {"at": e.at.isoformat(), "name": e.kind, "model": e.model, "object_id": e.object_id,
                 "content": e.content_id, "route": e.route, "search": e.search_id, "data": e.data}
                for e in EventLog.objects.filter(session=s).order_by("at", "pk")],
        }


def purge(days=None, request_days=None, aggregate_days=None):
    """Retention: pseudonymous sessions/events, sanitized request samples and daily aggregates each have their own
    period. Returns the number of rows deleted per kind."""
    now = timezone.now()
    days = days if days is not None else settings.ANALYTICS_RETENTION_DAYS
    request_days = request_days if request_days is not None else settings.ANALYTICS_REQUEST_RETENTION_DAYS
    aggregate_days = aggregate_days if aggregate_days is not None else settings.ANALYTICS_AGGREGATE_RETENTION_DAYS
    out = {}
    out["requests"], _ = RequestLog.objects.filter(at__lt=now - timezone.timedelta(days=request_days)).delete()
    cutoff = now - timezone.timedelta(days=days)
    out["sessions"], _ = VisitSession.objects.filter(last_seen_at__lt=cutoff).delete()
    out["events"], _ = EventLog.objects.filter(at__lt=cutoff).delete()
    out["aggregates"], _ = DailyMetric.objects.filter(
        day__lt=(now - timezone.timedelta(days=aggregate_days)).date()).delete()
    out["ingest_hours"], _ = IngestHour.objects.filter(hour__lt=now - timezone.timedelta(days=aggregate_days)).delete()
    return out


def forget_user(user_id):
    """Account deletion: detach the account from analytics now. Sessions and events become anonymous (the browser
    id remains until retention); daily aggregates never identify anyone."""
    VisitSession.objects.filter(user_id=user_id).update(user=None)
    EventLog.objects.filter(user_id=user_id).update(user_id=None)
    RequestLog.objects.filter(user_id=user_id).update(user_id=None)
