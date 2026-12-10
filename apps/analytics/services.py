from django.utils import timezone

from .models import EventLog, VisitSession

CLIENT_EVENTS = {"copy", "copy_with_values", "copy_template", "copy_preview", "copy_ordered", "copy_fused", "insert",
                 "search_select", "share_open", "language_switch"}


def client_event(request, kind, object_id="", data=None):
    """Client-side event (copy etc.). Returns False when the kind is unknown."""
    if kind not in CLIENT_EVENTS:
        return False
    sess = getattr(request, "analytics_session", None)
    user = getattr(request, "user", None)
    clean = {str(k)[:30]: (v if isinstance(v, (int, float, bool)) else str(v)[:120])
             for k, v in list((data or {}).items())[:10]}
    EventLog.objects.create(session=sess, user_id=user.pk if user and user.is_authenticated else None,
                            at=timezone.now(), kind=kind, object_id=str(object_id)[:64], data=clean)
    if sess is not None:
        from django.db.models import F
        VisitSession.objects.filter(pk=sess.pk).update(event_count=F("event_count") + 1)
    return True


def export_rows(since, until=None, include_bots=False):
    """Yield one dict per session (with its requests and events), oldest first, for JSONL export."""
    from .models import RequestLog
    qs = VisitSession.objects.filter(started_at__gte=since).order_by("started_at")
    if until is not None:
        qs = qs.filter(started_at__lt=until)
    if not include_bots:
        qs = qs.filter(is_bot=False)
    for s in qs.iterator(chunk_size=200):
        yield {
            "session": s.pk, "visitor": s.visitor_id, "user_id": s.user_id, "started_at": s.started_at.isoformat(),
            "last_seen_at": s.last_seen_at.isoformat(), "locale": s.locale, "landing_path": s.landing_path,
            "referrer": s.referrer, "user_agent": s.user_agent, "is_bot": s.is_bot, "ip_hash": s.ip_hash,
            "requests": [
                {"at": r.at.isoformat(), "method": r.method, "path": r.path, "route": r.route, "query": r.query,
                 "status": r.status, "ms": r.duration_ms, "source": r.source, "page": r.page, "locale": r.locale,
                 "bytes": r.response_bytes, "user_id": r.user_id}
                for r in RequestLog.objects.filter(session=s).order_by("at", "pk")],
            "events": [
                {"at": e.at.isoformat(), "kind": e.kind, "model": e.model, "object_id": e.object_id,
                 "source": e.source, "data": e.data, "user_id": e.user_id}
                for e in EventLog.objects.filter(session=s).order_by("at", "pk")],
        }


def purge(days):
    cutoff = timezone.now() - timezone.timedelta(days=days)
    n_sessions, _ = VisitSession.objects.filter(last_seen_at__lt=cutoff).delete()
    n_orphans, _ = EventLog.objects.filter(session__isnull=True, at__lt=cutoff).delete()
    return n_sessions, n_orphans
