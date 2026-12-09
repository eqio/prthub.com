---
name: prthub-import-prompts
description: Add licence-clean example prompts to the PRTHub library from public sources. Use when the user wants more demo/seed content.
---

# Importing public example prompts

**Licence first.** Only import material whose licence allows redistribution and record it.
Current source: `f/awesome-chatgpt-prompts` — `prompts.csv` is **CC0 1.0** (dual-licensed repo; code is MIT).
Before adding any other source, read its LICENSE and confirm the *content* licence; if unclear, do not import.

1. Curate: `.venv/bin/python scripts/curate_public_prompts.py` (downloads the CSV, filters by length/safety,
   buckets into categories, writes `apps/core/data/public_prompts.json`). Review the printed titles; extend
   `EXCLUDE`/`BUCKETS` in the script for mismatches rather than editing the JSON by hand.
2. Import: `.venv/bin/python manage.py seed_public_prompts` — idempotent; creates `SourceRecord` (contributor, URL,
   licence `cc0-1.0`, attribution), publishes as `prthub-seed`, **makes no model calls**, queues no translations.
3. Imported items are English, so they only appear in listings for `en` until translated. Translating them uses the
   paid AI path — ask the user (budget, locales) before enabling it.
4. Production: run the same command in `/srv/prthub/app` as the `prthub` user with `/etc/prthub/prthub.env`
   (see `/prthub-deploy`). Tests: `tests/test_seo_locales.py::test_public_prompts_import_*`.
