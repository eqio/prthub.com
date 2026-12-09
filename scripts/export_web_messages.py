"""Export the compiled gettext catalogs (locale/*/LC_MESSAGES/django.mo) to web/messages/<code>.json.

The web app uses the same msgids as Django, so the existing translation pipeline (core_strings.tsv, ui_*.tsv,
build_locales.py, check_locales) stays the single source of truth.  Web-only strings live in
apps/api/web_strings.py (gettext_noop) so makemessages extracts them.  Run after build_locales.py."""
import gettext
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from prthub import launch  # noqa: E402

OUT = os.path.join(ROOT, "web", "messages")


def locale_dir(code):
    return {"zh-hans": "zh_Hans", "zh-hant": "zh_Hant"}.get(code, code)


def main():
    os.makedirs(OUT, exist_ok=True)
    for code in launch.LOCALE_CODES:
        mo = os.path.join(ROOT, "locale", locale_dir(code), "LC_MESSAGES", "django.mo")
        cat = {}
        if code != "en" and os.path.exists(mo):
            with open(mo, "rb") as fh:
                t = gettext.GNUTranslations(fh)
            cat = {k: v for k, v in t._catalog.items() if isinstance(k, str) and k and v}
        meta = {"code": code, "tag": launch.LOCALE_TAGS[code], "name": launch.LOCALE_NAMES[code],
                "rtl": code in launch.RTL_LOCALES}
        with open(os.path.join(OUT, f"{code}.json"), "w", encoding="utf-8") as fh:
            json.dump({"meta": meta, "messages": dict(sorted(cat.items()))}, fh, ensure_ascii=False, indent=0)
    print(f"exported {len(launch.LOCALE_CODES)} locales to {OUT}")


if __name__ == "__main__":
    main()
