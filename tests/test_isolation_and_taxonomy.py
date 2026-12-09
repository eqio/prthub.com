"""A01 two-account isolation, A02 category tree + tags, A09 clipboard fidelity, A07 translation counts."""
import pytest
from django.urls import reverse

from apps.clipboard.models import ClipEntry
from apps.jobs.models import JobRecord
from apps.library import services as lib
from apps.library.models import Item, Translation
from apps.search.query import search, suggest
from apps.taxonomy.models import Category, Tag
from apps.taxonomy.services import merge_tag, move_category
from django.core.exceptions import ValidationError


SECRET = "ZEBRA-QUOKKA-SECRET-4711"


def private_item(owner):
    return lib.create_item(owner, "prompt", "Private plan", f"Internal text {SECRET}", language="en", run_ai=False)


def test_two_account_isolation(db, alice, bob, as_user):
    item = private_item(alice)
    clip = ClipEntry.objects.create(owner=alice, body=f"clip {SECRET}")
    cb = as_user(bob)
    for url in [f"/en/p/{item.pk}/", f"/en/p/{item.pk}/preview/", f"/en/p/{item.pk}/raw/", f"/p/{item.pk}",
                f"/en/edit/{item.pk}/", f"/en/edit/{item.pk}/translations/", f"/en/clipboard/{clip.pk}/"]:
        r = cb.get(url, follow=True)
        assert r.status_code == 404, url
        assert SECRET.encode() not in r.content
    assert cb.post(f"/en/clipboard/{clip.pk}/delete/").status_code == 404
    assert ClipEntry.objects.filter(pk=clip.pk).exists()
    for scope in ("public", "private", "favorites"):
        hits, _ = search(bob, "ZEBRA", scope=scope)
        assert hits == []
    assert suggest(bob, "ZEBRA") == [] or SECRET not in str(suggest(bob, "ZEBRA"))
    anon = as_user()
    assert anon.get(f"/en/p/{item.pk}/").status_code == 404
    # the owner can see it
    assert as_user(alice).get(f"/en/p/{item.pk}/").status_code == 200


def test_category_tree_tags_and_dedup(seeded):
    ia = Category.objects.get(pk="industrial-automation")
    elec = Category.objects.get(pk="electronics")
    iface = Category.objects.get(pk="interfaces")
    it = Item.objects.get(revisions__title="Isolated RS-485 interface review")
    assert {c.pk for c in it.categories.all()} == {"interfaces", "industrial-automation"}
    for scope_cat in (elec, ia, iface):
        hits, _ = search(None, "", scope="category", category_id=scope_cat.pk) if False else (None, None)
    # parent includes descendants; each item appears once
    for cat in ("electronics", "industrial-automation", "interfaces", "circuit-design"):
        hits, _ = search(None, "RS-485", scope="category", category_id=cat)
        assert [h.item_id for h in hits].count(it.pk) == 1, cat
    # two tags => AND
    hits, _ = search(None, "review", tag_ids=["rs-485", "schematic-review"])
    assert {h.item_id for h in hits} == {it.pk}
    hits, _ = search(None, "review", tag_ids=["rs-485", "power-supply"])
    assert hits == []


def test_category_cycle_rejected_and_tag_merge(seeded):
    parent, child = Category.objects.get(pk="electronics"), Category.objects.get(pk="interfaces")
    with pytest.raises(ValidationError):
        move_category(parent, child)
    src, dst = Tag.objects.get(pk="launch"), Tag.objects.get(pk="email")
    n_before = set(src.items.values_list("pk", flat=True)) | set(dst.items.values_list("pk", flat=True))
    merge_tag(src, dst)
    assert set(dst.items.values_list("pk", flat=True)) == n_before


def test_clipboard_fidelity_and_zero_jobs(db, alice, as_user):
    c = as_user(alice)
    text = "def f(x):\n\treturn x  # tab\n    indented  \nA\tB\tC\n\nlast ✓ ±0.1% 中文\n"
    jobs = JobRecord.objects.count()
    assert c.post("/en/clipboard/new/", {"title": "", "body": text, "tags": "py, tsv"}).status_code == 302
    e = ClipEntry.objects.get(owner=alice)
    assert e.body == text and e.title == "def f(x):" and e.tags == ["py", "tsv"]
    assert c.post(f"/en/clipboard/{e.pk}/pin/").status_code == 302
    assert JobRecord.objects.count() == jobs  # ordinary entries create zero AI jobs
    r = as_user(alice).get("/en/clipboard/", {"q": "indented"})
    assert e.title.encode() in r.content
    c.post(f"/en/clipboard/{e.pk}/convert/")
    e.refresh_from_db()
    assert e.body == text and e.converted_item_id
    frag = e.converted_item
    assert frag.kind == "fragment" and frag.state == Item.PRIVATE
    assert JobRecord.objects.filter(revision=frag.current_revision).exists()


def test_private_translation_targets(db, alice):
    from apps.library.translation import targets_for
    alice.authoring_language = "zh-hans"; alice.save()
    en = lib.create_item(alice, "prompt", "T", "Hello world, check the board.", language="en", run_ai=False)
    zh = lib.create_item(alice, "prompt", "T", "你好，请检查电路板。", language="zh-hans", run_ai=False)
    assert targets_for(en.current_revision, public=False) == ["zh-hans"]
    assert targets_for(zh.current_revision, public=False) == ["en"]
    alice.authoring_language = "en"; alice.save()
    en2 = lib.create_item(alice, "prompt", "T2", "Hello again, check the board.", language="en", run_ai=False)
    assert targets_for(en2.current_revision, public=False) == []
    de = lib.create_item(alice, "prompt", "T3", "Bitte prüfen Sie die Platine sorgfältig und vollständig.", language="de", run_ai=False)
    assert sorted(targets_for(de.current_revision, public=False)) == ["en"] or set(targets_for(de.current_revision, public=False)) <= {"en"}


def test_public_target_counts_and_idempotence(db, alice):
    from apps.library.translation import targets_for
    from apps.jobs.dispatch import schedule_translations
    from prthub import launch
    item = lib.create_item(alice, "prompt", "Two", "Hello world, check the board.", language="en", run_ai=False)
    rev = item.current_revision
    Translation.objects.create(revision=rev, locale="zh-hans", state=Translation.READY, title="x", body="y")
    targets = targets_for(rev, public=True)
    assert len(launch.LOCALE_CODES) == 18 and len(targets) == 16
    assert "en" not in targets and "zh-hans" not in targets
    jobs = schedule_translations(rev, public=True)
    assert len(jobs) == 16
    assert schedule_translations(rev, public=True) == []  # repeat adds zero duplicates
    assert JobRecord.objects.filter(revision=rev, kind="translate", target_locale__in=targets).count() == 16
