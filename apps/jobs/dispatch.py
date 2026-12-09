"""Create job-ledger rows and defer Procrastinate tasks in the caller's transaction."""
import logging

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.core.utils import fingerprint
from prthub import launch

from .models import JobRecord

log = logging.getLogger(__name__)


def _defer(job):
    from .tasks import run_job
    queue = "interactive" if job.priority >= JobRecord.PRIORITY_INTERACTIVE else "backfill"
    pid = run_job.configure(queue=queue, priority=job.priority).defer(job_id=job.pk)
    JobRecord.objects.filter(pk=job.pk).update(procrastinate_id=pid)
    return pid


def enqueue(kind, fp, *, revision=None, owner=None, guest_key="", target_locale="", rules_version="",
            priority=JobRecord.PRIORITY_INTERACTIVE, payload=None, request_identity="", defer=True,
            requeue_failed=False):
    """Idempotent: the same fingerprint returns the existing job (no duplicate, no extra charge)."""
    with transaction.atomic():
        existing = JobRecord.objects.select_for_update().filter(fingerprint=fp).first()
        if existing:
            if requeue_failed and existing.state in (JobRecord.FAILED, JobRecord.CANCELLED):
                existing.state = JobRecord.QUEUED
                existing.error = ""
                existing.cancel_reason = ""
                existing.attempts = 0
                existing.save()
                if defer:
                    _defer(existing)
                return existing, True
            return existing, False
        try:
            with transaction.atomic():
                job = JobRecord.objects.create(
                    kind=kind, fingerprint=fp, revision=revision, owner=owner, guest_key=guest_key,
                    target_locale=target_locale, rules_version=rules_version, priority=priority,
                    payload=payload or {}, request_identity=request_identity)
        except IntegrityError:  # concurrent duplicate
            return JobRecord.objects.get(fingerprint=fp), False
        if defer:
            _defer(job)
        return job, True


def after_revision_saved(revision, run_extraction=True):
    """Save → (extraction) + private bilingual translation, enqueued atomically with the revision."""
    item = revision.item
    if run_extraction and item.kind in ("prompt", "fragment"):
        enqueue("extract", fingerprint("extract", revision.pk, launch.EXTRACTION_RULES_VERSION),
                revision=revision, owner=item.owner, rules_version=launch.EXTRACTION_RULES_VERSION)
    schedule_translations(revision, public=False)


def schedule_translations(revision, public, priority=None):
    from apps.library.models import GlossaryState, Translation
    from apps.library.translation import targets_for

    targets = targets_for(revision, public=public)
    gv = GlossaryState.current()
    if priority is None:
        priority = JobRecord.PRIORITY_BACKFILL if public else JobRecord.PRIORITY_INTERACTIVE + 0
    # private bilingual work is interactive; public 18-locale backfill is lower priority
    batch_mode = public and len(targets) >= launch.BATCH_MIN_ITEMS and _batch_enabled()
    created = []
    for loc in targets:
        tr, _ = Translation.objects.get_or_create(revision=revision, locale=loc)
        if tr.state in (Translation.READY, Translation.REVIEWED) or tr.locked:
            continue
        fp = fingerprint("translate", revision.pk, loc, launch.TRANSLATION_RULES_VERSION, gv)
        job, new = enqueue("translate", fp, revision=revision, owner=revision.item.owner, target_locale=loc,
                           rules_version=launch.TRANSLATION_RULES_VERSION, priority=priority,
                           payload={"mode": "batch" if batch_mode else "single", "glossary_version": gv},
                           defer=not batch_mode, requeue_failed=False)
        if tr.state in (Translation.CANCELLED, Translation.FAILED) and not new and job.state in (
                JobRecord.CANCELLED, JobRecord.FAILED):
            job, new = enqueue("translate", fp, revision=revision, owner=revision.item.owner, target_locale=loc,
                               rules_version=launch.TRANSLATION_RULES_VERSION, priority=priority,
                               payload=job.payload, defer=not batch_mode, requeue_failed=True)
        Translation.objects.filter(pk=tr.pk).update(state=Translation.PENDING, job=job, error="")
        if new:
            created.append(job)
    if batch_mode and created:
        request_batch_submission()
    return created


def request_batch_submission():
    from procrastinate.exceptions import AlreadyEnqueued

    from .tasks import submit_batches
    try:
        with transaction.atomic():  # savepoint: a queueing-lock conflict must not abort the caller's transaction
            submit_batches.defer()
    except AlreadyEnqueued:
        pass


def _batch_enabled():
    from apps.ai.models import ModelRoute
    route = ModelRoute.objects.filter(task="translation").first()
    return bool(route and route.use_batch)


def cancel_open_jobs_for_revision(revision, reason, locales=None, kinds=None):
    qs = JobRecord.objects.filter(revision=revision, state__in=[JobRecord.QUEUED, JobRecord.SUBMITTED])
    if locales is not None:
        qs = qs.filter(target_locale__in=list(locales))
    if kinds is not None:
        qs = qs.filter(kind__in=list(kinds))
    n = 0
    for job in qs.select_for_update():
        job.state = JobRecord.CANCELLED
        job.cancel_reason = reason
        job.finished_at = timezone.now()
        job.save(update_fields=["state", "cancel_reason", "finished_at", "updated_at"])
        n += 1
        if job.kind == "translate":
            from apps.library.models import Translation
            Translation.objects.filter(revision=revision, locale=job.target_locale,
                                       state=Translation.PENDING).update(state=Translation.CANCELLED)
    return n
