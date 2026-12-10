"""Privacy scrub of data recorded before R13: derive coarse families/domains/routes from the stored values, then
the next migration drops the raw columns (full user agent, full referrer, landing path, IP hash). Raw search text
and other free text are removed from stored query parameters and page paths."""
from django.db import migrations

LEGACY_CLIENT = {"copy", "copy_with_values", "copy_template", "copy_preview", "copy_ordered", "copy_fused", "insert",
                 "search_select", "share_open", "language_switch"}


def scrub(apps, schema_editor):
    from apps.analytics import schema as s
    VisitSession = apps.get_model("analytics", "VisitSession")
    RequestLog = apps.get_model("analytics", "RequestLog")
    EventLog = apps.get_model("analytics", "EventLog")
    Item = apps.get_model("library", "Item")

    for v in VisitSession.objects.all().iterator(chunk_size=500):
        dev, br, os_ = s.ua_families(v.user_agent)
        dom = s.ref_domain(v.referrer)
        v.device, v.browser, v.os = dev, br, os_
        v.traffic = "bot" if (v.is_bot or dev == "bot") else "human"
        v.ref_domain, v.channel = dom, s.channel_for(dom, "")
        v.landing_route = s.normalize_path(v.landing_path)[0]
        v.user_agent, v.referrer, v.landing_path, v.ip_hash = "", "", "", ""
        v.save(update_fields=["device", "browser", "os", "traffic", "ref_domain", "channel", "landing_route",
                              "user_agent", "referrer", "landing_path", "ip_hash"])
    traffic = dict(VisitSession.objects.values_list("pk", "traffic"))
    for r in RequestLog.objects.all().iterator(chunk_size=1000):
        q = {}
        for k, val in (r.query or {}).items():
            if k in s.TEXT_PARAMS:
                if str(val).strip():
                    q[k] = "<text>"
            elif k in s.SAFE_PARAMS and __import__("re").fullmatch(s.SAFE_PARAMS[k], str(val)):
                q[k] = val
        r.query = q
        r.path = s.normalize_path(r.path)[0]
        r.page = s.normalize_path(r.page)[0] if r.page else ""
        r.traffic = traffic.get(r.session_id, "human")
        r.save(update_fields=["query", "path", "page", "traffic"])
    public = set(Item.objects.filter(state="published", trashed_at__isnull=True).values_list("pk", flat=True))
    for e in EventLog.objects.filter(kind__in=LEGACY_CLIENT).iterator(chunk_size=500):
        if e.object_id and e.object_id not in public:
            e.object_id = ""  # a private item's id must not stay in a usage event
        e.data = {k: v for k, v in (e.data or {}).items() if k == "chars" and isinstance(v, int)}
        e.save(update_fields=["object_id", "data"])
    for e in EventLog.objects.exclude(session=None).select_related("session").iterator(chunk_size=500):
        EventLog.objects.filter(pk=e.pk).update(visitor_id=e.session.visitor_id, traffic=e.session.traffic,
                                                received_at=e.at)


class Migration(migrations.Migration):
    dependencies = [("analytics", "0002_r13_fields"), ("library", "0001_initial")]
    operations = [migrations.RunPython(scrub, migrations.RunPython.noop)]
