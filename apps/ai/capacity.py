"""Monthly throughput estimate in prompts (estimates are always labelled separately from actual spend)."""
from dataclasses import dataclass
from decimal import ROUND_FLOOR, Decimal

from django.db.models import Avg, Count

from . import budget
from .models import ModelPrice, Reservation
from .routes import get_route

D = Decimal

DEFAULT_ASSUMPTIONS = {
    "public_share": "0.5",           # fraction of new items that are published
    "fusions_per_item": "0",          # expected fusion runs per new item
    "private_missing_languages": "1",  # translations a private item needs (owner pref / English)
    "public_missing_languages": "16",  # extra translations after publication
    "retry_reserve_pct": "0",         # % of available funds withheld for retries
    "avg_text_chars": "1500",
    "sample_tokens": {},              # operator-supplied {task: {"in": n, "out": n}} when no history exists
}


@dataclass
class TaskCost:
    task: str
    unit_cost: Decimal | None
    avg_in: float
    avg_out: float
    samples: int
    source: str  # observed | operator-sample | none


def task_costs(assumptions):
    out = {}
    for task in ("extraction", "translation", "fusion"):
        route = get_route(task)
        price = ModelPrice.current(route.provider, route.model)
        agg = Reservation.objects.filter(task=task, state=Reservation.SETTLED).aggregate(
            i=Avg("input_tokens"), o=Avg("output_tokens"), n=Count("id"))
        sample = (assumptions.get("sample_tokens") or {}).get(task)
        if agg["n"]:
            ai, ao, src = agg["i"] or 0, agg["o"] or 0, "observed"
        elif sample:
            ai, ao, src = float(sample.get("in", 0)), float(sample.get("out", 0)), "operator-sample"
        else:
            out[task] = TaskCost(task, None, 0, 0, 0, "none")
            continue
        cost = price.cost(int(round(ai)), int(round(ao)), batch=False) if price else None
        out[task] = TaskCost(task, cost, ai, ao, agg["n"] or 0, src)
    return out


def per_item_costs(costs, a):
    ext, tr, fu = costs["extraction"].unit_cost, costs["translation"].unit_cost, costs["fusion"].unit_cost
    if ext is None or tr is None:
        return None
    private = ext + tr * D(a["private_missing_languages"])
    public = private + tr * D(a["public_missing_languages"])
    return {"private": private, "public": public, "fusion": fu}


def compute(budget_usd, settled, reserved, reserve_pct, private_cost, public_cost, fusion_cost, public_share,
            fusions_per_item):
    """Pure accounting: available = budget − settled − reservations − reserve (floored at 0)."""
    gross = D(budget_usd) - D(settled) - D(reserved)
    reserve = (gross * D(reserve_pct) / D(100)) if gross > 0 else D(0)
    available = max(D(0), gross - reserve)
    share = D(public_share)
    fusion = D(fusion_cost or 0) * D(fusions_per_item)

    def items(unit):
        if unit is None or unit <= 0:
            return None
        return int((available / unit).to_integral_value(rounding=ROUND_FLOOR))

    weighted = share * D(public_cost) + (1 - share) * D(private_cost) + fusion
    return {
        "available": available.quantize(D("0.01")),
        "reserve": reserve.quantize(D("0.01")),
        "weighted_cost": weighted,
        "items_mixed": items(weighted),
        "items_private_only": items(D(private_cost) + fusion),
        "items_public_only": items(D(public_cost) + fusion),
    }


def estimate(assumptions=None):
    from apps.core.models import SiteSettings
    a = {**DEFAULT_ASSUMPTIONS, **(assumptions or SiteSettings.get().capacity_assumptions or {})}
    b = budget.summary()
    costs = task_costs(a)
    per = per_item_costs(costs, a)
    if per is None:
        return {"pending": True, "assumptions": a, "budget": b, "task_costs": costs}
    fusions = D(a["fusions_per_item"])
    if per["fusion"] is None and fusions > 0:
        return {"pending": True, "assumptions": a, "budget": b, "task_costs": costs}
    result = compute(b["limit"], b["settled"], b["reserved"], a["retry_reserve_pct"], per["private"],
                     per["public"], per["fusion"] or 0, a["public_share"], fusions)
    return {"pending": False, "assumptions": a, "budget": b, "task_costs": costs, "per_item": per, **result}
