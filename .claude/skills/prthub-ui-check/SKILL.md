---
name: prthub-ui-check
description: Verify PRTHub UI changes — run the test suite and look at real pages at desktop and 375px widths. Use after any template/CSS/JS change.
---

# UI verification

1. `.venv/bin/python -m pytest tests -q` — includes Chromium browser tests (`tests/test_browser.py`: desktop + 375 px,
   drawer, copy, composer) and a render test for every manage page.
2. Visual look: serve with `.venv/bin/python manage.py runserver 127.0.0.1:8000` (needs the DB container
   `prthub-db-1` on :5433) and screenshot with Playwright (already installed for tests):
   `/en/`, `/ar/` (RTL), `/zh-hans/`, a detail page, `/en/composer/`, `/en/favorites/`, `/en/clipboard/`, at widths 1280 and 375.
3. Check: no horizontal scroll at 375 px, focus rings visible, buttons ≥ 40 px (32 px for `.small`),
   RTL mirrors correctly, language switch reloads in the new language with no extra click,
   boosted navigation (header links) swaps `#main` and shows the top progress bar.
4. **web/ (Next.js)**: build against a local Django (rewrites read `API_ORIGIN` at build time):
   ```bash
   DJANGO_CSRF_TRUSTED_ORIGINS=http://127.0.0.1:3100 .venv/bin/python manage.py runserver 127.0.0.1:8011 --noreload &
   cd web && export PATH=/opt/node-v24.21.0-linux-x64/bin:$PATH NEXT_TELEMETRY_DISABLED=1
   API_ORIGIN=http://127.0.0.1:8011 npx next build && API_ORIGIN=http://127.0.0.1:8011 API_HOST=127.0.0.1 npx next start -p 3100 -H 127.0.0.1 &
   cd .. && .venv/bin/python web/scripts/smoke.py <shots dir> <item id that has a {{variable}}>
   ```
   The smoke script fails on console errors, any request to another origin, or horizontal overflow, for
   en / ar / zh-hans at 1280 and 375 px, and exercises variable fill + copy, suggestions and language switch.
   (Locally the browser origin is :3100, so Django must trust it for CSRF; in production nginx serves both
   under www.prthub.com.) Look at the screenshots yourself as well. Stop with `kill` on the PIDs from `ss -ltnp` (never `pkill -f`
   with a pattern that also matches your own shell).
5. Never claim visual quality from tests alone — say if you only ran tests.
