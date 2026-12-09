"""One guarded path for every interactive paid call: reserve → submit → persist id → wait → settle."""
import json
import logging

from apps.jobs.models import JobRecord
from apps.jobs.runner import Fail, Retry

from . import budget
from .providers import ProviderError, ProviderTimeout, ProviderUnavailable, TransientProviderError, get_provider
from .routes import get_route

log = logging.getLogger(__name__)
WAIT_SECONDS = 90


def call_structured(job, task, *, instructions, payload, schema_name, schema, user=None, pool="user"):
    route = get_route(task)
    if not route.enabled:
        raise Fail(f"The {task} route is disabled.")
    try:
        provider = get_provider(route.provider)
    except ProviderUnavailable as e:
        raise Fail(f"AI unavailable: {e}")
    input_text = json.dumps(payload, ensure_ascii=False)
    res = budget.open_reservation_for(job)

    if job.provider_request_id:  # resumed after restart/timeout: reconcile, never resend
        try:
            result = provider.wait(job.provider_request_id, WAIT_SECONDS)
        except ProviderTimeout:
            JobRecord.objects.filter(pk=job.pk).update(state=JobRecord.AMBIGUOUS)
            if res:
                budget.mark_ambiguous(res)
            raise Retry("provider still processing", delay=20)
        except TransientProviderError as e:
            raise Retry(str(e))
        except ProviderError as e:
            if res:
                budget.release(res)
            JobRecord.objects.filter(pk=job.pk).update(provider_request_id="")
            raise Fail(str(e))
        if res:
            budget.settle(res, result.input_tokens, result.output_tokens)
        return result

    if res is None:
        try:
            res = budget.reserve(task=task, provider=route.provider, model=route.model,
                                 input_text_len=len(input_text) + len(instructions),
                                 max_output_tokens=route.max_output_tokens, user=user, pool=pool, job=job)
        except (budget.BudgetExhausted, budget.QuotaExceeded, budget.NoPrice) as e:
            raise Fail(str(e))
    try:
        rid = provider.submit(model=route.model, instructions=instructions, input_text=input_text,
                              schema_name=schema_name, schema=schema, max_output_tokens=route.max_output_tokens,
                              metadata={"job": job.pk, "task": task})
    except ProviderTimeout:
        # outcome unknown and no id to reconcile: keep the reservation held as ambiguous
        budget.mark_ambiguous(res)
        JobRecord.objects.filter(pk=job.pk).update(state=JobRecord.AMBIGUOUS)
        raise Retry("submission outcome unknown", delay=60)
    except TransientProviderError as e:
        budget.release(res)
        raise Retry(str(e))
    except ProviderError as e:
        budget.release(res)
        raise Fail(str(e))
    JobRecord.objects.filter(pk=job.pk).update(provider_request_id=rid, provider=route.provider, model=route.model)
    job.provider_request_id = rid
    try:
        result = provider.wait(rid, WAIT_SECONDS)
    except ProviderTimeout:
        budget.mark_ambiguous(res)
        JobRecord.objects.filter(pk=job.pk).update(state=JobRecord.AMBIGUOUS)
        raise Retry("provider timeout after submission", delay=20)
    except TransientProviderError as e:
        raise Retry(str(e))
    except ProviderError as e:
        budget.release(res)
        JobRecord.objects.filter(pk=job.pk).update(provider_request_id="")
        raise Fail(str(e))
    budget.settle(res, result.input_tokens, result.output_tokens)
    return result
