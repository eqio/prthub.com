"""Atomic budget reservations before every paid submission."""
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.core.models import SiteSettings

from .models import BudgetPeriod, ModelPrice, Reservation


class BudgetExhausted(Exception):
    pass


class QuotaExceeded(Exception):
    pass


class NoPrice(Exception):
    pass


def current_period_key(now=None):
    return (now or timezone.now()).strftime("%Y-%m")


def _period_for_update(now=None):
    s = SiteSettings.get()
    period, _ = BudgetPeriod.objects.get_or_create(period=current_period_key(now),
                                                   defaults={"limit_usd": s.monthly_budget_usd})
    period = BudgetPeriod.objects.select_for_update().get(pk=period.pk)
    if period.limit_usd != s.monthly_budget_usd:
        period.limit_usd = s.monthly_budget_usd
        period.save(update_fields=["limit_usd"])
    return period


def estimate_tokens(text):
    # conservative: ~1 token per 3 characters for mixed scripts, plus instruction overhead
    return len(text or "") // 3 + 400


def reserve(*, task, provider, model, input_text_len, max_output_tokens, user=None, pool="user", job=None,
            batch=False):
    price = ModelPrice.current(provider, model)
    if price is None:
        raise NoPrice(f"No price configured for {provider}/{model}")
    est = price.cost(input_text_len // 3 + 400, max_output_tokens, batch=batch)
    with transaction.atomic():
        period = _period_for_update()
        s = SiteSettings.get()
        if not s.paid_ai_enabled:
            raise BudgetExhausted("Paid AI work is disabled by the operator.")
        if period.available_usd < est:
            raise BudgetExhausted("The monthly AI budget is exhausted.")
        if user is not None and user.monthly_ai_usd is not None:
            used = Reservation.objects.filter(period=period, user=user).exclude(state=Reservation.RELEASED).aggregate(
                s=Sum("estimated_usd", default=Decimal("0")))["s"]
            if used + est > user.monthly_ai_usd:
                raise QuotaExceeded("Your monthly AI quota is used up.")
        period.reserved_usd += est
        period.save(update_fields=["reserved_usd"])
        return Reservation.objects.create(
            period=period, job=job, user=user, pool=pool, task=task, provider=provider, model=model, price=price,
            price_snapshot={"input_per_mtok": str(price.input_per_mtok), "output_per_mtok": str(price.output_per_mtok),
                            "batch_discount": str(price.batch_discount), "price_id": price.pk},
            batch=batch, estimated_usd=est)


def settle(reservation, input_tokens, output_tokens):
    with transaction.atomic():
        res = Reservation.objects.select_for_update().get(pk=reservation.pk)
        if res.state in (Reservation.SETTLED, Reservation.RELEASED):
            return res  # duplicate callback
        period = BudgetPeriod.objects.select_for_update().get(pk=res.period_id)
        actual = res.price.cost(input_tokens, output_tokens, batch=res.batch)  # original price snapshot
        period.reserved_usd -= res.estimated_usd
        period.settled_usd += actual
        period.save(update_fields=["reserved_usd", "settled_usd"])
        res.actual_usd = actual
        res.input_tokens, res.output_tokens = input_tokens, output_tokens
        res.state = Reservation.SETTLED
        res.settled_at = timezone.now()
        res.save()
        return res


def release(reservation):
    with transaction.atomic():
        res = Reservation.objects.select_for_update().get(pk=reservation.pk)
        if res.state in (Reservation.SETTLED, Reservation.RELEASED):
            return res
        period = BudgetPeriod.objects.select_for_update().get(pk=res.period_id)
        period.reserved_usd -= res.estimated_usd
        period.save(update_fields=["reserved_usd"])
        res.state = Reservation.RELEASED
        res.settled_at = timezone.now()
        res.save(update_fields=["state", "settled_at"])
        return res


def mark_ambiguous(reservation):
    """Charge unknown (e.g. timeout after submission): keep the money reserved until reconciled."""
    Reservation.objects.filter(pk=reservation.pk, state=Reservation.RESERVED).update(state=Reservation.AMBIGUOUS)


def open_reservation_for(job):
    return job.reservations.filter(state__in=[Reservation.RESERVED, Reservation.AMBIGUOUS]).order_by("-id").first()


def summary(period_key=None):
    period = BudgetPeriod.objects.filter(period=period_key or current_period_key()).first()
    s = SiteSettings.get()
    if period is None:
        return {"period": period_key or current_period_key(), "limit": s.monthly_budget_usd,
                "settled": Decimal("0"), "reserved": Decimal("0"), "available": s.monthly_budget_usd}
    return {"period": period.period, "limit": period.limit_usd, "settled": period.settled_usd,
            "reserved": period.reserved_usd, "available": period.available_usd}
