"""Regressions from the 2026-12-10 UX review: search filters combine, the composer keeps the content language,
listings can show other languages, category counts are per language, and the CC0 import repair."""
import json
import sys
from pathlib import Path

from django.core.management import call_command
from django.test import Client

from apps.composer import services as composer
from apps.composer.models import ComposerPart
from apps.library.models import Item

ROOT = Path(__file__).resolve().parents[1]


def items(**p):
    return Client(HTTP_HOST="localhost").get("/api/v1/items", p).json()


def by_title(page):
    return {r["title"] for r in page["results"]}


def test_query_and_tags_combine_and_are_labelled(seeded):
    q = items(locale="zh-hans", q="运放")
    assert "运算放大器电路评审" in by_title(q)
    both = items(locale="zh-hans", q="运放", tag="schematic-review")
    assert by_title(both) == {"运算放大器电路评审"}  # narrowing, never broadening: RS-485 is not added
    assert both["filters"]["tags"] == [{"id": "schematic-review", "name": both["filters"]["tags"][0]["name"]}]
    tag_only = items(locale="zh-hans", tag="schematic-review")
    assert "隔离 RS-485 接口评审" in by_title(tag_only) and tag_only["count"] > both["count"]
    # several tags: all must match
    two = items(locale="en", tag="schematic-review,rs-485")
    assert two["count"] >= 1 and all({"schematic-review", "rs-485"} <= {t["id"] for t in r["tags"]} for r in two["results"])
    assert items(locale="en", tag="no-such-tag")["filters"]["tags"] == []


def test_other_languages_and_counts(seeded):
    zh, every = items(locale="zh-hans"), items(locale="zh-hans", langs="all")
    assert every["all_langs"] and every["count"] > zh["count"]
    assert any(r["fallback"] for r in every["results"]) and not any(r["fallback"] for r in zh["results"])
    cats = Client(HTTP_HOST="localhost").get("/api/v1/categories", {"locale": "zh-hans"}).json()
    flat = {}

    def walk(ns):
        for n in ns:
            flat[n["id"]] = n["count"]
            walk(n["children"])
    walk(cats)
    assert flat["analog"] >= 1 and flat["electronics"] >= flat["analog"]  # parents include their children
    assert sum(1 for v in flat.values() if v) >= 1


def _csrf_client():
    c = Client(enforce_csrf_checks=True, HTTP_HOST="localhost")
    return c, c.get("/api/v1/meta").json()["csrf_token"]


def test_composer_keeps_the_language_it_was_added_in(seeded):
    rs = Item.objects.public().get(published_revision__title="Isolated RS-485 interface review")
    c, tok = _csrf_client()
    r = c.post(f"/api/v1/composer/add/{rs.pk}?locale=zh-hans&lang=zh-hans", "{}", content_type="application/json",
               HTTP_X_CSRFTOKEN=tok).json()
    assert r["lang"] == "zh-hans" and r["draft"]
    state = c.get("/api/v1/composer", {"locale": "zh-hans"}).json()
    part = state["parts"][0]
    assert part["title"] == "隔离 RS-485 接口评审" and part["lang"] == "zh-hans"
    assert "{{project_name}}" in part["text"] and "资深硬件评审" in part["text"]  # template keeps its placeholder
    assert state["assembled"].startswith("你是一名资深硬件评审工程师")
    # the English page still adds English; a language with no ready translation keeps the original
    c.post(f"/api/v1/composer/add/{rs.pk}?locale=en", "{}", content_type="application/json", HTTP_X_CSRFTOKEN=tok)
    c.post(f"/api/v1/composer/add/{rs.pk}?locale=ko&lang=ko", "{}", content_type="application/json", HTTP_X_CSRFTOKEN=tok)
    langs = [p["lang"] for p in c.get("/api/v1/composer", {"locale": "en"}).json()["parts"]]
    assert langs == ["zh-hans", "en", "en"]
    # fusion input and saved compositions use the same text the visitor saw
    draft = ComposerPart.objects.get(pk=part["id"]).draft
    fragments = composer.build_fusion_payload(draft, {})[0]
    assert fragments[0]["text"].startswith("你是一名资深硬件评审工程师")


def test_import_frontmatter_and_industry_rules():
    sys.path.insert(0, str(ROOT / "scripts"))
    from curate_public_prompts import bucket_of, split_frontmatter, summary_of
    body, meta = split_frontmatter("---\nname: x\ndescription: Helps with contracts.\n---\n\nAct as a lawyer.")
    assert body == "Act as a lawyer." and summary_of(body, meta) == "Helps with contracts."
    assert bucket_of("Senior Python Code Auditor (Spanish Output)") == "software-development"
    assert bucket_of("Business Legal Assistant") == "legal-finance"
    assert bucket_of("Virtual Fitness Coach") == "health-wellness"
    assert bucket_of("Syntax Checker") != "legal-finance"  # "tax" only at a word start
    rows = json.loads((ROOT / "apps/core/data/public_prompts.json").read_text())
    assert not any(r["body"].lstrip().startswith("---") or r["summary"].startswith("---") for r in rows)


def test_seed_repair_fixes_existing_items_without_ai(db):
    call_command("seed_public_prompts")
    item = Item.objects.get(published_revision__meta__seed="public:business-legal-assistant")
    rev = item.published_revision
    from apps.library.models import Revision  # how the first import stored it (bypassing the immutability guard)
    Revision.objects.filter(pk=rev.pk).update(body="---\nname: business-legal-assistant\n---\n" + rev.body)
    py = Item.objects.get(published_revision__meta__seed="public:senior-python-code-auditor-spanish-output")
    from apps.taxonomy.models import Category
    from apps.library import services as lib
    lib.set_categories(py, Category.objects.get(pk="legal-finance"))
    call_command("seed_public_prompts", "--repair", "--dry-run")
    assert Item.objects.get(pk=py.pk).primary_category_id == "legal-finance"  # dry run changed nothing
    call_command("seed_public_prompts", "--repair")
    item.refresh_from_db(); py.refresh_from_db()
    assert not item.published_revision.body.startswith("---") and item.published_revision.number == rev.number + 1
    assert py.primary_category_id == "software-development"
    from apps.jobs.models import JobRecord
    assert not JobRecord.objects.filter(kind__in=["extract", "translate"]).exists()
