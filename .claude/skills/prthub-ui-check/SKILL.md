---
name: prthub-ui-check
description: Verify PRTHub UI changes — run the test suite and look at real pages at desktop and 375px widths. Use after any template/CSS/JS change.
---

# UI verification

1. `.venv/bin/python -m pytest tests -q` — includes Chromium browser tests (`tests/test_browser.py`: desktop + 375 px,
   drawer, copy, composer) and a render test for every manage page.
2. Visual look: serve with `.venv/bin/python manage.py runserver 127.0.0.1:8000` (needs the DB container
   `prthub-db-1` on :5433) and screenshot with Playwright (already installed for tests):
   `/en/`, `/ar/` (RTL), `/zh-hans/`, a detail page, `/en/composer/`, at widths 1280 and 375.
3. Check: no horizontal scroll at 375 px, focus rings visible, buttons ≥ 40 px (32 px for `.small`),
   RTL mirrors correctly, language switch reloads in the new language with no extra click,
   boosted navigation (header links) swaps `#main` and shows the top progress bar.
4. Never claim visual quality from tests alone — say if you only ran tests.
