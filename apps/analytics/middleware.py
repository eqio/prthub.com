import hashlib
import re
import secrets
import time

from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.urls import Resolver404, resolve
from django.utils import timezone

from .context import current
from .models import RequestLog, VisitSession

SID, VID = "prt_sid", "prt_vid"
ID_RE = re.compile(r"^[0-9a-f]{32}$")
SKIP = ("/static/", "/_next/", "/favicon", "/media/")
BOT_RE = re.compile(r"bot|crawl|spider|slurp|bingpreview|headless|python-requests|curl|wget", re.I)
SENSITIVE_KEYS = {"password", "token", "key", "secret", "csrfmiddlewaretoken", "code"}


def client_ip(request):
    if getattr(settings, "ANALYTICS_TRUST_PROXY", False):
        ip = request.META.get("HTTP_X_REAL_IP") or request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")[0]
        if ip.strip():
            return ip.strip()
    return request.META.get("REMOTE_ADDR", "")


def ip_hash(ip):
    """Salted, truncated hash: groups requests from one address without storing the address."""
    return hashlib.sha256(f"{settings.SECRET_KEY}:{ip}".encode()).hexdigest()[:16] if ip else ""


def _query(request):
    out = {}
    for k in list(request.GET.keys())[:20]:
        if k.lower() in SENSITIVE_KEYS or k == "_rsc":
            continue
        out[k[:40]] = request.GET.get(k, "")[:200]
    return out


class AnalyticsMiddleware:
    """Assigns a session id (cookie, rotates after idle time) and logs every request to RequestLog."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not getattr(settings, "ANALYTICS_ENABLED", True) or request.path.startswith(SKIP):
            return self.get_response(request)
        t0 = time.perf_counter()
        now = timezone.now()
        idle = timezone.timedelta(minutes=getattr(settings, "ANALYTICS_SESSION_IDLE_MINUTES", 30))
        try:
            sess = self._session(request, now, idle)
        except Exception:  # analytics must never break a page
            import logging
            logging.getLogger("prthub.analytics").exception("session setup failed")
            return self.get_response(request)
        request.analytics_session = sess
        token = current.set((sess.pk, None))
        try:
            response = self.get_response(request)
        finally:
            current.reset(token)
        try:
            self._log(request, response, sess, t0, now)
        except Exception:  # logging must never break a page
            import logging
            logging.getLogger("prthub.analytics").exception("request log failed")
        secure = not settings.DEBUG
        response.set_cookie(SID, sess.pk, max_age=int(idle.total_seconds()), httponly=True, samesite="Lax",
                            secure=secure)
        response.set_cookie(VID, sess.visitor_id, max_age=365 * 86400, httponly=True, samesite="Lax", secure=secure)
        return response

    def _session(self, request, now, idle):
        vid = request.COOKIES.get(VID, "")
        vid = vid if ID_RE.match(vid) else secrets.token_hex(16)
        sid = request.COOKIES.get(SID, "")
        sess = VisitSession.objects.filter(pk=sid).first() if ID_RE.match(sid) else None
        if sess is not None and now - sess.last_seen_at <= idle:
            return sess
        # A web-app server render may pass a fresh id it just issued, and fires several API calls with it at once:
        # insert with ON CONFLICT DO NOTHING and read the row back, so parallel requests share one session.
        new_id = sid if (ID_RE.match(sid) and sess is None) else secrets.token_hex(16)
        ua = request.META.get("HTTP_USER_AGENT", "")[:300]
        VisitSession.objects.bulk_create([VisitSession(
            id=new_id, visitor_id=vid, started_at=now, last_seen_at=now,
            locale=getattr(request, "LANGUAGE_CODE", "") or "", landing_path=request.path[:500],
            referrer=request.META.get("HTTP_REFERER", "")[:500], user_agent=ua, is_bot=bool(BOT_RE.search(ua)),
            ip_hash=ip_hash(client_ip(request)))], ignore_conflicts=True)
        return VisitSession.objects.get(pk=new_id)

    def _log(self, request, response, sess, t0, now):
        user = getattr(request, "user", None)
        uid = user.pk if user is not None and user.is_authenticated else None
        try:
            route = resolve(request.path_info).view_name or ""
        except Resolver404:
            route = ""
        ssr = request.headers.get("X-Prthub-Ssr") == "1"
        source = "ssr" if ssr else "api" if request.path.startswith("/api/") else (
            "htmx" if request.headers.get("HX-Request") else "page")
        size = None
        if not getattr(response, "streaming", False):
            size = len(response.content)
        with transaction.atomic():
            RequestLog.objects.create(
                session=sess, user_id=uid, at=now, method=request.method[:8], path=request.path[:500],
                route=route[:120], query=_query(request), status=response.status_code,
                duration_ms=int((time.perf_counter() - t0) * 1000), source=source,
                page=request.headers.get("X-Prthub-Page", "")[:500] if ssr else "",
                locale=getattr(request, "LANGUAGE_CODE", "") or request.GET.get("locale", "")[:16],
                response_bytes=size)
            upd = {"last_seen_at": timezone.now(), "request_count": F("request_count") + 1}
            if uid and sess.user_id != uid:
                upd["user_id"] = uid
            VisitSession.objects.filter(pk=sess.pk).update(**upd)
