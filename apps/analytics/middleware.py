import re
import secrets
import time

from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.urls import Resolver404, resolve
from django.utils import timezone

from . import schema
from .context import current
from .models import RequestLog, VisitSession

SID, VID, OPTOUT = "prt_sid", "prt_vid", "prt_optout"
ID_RE = re.compile(r"^[0-9a-f]{32}$")
SKIP = ("/static/", "/_next/", "/favicon", "/media/")


def client_ip(request):
    """Used transiently (internal-network check only); never stored."""
    if getattr(settings, "ANALYTICS_TRUST_PROXY", False):
        ip = request.META.get("HTTP_X_REAL_IP") or request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")[0]
        if ip.strip():
            return ip.strip()
    return request.META.get("REMOTE_ADDR", "")


def measured(request):
    """Pseudonymous measurement applies unless the site runs in aggregate mode or the visitor opted out
    (Global Privacy Control, Do Not Track when honoured, or the opt-out cookie)."""
    if getattr(settings, "ANALYTICS_MODE", "full") != "full":
        return False
    if request.headers.get("Sec-Gpc") == "1" or request.COOKIES.get(OPTOUT) == "1":
        return False
    if getattr(settings, "ANALYTICS_HONOR_DNT", True) and request.headers.get("Dnt") == "1":
        return False
    return True


def acquisition(request, path):
    """Channel / referrer domain / campaign for a session's first eligible landing (a Django page load)."""
    dom = schema.ref_domain(request.META.get("HTTP_REFERER", ""))
    camp = schema.campaign_value(request.GET.get("utm_campaign") or request.GET.get("utm_source", ""))
    return {"ref_domain": dom, "campaign": camp, "channel": schema.channel_for(dom, camp),
            "landing_route": schema.normalize_path(path)[0], "acquired": True}


class AnalyticsMiddleware:
    """Assigns the session (cookie; a new one after 30 idle minutes) and records each request as a sanitized sample.
    Never stores the raw path, query text, referrer URL, user agent or IP address."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if (not getattr(settings, "ANALYTICS_ENABLED", True) or getattr(settings, "ANALYTICS_MODE", "full") == "off"
                or request.path.startswith(SKIP)):
            return self.get_response(request)
        t0 = time.perf_counter()
        now = timezone.now()
        if not measured(request):
            response = self.get_response(request)
            self._safe_log(request, response, None, t0, now)
            for c in (SID, VID):
                if c in request.COOKIES:
                    response.delete_cookie(c)
            return response
        idle = timezone.timedelta(minutes=getattr(settings, "ANALYTICS_SESSION_IDLE_MINUTES", 30))
        try:
            sess = self._session(request, now, idle)
        except Exception:  # analytics must never break a page
            import logging
            logging.getLogger("prthub.analytics").exception("session setup failed")
            return self.get_response(request)
        try:  # non-human is sticky: a crawler, synthetic check or staff sign-in reclassifies a human session
            cls = schema.traffic_class(request, request.META.get("HTTP_USER_AGENT", ""))
            if sess.traffic == schema.HUMAN and cls != schema.HUMAN:
                VisitSession.objects.filter(pk=sess.pk).update(traffic=cls)
                sess.traffic = cls
        except Exception:
            pass
        request.analytics_session = sess
        token = current.set((sess.pk, None))
        try:
            response = self.get_response(request)
        finally:
            current.reset(token)
        self._safe_log(request, response, sess, t0, now)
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
        if sess is not None and now - sess.last_seen_at < idle:
            return sess
        # A web-app server render may pass a fresh id it just issued, and fires several API calls with it at once:
        # insert with ON CONFLICT DO NOTHING and read the row back, so parallel requests share one session.
        new_id = sid if (ID_RE.match(sid) and sess is None) else secrets.token_hex(16)
        ua = request.META.get("HTTP_USER_AGENT", "")
        device, browser, os_ = schema.ua_families(ua)
        fields = {"locale": (getattr(request, "LANGUAGE_CODE", "") or "")[:16], "traffic": schema.traffic_class(request, ua),
                  "device": device, "browser": browser, "os": os_}
        if self._is_page(request):
            fields.update(acquisition(request, request.path))
        VisitSession.objects.bulk_create([VisitSession(id=new_id, visitor_id=vid, started_at=now, last_seen_at=now,
                                                       **fields)], ignore_conflicts=True)
        return VisitSession.objects.get(pk=new_id)

    @staticmethod
    def _is_page(request):
        return (request.method == "GET" and not request.path.startswith("/api/") and not request.headers.get("HX-Request")
                and request.headers.get("X-Prthub-Ssr") != "1")

    def _safe_log(self, request, response, sess, t0, now):
        try:
            self._log(request, response, sess, t0, now)
        except Exception:  # logging must never break a page
            import logging
            logging.getLogger("prthub.analytics").exception("request log failed")

    def _log(self, request, response, sess, t0, now):
        user = getattr(request, "user", None)
        signed_in = user is not None and user.is_authenticated
        uid = user.pk if (sess is not None and signed_in) else None
        try:
            route = resolve(request.path_info).view_name or ""
        except Resolver404:
            route = ""
        ssr = request.headers.get("X-Prthub-Ssr") == "1"
        source = "ssr" if ssr else "api" if request.path.startswith("/api/") else (
            "htmx" if request.headers.get("HX-Request") else "page")
        size = None if getattr(response, "streaming", False) else len(response.content)
        if sess is not None:
            traffic = sess.traffic
            if traffic == schema.HUMAN and signed_in and user.is_staff:
                traffic = schema.STAFF  # a staff sign-in turns the session into staff traffic
        else:
            traffic = schema.traffic_class(request, request.META.get("HTTP_USER_AGENT", ""))
        with transaction.atomic():
            RequestLog.objects.create(
                request_id=secrets.token_hex(8), session=sess, user_id=uid, at=now, method=request.method[:8],
                path=schema.normalize_path(request.path)[0][:500], route=route[:120],
                query=schema.safe_query(request.GET) if sess is not None else {}, status=response.status_code,
                duration_ms=int((time.perf_counter() - t0) * 1000), source=source,
                page=schema.normalize_path(request.headers.get("X-Prthub-Page", ""))[0][:500] if ssr else "",
                locale=(getattr(request, "LANGUAGE_CODE", "") or request.GET.get("locale", ""))[:16],
                response_bytes=size, traffic=traffic, measured=sess is not None)
            if sess is not None:
                upd = {"last_seen_at": timezone.now(), "request_count": F("request_count") + 1}
                if uid and sess.user_id != uid:
                    upd["user_id"] = uid
                if traffic != sess.traffic:
                    upd["traffic"] = traffic
                VisitSession.objects.filter(pk=sess.pk).update(**upd)
