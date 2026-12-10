"""R13 analytics workspace: Overview, Acquisition, Pages, Search, Funnels & retention, Health; CSV export.

Viewing needs the operator role; CSV export and the recent-request samples need the admin role and are audited.
Every number comes from apps.analytics.metrics, so cards, tables and exports share one definition.
"""
import csv

from django.http import StreamingHttpResponse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.translation import gettext as _

from apps.analytics import metrics, schema
from apps.core.audit import audit
from apps.core.middleware import mark_private
from apps.core.permissions import admin_required, is_site_admin, operator_required

from .views import _r

SECTIONS = ("overview", "acquisition", "pages", "search", "funnels", "health")
RANGES = ("today", "yesterday", "7d", "30d", "90d", "custom")
GRANS = ("hour", "day", "week", "month")


def labels():
    """Display names for metric keys (the keys themselves stay stable in exports)."""
    return {
        "direct": _("Direct / unknown"), "organic_search": _("Organic search"), "referral": _("Referral"),
        "campaign": _("Campaign"), "social": _("Social"), "internal": _("Internal"),
        "guest": _("Guest"), "signed_in": _("Signed in"), "small": _("Small groups (suppressed)"),
        "human": _("Human"), "bot": _("Known crawlers"), "staff": _("Staff"), "synthetic": _("Synthetic checks"),
        "unknown": _("Unknown"), "": "—",
        "search_list_copy": _("Search → copy from the list"), "search_detail_copy": _("Search → detail → copy"),
        "composer": _("Composer: first input → composed → copied or saved"),
        "signin_favorite": _("Sign-in prompt → sign-in → favorite saved"),
        "signin_save": _("Sign-in prompt → sign-in → saved"),
        "signin_clipboard": _("Sign-in prompt → sign-in → clipboard"),
        "signin_composer": _("Sign-in prompt → sign-in → Composer"),
        "clipboard_reuse": _("Clipboard: saved → used again later"),
        "searches": _("Searches"), "list_copy": _("Copied from the list"), "opened": _("Opened a result"),
        "detail_copy": _("Copied in the detail page"), "started": _("Drafts started"), "composed": _("Two or more parts"),
        "copied_or_saved": _("Copied or saved within 24 h"), "prompts": _("Sign-in prompts"),
        "completed": _("Action completed"), "savers": _("Saved an entry"),
        "reused": _("Used one again"),
    }


def period_from(request):
    g = request.GET
    rng = g.get("range") if g.get("range") in RANGES else "7d"
    traffic = [t for t in g.getlist("traffic") if t in metrics.TRAFFIC] or [schema.HUMAN]
    loc = g.get("ui_locale", "")
    filters = {"ui_locale": loc if schema.LOC[1].match(loc or "") else "",
               "channel": g.get("channel") if g.get("channel") in (
                   "direct", "organic_search", "referral", "campaign", "social", "internal") else "",
               "audience": g.get("audience") if g.get("audience") in ("guest", "signed_in") else ""}
    return metrics.period_for(rng, parse_date(g.get("from") or ""), parse_date(g.get("to") or ""), traffic, **filters)


def _gran(request, p):
    g = request.GET.get("gran")
    if g in GRANS:
        return "day" if (g == "hour" and p.days > 2) else g
    return "hour" if p.days <= 2 else "day" if p.days <= 92 else "week"


def _delta(cur, prev):
    if cur is None or prev in (None, 0):
        return None
    return (cur - prev) / prev


def _chart(points, key="pageviews", w=720, h=160):
    """SVG bar geometry (no inline styles; colours come from CSS classes)."""
    vals = [p[key] or 0 for p in points]
    top = max(vals + [1])
    n = max(len(vals), 1)
    bw = w / n
    bars = []
    for i, (pt, v) in enumerate(zip(points, vals)):
        bh = round((h - 20) * v / top, 1)
        bars.append({"x": round(i * bw + 1, 1), "y": round(h - bh, 1), "w": max(round(bw - 2, 1), 1), "h": bh,
                     "v": v, "at": pt["at"]})
    return {"w": w, "h": h, "bars": bars, "top": top}


def _status(cov, tot):
    if cov["state"] == "none":
        return "no_coverage"
    if cov["unfinished"]:
        return "unfinished"
    if cov["state"] == "partial":
        return "partial"
    return "healthy_zero" if not tot.get("pageviews") else "complete"


@operator_required
def analytics(request, section="overview"):
    if section not in SECTIONS:
        section = "overview"
    p = period_from(request)
    gran = _gran(request, p)
    cov = metrics.coverage(p)
    ctx = {"section": "analytics", "tab": section, "p": p, "gran": gran, "cov": cov, "fresh": metrics.freshness(),
           "labels": labels(), "raw": metrics.is_raw(p), "tz": str(metrics.tz()),
           "min_cohort": metrics.settings.ANALYTICS_MIN_COHORT,
           "can_export": is_site_admin(request.user), "query": request.GET.urlencode(), "ranges": RANGES,
           "grans": GRANS, "traffic_classes": metrics.TRAFFIC, "sections": SECTIONS,
           "definitions": metrics.DEFINITIONS}
    if section == "overview":
        tot, prev = metrics.totals(p), metrics.totals(p.previous())
        cards = [(k, tot.get(k), prev.get(k), _delta(tot.get(k), prev.get(k))) for k in (
            "pageviews", "uv", "sessions", "copies", "signups", "searches")]
        pts = metrics.series(p, gran)
        ctx.update(totals=tot, previous=prev, cards=cards, online=metrics.online(p.traffic), series=pts,
                   chart=_chart(pts), status=_status(cov, tot), top_pages=metrics.pages(p, 10),
                   channels=metrics.acquisition(p, "channel"), countries=metrics.acquisition(p, "country"))
    elif section == "acquisition":
        ctx["dims"] = [(d, metrics.acquisition(p, d)) for d in metrics.SESSION_DIMS + ("exit_route",)
                       if metrics.is_raw(p) or d != "exit_route"]
    elif section == "pages":
        rows, extra = metrics.content(p) if metrics.is_raw(p) else ([], {"small_items": 0})
        ctx.update(routes=metrics.pages(p), content=rows, content_extra=extra, locales=metrics.locales(p))
    elif section == "search":
        ctx["s"] = metrics.search(p)
    elif section == "funnels":
        subject = "account" if request.GET.get("subject") == "account" else "browser"
        ctx.update(funnels=metrics.funnels(p), retention=metrics.retention(p, subject), subject=subject)
    elif section == "health":
        ctx.update(h=metrics.health(p), can_see_requests=is_site_admin(request.user))
        if is_site_admin(request.user) and request.GET.get("recent") == "1":
            audit(request.user, "analytics.recent_requests", None, request=request)
            ctx["recent"] = list(metrics.recent_requests())
    return _r(request, "manage/analytics.html", ctx)


class _Echo:
    def write(self, value):
        return value


def export_rows(p, section, gran):
    """The rows behind a report section, with the same period, filters, timezone and definitions as the screen."""
    head = [("# PRTHub analytics export", ""), ("# section", section), ("# from", p.first.isoformat()),
            ("# to", p.last.isoformat()), ("# timezone", str(metrics.tz())), ("# traffic", ",".join(p.traffic)),
            ("# filters", ";".join(f"{k}={v}" for k, v in sorted(p.filters.items()) if v) or "none"),
            ("# definitions", metrics.DEFINITIONS), ("# generated_at_utc", timezone.now().isoformat(timespec="seconds")),
            ("# coverage", metrics.coverage(p)["state"]),
            ("# suppression", f"groups with fewer than {metrics.settings.ANALYTICS_MIN_COHORT} browsers merged")]
    yield from ([a, b] for a, b in head)
    if section == "overview":
        yield ["metric", "value", "previous"]
        tot, prev = metrics.totals(p), metrics.totals(p.previous())
        for k, v in tot.items():
            yield [k, "" if v is None else v, "" if prev.get(k) is None else prev.get(k)]
        yield []
        yield ["bucket_start", "pageviews", "sessions", "copies", "unique_browsers_in_bucket"]
        for r in metrics.series(p, gran):
            yield [r["at"].isoformat(), r["pageviews"], r["sessions"], r["copies"], "" if r["uv"] is None else r["uv"]]
    elif section == "acquisition":
        yield ["dimension", "key", "sessions", "browsers"]
        for d in metrics.SESSION_DIMS:
            for r in metrics.acquisition(p, d):
                yield [d, "(small groups)" if r.get("suppressed") else r["key"], r["value"],
                       "" if r.get("browsers") is None else r["browsers"]]
    elif section == "pages":
        yield ["route", "pageviews", "browsers"]
        for r in metrics.pages(p, 500):
            yield ["(small groups)" if r.get("suppressed") else r["key"], r["value"], r.get("browsers") or ""]
        if metrics.is_raw(p):
            yield []
            yield ["content_id", "kind", "language", "views", "copies", "favorites", "composer_adds", "browsers"]
            for r in metrics.content(p, 500)[0]:
                yield [r["key"], r["kind"], r["lang"], r["value"], r["copies"], r["favorites"], r["adds"], r["browsers"]]
    elif section == "search":
        s = metrics.search(p)
        yield ["metric", "value"]
        for k in ("searches", "zero", "zero_rate", "used", "use_rate", "opens"):
            yield [k, "" if s[k] is None else s[k]]
        for group in ("opens_by_rank", "by_class", "by_category", "by_language"):
            yield []
            yield [group, "searches_or_opens", "zero_results"]
            for r in s[group]:
                yield [r["key"], r["value"], r.get("zero", "")]
    elif section == "funnels":
        yield ["funnel", "step", "count", "rate_from_first", "drop_from_previous"]
        for f in metrics.funnels(p):
            for st in f["steps"]:
                yield [f["name"], st["key"], st["value"], "" if st["rate"] is None else st["rate"],
                       "" if st["drop"] is None else st["drop"]]
        ret = metrics.retention(p)
        if ret.get("available"):
            yield []
            yield ["cohort_day", "size", "d1", "d7", "d30"]
            k = metrics.settings.ANALYTICS_MIN_COHORT
            for r in ret["cohorts"]:
                if r["size"] < k:
                    yield [r["day"].isoformat(), f"<{k}", "suppressed", "suppressed", "suppressed"]
                else:
                    yield [r["day"].isoformat(), r["size"]] + [
                        "immature" if r[f"d{n}"] is None else round(r[f"d{n}"], 4) for n in (1, 7, 30)]
    elif section == "health":
        h = metrics.health(p)
        yield ["metric", "value"]
        for k in ("requests", "rate_5xx", "p50", "p95", "unmeasured", "delay_p50_s", "delay_p95_s"):
            yield [k, "" if h[k] is None else h[k]]
        for k, v in h["classes"].items():
            yield [f"status_{k}", v]
        for k, v in h["by_traffic"].items():
            yield [f"requests_{k}", v]
        for k, v in h["ingest"].items():
            yield [f"events_{k}", v]
        yield []
        yield ["top_404_route", "requests"]
        for r in h["top_404"]:
            yield [r["key"], r["value"]]


@admin_required
def analytics_export(request, section="overview"):
    if section not in SECTIONS:
        section = "overview"
    p = period_from(request)
    gran = _gran(request, p)
    audit(request.user, "analytics.export", None, request=request, section=section, **p.label())
    w = csv.writer(_Echo())
    resp = StreamingHttpResponse((w.writerow(r) for r in export_rows(p, section, gran)), content_type="text/csv")
    resp["Content-Disposition"] = (f'attachment; filename="prthub-{section}-{p.first:%Y%m%d}-{p.last:%Y%m%d}.csv"')
    return mark_private(resp)

