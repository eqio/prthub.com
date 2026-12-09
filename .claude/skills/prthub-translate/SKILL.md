---
name: prthub-translate
description: Add or update interface translations for PRTHub's 18 launch locales after UI strings change. Use whenever a template or view gains new {% translate %} text.
---

# Interface translations (17 non-English locales)

Catalogs are generated, not hand-edited: `scripts/build_locales.py` reads English msgids from
`locale/en/LC_MESSAGES/django.po` plus the TSV tables and writes `locale/<lang>/LC_MESSAGES/django.{po,mo}`.

1. Extract new msgids: `.venv/bin/python manage.py makemessages -l en --no-obsolete` (en catalog is the source list).
2. Find what is missing: `.venv/bin/python manage.py check_locales` — lists locales below 100%.
3. Append rows to a new `scripts/ui_N.tsv` (one row per missing string). Format: `<index>|<17 translations>`
   where index is the 1-based line of the msgid in `scripts/rest_ids.txt` (append the new msgid there first).
   Column order: zh-hans, zh-hant, ja, ko, de, fr, es, pt, it, nl, ru, ar, tr, hi, id, vi, th.
   Keep placeholders (`%(n)s`, `{{var}}`) byte-identical; use `¦` for a literal pipe. Every row must have 18 fields.
   New *core* strings may instead go in `scripts/core_strings.tsv` (msgid|17 translations).
4. Build + gate: `.venv/bin/python scripts/build_locales.py && .venv/bin/python manage.py check_locales --min-overall 100`.
5. Export for the web app: `.venv/bin/python scripts/export_web_messages.py` (writes `web/messages/*.json`; a test
   fails if they are stale or if any `t("...")` msgid in `web/src` is untranslated).
6. `msgfmt -c --check-format` over each .po must show no errors; run the tests (a test enforces 100%).

Translations are model-written and not native-reviewed; say so when reporting. AI translation of *user content*
is a different system (Procrastinate jobs, billed) — never trigger it without the user's approval.
