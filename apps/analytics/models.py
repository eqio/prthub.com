"""First-party analytics (R13). Pseudonymous, allowlisted data only — never prompt, clipboard or search text, query
strings, full URLs or user agents, IP addresses or private object ids in a route dimension. Field rules live in
apps/analytics/schema.py; metric definitions in apps/analytics/metrics.py; the dictionary in docs/ANALYTICS.md."""
from django.conf import settings
from django.db import models

TRAFFIC_CHOICES = [(t, t) for t in ("human", "bot", "staff", "synthetic", "internal")]


class VisitSession(models.Model):
    """A browsing session: a run of activity with no gap of 30 minutes or more. Crossing midnight or signing in does
    not split it. Acquisition is set from the first page view of the session and never reassigned."""

    id = models.CharField(primary_key=True, max_length=32)
    visitor_id = models.CharField(max_length=32, db_index=True)  # first-party browser id (estimates a browser)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                             related_name="visit_sessions")
    started_at = models.DateTimeField(db_index=True)
    last_seen_at = models.DateTimeField()
    locale = models.CharField(max_length=16, blank=True)          # interface language at the start
    traffic = models.CharField(max_length=16, choices=TRAFFIC_CHOICES, default="human", db_index=True)
    device = models.CharField(max_length=16, blank=True)          # desktop | mobile | tablet | bot | unknown
    browser = models.CharField(max_length=24, blank=True)         # family only
    os = models.CharField(max_length=16, blank=True)              # family only
    country = models.CharField(max_length=8, default="unknown")   # coarse; "unknown" unless geography is enabled
    acquired = models.BooleanField(default=False)                 # acquisition fixed by the first page view
    channel = models.CharField(max_length=20, default="direct")
    ref_domain = models.CharField(max_length=120, blank=True)
    campaign = models.CharField(max_length=40, blank=True)        # allowlisted code or "other"
    landing_route = models.CharField(max_length=120, blank=True)
    request_count = models.PositiveIntegerField(default=0)
    event_count = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-started_at"]


class RequestLog(models.Model):
    """One server request (origin-only observation point). Kept briefly (ANALYTICS_REQUEST_RETENTION_DAYS) as a
    sanitized sample; daily rollups keep the totals. `path` holds the normalized route pattern, never the raw path."""

    SOURCES = [("page", "page"), ("htmx", "htmx"), ("api", "api"), ("ssr", "web app (server)")]

    request_id = models.CharField(max_length=16, blank=True)      # random, for correlating an incident
    session = models.ForeignKey(VisitSession, null=True, on_delete=models.CASCADE, related_name="requests")
    user_id = models.BigIntegerField(null=True, blank=True)
    at = models.DateTimeField(db_index=True)
    method = models.CharField(max_length=8)
    path = models.CharField(max_length=500)                       # normalized route pattern
    route = models.CharField(max_length=120, blank=True, db_index=True)  # Django view name
    query = models.JSONField(default=dict, blank=True)            # structural parameters only (schema.safe_query)
    status = models.PositiveSmallIntegerField()
    duration_ms = models.PositiveIntegerField()
    source = models.CharField(max_length=8, choices=SOURCES)
    page = models.CharField(max_length=500, blank=True, help_text="Normalized web-app page of a server-side call")
    locale = models.CharField(max_length=16, blank=True)
    response_bytes = models.PositiveIntegerField(null=True, blank=True)
    traffic = models.CharField(max_length=16, default="human")
    measured = models.BooleanField(default=True)                  # False: opted out — aggregate service counter only

    class Meta:
        ordering = ["at"]
        indexes = [models.Index(fields=["session", "at"])]


class EventLog(models.Model):
    """Product events (schema v1, allowlisted in schema.EVENTS) and record changes (record.create/update/delete).
    Client events carry a unique `event_id`, so replays and retries are stored once."""

    event_id = models.CharField(max_length=36, null=True, blank=True, unique=True)
    schema = models.PositiveSmallIntegerField(default=0)          # 0 = legacy / record change, 1 = R13 schema v1
    session = models.ForeignKey(VisitSession, null=True, blank=True, on_delete=models.CASCADE, related_name="events")
    visitor_id = models.CharField(max_length=32, blank=True, db_index=True)
    user_id = models.BigIntegerField(null=True, blank=True)
    at = models.DateTimeField(db_index=True)                      # when it happened (client time, bounded)
    received_at = models.DateTimeField(null=True, blank=True)     # when the server stored it
    kind = models.CharField(max_length=40, db_index=True)         # event name
    model = models.CharField(max_length=60, blank=True)
    object_id = models.CharField(max_length=64, blank=True)
    content_id = models.CharField(max_length=32, blank=True, db_index=True)  # public item only
    route = models.CharField(max_length=120, blank=True, db_index=True)
    ui_locale = models.CharField(max_length=16, blank=True, db_index=True)
    nav_id = models.CharField(max_length=36, blank=True)
    search_id = models.CharField(max_length=36, blank=True, db_index=True)
    flow_id = models.CharField(max_length=36, blank=True)
    traffic = models.CharField(max_length=16, default="human", db_index=True)
    source = models.CharField(max_length=8, default="web")   # web | worker | cli
    data = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["at"]
        indexes = [models.Index(fields=["session", "at"]), models.Index(fields=["model", "object_id"]),
                   models.Index(fields=["kind", "at"])]


class DailyMetric(models.Model):
    """Additive daily totals in the reporting timezone, kept after raw events expire (13 months by default)."""

    day = models.DateField(db_index=True)
    metric = models.CharField(max_length=40)
    dim = models.CharField(max_length=40, blank=True)
    key = models.CharField(max_length=120, blank=True)
    traffic = models.CharField(max_length=16, default="human")
    value = models.FloatField(default=0)

    class Meta:
        unique_together = [("day", "metric", "dim", "key", "traffic")]


class RollupRun(models.Model):
    """One completed rollup of a day: what was computed, from how much raw data, and under which definitions."""

    day = models.DateField(unique=True)
    tz = models.CharField(max_length=64)
    definitions = models.CharField(max_length=16)
    computed_at = models.DateTimeField()
    raw_events = models.PositiveIntegerField(default=0)
    raw_requests = models.PositiveIntegerField(default=0)


class IngestHour(models.Model):
    """Collection health per hour: accepted, duplicate, rejected and failed client events."""

    hour = models.DateTimeField(unique=True)
    accepted = models.PositiveIntegerField(default=0)
    duplicates = models.PositiveIntegerField(default=0)
    rejected = models.PositiveIntegerField(default=0)
    failed = models.PositiveIntegerField(default=0)
