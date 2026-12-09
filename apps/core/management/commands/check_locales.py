"""Check interface catalogs for every launch locale.

  manage.py check_locales                # report core + overall coverage, fail if a core key is missing
  manage.py check_locales --min-overall 90

"Core" = the strings in scripts/core_strings.tsv (navigation, auth, library, search, composer, clipboard,
publishing, validation and status messages). "Overall" = every msgid found in templates and code.
"""
import gettext
import os
import sys

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from prthub import launch

sys.path.insert(0, os.path.join(settings.BASE_DIR, "scripts"))


def locale_dir(code):
    return {"zh-hans": "zh_Hans", "zh-hant": "zh_Hant"}.get(code, code)


class Command(BaseCommand):
    help = "Report missing interface strings per launch locale."

    def add_arguments(self, parser):
        parser.add_argument("--min-overall", type=float, default=0.0)

    def handle(self, *a, min_overall, **o):
        from build_locales import read_msgids
        base = settings.LOCALE_PATHS[0]
        ref = os.path.join(base, "en", "LC_MESSAGES", "django.po")
        if not os.path.exists(ref):
            raise CommandError("Run `python manage.py makemessages -l en` then `python scripts/build_locales.py`.")
        all_ids = set(read_msgids(ref))
        core = {l.split("|")[0] for l in open(os.path.join(settings.BASE_DIR, "scripts", "core_strings.tsv"),
                                              encoding="utf-8") if l.strip() and not l.startswith("#")} & all_ids
        failed = False
        for code in launch.LOCALE_CODES:
            if code == "en":
                continue
            mo = os.path.join(base, locale_dir(code), "LC_MESSAGES", "django.mo")
            if not os.path.exists(mo):
                self.stdout.write(f"{code}: MISSING catalog")
                failed = True
                continue
            with open(mo, "rb") as fh:
                cat = gettext.GNUTranslations(fh)._catalog
            miss_core = sorted(k for k in core if not cat.get(k))
            miss_all = [k for k in all_ids if not cat.get(k)]
            pct_all = 100 * (1 - len(miss_all) / max(len(all_ids), 1))
            self.stdout.write(f"{code:8} core {100 * (1 - len(miss_core) / len(core)):5.1f}%  overall {pct_all:5.1f}%")
            for k in miss_core[:5]:
                self.stdout.write(f"    missing core key: {k[:70]}")
            if miss_core or pct_all < min_overall:
                failed = True
        if failed:
            raise CommandError("Some locales are incomplete.")
        self.stdout.write(self.style.SUCCESS(f"{len(core)} core strings translated in all {len(launch.LOCALE_CODES) - 1} non-English locales."))
