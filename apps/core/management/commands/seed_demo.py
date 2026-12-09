"""Idempotent seed data: two industries (electronics / circuit design and marketing), original example
prompts, taxonomy with 18-locale names where practical, aliases, glossary and the prompts.chat source."""
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.library import services as lib
from apps.library.models import GlossaryEntry, GlossaryState, Item, Publication, SourceConfig, Translation
from apps.search.indexer import reindex_all
from apps.taxonomy.models import Alias, Category, Tag, TaskType, TermName

CATEGORIES = [  # id, parent, {locale: name}
    ("electronics", None, {"en": "Electronics", "zh-hans": "电子", "de": "Elektronik", "ja": "電子工学", "fr": "Électronique"}),
    ("circuit-design", "electronics", {"en": "Circuit Design", "zh-hans": "电路设计", "de": "Schaltungsentwurf", "ja": "回路設計", "fr": "Conception de circuits"}),
    ("interfaces", "circuit-design", {"en": "Interfaces", "zh-hans": "接口", "de": "Schnittstellen", "ja": "インターフェース", "fr": "Interfaces"}),
    ("power", "circuit-design", {"en": "Power", "zh-hans": "电源", "de": "Stromversorgung", "ja": "電源", "fr": "Alimentation"}),
    ("analog", "circuit-design", {"en": "Analog", "zh-hans": "模拟电路", "de": "Analogtechnik", "ja": "アナログ回路", "fr": "Analogique"}),
    ("industrial-automation", None, {"en": "Industrial Automation", "zh-hans": "工业自动化", "de": "Industrieautomation", "ja": "産業オートメーション", "fr": "Automatisation industrielle"}),
    ("marketing", None, {"en": "Marketing", "zh-hans": "市场营销", "de": "Marketing", "ja": "マーケティング", "fr": "Marketing"}),
    ("email-campaigns", "marketing", {"en": "Email Campaigns", "zh-hans": "邮件营销", "de": "E-Mail-Kampagnen", "ja": "メールキャンペーン", "fr": "Campagnes e-mail"}),
    ("seo", "marketing", {"en": "SEO", "zh-hans": "搜索引擎优化", "de": "SEO", "ja": "SEO", "fr": "SEO"}),
]
TAGS = {  # id: (curated, names)
    "rs-485": (True, {"en": "RS-485", "zh-hans": "RS-485"}),
    "schematic-review": (True, {"en": "Schematic review", "zh-hans": "原理图评审", "de": "Schaltplanprüfung"}),
    "output-format": (False, {"en": "Output format", "zh-hans": "输出格式", "de": "Ausgabeformat"}),
    "tolerance": (False, {"en": "Tolerance", "zh-hans": "公差", "de": "Toleranz"}),
    "operational-amplifier": (True, {"en": "Operational amplifier", "zh-hans": "运算放大器", "de": "Operationsverstärker"}),
    "power-supply": (False, {"en": "Power supply", "zh-hans": "电源", "de": "Netzteil"}),
    "email": (False, {"en": "Email", "zh-hans": "邮件"}),
    "launch": (False, {"en": "Product launch", "zh-hans": "产品发布"}),
}
TASKS = {"review": {"en": "Review", "zh-hans": "评审"}, "generate": {"en": "Generate", "zh-hans": "生成"},
         "format": {"en": "Output format", "zh-hans": "输出格式"}}

ITEMS = [  # key, kind, title, body, lang, cat, extra cats, tags, summary
    ("rs485", "prompt", "Isolated RS-485 interface review",
     "You are a senior hardware reviewer. Review the isolated RS-485 interface in the attached schematic for {{project_name}}.\n"
     "Check bus termination, fail-safe biasing, isolation barrier clearance, common-mode range and ESD protection.\n"
     "Every issue must name the affected component reference (for example R17 or U3). Use ±0.1% resistors only where the "
     "reference ladder VREF+ / VREF− requires them. Return a table: Ref | Issue | Severity | Fix.",
     "en", "interfaces", ["industrial-automation"], ["rs-485", "schematic-review"],
     "Checklist-driven review of an isolated RS-485 transceiver stage."),
    ("f-ref", "fragment", "Name the component reference in every issue",
     "Every issue you report must name the affected component reference designator (for example R17, C4, U3). "
     "If an issue spans several parts, list each reference.",
     "en", "circuit-design", [], ["schematic-review"], "Rule: every issue cites a reference designator."),
    ("f-tol", "fragment", "3.3 V rail tolerance requirement",
     "The 3.3 V rail for {{project_name}} must hold ±0.1% at the ADC reference. Flag any divider or regulator network "
     "whose combined tolerance exceeds ±0.1%, and state the VREF+ and VREF− nodes you assumed.",
     "en", "power", [], ["tolerance", "power-supply"], "Tolerance rule for the 3.3 V reference rail."),
    ("f-table", "fragment", "Required output table",
     "Return the findings as a table with the columns Ref | Issue | Severity | Fix. Do not add prose outside the table.",
     "en", "circuit-design", [], ["output-format"], "Output-format fragment: findings table."),
    ("f-json", "fragment", "Return JSON only",
     "Return JSON only. Do not include any text outside the JSON object.",
     "en", "circuit-design", [], ["output-format"], "Output-format fragment: JSON only."),
    ("f-md", "fragment", "Return a Markdown table only",
     "Return a Markdown table only. Do not include any text outside the table.",
     "en", "circuit-design", [], ["output-format"], "Output-format fragment: Markdown table only."),
    ("opamp-zh", "prompt", "运算放大器电路评审",
     "请评审下面的运算放大器电路：检查增益设置、相位裕度、输入偏置电流、电源去耦和输出摆幅。"
     "所有结论必须标注元件位号，例如 R17。电源电压按 {{supply}} 处理，参考电压 VREF+ 与 VREF− 不得混淆。",
     "zh-hans", "analog", [], ["operational-amplifier", "schematic-review"], "运算放大器电路的逐项评审清单。"),
    ("psu-zh", "prompt", "电源设计检查清单",
     "检查电源设计：输入范围、纹波、启动顺序、过流保护与热设计。输出一张表格，列为 位号 | 问题 | 严重程度 | 建议。",
     "zh-hans", "power", [], ["power-supply"], "电源设计的检查清单。"),
    ("rs485-ja", "prompt", "RS-485 回路レビュー",
     "RS-485 インターフェース回路をレビューしてください。終端抵抗、フェイルセーフバイアス、絶縁耐圧、ESD 保護を確認し、部品番号 R17 を明記してください。",
     "ja", "interfaces", ["industrial-automation"], ["rs-485"], "RS-485 回路のレビュー手順。"),
    ("psu-th", "prompt", "ตรวจสอบวงจรแหล่งจ่ายไฟ",
     "ตรวจสอบวงจรแหล่งจ่ายไฟ: ช่วงแรงดันอินพุต ริปเปิล ลำดับการเริ่มทำงาน และการป้องกันกระแสเกิน ระบุหมายเลขอ้างอิงชิ้นส่วนทุกครั้ง",
     "th", "power", [], ["power-supply"], "รายการตรวจสอบวงจรแหล่งจ่ายไฟ"),
    ("launch-email", "prompt", "Product launch email sequence",
     "Write a three-email launch sequence for {{product_name}} aimed at {{audience}}. Email 1 announces the product, "
     "email 2 answers objections, email 3 closes with a deadline. Keep each email under 150 words.",
     "en", "email-campaigns", [], ["email", "launch"], "Three-email product launch sequence."),
    ("seo-meta", "prompt", "SEO meta description generator",
     "Write a meta description of at most 155 characters for the page titled {{page_title}}. Include the keyword "
     "{{keyword}} once, use an active verb, and end with a call to action.",
     "en", "seo", [], ["launch"], "Meta descriptions within the 155-character limit."),
]
TRANSLATIONS = {  # key: {locale: (title, summary, body)}
    "opamp-zh": {"de": ("Prüfung von Operationsverstärker-Schaltungen",
                        "Checkliste zur Prüfung von Operationsverstärker-Schaltungen.",
                        "Prüfen Sie die folgende Operationsverstärker-Schaltung: Verstärkung, Phasenreserve, Eingangsruhestrom, "
                        "Entkopplung der Versorgung und Ausgangshub. Jede Feststellung muss die Bauteilreferenz nennen, z. B. R17. "
                        "Die Versorgungsspannung gilt als {{supply}}; VREF+ und VREF− dürfen nicht verwechselt werden."),
                "en": ("Operational amplifier circuit review", "Item-by-item checklist for op-amp circuits.",
                       "Review the following operational amplifier circuit: gain setting, phase margin, input bias current, supply "
                       "decoupling and output swing. Every finding must name the component reference, for example R17. "
                       "Treat the supply voltage as {{supply}}; do not confuse VREF+ with VREF−.")},
    "rs485": {"zh-hans": ("隔离 RS-485 接口评审", "隔离 RS-485 收发器电路的清单式评审。",
                          "你是一名资深硬件评审工程师。请评审 {{project_name}} 原理图中的隔离 RS-485 接口。\n"
                          "检查总线端接、失效保护偏置、隔离栅间距、共模范围和 ESD 保护。\n"
                          "每个问题必须标注相关元件位号（例如 R17 或 U3）。仅在 VREF+ / VREF− 基准分压需要时使用 ±0.1% 电阻。"
                          "以表格返回：位号 | 问题 | 严重程度 | 修复。"),
              "de": ("Prüfung der isolierten RS-485-Schnittstelle", "Checklistenbasierte Prüfung einer isolierten RS-485-Stufe.",
                     "Sie sind ein erfahrener Hardware-Reviewer. Prüfen Sie die isolierte RS-485-Schnittstelle im Schaltplan für {{project_name}}.\n"
                     "Prüfen Sie Busabschluss, Fail-safe-Vorspannung, Isolationsabstände, Gleichtaktbereich und ESD-Schutz.\n"
                     "Jedes Problem muss die betroffene Bauteilreferenz nennen (z. B. R17 oder U3). Verwenden Sie ±0,1%-Widerstände nur dort, "
                     "wo die Referenzteilung VREF+ / VREF− es verlangt. Ausgabe als Tabelle: Ref | Problem | Schweregrad | Lösung.")},
}
GLOSSARY = [("operational amplifier", "en", {"zh-hans": "运算放大器", "de": "Operationsverstärker", "ja": "オペアンプ"}, False),
            ("fail-safe bias", "en", {"zh-hans": "失效保护偏置", "de": "Fail-safe-Vorspannung"}, False),
            ("VREF+", "en", {}, True), ("VREF−", "en", {}, True), ("RS-485", "en", {}, True)]
ALIASES = [("shorthand", "运放", "zh-hans", "运算放大器"), ("shorthand", "运放", "", "运算放大器"),
           ("shorthand", "op amp", "en", "operational amplifier"), ("shorthand", "opamp", "en", "operational amplifier")]


class Command(BaseCommand):
    help = "Seed taxonomy, glossary, import source and original example prompts (idempotent)."

    @transaction.atomic
    def handle(self, *a, **o):
        author, _ = User.objects.get_or_create(username="prthub-seed", defaults={"role": "user", "is_active": True})
        author.set_unusable_password()
        author.save()
        for cid, parent, names in CATEGORIES:
            c, _ = Category.objects.get_or_create(id=cid, defaults={"parent_id": parent})
            for loc, n in names.items():
                TermName.objects.update_or_create(kind="category", term_id=cid, locale=loc, defaults={"name": n})
        for i, (tid, (curated, names)) in enumerate(TAGS.items()):
            Tag.objects.update_or_create(id=tid, defaults={"curated": curated})
            for loc, n in names.items():
                TermName.objects.update_or_create(kind="tag", term_id=tid, locale=loc, defaults={"name": n})
        for i, (tid, names) in enumerate(TASKS.items()):
            TaskType.objects.get_or_create(id=tid, defaults={"sort_order": i})
            for loc, n in names.items():
                TermName.objects.update_or_create(kind="task", term_id=tid, locale=loc, defaults={"name": n})
        for kind, term, loc, exp in ALIASES:
            Alias.objects.get_or_create(kind=kind, normalized=__import__("apps.search.normalize", fromlist=["x"]).normalize_text(term),
                                        target_kind="", target_id="", expansion=exp,
                                        defaults={"term": term, "locale": loc, "industry": "electronics"})
        Alias.objects.get_or_create(kind="alias", target_kind="category", target_id="industrial-automation",
                                    normalized="plc", expansion="", defaults={"term": "PLC", "industry": "automation"})
        for term, loc, tr, prot in GLOSSARY:
            GlossaryEntry.objects.update_or_create(term=term, locale=loc, defaults={
                "translations": tr, "protected": prot, "industry": "electronics"})
        GlossaryState.current()
        SourceConfig.objects.update_or_create(platform="prompts.chat", defaults={
            "name": "prompts.chat", "enabled": True, "connector": "prompts_chat",
            "allowed_hosts": ["prompts.chat"], "api_base": "https://prompts.chat", "default_license": "cc0-1.0",
            "default_redistribution": "allowed", "rate_per_minute": 30,
            "license_note": "Verify the licence of each imported item against the source before publishing."})
        SourceConfig.objects.update_or_create(platform="manual", defaults={
            "name": "Manual paste", "enabled": True, "connector": "manual", "allowed_hosts": [],
            "default_license": "unknown", "default_redistribution": "unknown"})
        made = 0
        for key, kind, title, body, lang, cat, extra, tags, summary in ITEMS:
            marker = f"seed:{key}"
            if Item.objects.filter(owner=author, revisions__meta__seed=marker).exists():
                continue
            item = lib.create_item(author, kind, title, body, language=lang, summary=summary, origin="manual",
                                   category=Category.objects.get(pk=cat),
                                   extra_categories=[Category.objects.get(pk=c) for c in extra],
                                   tags=[Tag.objects.get(pk=t) for t in tags], meta={"seed": marker}, run_ai=False)
            rev = item.current_revision
            for loc, (t, s, b) in TRANSLATIONS.get(key, {}).items():
                Translation.objects.update_or_create(revision=rev, locale=loc, defaults={
                    "state": Translation.READY, "title": t, "summary": s, "body": b, "model": "seed-example",
                    "ready_at": timezone.now(), "supplied_by_import": True})
            # Published directly: seed content is original and carries no provider cost.
            Publication.objects.create(item=item, revision=rev, published_by=author, license="owned",
                                       public_fields={"title": title, "seed": True})
            item.state, item.published_revision, item.published_at = Item.PUBLISHED, rev, timezone.now()
            item.save()
            made += 1
        n = reindex_all()
        self.stdout.write(self.style.SUCCESS(f"Seeded {made} new items; indexed {n} search documents."))
