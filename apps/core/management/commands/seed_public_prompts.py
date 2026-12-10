"""Import the curated, CC0-licensed example prompts (apps/core/data/public_prompts.json) as published items.

Source: github.com/f/awesome-chatgpt-prompts — prompts.csv is dedicated to the public domain (CC0 1.0).
Every item keeps a SourceRecord (platform, contributor, URL, licence).  Idempotent; makes no model calls
(run_ai=False) and queues no translations, so it costs nothing.  Re-run `scripts/curate_public_prompts.py`
to refresh the data file."""
import json
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from apps.accounts.models import User
from apps.library import services as lib
from apps.core.audit import audit
from apps.library.models import Item, Publication, Revision, SourceConfig, SourceRecord
from apps.search.indexer import reindex_all
from apps.taxonomy.models import Category, Tag, TermName

DATA = Path(__file__).resolve().parents[2] / "data" / "public_prompts.json"
REPO = "https://github.com/f/awesome-chatgpt-prompts"
PLATFORM = "awesome-chatgpt-prompts"
CATEGORIES = {  # id: (parent, {locale: name})
    "software-development": (None, {"en": "Software Development", "zh-hans": "软件开发", "zh-hant": "軟體開發", "ja": "ソフトウェア開発", "de": "Softwareentwicklung", "fr": "Développement logiciel", "es": "Desarrollo de software"}),
    "writing-content": (None, {"en": "Writing & Content", "zh-hans": "写作与内容", "zh-hant": "寫作與內容", "ja": "ライティング・コンテンツ", "de": "Schreiben & Inhalte", "fr": "Rédaction et contenu", "es": "Escritura y contenido"}),
    "education": (None, {"en": "Education", "zh-hans": "教育", "zh-hant": "教育", "ja": "教育", "de": "Bildung", "fr": "Éducation", "es": "Educación"}),
    "business-career": (None, {"en": "Business & Career", "zh-hans": "商业与职业", "zh-hant": "商業與職涯", "ja": "ビジネス・キャリア", "de": "Business & Karriere", "fr": "Affaires et carrière", "es": "Negocios y carrera"}),
    "health-wellness": (None, {"en": "Health & Wellness", "zh-hans": "健康与养生", "zh-hant": "健康與養生", "ja": "健康・ウェルネス", "de": "Gesundheit & Wohlbefinden", "fr": "Santé et bien-être", "es": "Salud y bienestar"}),
    "marketing": (None, {"en": "Marketing", "zh-hans": "市场营销", "de": "Marketing", "ja": "マーケティング", "fr": "Marketing"}),
    "legal-finance": (None, {"en": "Legal & Finance", "zh-hans": "法律与金融", "zh-hant": "法律與金融", "ja": "法務・金融", "de": "Recht & Finanzen", "fr": "Droit et finance", "es": "Legal y finanzas"}),
}
TAG_NAMES = {"public-domain": {"en": "Public domain", "zh-hans": "公共领域"}, "role-prompt": {"en": "Role prompt", "zh-hans": "角色提示词"}}


class Command(BaseCommand):
    help = "Import curated CC0 example prompts with provenance (idempotent, no model calls)."

    def add_arguments(self, parser):
        parser.add_argument("--repair", action="store_true",
                            help="Bring already-imported items in line with the data file (industry, summary, body). "
                                 "Text changes become a new published revision; no model calls, no translations queued.")
        parser.add_argument("--dry-run", action="store_true", help="With --repair: report, change nothing.")

    def repair(self, author, rows, dry_run):
        by_marker = {f"public:{r['id']}": r for r in rows}
        fixed = 0
        for item in Item.objects.filter(owner=author, state=Item.PUBLISHED).select_related("published_revision"):
            cur = item.published_revision
            r = by_marker.get((cur.meta or {}).get("seed", "")) if cur else None
            if r is None:
                continue
            changes = (["industry"] if item.primary_category_id != r["category"] else []) + \
                      (["text"] if (cur.body, cur.summary) != (r["body"], r["summary"]) else [])
            if not changes:
                continue
            fixed += 1
            self.stdout.write(f"{'would fix' if dry_run else 'fixed'} {item.pk} {cur.title!r}: {', '.join(changes)}")
            if dry_run:
                continue
            if "industry" in changes:
                lib.set_categories(item, Category.objects.get(pk=r["category"]))
            if "text" in changes:
                rev = Revision.objects.create(
                    item=item, number=(item.revisions.aggregate(m=Max("number"))["m"] or 0) + 1, parent=cur,
                    title=cur.title, summary=r["summary"], body=r["body"], language=cur.language, origin="import",
                    created_by=author, variables=cur.variables, locked_passages=cur.locked_passages,
                    protected_terms=cur.protected_terms, conditions=cur.conditions, meta=cur.meta)
                Publication.objects.create(item=item, revision=rev, published_by=author, license=item.license,
                                           public_fields={"title": rev.title, "seed": True, "source": PLATFORM,
                                                          "repair": True})
                item.current_revision = item.published_revision = rev
                item.save(update_fields=["current_revision", "published_revision", "updated_at"])
            audit(author, "seed.repair", item, changes=changes)
        return fixed

    @transaction.atomic
    def handle(self, *a, **o):
        rows = json.loads(DATA.read_text(encoding="utf-8"))
        author, _ = User.objects.get_or_create(username="prthub-seed", defaults={"role": "user", "is_active": True})
        for cid, (parent, names) in CATEGORIES.items():
            Category.objects.get_or_create(id=cid, defaults={"parent_id": parent})
            for loc, n in names.items():
                TermName.objects.update_or_create(kind="category", term_id=cid, locale=loc, defaults={"name": n})
        for tid, names in TAG_NAMES.items():
            Tag.objects.get_or_create(id=tid, defaults={"curated": False})
            for loc, n in names.items():
                TermName.objects.update_or_create(kind="tag", term_id=tid, locale=loc, defaults={"name": n})
        SourceConfig.objects.update_or_create(platform=PLATFORM, defaults={
            "name": "awesome-chatgpt-prompts (CC0)", "enabled": False, "connector": "manual", "allowed_hosts": ["github.com"],
            "default_license": "cc0-1.0", "default_redistribution": "allowed", "rate_per_minute": 0,
            "license_note": "prompts.csv is CC0 1.0 (see LICENSE in the repository). Curated import, no live connector."})
        if o["repair"]:
            fixed = self.repair(author, rows, o["dry_run"])
            if o["dry_run"]:
                transaction.set_rollback(True)
                self.stdout.write(f"Dry run: {fixed} item(s) would change; nothing was written.")
                return
            self.stdout.write(self.style.SUCCESS(f"Repaired {fixed} item(s); indexed {reindex_all()} search documents."))
            return
        made = 0
        for r in rows:
            marker = f"public:{r['id']}"
            if Item.objects.filter(owner=author, revisions__meta__seed=marker).exists():
                continue
            cat = Category.objects.get(pk=r["category"])
            src = SourceRecord.objects.create(
                owner=author, platform=PLATFORM, external_id=r["id"], canonical_url=REPO, author=r["contributor"],
                author_url=f"https://github.com/{r['contributor'].split(',')[0]}" if r["contributor"] else "",
                acquisition="manual_paste", license="cc0-1.0", redistribution="allowed",
                attribution=f"Prompt by {r['contributor'] or 'unknown'} via f/awesome-chatgpt-prompts (CC0 1.0)")
            item = lib.create_item(author, "prompt", r["title"], r["body"], language="en", summary=r["summary"],
                                   origin="import", category=cat, tags=[Tag.objects.get(pk="public-domain"), Tag.objects.get(pk="role-prompt")],
                                   license="cc0-1.0", redistribution="allowed", attribution=src.attribution,
                                   source=src, meta={"seed": marker}, run_ai=False)
            rev = item.current_revision
            Publication.objects.create(item=item, revision=rev, published_by=author, license="cc0-1.0",
                                       public_fields={"title": r["title"], "seed": True, "source": PLATFORM})
            item.state, item.published_revision, item.published_at = Item.PUBLISHED, rev, timezone.now()
            item.save()
            made += 1
        self.stdout.write(self.style.SUCCESS(f"Imported {made} new prompts; indexed {reindex_all()} search documents."))
