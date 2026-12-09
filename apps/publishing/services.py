"""Publication, withdrawal and republication with dependency checks."""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.core.audit import audit
from apps.core.models import SiteSettings
from apps.library.models import (ATTRIBUTION_REQUIRED, SHAREABLE_LICENSES, Item, Publication, Revision,
                                 RevisionDependency)
from prthub import launch


def live_publication_revision_ids():
    return Publication.objects.filter(withdrawn_at__isnull=True, item__state=Item.PUBLISHED,
                                      item__trashed_at__isnull=True).values_list("revision_id", flat=True)


def dependency_report(revision, author):
    """Each pinned dependency with whether it can be part of a public composition."""
    live = set(live_publication_revision_ids())
    rows = []
    for dep in RevisionDependency.objects.filter(revision=revision).select_related("depends_on__item__owner"):
        r = dep.depends_on
        it = r.item
        ok = r.pk in live
        reason = ""
        if not ok:
            if it.owner_id == author.pk:
                reason = "private_own"      # author may publish a shareable version and select it
            elif it.state == Item.WITHDRAWN or it.trashed_at:
                reason = "withdrawn"
            else:
                reason = "private_other"
        rows.append({"position": dep.position, "revision": r, "item": it, "ok": ok, "reason": reason,
                     "license": it.license, "attribution": it.attribution or f"{it.owner.username} — {it.pk}"})
    return rows


def publish_preview(item, user):
    rev = item.current_revision
    deps = dependency_report(rev, user) if item.kind == Item.COMPOSITION else []
    problems = []
    if item.license not in SHAREABLE_LICENSES or item.redistribution != "allowed":
        problems.append("rights")
    if item.license in ATTRIBUTION_REQUIRED and not item.attribution:
        problems.append("attribution")
    if any(not d["ok"] for d in deps):
        problems.append("dependencies")
    if item.trashed_at:
        problems.append("trashed")
    attributions = []
    if item.attribution:
        attributions.append(item.attribution)
    for d in deps:
        if d["item"].owner_id != user.pk or d["item"].attribution:
            attributions.append(d["attribution"])
    return {
        "revision": rev, "dependencies": deps, "problems": problems,
        "public_fields": {"title": rev.title, "summary": rev.summary, "template": rev.body,
                          "variables": [v.get("name") for v in rev.variables], "license": item.license,
                          "attribution": attributions, "language": rev.language,
                          "categories": [c.pk for c in item.categories.all()], "tags": [t.pk for t in item.tags.all()],
                          "author": item.owner.username},
        "moderation": SiteSettings.get().moderation_enabled,
    }


@transaction.atomic
def publish(item, user, request=None):
    item = Item.objects.select_for_update().get(pk=item.pk)
    preview = publish_preview(item, user)
    if preview["problems"]:
        audit(user, "publish.rejected", item, result="denied", request=request, problems=preview["problems"])
        raise ValidationError(preview["problems"])
    rev = item.current_revision
    Publication.objects.create(item=item, revision=rev, published_by=user, license=item.license,
                               attribution="; ".join(preview["public_fields"]["attribution"])[:500],
                               public_fields={k: v for k, v in preview["public_fields"].items() if k != "template"})
    item.state = Item.PUBLISHED
    item.published_revision = rev
    item.published_at = timezone.now()
    item.withdrawn_at = None
    item.moderation_state = Item.MOD_PENDING if preview["moderation"] else Item.MOD_NONE
    item.save()
    audit(user, "publish", item, request=request, revision=rev.pk, moderation=item.moderation_state)
    if item.moderation_state == Item.MOD_NONE:
        start_public_translation(rev)
    after_visibility_change(item)
    return item


def start_public_translation(revision):
    from apps.jobs.dispatch import schedule_translations
    return schedule_translations(revision, public=True)


@transaction.atomic
def approve(item, operator, request=None):
    Item.objects.filter(pk=item.pk).update(moderation_state=Item.MOD_APPROVED)
    item.refresh_from_db()
    audit(operator, "moderation.approve", item, request=request)
    if item.published_revision_id:
        start_public_translation(item.published_revision)
    after_visibility_change(item)


@transaction.atomic
def reject(item, operator, request=None, reason=""):
    Item.objects.filter(pk=item.pk).update(moderation_state=Item.MOD_REJECTED)
    audit(operator, "moderation.reject", item, request=request, reason=reason)
    after_visibility_change(item)


@transaction.atomic
def withdraw(item, user, request=None, reason="owner"):
    """Stops public access immediately: the live gate reads these rows on every request."""
    item = Item.objects.select_for_update().get(pk=item.pk)
    now = timezone.now()
    Publication.objects.filter(item=item, withdrawn_at__isnull=True).update(withdrawn_at=now)
    item.state = Item.WITHDRAWN
    item.withdrawn_at = now
    item.save(update_fields=["state", "withdrawn_at", "updated_at"])
    # cancel public-only translation work for the withdrawn revisions; private bilingual pair is kept
    from apps.jobs.dispatch import cancel_open_jobs_for_revision
    from apps.library.translation import plan_targets
    cancelled = 0
    for rev in Revision.objects.filter(publications__item=item).distinct():
        private_targets = set(plan_targets(rev.language, set(), False, item.owner.authoring_language))
        public_only = [loc for loc in launch.LOCALE_CODES
                       if loc not in private_targets]
        cancelled += cancel_open_jobs_for_revision(rev, reason="withdrawn", locales=public_only,
                                                   kinds=["translate"])
    audit(user, "withdraw", item, request=request, reason=reason, cancelled_jobs=cancelled,
          dependents=len(dependent_item_ids(item)))
    after_visibility_change(item)
    return item


@transaction.atomic
def make_private(item, user, request=None):
    withdraw(item, user, request=request, reason="make_private")
    Item.objects.filter(pk=item.pk).update(state=Item.PRIVATE)


def dependent_item_ids(item):
    rev_ids = Revision.objects.filter(item=item).values_list("pk", flat=True)
    dep_revs = RevisionDependency.objects.filter(depends_on_id__in=rev_ids).values_list("revision_id", flat=True)
    return set(Item.objects.filter(published_revision_id__in=dep_revs).values_list("pk", flat=True)) | set(
        Item.objects.filter(current_revision_id__in=dep_revs).values_list("pk", flat=True))


def after_visibility_change(item):
    """Reindex the item and everything that depends on it (search docs, snippets, suggestions)."""
    from apps.search.indexer import reindex_item
    ids = {item.pk} | dependent_item_ids(item)

    def go():
        for pk in ids:
            reindex_item(pk)
    transaction.on_commit(go)
