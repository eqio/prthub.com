"""Custom staff area. Operators manage public content; only site administrators manage keys, models,
prices, budget and roles. Private prompt/clipboard bodies are never shown here."""
import json
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from apps.accounts.models import User
from apps.ai import budget, capacity, keys
from apps.ai.models import ModelPrice, ModelRoute, ProviderKey, ProviderModel, Reservation
from apps.ai.providers import OpenAIProvider, ProviderError, get_provider
from apps.core.audit import audit
from apps.core.middleware import mark_private
from apps.core.models import AuditLog, SiteSettings
from apps.core.permissions import admin_required, operator_required
from apps.jobs.models import JobRecord
from apps.library.editor_views import retry_translation, translation_edit_common
from apps.library.models import (GlossaryEntry, GlossaryState, Item, Report, SourceConfig, Suggestion,
                                 Translation)
from apps.library.services import restore_item, trash_item
from apps.publishing import services as pub
from apps.taxonomy.models import Alias, Category, Tag, TermName
from apps.taxonomy.services import category_tree, merge_category, merge_tag, move_category, names_map
from prthub import launch


def _r(request, tpl, ctx):
    ctx.setdefault("section", tpl.split("/")[-1].split(".")[0])
    return mark_private(render(request, tpl, ctx))


@operator_required
def dashboard(request):
    ctx = {
        "pending_moderation": Item.objects.filter(state=Item.PUBLISHED, moderation_state=Item.MOD_PENDING).count(),
        "open_reports": Report.objects.filter(state="open").count(),
        "failed_jobs": JobRecord.objects.filter(state=JobRecord.FAILED).count(),
        "open_jobs": JobRecord.objects.filter(state__in=[JobRecord.QUEUED, JobRecord.RUNNING, JobRecord.SUBMITTED,
                                                          JobRecord.AMBIGUOUS]).count(),
        "review_translations": Translation.objects.filter(Q(needs_review=True) | Q(state=Translation.FAILED),
                                                          revision__item__state=Item.PUBLISHED).count(),
        "review_taxonomy": Suggestion.objects.filter(needs_review=True, state__in=["accepted", "edited"]).count(),
        "budget": budget.summary(),
        "settings": SiteSettings.get(),
    }
    return _r(request, "manage/dashboard.html", ctx)


# --- users ------------------------------------------------------------------------------

@operator_required
def users(request):
    q = request.GET.get("q", "").strip()
    qs = User.objects.all().order_by("username")
    if q:
        qs = qs.filter(Q(username__icontains=q) | Q(email__icontains=q))
    page = Paginator(qs, 50).get_page(request.GET.get("page"))
    return _r(request, "manage/users.html", {"page": page, "q": q})


@operator_required
def user_detail(request, pk):
    u = get_object_or_404(User, pk=pk)
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "role":
            if not (request.user.is_superuser or request.user.role == User.ROLE_ADMIN):
                audit(request.user, "user.role_denied", u, result="denied", request=request)
                messages.error(request, _("Only site administrators can change roles."))
                return redirect("manage:user", pk)
            role = request.POST.get("role")
            if role in dict(User.ROLES):
                old = u.role
                u.role = role
                u.save()
                audit(request.user, "user.role", u, request=request, old=old, new=role)
        elif action in ("suspend", "reactivate"):
            if u.pk == request.user.pk:
                messages.error(request, _("You cannot suspend yourself."))
                return redirect("manage:user", pk)
            if u.role == User.ROLE_ADMIN and request.user.role != User.ROLE_ADMIN and not request.user.is_superuser:
                raise Http404
            u.is_active = action == "reactivate"
            u.suspended_at = None if u.is_active else timezone.now()
            u.suspended_reason = "" if u.is_active else request.POST.get("reason", "")[:200]
            u.save()
            audit(request.user, f"user.{action}", u, request=request)
        elif action == "quota":
            jobs = request.POST.get("daily_ai_jobs", "").strip()
            usd = request.POST.get("monthly_ai_usd", "").strip()
            old = (u.daily_ai_jobs, str(u.monthly_ai_usd))
            u.daily_ai_jobs = int(jobs) if jobs.isdigit() else None
            try:
                u.monthly_ai_usd = Decimal(usd) if usd else None
            except InvalidOperation:
                u.monthly_ai_usd = None
            u.save()
            audit(request.user, "user.quota", u, request=request, old=old,
                  new=(u.daily_ai_jobs, str(u.monthly_ai_usd)))
        messages.success(request, _("Saved."))
        return redirect("manage:user", pk)
    stats = {"items": Item.objects.filter(owner=u).count(),
             "public": Item.objects.filter(owner=u, state=Item.PUBLISHED).count(),
             "spend": Reservation.objects.filter(user=u, state=Reservation.SETTLED).aggregate(
                 s=Sum("actual_usd"))["s"] or 0}
    return _r(request, "manage/user_detail.html", {"u": u, "stats": stats, "roles": User.ROLES,
                                                   "log": AuditLog.objects.filter(target_type="user",
                                                                                  target_id=str(u.pk))[:30]})


# --- taxonomy -------------------------------------------------------------------------------

@operator_required
def taxonomy(request):
    lang = translation.get_language()
    roots, idx = category_tree(lang)
    tags = list(Tag.objects.all().order_by("id"))
    tnames = names_map("tag", [t.pk for t in tags], lang)
    for t in tags:
        t.display = tnames.get(t.pk, t.pk)
        t.count = t.itemtag_set.count()
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            with transaction.atomic():
                _taxonomy_action(request, action)
            messages.success(request, _("Saved."))
        except ValidationError as e:
            messages.error(request, " ".join(e.messages))
        return redirect("manage:taxonomy")
    flat = []

    def walk(nodes):
        for n in nodes:
            n.indent = "\u2003" * n.depth
            flat.append(n)
            walk(n.kids)
    walk(roots)
    return _r(request, "manage/taxonomy.html", {"flat": flat, "tags": tags,
                                                "aliases": Alias.objects.all().order_by("term")[:300]})


def _names_from_post(request):
    out = {}
    for code in launch.LOCALE_CODES:
        v = request.POST.get(f"name_{code}", "").strip()
        if v:
            out[code] = v[:120]
    return out


def _taxonomy_action(request, action):
    u = request.user
    if action == "add_category":
        cid = request.POST.get("id", "").strip()
        if not cid or Category.objects.filter(pk=cid).exists():
            raise ValidationError(_("Choose a new, unique category ID."))
        parent = Category.objects.filter(pk=request.POST.get("parent") or None).first()
        c = Category.objects.create(id=cid, parent=parent, sort_order=int(request.POST.get("sort_order") or 0))
        for loc, name in (_names_from_post(request) or {"en": cid}).items():
            TermName.objects.update_or_create(kind="category", term_id=c.pk, locale=loc, defaults={"name": name})
        audit(u, "taxonomy.add_category", c, parent=getattr(parent, "pk", None))
    elif action == "move_category":
        c = get_object_or_404(Category, pk=request.POST.get("id"))
        parent = Category.objects.filter(pk=request.POST.get("parent") or None).first()
        move_category(c, parent, u, sort_order=int(request.POST.get("sort_order") or c.sort_order))
    elif action == "merge_category":
        merge_category(get_object_or_404(Category, pk=request.POST.get("src")),
                       get_object_or_404(Category, pk=request.POST.get("dst")), u)
        _reindex_all_public()
    elif action == "add_tag":
        tid = request.POST.get("id", "").strip()
        if not tid or Tag.objects.filter(pk=tid).exists():
            raise ValidationError(_("Choose a new, unique tag ID."))
        t = Tag.objects.create(id=tid, curated=bool(request.POST.get("curated")))
        for loc, name in (_names_from_post(request) or {"en": tid}).items():
            TermName.objects.update_or_create(kind="tag", term_id=t.pk, locale=loc, defaults={"name": name})
        audit(u, "taxonomy.add_tag", t)
    elif action == "curate_tag":
        t = get_object_or_404(Tag, pk=request.POST.get("id"))
        t.curated = not t.curated
        t.save(update_fields=["curated"])
        audit(u, "taxonomy.curate_tag", t, curated=t.curated)
    elif action == "merge_tag":
        merge_tag(get_object_or_404(Tag, pk=request.POST.get("src")), get_object_or_404(Tag, pk=request.POST.get("dst")), u)
        _reindex_all_public()
    elif action == "rename":
        kind = request.POST.get("kind")
        tid = request.POST.get("id")
        for loc, name in _names_from_post(request).items():
            TermName.objects.update_or_create(kind=kind, term_id=tid, locale=loc, defaults={"name": name})
        audit(u, "taxonomy.rename", None, kind=kind, id=tid)
    elif action == "add_alias":
        a = Alias(kind=request.POST.get("alias_kind", "alias"), term=request.POST.get("term", "").strip(),
                  locale=request.POST.get("locale", ""), target_kind=request.POST.get("target_kind", ""),
                  target_id=request.POST.get("target_id", ""), expansion=request.POST.get("expansion", "").strip())
        if not a.term:
            raise ValidationError(_("Enter the alias term."))
        a.save()
        audit(u, "taxonomy.add_alias", a, term=a.term)
        _reindex_all_public()


def _reindex_all_public():
    from apps.search.indexer import reindex_item
    ids = list(Item.objects.filter(trashed_at__isnull=True).values_list("pk", flat=True))
    transaction.on_commit(lambda: [reindex_item(i) for i in ids])


@operator_required
def review_taxonomy(request):
    rows = Suggestion.objects.filter(needs_review=True).exclude(state="discarded").select_related("revision__item")
    if request.method == "POST":
        s = get_object_or_404(Suggestion, pk=request.POST.get("id"), needs_review=True)
        if request.POST.get("action") == "approve" and s.kind == "new_tag":
            tid = request.POST.get("new_id", "").strip() or s.value["name"].lower().replace(" ", "-")[:60]
            tag, _created = Tag.objects.get_or_create(pk=tid)
            TermName.objects.get_or_create(kind="tag", term_id=tag.pk, locale="en", defaults={"name": s.value["name"]})
            audit(request.user, "taxonomy.approve_new_tag", tag, suggestion=s.pk)
        elif request.POST.get("action") == "approve" and s.kind == "new_category":
            cid = request.POST.get("new_id", "").strip() or s.value["name"].lower().replace(" ", "-")[:60]
            parent = Category.objects.filter(pk=request.POST.get("parent") or None).first()
            cat, _created = Category.objects.get_or_create(pk=cid, defaults={"parent": parent})
            TermName.objects.get_or_create(kind="category", term_id=cat.pk, locale="en",
                                           defaults={"name": s.value["name"]})
            audit(request.user, "taxonomy.approve_new_category", cat, suggestion=s.pk)
        s.needs_review = False
        s.save(update_fields=["needs_review"])
        return redirect("manage:review_taxonomy")
    # operators see only the proposed term, never the private prompt text
    return _r(request, "manage/review_taxonomy.html", {"rows": rows})


# --- glossary & sources ------------------------------------------------------------------

@operator_required
def glossary(request):
    if request.method == "POST":
        action = request.POST.get("action")
        with transaction.atomic():
            if action == "delete":
                g = get_object_or_404(GlossaryEntry, pk=request.POST.get("id"))
                g.delete()
                audit(request.user, "glossary.delete", g, term=g.term)
            else:
                trans = {code: request.POST.get(f"t_{code}", "").strip() for code in launch.LOCALE_CODES
                         if request.POST.get(f"t_{code}", "").strip()}
                g, _c = GlossaryEntry.objects.update_or_create(
                    term=request.POST.get("term", "").strip(), locale=request.POST.get("locale", "en"),
                    defaults={"translations": trans, "protected": bool(request.POST.get("protected")),
                              "industry": request.POST.get("industry", ""), "note": request.POST.get("note", "")})
                audit(request.user, "glossary.save", g, term=g.term)
            v = GlossaryState.bump()
        messages.success(request, _("Glossary updated (version %(v)s).") % {"v": v})
        return redirect("manage:glossary")
    return _r(request, "manage/glossary.html", {"entries": GlossaryEntry.objects.all().order_by("term"),
                                                "version": GlossaryState.current(),
                                                "locales": launch.LOCALE_CODES})


@operator_required
def sources(request):
    if request.method == "POST":
        cfg = SourceConfig.objects.filter(pk=request.POST.get("id")).first() or SourceConfig()
        cfg.platform = request.POST.get("platform", cfg.platform).strip()
        cfg.name = request.POST.get("name", cfg.name).strip()
        cfg.enabled = bool(request.POST.get("enabled"))
        cfg.connector = request.POST.get("connector", "manual")
        cfg.allowed_hosts = [h.strip() for h in request.POST.get("allowed_hosts", "").split(",") if h.strip()]
        cfg.api_base = request.POST.get("api_base", "").strip()
        cfg.default_license = request.POST.get("default_license", "unknown")
        cfg.default_redistribution = request.POST.get("default_redistribution", "unknown")
        cfg.rate_per_minute = int(request.POST.get("rate_per_minute") or 30)
        cfg.license_note = request.POST.get("license_note", "")[:300]
        cfg.save()
        audit(request.user, "source.save", cfg, platform=cfg.platform, enabled=cfg.enabled)
        messages.success(request, _("Saved."))
        return redirect("manage:sources")
    from apps.library.models import LICENSES
    return _r(request, "manage/sources.html", {"sources": SourceConfig.objects.all(), "licenses": LICENSES})


# --- moderation, reports, content ------------------------------------------------------------

@operator_required
def moderation(request):
    if request.method == "POST":
        item = get_object_or_404(Item, pk=request.POST.get("id"), state=Item.PUBLISHED)
        if request.POST.get("action") == "approve":
            pub.approve(item, request.user, request=request)
        else:
            pub.reject(item, request.user, request=request, reason=request.POST.get("reason", ""))
        return redirect("manage:moderation")
    pending = Item.objects.filter(state=Item.PUBLISHED, moderation_state=Item.MOD_PENDING).select_related(
        "published_revision", "owner")
    return _r(request, "manage/moderation.html", {"pending": pending})


@operator_required
def reports(request):
    if request.method == "POST":
        r = get_object_or_404(Report, pk=request.POST.get("id"))
        action = request.POST.get("action")
        if action == "withdraw" and r.item.state == Item.PUBLISHED:
            pub.withdraw(r.item, request.user, request=request, reason=f"report:{r.pk}")
        r.state = "dismissed" if action == "dismiss" else "resolved"
        r.handled_by = request.user
        r.save()
        audit(request.user, f"report.{action}", r, item=r.item_id)
        return redirect("manage:reports")
    rows = Report.objects.select_related("item__published_revision", "reporter").order_by("state", "-created_at")
    return _r(request, "manage/reports.html", {"rows": rows[:200]})


def _content_queryset(request):
    qs = Item.objects.exclude(state=Item.PRIVATE).select_related("published_revision", "owner")
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(pk=q) | Q(published_revision__title__icontains=q) | Q(owner__username__iexact=q))
    state = request.GET.get("state", "")
    if state in ("published", "withdrawn"):
        qs = qs.filter(state=state)
    if request.GET.get("trash") == "1":
        qs = qs.filter(trashed_at__isnull=False)
    elif request.GET.get("trash") != "all":
        qs = qs.filter(trashed_at__isnull=True)
    cat = request.GET.get("cat")
    if cat:
        c = Category.objects.filter(pk=cat).first()
        if c:
            qs = qs.filter(categories__in=c.descendant_ids()).distinct()
    owner = request.GET.get("owner")
    if owner:
        qs = qs.filter(owner__username=owner)
    return qs.order_by("-published_at")


@operator_required
def content(request):
    qs = _content_queryset(request)
    page = Paginator(qs, 50).get_page(request.GET.get("page"))
    return _r(request, "manage/content.html", {"page": page, "params": request.GET, "count": qs.count()})


@operator_required
def bulk(request):
    """Two-step bulk action: preview the affected count, then confirm."""
    action = request.POST.get("action") or request.GET.get("action")
    if action not in ("withdraw", "restore_publication", "trash", "restore"):
        raise Http404
    qs = _content_queryset(request)
    ids = request.POST.getlist("ids") if request.method == "POST" and request.POST.getlist("ids") else None
    if ids is not None:
        qs = qs.filter(pk__in=ids)
    affected = list(qs.values_list("pk", flat=True)[:5000])
    if request.method == "POST" and request.POST.get("confirm") == "1":
        done = 0
        for item in Item.objects.filter(pk__in=affected):
            try:
                if action == "withdraw" and item.state == Item.PUBLISHED:
                    pub.withdraw(item, request.user, request=request, reason="bulk")
                    done += 1
                elif action == "restore_publication" and item.state == Item.WITHDRAWN:
                    item.current_revision = item.published_revision or item.current_revision
                    pub.publish(item, item.owner, request=request)
                    done += 1
                elif action == "trash" and item.trashed_at is None:
                    trash_item(request.user, item, request=request)
                    done += 1
                elif action == "restore" and item.trashed_at is not None:
                    restore_item(request.user, item, request=request)
                    done += 1
            except ValidationError:
                continue
        audit(request.user, f"bulk.{action}", None, request=request, requested=len(affected), affected=done,
              filters={k: v for k, v in request.GET.items()})
        messages.success(request, _("%(n)s of %(m)s items changed.") % {"n": done, "m": len(affected)})
        return redirect(reverse("manage:content") + "?" + request.GET.urlencode())
    return _r(request, "manage/bulk_confirm.html", {"action": action, "affected": affected, "count": len(affected),
                                                    "query": request.GET.urlencode(), "ids": ids or []})


@operator_required
def translations_review(request):
    loc = request.GET.get("locale", "")
    state = request.GET.get("state", "review")
    qs = Translation.objects.filter(revision__item__state=Item.PUBLISHED).select_related("revision__item")
    if state == "review":
        qs = qs.filter(needs_review=True)
    elif state in ("failed", "pending", "ready", "human_reviewed"):
        qs = qs.filter(state=state)
    if loc:
        qs = qs.filter(locale=loc)
    if request.method == "POST":
        tr = get_object_or_404(Translation, pk=request.POST.get("id"), revision__item__state=Item.PUBLISHED)
        if request.POST.get("action") == "retry":
            retry_translation(tr)
            audit(request.user, "translation.retry", tr, request=request, locale=tr.locale)
        elif request.POST.get("action") == "approve":
            Translation.objects.filter(pk=tr.pk).update(needs_review=False, state=Translation.REVIEWED,
                                                        reviewed_by=request.user, reviewed_at=timezone.now())
            audit(request.user, "translation.approve", tr, request=request, locale=tr.locale)
        elif request.POST.get("action") == "retry_all_failed":
            n = 0
            for t in qs.filter(state=Translation.FAILED)[:500]:
                retry_translation(t)
                n += 1
            audit(request.user, "translation.retry_bulk", None, request=request, affected=n, locale=loc)
        return redirect(reverse("manage:translations") + "?" + request.GET.urlencode())
    page = Paginator(qs.order_by("-updated_at"), 50).get_page(request.GET.get("page"))
    counts = dict(Translation.objects.filter(revision__item__state=Item.PUBLISHED).values_list("state")
                  .annotate(n=Count("id")).values_list("state", "n"))
    return _r(request, "manage/translations.html", {"page": page, "loc": loc, "state": state,
                                                    "locales": launch.LOCALE_CODES, "counts": counts})


@operator_required
def translation_edit(request, tr_id):
    tr = get_object_or_404(Translation, pk=tr_id, revision__item__state=Item.PUBLISHED)
    return translation_edit_common(request, tr.revision.item, tr, redirect_to=("manage:translations",))


# --- jobs, audit, import/export ---------------------------------------------------------

@operator_required
def jobs(request):
    qs = JobRecord.objects.all()
    for f in ("kind", "state", "target_locale"):
        v = request.GET.get(f)
        if v:
            qs = qs.filter(**{f: v})
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(pk=q) if q.isdigit() else Q(fingerprint__startswith=q) | Q(provider_request_id=q) |
                       Q(revision__item_id=q) | Q(custom_id=q))
    if request.method == "POST":
        job = get_object_or_404(JobRecord, pk=request.POST.get("id"))
        action = request.POST.get("action")
        if action == "retry" and job.state in (JobRecord.FAILED, JobRecord.CANCELLED):
            from apps.jobs.dispatch import enqueue
            enqueue(job.kind, job.fingerprint, revision=job.revision, owner=job.owner, target_locale=job.target_locale,
                    rules_version=job.rules_version, priority=job.priority, payload=job.payload, requeue_failed=True)
        elif action == "cancel" and job.is_open:
            JobRecord.objects.filter(pk=job.pk).update(state=JobRecord.CANCELLED, cancel_reason="operator")
        audit(request.user, f"job.{action}", job, request=request)
        return redirect(reverse("manage:jobs") + "?" + request.GET.urlencode())
    page = Paginator(qs.select_related("revision").order_by("-created_at"), 50).get_page(request.GET.get("page"))
    stats = dict(JobRecord.objects.values_list("state").annotate(n=Count("id")).values_list("state", "n"))
    return _r(request, "manage/jobs.html", {"page": page, "params": request.GET, "stats": stats,
                                            "kinds": JobRecord.KINDS, "states": JobRecord.STATES})


@operator_required
def audit_log(request):
    qs = AuditLog.objects.select_related("actor")
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(action__icontains=q) | Q(target_id=q) | Q(actor__username__iexact=q))
    page = Paginator(qs, 100).get_page(request.GET.get("page"))
    return _r(request, "manage/audit.html", {"page": page, "q": q})


EXPORT_FIELDS = ["id", "kind", "state", "owner", "license", "attribution", "primary_category", "categories", "tags",
                 "published_at", "title", "summary", "language", "public_body", "favorite_count"]


@operator_required
def export(request):
    scope = request.GET.get("scope", "")
    if scope == "public_items":
        rows = []
        for it in _content_queryset(request).filter(state=Item.PUBLISHED).prefetch_related("categories", "tags"):
            rev = it.published_revision
            rows.append({"id": it.pk, "kind": it.kind, "state": it.state, "owner": it.owner.username,
                         "license": it.license, "attribution": it.attribution,
                         "primary_category": it.primary_category_id,
                         "categories": [c.pk for c in it.categories.all()], "tags": [t.pk for t in it.tags.all()],
                         "published_at": it.published_at.isoformat() if it.published_at else None,
                         "title": rev.title, "summary": rev.summary, "language": rev.language,
                         "public_body": rev.body, "favorite_count": it.favorite_count})
        data = {"scope": scope, "fields": EXPORT_FIELDS, "count": len(rows), "items": rows}
    elif scope == "taxonomy":
        data = {"scope": scope,
                "categories": list(Category.objects.values("id", "parent_id", "sort_order", "is_active",
                                                           "merged_into_id")),
                "tags": list(Tag.objects.values("id", "curated", "is_active", "merged_into_id")),
                "names": list(TermName.objects.values("kind", "term_id", "locale", "name")),
                "aliases": list(Alias.objects.values("kind", "term", "locale", "target_kind", "target_id",
                                                     "expansion"))}
    elif scope == "glossary":
        data = {"scope": scope, "entries": list(GlossaryEntry.objects.values("term", "locale", "translations",
                                                                             "protected", "industry", "note"))}
    elif scope == "audit":
        data = {"scope": scope, "entries": [
            {"at": a.created_at.isoformat(), "actor": a.actor.username if a.actor else None, "action": a.action,
             "target": f"{a.target_type}:{a.target_id}", "result": a.result, "detail": a.detail}
            for a in AuditLog.objects.select_related("actor")[:5000]]}
    else:
        return _r(request, "manage/export.html", {})
    audit(request.user, "export", None, request=request, scope=scope,
          count=data.get("count") or len(next(v for v in data.values() if isinstance(v, list))))
    resp = HttpResponse(json.dumps(data, ensure_ascii=False, indent=1, default=str),
                        content_type="application/json; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="prthub-{scope}.json"'
    return mark_private(resp)


@operator_required
@require_POST
def import_data(request):
    f = request.FILES.get("file")
    try:
        data = json.loads(f.read().decode("utf-8")) if f else {}
    except ValueError:
        messages.error(request, _("The file is not valid JSON."))
        return redirect("manage:export")
    n = 0
    with transaction.atomic():
        if data.get("scope") == "glossary":
            for e in data.get("entries", []):
                GlossaryEntry.objects.update_or_create(term=e["term"], locale=e.get("locale", "en"), defaults={
                    "translations": e.get("translations", {}), "protected": e.get("protected", False),
                    "industry": e.get("industry", ""), "note": e.get("note", "")})
                n += 1
            GlossaryState.bump()
        elif data.get("scope") == "taxonomy":
            for c in sorted(data.get("categories", []), key=lambda c: c.get("parent_id") is not None):
                Category.objects.get_or_create(pk=c["id"], defaults={"parent_id": c.get("parent_id"),
                                                                     "sort_order": c.get("sort_order", 0)})
                n += 1
            for t in data.get("tags", []):
                Tag.objects.get_or_create(pk=t["id"], defaults={"curated": t.get("curated", False)})
                n += 1
            for nm in data.get("names", []):
                TermName.objects.update_or_create(kind=nm["kind"], term_id=nm["term_id"], locale=nm["locale"],
                                                  defaults={"name": nm["name"]})
        else:
            messages.error(request, _("Unsupported import scope."))
            return redirect("manage:export")
    audit(request.user, "import_data", None, request=request, scope=data.get("scope"), affected=n)
    messages.success(request, _("Imported %(n)s records.") % {"n": n})
    return redirect("manage:export")


# --- AI administration (site administrators only) ---------------------------------------------

@admin_required
def ai_settings(request):
    s = SiteSettings.get()
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "add_key":
            secret = request.POST.get("secret", "")
            try:
                k = keys.store_key(request.POST.get("provider", "openai"), request.POST.get("label", "default")[:80],
                                   secret, request.user, request=request)
                messages.success(request, _("Key saved: %(m)s") % {"m": k.masked})
            except Exception as e:  # never echo the secret
                messages.error(request, _("Key not saved: %(e)s") % {"e": type(e).__name__})
        elif action in ("test_key", "rotate_key", "enable_key", "disable_key", "select_key"):
            k = get_object_or_404(ProviderKey, pk=request.POST.get("id"))
            if action == "test_key":
                ok, msg = _test_key(k)
                keys.record_test(k, ok, msg)
                audit(request.user, "provider_key.test", k, request=request, ok=ok, masked=k.masked)
                (messages.success if ok else messages.error)(request, msg)
            elif action == "rotate_key":
                new = keys.rotate_key(k, request.POST.get("secret", ""), request.user, request=request)
                messages.success(request, _("Rotated. Active key: %(m)s") % {"m": new.masked})
            elif action == "enable_key":
                keys.set_enabled(k, True, request.user, request=request)
            elif action == "disable_key":
                keys.set_enabled(k, False, request.user, request=request)
            elif action == "select_key":
                keys.select_key(k, request.user, request=request)
        elif action == "route":
            r = get_object_or_404(ModelRoute, task=request.POST.get("task"))
            old = (r.provider, r.model, r.max_output_tokens, r.enabled)
            model = request.POST.get("model", r.model).strip()
            pm = ProviderModel.objects.filter(provider=r.provider, model=model).first()
            if ProviderModel.objects.exists() and (pm is None or not pm.available):
                messages.error(request, _("Model %(m)s is not verified for this account. Run the catalog check.")
                               % {"m": model})
                return redirect("manage:ai")
            r.model = model
            r.max_output_tokens = int(request.POST.get("max_output_tokens") or r.max_output_tokens)
            r.enabled = bool(request.POST.get("enabled"))
            r.use_batch = bool(request.POST.get("use_batch"))
            r.save()
            audit(request.user, "route.update", r, request=request, task=r.task, old=old,
                  new=(r.provider, r.model, r.max_output_tokens, r.enabled))
        elif action == "price":
            try:
                p = ModelPrice.objects.create(
                    provider=request.POST.get("provider", "openai"), model=request.POST.get("model", "").strip(),
                    input_per_mtok=Decimal(request.POST.get("input_per_mtok")),
                    output_per_mtok=Decimal(request.POST.get("output_per_mtok")),
                    batch_discount=Decimal(request.POST.get("batch_discount") or "0.5"), created_by=request.user)
                audit(request.user, "price.add", p, request=request, model=p.model, input=str(p.input_per_mtok),
                      output=str(p.output_per_mtok))
            except (InvalidOperation, TypeError):
                messages.error(request, _("Enter valid prices."))
        elif action == "budget":
            old = {"budget": str(s.monthly_budget_usd), "guest": s.guest_fusion_allowance}
            try:
                s.monthly_budget_usd = Decimal(request.POST.get("monthly_budget_usd"))
                s.retry_reserve_pct = Decimal(request.POST.get("retry_reserve_pct") or "0")
            except (InvalidOperation, TypeError):
                messages.error(request, _("Enter a valid amount."))
                return redirect("manage:ai")
            s.guest_fusion_allowance = int(request.POST.get("guest_fusion_allowance") or 0)
            s.guest_daily_quota = int(request.POST.get("guest_daily_quota") or 0)
            s.guest_rate_per_ip_hour = int(request.POST.get("guest_rate_per_ip_hour") or 0)
            s.user_daily_ai_jobs = int(request.POST.get("user_daily_ai_jobs") or 0)
            s.paid_ai_enabled = bool(request.POST.get("paid_ai_enabled"))
            pol = request.POST.get("publication_policy")
            if pol in ("author_confirmed", "pre_moderation"):
                s.publication_policy = pol
            s.save()
            audit(request.user, "settings.update", s, request=request, old=old,
                  new={"budget": str(s.monthly_budget_usd), "guest": s.guest_fusion_allowance,
                       "paid": s.paid_ai_enabled, "policy": s.publication_policy})
        elif action == "catalog":
            ok, msg = _check_catalog(request.user)
            (messages.success if ok else messages.error)(request, msg)
        return redirect("manage:ai")
    from apps.ai.routes import ensure_defaults
    ensure_defaults()
    return _r(request, "manage/ai.html", {
        "keys": ProviderKey.objects.all().order_by("-created_at"), "routes": ModelRoute.objects.all().order_by("task"),
        "prices": ModelPrice.objects.all()[:50], "settings": s, "models": ProviderModel.objects.all().order_by("model"),
        "env_key": bool(settings.OPENAI_API_KEY_ENV)})


def _test_key(k):
    try:
        provider = get_provider(k.provider, secret=keys.secret_for(k))
        models = provider.list_models()
        return True, _("Key works: %(n)s models visible.") % {"n": len(models)}
    except ProviderError as e:
        return False, _("Key test failed: %(e)s") % {"e": str(e)[:120]}
    except Exception as e:
        return False, _("Key test failed: %(e)s") % {"e": type(e).__name__}


def _check_catalog(user):
    try:
        provider = get_provider("openai")
        ids = provider.list_models()
    except Exception as e:
        return False, _("Catalog check failed: %(e)s") % {"e": type(e).__name__}
    wanted = set(ModelRoute.objects.values_list("model", flat=True)) | set(
        ModelPrice.objects.values_list("model", flat=True)) | {"gpt-6-luna"}
    for m in sorted(wanted):
        available = m in ids
        structured = False
        note = ""
        if available and isinstance(provider, OpenAIProvider):
            try:
                structured = provider.probe_structured(m)
            except Exception as e:
                note = type(e).__name__
        elif available:
            structured = provider.probe_structured(m)
        ProviderModel.objects.update_or_create(provider="openai", model=m, defaults={
            "available": available, "supports_structured": structured, "supports_batch": available,
            "checked_at": timezone.now(), "note": note})
    audit(user, "provider.catalog_check", None, models=sorted(wanted), visible=len(ids))
    return True, _("Catalog checked: %(n)s models visible to this account.") % {"n": len(ids)}


@admin_required
def usage(request):
    period = request.GET.get("period") or budget.current_period_key()
    res = Reservation.objects.filter(period__period=period)
    by = {}
    for dim in ("task", "model", "pool"):
        by[dim] = list(res.values(dim).annotate(
            settled=Sum("actual_usd"), reserved=Sum("estimated_usd", filter=Q(state__in=["reserved", "ambiguous"])),
            tin=Sum("input_tokens"), tout=Sum("output_tokens"), retries=Sum("retries"), n=Count("id")).order_by(dim))
    by_user = list(res.filter(user__isnull=False).values("user__username").annotate(
        settled=Sum("actual_usd"), n=Count("id")).order_by("-settled")[:30])
    pending = dict(JobRecord.objects.filter(state__in=[JobRecord.QUEUED, JobRecord.RUNNING, JobRecord.SUBMITTED,
                                                       JobRecord.AMBIGUOUS]).values_list("kind")
                   .annotate(n=Count("id")).values_list("kind", "n"))
    retries = JobRecord.objects.filter(attempts__gt=1).count()
    est = capacity.estimate()
    periods = list(Reservation.objects.values_list("period__period", flat=True).distinct())
    if request.GET.get("format") == "json":
        return mark_private(JsonResponse({"period": period, "budget": {k: str(v) for k, v in budget.summary(period).items()},
                                          "by": by, "pending": pending}, json_dumps_params={"default": str}))
    return _r(request, "manage/usage.html", {"period": period, "periods": periods, "b": budget.summary(period),
                                             "by": by, "by_user": by_user, "pending": pending, "retries": retries,
                                             "est": est, "ambiguous": res.filter(state="ambiguous")})


@admin_required
def capacity_view(request):
    s = SiteSettings.get()
    if request.method == "POST":
        a = dict(capacity.DEFAULT_ASSUMPTIONS)
        a.update(s.capacity_assumptions or {})
        for k in ("public_share", "fusions_per_item", "private_missing_languages", "public_missing_languages",
                  "retry_reserve_pct", "avg_text_chars"):
            v = request.POST.get(k, "").strip()
            if v:
                try:
                    Decimal(v)
                    a[k] = v
                except InvalidOperation:
                    pass
        samples = {}
        for task in ("extraction", "translation", "fusion"):
            i, o = request.POST.get(f"{task}_in", "").strip(), request.POST.get(f"{task}_out", "").strip()
            if i.isdigit() and o.isdigit():
                samples[task] = {"in": int(i), "out": int(o)}
        a["sample_tokens"] = samples
        s.capacity_assumptions = a
        s.save(update_fields=["capacity_assumptions"])
        audit(request.user, "capacity.assumptions", s, request=request, assumptions=a)
        return redirect("manage:capacity")
    return _r(request, "manage/capacity.html", {"est": capacity.estimate()})


@admin_required
@require_POST
def release_reservation(request, pk):
    r = get_object_or_404(Reservation, pk=pk, state="ambiguous")
    budget.release(r)
    audit(request.user, "reservation.release", r, request=request, amount=str(r.estimated_usd))
    return redirect("manage:usage")


# ---------- usage sessions (apps.analytics) ----------
@admin_required
def sessions(request):
    from apps.analytics.models import EventLog, RequestLog, VisitSession
    qs = VisitSession.objects.select_related("user")
    if request.GET.get("bots") != "1":
        qs = qs.filter(traffic="human")
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(pk=q) | Q(visitor_id=q) | Q(user__username__iexact=q) | Q(landing_route__icontains=q))
    since = timezone.now() - timezone.timedelta(days=1)
    stats = {
        "sessions_24h": VisitSession.objects.filter(started_at__gte=since, traffic="human").count(),
        "requests_24h": RequestLog.objects.filter(at__gte=since).count(),
        "copies_24h": EventLog.objects.filter(at__gte=since, traffic="human",
                                              kind__in=("copy_succeeded", "copy", "copy_with_values", "copy_template",
                                                        "copy_preview", "copy_ordered", "copy_fused")).count(),
        "records_24h": EventLog.objects.filter(at__gte=since, kind__startswith="record.").count(),
    }
    page = Paginator(qs, 50).get_page(request.GET.get("page"))
    return _r(request, "manage/sessions.html", {"page": page, "q": q, "stats": stats})


@admin_required
def session_detail(request, sid):
    from apps.analytics.models import VisitSession
    s = get_object_or_404(VisitSession.objects.select_related("user"), pk=sid)
    rows = [("request", r.at, r) for r in s.requests.all()] + [("event", e.at, e) for e in s.events.all()]
    rows.sort(key=lambda x: x[1])
    return _r(request, "manage/session_detail.html", {"s": s, "rows": rows, "section": "sessions"})


@admin_required
def sessions_export(request):
    from django.http import StreamingHttpResponse

    from apps.analytics.services import export_rows
    days = max(1, min(int(request.GET.get("days", "7") or 7), 366))
    since = timezone.now() - timezone.timedelta(days=days)
    audit(request.user, "analytics.export", None, request=request, days=days)
    traffic = None if request.GET.get("bots") == "1" else ("human",)
    resp = StreamingHttpResponse((json.dumps(r, ensure_ascii=False) + "\n" for r in export_rows(since, traffic=traffic)),
                                 content_type="application/x-ndjson")
    resp["Content-Disposition"] = f'attachment; filename="prthub-sessions-{days}d.jsonl"'
    return mark_private(resp)
