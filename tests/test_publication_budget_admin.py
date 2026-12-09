"""A08 withdrawal cascade, A10 keys/roles/budget, A15 capacity, A14 admin."""
from decimal import Decimal
import threading

import pytest
from django.db import connection

from apps.ai import budget, capacity
from apps.ai.models import ModelPrice, ProviderKey, Reservation, BudgetPeriod
from apps.core.models import AuditLog, SiteSettings
from apps.library import services as lib
from apps.library.models import Item, RevisionDependency, Translation
from apps.publishing import services as pub
from apps.search.query import search
from django.core.exceptions import ValidationError

SECRET = "sk-test-SECRETVALUE1234567890abcd"


def public_fragment(user, title="Public rule", body="Always cite the reference designator."):
    it = lib.create_item(user, "fragment", title, body, language="en", run_ai=False)
    pub.publish(it, user)
    return Item.objects.get(pk=it.pk)


def composition_with(user, *deps):
    comp = lib.create_item(user, "composition", "Combined", "Body of combined prompt " + " ".join(d.pk for d in deps),
                           language="en", run_ai=False)
    for i, d in enumerate(deps, 1):
        RevisionDependency.objects.create(revision=comp.current_revision, depends_on=d.current_revision, position=i)
    return comp


def test_publication_blocked_by_private_dependency_then_withdrawal_cascade(db, alice, as_user):
    pubf = public_fragment(alice)
    privf = lib.create_item(alice, "fragment", "Private rule", "Secret-ish private fragment text here", language="en", run_ai=False)
    comp = composition_with(alice, pubf, privf)
    with pytest.raises(ValidationError):
        pub.publish(comp, alice)
    # resolve: replace the private dependency by the public one
    RevisionDependency.objects.filter(revision=comp.current_revision, depends_on=privf.current_revision).delete()
    pub.publish(comp, alice)
    comp = Item.objects.get(pk=comp.pk)
    other = as_user()
    assert other.get(f"/p/{comp.pk}", follow=True).status_code == 200
    hits, _ = search(None, "Combined")
    assert comp.pk in [h.item_id for h in hits]
    # withdraw the referenced public fragment with translations pending
    pub.withdraw(pubf, alice)
    for url in (f"/en/p/{comp.pk}/", f"/en/p/{comp.pk}/preview/", f"/en/p/{comp.pk}/raw/", f"/p/{comp.pk}",
                f"/en/p/{pubf.pk}/", f"/de/p/{comp.pk}/"):
        assert other.get(url, follow=True).status_code == 404, url
    assert comp.pk not in [h.item_id for h in search(None, "Combined")[0]]
    assert not Item.objects.public().filter(pk=comp.pk).exists()
    # replace the withdrawn dependency and republish
    repl = public_fragment(alice, "Replacement rule", "Always cite the reference designator, replacement.")
    RevisionDependency.objects.filter(revision=comp.current_revision).update(depends_on=repl.current_revision)
    pub.publish(Item.objects.get(pk=comp.pk), alice)
    assert other.get(f"/en/p/{comp.pk}/").status_code == 200


def test_unknown_redistribution_blocks_publication(db, alice):
    it = lib.create_item(alice, "prompt", "Imported thing", "Body text of imported material here.", language="en",
                         license="unknown", redistribution="unknown", run_ai=False)
    with pytest.raises(ValidationError):
        pub.publish(it, alice)


def test_capacity_fixtures():
    r = capacity.compute(200, 0, 0, 0, Decimal("0.002"), Decimal("0.010"), Decimal("0.004"), Decimal("0"), 0)
    assert r["items_private_only"] == 100000 and r["items_public_only"] == 20000
    r = capacity.compute(200, 0, 0, 0, Decimal("0.002"), Decimal("0.010"), Decimal("0.004"), Decimal("0.5"), Decimal("0.5"))
    assert r["items_mixed"] == 25000
    r = capacity.compute(200, 50, 30, 10, Decimal("0.002"), Decimal("0.010"), 0, 0, 0)
    assert r["available"] == Decimal("108.00")


def test_price_snapshot_retained(db):
    ModelPrice.objects.create(provider="openai", model="m1", input_per_mtok=Decimal("1"), output_per_mtok=Decimal("2"))
    res = budget.reserve(task="translation", provider="openai", model="m1", input_text_len=3000, max_output_tokens=1000)
    ModelPrice.objects.create(provider="openai", model="m1", input_per_mtok=Decimal("100"), output_per_mtok=Decimal("200"))
    done = budget.settle(res, 1_000_000, 1_000_000)
    assert done.actual_usd == Decimal("3.000000")  # old price, not 300
    assert budget.settle(res, 5, 5).actual_usd == done.actual_usd  # duplicate callback ignored
    new = budget.reserve(task="translation", provider="openai", model="m1", input_text_len=3000, max_output_tokens=1000)
    assert new.price_snapshot["input_per_mtok"] == "100.0000"


@pytest.mark.django_db(transaction=True)
def test_concurrent_reservations_at_budget_limit():
    s = SiteSettings.get(); s.monthly_budget_usd = Decimal("0.05"); s.save()
    ModelPrice.objects.create(provider="openai", model="m2", input_per_mtok=Decimal("0"), output_per_mtok=Decimal("10"))
    ok, denied = [], []

    def work():
        try:
            ok.append(budget.reserve(task="fusion", provider="openai", model="m2", input_text_len=0, max_output_tokens=1000))
        except budget.BudgetExhausted:
            denied.append(1)
        finally:
            connection.close()
    ts = [threading.Thread(target=work) for _ in range(8)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert len(ok) == 5 and len(denied) == 3  # 0.01 each against 0.05
    assert BudgetPeriod.objects.get().reserved_usd == Decimal("0.05")


def test_roles_and_secrets(db, admin, operator, as_user):
    oc, ac = as_user(operator), as_user(admin)
    for method, data in (("get", {}), ("post", {"action": "add_key", "secret": SECRET, "label": "x"})):
        r = getattr(oc, method)("/en/manage/ai/", data)
        assert r.status_code in (302, 403, 404), r.status_code
    assert not ProviderKey.objects.exists()
    assert oc.get("/en/manage/").status_code == 200          # operators still reach the shared area
    assert oc.get("/en/manage/usage/").status_code in (302, 403, 404)
    r = ac.post("/en/manage/ai/", {"action": "add_key", "secret": SECRET, "label": "main"}, follow=True)
    assert SECRET.encode() not in r.content
    k = ProviderKey.objects.get()
    assert bytes(k.ciphertext) and SECRET.encode() not in bytes(k.ciphertext)
    page = ac.get("/en/manage/ai/").content
    assert SECRET.encode() not in page and k.masked.encode() in page
    for a in AuditLog.objects.all():
        assert SECRET not in str(a.detail)
    for scope in ("audit", "taxonomy", "glossary"):
        assert SECRET.encode() not in ac.get("/en/manage/export/", {"scope": scope}).content
    assert oc.post("/en/manage/ai/", {"action": "route", "task": "fusion", "model": "x"}).status_code in (302, 403, 404)


def test_suspend_quota_and_audit(db, admin, alice, as_user):
    ac = as_user(admin)
    ac.post(f"/en/manage/users/{alice.pk}/", {"action": "suspend", "reason": "test"})
    alice.refresh_from_db(); assert not alice.is_active
    assert not as_user().login(username="alice", password="pw-12345-x")
    ac.post(f"/en/manage/users/{alice.pk}/", {"action": "reactivate"})
    ac.post(f"/en/manage/users/{alice.pk}/", {"action": "quota", "daily_ai_jobs": "3", "monthly_ai_usd": "1.50"})
    alice.refresh_from_db(); assert alice.is_active and alice.daily_ai_jobs == 3 and alice.monthly_ai_usd == Decimal("1.50")
    assert AuditLog.objects.filter(actor=admin, action__in=["user.suspend", "user.reactivate", "user.quota"]).count() == 3


def test_bulk_withdrawal_counts_and_restore(seeded, admin, as_user):
    ac = as_user(admin)
    r = ac.post("/en/manage/content/bulk/?cat=email-campaigns", {"action": "withdraw"})
    assert r.status_code == 200 and b"<b>1</b>" in r.content
    ac.post("/en/manage/content/bulk/?cat=email-campaigns", {"action": "withdraw", "confirm": "1"})
    assert Item.objects.filter(state=Item.WITHDRAWN).count() == 1
    assert AuditLog.objects.filter(action="bulk.withdraw", detail__affected=1).exists()
    ac.post("/en/manage/content/bulk/?cat=email-campaigns&state=withdrawn", {"action": "restore_publication", "confirm": "1"})
    assert Item.objects.filter(state=Item.PUBLISHED).count() == 12


@pytest.mark.parametrize("name", "dashboard users taxonomy review_taxonomy glossary sources moderation reports content "
                                 "translations jobs audit export ai usage capacity".split())
def test_every_manage_page_renders_for_admin(seeded, admin, as_user, name):
    from django.urls import reverse
    r = as_user(admin).get(reverse("manage:" + name))
    assert r.status_code == 200 and "no-store" in r["Cache-Control"]


def test_manage_requires_staff(seeded, alice, as_user):
    assert as_user().get("/en/manage/").status_code in (302, 403, 404)
    assert as_user(alice).get("/en/manage/").status_code in (302, 403, 404)
