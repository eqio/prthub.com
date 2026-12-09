"""Per-session usage log for later analysis: every request (pages, HTMX, API), every record change and
client-side events such as copies. Content is not stored — only ids, paths, query parameters and sizes."""
from django.conf import settings
from django.db import models


class VisitSession(models.Model):
    """One browsing session: a run of requests with no gap longer than ANALYTICS_SESSION_IDLE_MINUTES."""

    id = models.CharField(primary_key=True, max_length=32)
    visitor_id = models.CharField(max_length=32, db_index=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                             related_name="visit_sessions")
    started_at = models.DateTimeField(db_index=True)
    last_seen_at = models.DateTimeField()
    locale = models.CharField(max_length=16, blank=True)
    landing_path = models.CharField(max_length=500, blank=True)
    referrer = models.CharField(max_length=500, blank=True)
    user_agent = models.CharField(max_length=300, blank=True)
    is_bot = models.BooleanField(default=False)
    ip_hash = models.CharField(max_length=16, blank=True)
    request_count = models.PositiveIntegerField(default=0)
    event_count = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-started_at"]


class RequestLog(models.Model):
    SOURCES = [("page", "page"), ("htmx", "htmx"), ("api", "api"), ("ssr", "web app (server)")]

    session = models.ForeignKey(VisitSession, null=True, on_delete=models.CASCADE, related_name="requests")
    user_id = models.BigIntegerField(null=True, blank=True)
    at = models.DateTimeField(db_index=True)
    method = models.CharField(max_length=8)
    path = models.CharField(max_length=500)
    route = models.CharField(max_length=120, blank=True, db_index=True)
    query = models.JSONField(default=dict, blank=True)
    status = models.PositiveSmallIntegerField()
    duration_ms = models.PositiveIntegerField()
    source = models.CharField(max_length=8, choices=SOURCES)
    page = models.CharField(max_length=500, blank=True, help_text="Web-app page that made a server-side API call")
    locale = models.CharField(max_length=16, blank=True)
    response_bytes = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        ordering = ["at"]
        indexes = [models.Index(fields=["session", "at"])]


class EventLog(models.Model):
    """Record changes (record.create/update/delete) and client events (copy, copy_with_values, ...)."""

    session = models.ForeignKey(VisitSession, null=True, blank=True, on_delete=models.CASCADE, related_name="events")
    user_id = models.BigIntegerField(null=True, blank=True)
    at = models.DateTimeField(db_index=True)
    kind = models.CharField(max_length=40, db_index=True)
    model = models.CharField(max_length=60, blank=True)
    object_id = models.CharField(max_length=64, blank=True)
    source = models.CharField(max_length=8, default="web")   # web | worker | cli
    data = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["at"]
        indexes = [models.Index(fields=["session", "at"]), models.Index(fields=["model", "object_id"])]
