"""Executes JobRecords. Safe against worker restarts, duplicates and late results."""
import logging
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.core.logging import redact

from .models import JobRecord

log = logging.getLogger(__name__)
STALL_AFTER = timedelta(minutes=5)


class Retry(Exception):
    """Transient failure: retry with backoff if attempts remain."""

    def __init__(self, message, delay=30):
        super().__init__(message)
        self.delay = delay


class Fail(Exception):
    """Permanent failure for this job."""


def handlers():
    from apps.ai import extraction, fusion, translation
    from apps.library import importers
    return {
        "extract": extraction.run_job,
        "fuse": fusion.run_job,
        "translate": translation.run_job,
        "import": importers.run_job,
    }


def run(job_id):
    with transaction.atomic():
        job = JobRecord.objects.select_for_update().filter(pk=job_id).first()
        if job is None or job.state not in (JobRecord.QUEUED, JobRecord.RUNNING, JobRecord.AMBIGUOUS):
            return  # duplicate delivery, cancelled or already finished
        if job.payload.get("mode") == "batch" and job.batch_id:
            return  # owned by a provider batch
        resuming = job.state in (JobRecord.RUNNING, JobRecord.AMBIGUOUS)
        job.state = JobRecord.RUNNING
        if not resuming or not job.provider_request_id:
            job.attempts += 1
        job.started_at = job.started_at or timezone.now()
        job.save(update_fields=["state", "attempts", "started_at", "updated_at"])
    handler = handlers().get(job.kind)
    if handler is None:
        _finish(job, JobRecord.FAILED, error=f"no handler for {job.kind}")
        return
    try:
        handler(job)
    except Retry as e:
        job.refresh_from_db()
        if job.state == JobRecord.CANCELLED:
            return
        if job.attempts >= job.max_attempts:
            _finish(job, JobRecord.FAILED, error=str(e))
            _on_failed(job)
        else:
            JobRecord.objects.filter(pk=job.pk).update(state=JobRecord.QUEUED, error=redact(str(e))[:300])
            from .tasks import run_job
            queue = "interactive" if job.priority >= JobRecord.PRIORITY_INTERACTIVE else "backfill"
            run_job.configure(queue=queue, priority=job.priority,
                              schedule_in={"seconds": e.delay * job.attempts}).defer(job_id=job.pk)
    except Fail as e:
        _finish(job, JobRecord.FAILED, error=str(e))
        _on_failed(job)
    except Exception as e:  # unexpected: record redacted and fail the job
        log.exception("job %s failed", job.pk)
        _finish(job, JobRecord.FAILED, error=f"{type(e).__name__}: {e}")
        _on_failed(job)


def _finish(job, state, error="", result=None):
    fields = {"state": state, "finished_at": timezone.now(), "error": redact(error)[:300]}
    if result is not None:
        fields["result"] = result
    JobRecord.objects.filter(pk=job.pk).exclude(state=JobRecord.CANCELLED).update(**fields)
    try:  # R13: task type, outcome, duration and a correlation id only (spend stays in the AI ledger)
        from apps.analytics.services import server_event
        start = getattr(job, "started_at", None) or job.created_at
        server_event("ai_task", None, task=job.kind[:64], outcome=state[:64], job=job.pk,
                     duration_ms=max(0, int((fields["finished_at"] - start).total_seconds() * 1000)))
    except Exception:
        pass


def finish_ok(job, result=None):
    _finish(job, JobRecord.SUCCEEDED, result=result or {})


def _on_failed(job):
    if job.kind == "translate":
        from apps.library.models import Translation
        Translation.objects.filter(revision_id=job.revision_id, locale=job.target_locale, job=job,
                                   locked=False, state=Translation.PENDING).update(
            state=Translation.FAILED, error=redact(job.error or "failed")[:300])
    elif job.kind == "fuse":
        from apps.composer.models import FusionRun
        FusionRun.objects.filter(job=job).exclude(state__in=["ready", "cancelled"]).update(
            state="failed", error=redact(job.error or "failed")[:300])
    elif job.kind == "import":
        from apps.library.models import ImportRequest
        ImportRequest.objects.filter(job=job).update(state="failed", error=redact(job.error or "failed")[:300])


def maintenance():
    """Periodic: recover stalled jobs after worker restarts, poll provider batches, reconcile."""
    from apps.ai.batching import poll_batches, submit_pending_batches
    recover_stalled()
    try:
        submit_pending_batches()
        poll_batches()
    except Exception:
        log.exception("batch maintenance failed")


def recover_stalled(now=None):
    """Jobs left RUNNING/AMBIGUOUS by a dead worker are re-deferred; the handler reconciles
    any provider_request_id with the provider before it would resend."""
    from .tasks import run_job
    now = now or timezone.now()
    n = 0
    stale = JobRecord.objects.filter(state__in=[JobRecord.RUNNING, JobRecord.AMBIGUOUS],
                                     updated_at__lt=now - STALL_AFTER, batch__isnull=True)
    for job in stale:
        JobRecord.objects.filter(pk=job.pk).update(updated_at=now)
        queue = "interactive" if job.priority >= JobRecord.PRIORITY_INTERACTIVE else "backfill"
        run_job.configure(queue=queue, priority=job.priority).defer(job_id=job.pk)
        n += 1
    return n
