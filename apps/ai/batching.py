"""Provider Batch API for public translation backfills, with per-item reconciliation."""
import logging

from django.db import transaction
from django.utils import timezone

from apps.jobs.models import JobRecord, ProviderBatch

from . import budget
from .providers import ProviderError, ProviderUnavailable, get_provider
from .routes import get_route

log = logging.getLogger(__name__)


def submit_pending_batches(max_items=200):
    import json

    from apps.ai.translation import INSTRUCTIONS, SCHEMA, build_payload

    route = get_route("translation")
    pending = list(JobRecord.objects.filter(kind="translate", state=JobRecord.QUEUED, batch__isnull=True,
                                            payload__mode="batch").select_related("revision")[:max_items])
    if not pending:
        return None
    try:
        provider = get_provider(route.provider)
    except ProviderUnavailable as e:
        for job in pending:
            _fail(job, f"AI unavailable: {e}")
        return None
    requests, reservations, jobs = [], [], []
    with transaction.atomic():
        batch = ProviderBatch.objects.create(provider=route.provider, model=route.model, state="preparing")
        for job in pending:
            job = JobRecord.objects.select_for_update().get(pk=job.pk)
            if job.state != JobRecord.QUEUED or job.batch_id:
                continue
            payload, literals = build_payload(job.revision, job.target_locale)
            text = json.dumps(payload, ensure_ascii=False)
            try:
                res = budget.reserve(task="translation", provider=route.provider, model=route.model,
                                     input_text_len=len(text) + len(INSTRUCTIONS),
                                     max_output_tokens=route.max_output_tokens, user=None, pool="system",
                                     job=job, batch=True)
            except (budget.BudgetExhausted, budget.QuotaExceeded, budget.NoPrice) as e:
                _fail(job, str(e))
                continue
            custom_id = f"job-{job.pk}"
            JobRecord.objects.filter(pk=job.pk).update(batch=batch, custom_id=custom_id, state=JobRecord.SUBMITTED,
                                                       provider=route.provider, model=route.model,
                                                       attempts=job.attempts + 1, started_at=timezone.now())
            requests.append((custom_id, INSTRUCTIONS, text, "translation", SCHEMA, route.max_output_tokens))
            reservations.append(res)
            jobs.append(job)
        batch.item_count = len(requests)
        batch.save()
    if not requests:
        batch.delete()
        return None
    try:
        batch_id, file_id = provider.batch_submit(model=route.model, requests=requests,
                                                  metadata={"prthub_batch": batch.pk})
    except ProviderError as e:
        # nothing was accepted: release and fall back to the rate-limited worker path
        for res in reservations:
            budget.release(res)
        JobRecord.objects.filter(batch=batch).update(batch=None, custom_id="", state=JobRecord.QUEUED,
                                                     payload={"mode": "single"})
        from apps.jobs.dispatch import _defer
        for job in jobs:
            job.refresh_from_db()
            _defer(job)
        batch.state = "failed_submit"
        batch.save(update_fields=["state"])
        log.warning("batch submit failed, fell back to single jobs: %s", e)
        return None
    ProviderBatch.objects.filter(pk=batch.pk).update(provider_batch_id=batch_id, input_file_id=file_id,
                                                     state="submitted")
    return batch


def _fail(job, message):
    from apps.library.models import Translation
    JobRecord.objects.filter(pk=job.pk).update(state=JobRecord.FAILED, error=message[:300],
                                               finished_at=timezone.now())
    Translation.objects.filter(revision_id=job.revision_id, locale=job.target_locale, job=job, locked=False,
                               state="pending").update(state="failed", error=message[:300])


def poll_batches():
    for batch in ProviderBatch.objects.filter(state__in=["submitted", "validating", "in_progress", "finalizing"]):
        try:
            provider = get_provider(batch.provider)
            st = provider.batch_status(batch.provider_batch_id)
        except ProviderError:
            continue
        if st["status"] in ("validating", "in_progress", "finalizing"):
            ProviderBatch.objects.filter(pk=batch.pk).update(state=st["status"])
            continue
        apply_batch(batch, provider, st)


def apply_batch(batch, provider, st):
    """Idempotent: duplicate polls/callbacks re-apply nothing; failed items retry individually."""
    from apps.ai.translation import apply_result, build_payload

    seen = set()
    for file_id in filter(None, [st.get("output_file_id"), st.get("error_file_id")]):
        for custom_id, result, error in provider.batch_results(file_id):
            job = JobRecord.objects.filter(batch=batch, custom_id=custom_id).first()
            if job is None or custom_id in seen:
                continue
            seen.add(custom_id)
            if job.state != JobRecord.SUBMITTED:
                continue  # already applied (duplicate / out-of-order)
            res = budget.open_reservation_for(job)
            if result is None:
                if res:
                    budget.release(res)
                _retry_single(job, error)
                continue
            if res:
                budget.settle(res, result.input_tokens, result.output_tokens)
            _, literals = build_payload(job.revision, job.target_locale)
            outcome = apply_result(job, result.data, literals, model=result.model or batch.model)
            JobRecord.objects.filter(pk=job.pk, state=JobRecord.SUBMITTED).update(
                state=JobRecord.SUCCEEDED, result={"outcome": outcome}, finished_at=timezone.now(),
                provider_request_id=result.request_id)
    # anything the provider did not report back is retried individually
    for job in JobRecord.objects.filter(batch=batch, state=JobRecord.SUBMITTED):
        res = budget.open_reservation_for(job)
        if st["status"] == "completed" or st["status"] in ("failed", "expired", "cancelled"):
            if res:
                budget.release(res)
            _retry_single(job, f"not returned by batch ({st['status']})")
    ProviderBatch.objects.filter(pk=batch.pk).update(state=st["status"], completed_at=timezone.now(),
                                                     output_file_id=st.get("output_file_id") or "",
                                                     error_file_id=st.get("error_file_id") or "")


def _retry_single(job, error):
    from apps.jobs.dispatch import _defer
    if job.attempts >= job.max_attempts:
        _fail(job, error or "failed")
        return
    JobRecord.objects.filter(pk=job.pk).update(state=JobRecord.QUEUED, batch=None, custom_id="",
                                               payload={**job.payload, "mode": "single"}, error=(error or "")[:300])
    job.refresh_from_db()
    _defer(job)

