"""Library service layer: object permissions, revisions, copies, categories and tags."""
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Max
from django.http import Http404
from django.utils import timezone

from apps.core.audit import audit
from apps.search.normalize import detect_language

from .models import Item, ItemCategory, ItemTag, Revision, Translation


# --- permissions -----------------------------------------------------------------

def can_view(user, item):
    if item.trashed_at is not None:
        return bool(user and user.is_authenticated and item.owner_id == user.pk)
    if user and user.is_authenticated and item.owner_id == user.pk:
        return True
    return Item.objects.public().filter(pk=item.pk).exists()


def can_edit(user, item):
    return bool(user and user.is_authenticated and user.is_active and item.owner_id == user.pk)


def get_viewable_item(user, item_id):
    """404 (never 403) for anything the user may not see, so existence is not disclosed."""
    item = Item.objects.select_related("current_revision", "published_revision", "owner").filter(pk=item_id).first()
    if item is None or not can_view(user, item):
        raise Http404
    return item


def get_editable_item(user, item_id):
    item = Item.objects.select_related("current_revision").filter(pk=item_id, trashed_at__isnull=True).first()
    if item is None or not can_edit(user, item):
        raise Http404
    return item


def display_revision(user, item):
    """Owner sees the current draft; everyone else sees the live published revision."""
    if user and user.is_authenticated and item.owner_id == user.pk:
        return item.current_revision
    return item.published_revision


def available_languages(revision):
    langs = {revision.language: "original"}
    for t in revision.translations.all():
        if t.is_available:
            langs.setdefault(t.locale, t.state)
    return langs


def in_locale_q(locale, prefix="published_revision"):
    """Items whose live revision is written or ready-translated in `locale` (no cross-language fallback)."""
    from django.db.models import Q
    from .models import Translation
    ready = Translation.objects.filter(locale=locale, state__in=(Translation.READY, Translation.REVIEWED))
    return Q(**{f"{prefix}__language": locale}) | Q(**{f"{prefix}_id__in": ready.values("revision_id")})


def ready_item_ids(item_ids, locale):
    from .models import Item
    return set(Item.objects.filter(pk__in=list(item_ids)).filter(in_locale_q(locale)).values_list("pk", flat=True))


def rendition(revision, locale):
    """Exactly what the preview shows and copy copies: (lang, title, summary, body, status, is_fallback)."""
    if locale == revision.language:
        return {"lang": revision.language, "title": revision.title, "summary": revision.summary,
                "body": revision.body, "status": "original", "fallback": False}
    t = revision.translations.filter(locale=locale).first()
    if t and t.is_available:
        return {"lang": locale, "title": t.title, "summary": t.summary, "body": t.body, "status": t.state,
                "fallback": False, "needs_review": t.needs_review}
    return {"lang": revision.language, "title": revision.title, "summary": revision.summary,
            "body": revision.body, "status": "original", "fallback": True,
            "requested": locale, "requested_state": t.state if t else "missing"}


# --- create / revise ----------------------------------------------------------------

@transaction.atomic
def create_item(owner, kind, title, body, *, language=None, summary="", origin="manual", category=None,
                extra_categories=(), tags=(), license="owned", redistribution="allowed", attribution="",
                source=None, variables=None, locked_passages=None, meta=None, request=None, run_ai=True):
    item = Item.objects.create(kind=kind, owner=owner, license=license, redistribution=redistribution,
                               attribution=attribution, source=source, primary_category=category)
    rev = Revision.objects.create(
        item=item, number=1, title=title.strip() or "Untitled", summary=summary, body=body,
        language=language or detect_language(f"{title}\n{body}"), origin=origin, created_by=owner,
        variables=variables or [], locked_passages=locked_passages or [], meta=meta or {})
    item.current_revision = rev
    item.save(update_fields=["current_revision"])
    set_categories(item, category, extra_categories)
    set_tags(item, tags)
    audit(owner, "item.create", item, request=request, kind=kind)
    from apps.jobs.dispatch import after_revision_saved
    after_revision_saved(rev, run_extraction=run_ai and origin != "fusion")
    return item


@transaction.atomic
def new_revision(item, user, *, title=None, summary=None, body=None, language=None, origin="edit",
                 variables=None, locked_passages=None, meta=None, protected_terms=None, conditions=None,
                 run_ai=True):
    item = Item.objects.select_for_update().get(pk=item.pk)
    cur = item.current_revision
    number = (item.revisions.aggregate(m=Max("number"))["m"] or 0) + 1
    rev = Revision(
        item=item, number=number, parent=cur,
        title=(title if title is not None else cur.title).strip() or "Untitled",
        summary=summary if summary is not None else cur.summary,
        body=body if body is not None else cur.body,
        language=language or cur.language, origin=origin, created_by=user,
        variables=variables if variables is not None else cur.variables,
        locked_passages=locked_passages if locked_passages is not None else cur.locked_passages,
        protected_terms=protected_terms if protected_terms is not None else cur.protected_terms,
        conditions=conditions if conditions is not None else cur.conditions,
        meta=meta if meta is not None else cur.meta)
    if (rev.compute_hash() == cur.content_hash and rev.meta == cur.meta and rev.variables == cur.variables
            and rev.locked_passages == cur.locked_passages and rev.protected_terms == cur.protected_terms
            and rev.conditions == cur.conditions):
        return cur  # nothing changed: keep the existing revision
    rev.save()
    item.current_revision = rev
    item.save(update_fields=["current_revision", "updated_at"])
    from apps.jobs.dispatch import after_revision_saved, cancel_open_jobs_for_revision
    if cur.pk != (item.published_revision_id or 0):
        cancel_open_jobs_for_revision(cur, reason="superseded")
    after_revision_saved(rev, run_extraction=run_ai and origin not in ("fusion", "assembly"))
    return rev


def set_categories(item, primary, extra=()):
    ItemCategory.objects.filter(item=item).delete()
    item.primary_category = primary
    item.save(update_fields=["primary_category"])
    seen = set()
    if primary is not None:
        ItemCategory.objects.create(item=item, category=primary, is_primary=True)
        seen.add(primary.pk)
    for c in extra:
        if c and c.pk not in seen:
            ItemCategory.objects.create(item=item, category=c)
            seen.add(c.pk)
    _touch_index(item)


def set_tags(item, tags):
    ItemTag.objects.filter(item=item).delete()
    for t in {t.pk: t for t in tags if t}.values():
        ItemTag.objects.create(item=item, tag=t)
    _touch_index(item)


def _touch_index(item):
    from apps.search.indexer import reindex_item
    transaction.on_commit(lambda: reindex_item(item.pk))


@transaction.atomic
def save_copy(user, item, request=None):
    """Independent private draft with provenance, only when reuse is permitted."""
    src_rev = display_revision(user, item) if item.owner_id == user.pk else item.published_revision
    if src_rev is None or not can_view(user, item):
        raise Http404
    if item.owner_id != user.pk and not (item.allow_copies and item.shareable_rights()):
        raise PermissionDenied("Reuse of this item is not permitted.")
    author = item.owner.username
    attribution = item.attribution or f"Original by {author} — {item.pk}"
    copy = create_item(
        user, item.kind, src_rev.title, src_rev.body, language=src_rev.language, summary=src_rev.summary,
        origin="copy", category=item.primary_category,
        extra_categories=[c for c in item.categories.all() if c.pk != item.primary_category_id],
        tags=list(item.tags.all()), license=item.license, redistribution=item.redistribution,
        attribution=attribution, variables=src_rev.variables, locked_passages=src_rev.locked_passages,
        run_ai=False, request=request)
    copy.copied_from_revision = src_rev
    copy.save(update_fields=["copied_from_revision"])
    # reuse ready translations of the source revision for the copy's first revision
    for t in src_rev.translations.filter(state__in=[Translation.READY, Translation.REVIEWED]):
        Translation.objects.get_or_create(
            revision=copy.current_revision, locale=t.locale,
            defaults=dict(state=Translation.READY, title=t.title, summary=t.summary, body=t.body, model=t.model,
                          glossary_version=t.glossary_version, rules_version=t.rules_version,
                          ready_at=timezone.now()))
    audit(user, "item.save_copy", copy, request=request, source_item=item.pk, source_revision=src_rev.pk)
    return copy


@transaction.atomic
def trash_item(user, item, request=None):
    item.trashed_at = timezone.now()
    item.save(update_fields=["trashed_at"])
    from apps.publishing.services import after_visibility_change
    after_visibility_change(item)
    audit(user, "item.trash", item, request=request)


@transaction.atomic
def restore_item(user, item, request=None):
    item.trashed_at = None
    item.save(update_fields=["trashed_at"])
    from apps.publishing.services import after_visibility_change
    after_visibility_change(item)
    audit(user, "item.restore", item, request=request)
