---
name: prthub-iterate
description: Entry point for any change to PRTHub (prthub.com). Use at the start of a feature, fix, or UI tweak to follow the project's conventions and pick the right follow-up skill.
---

# PRTHub iteration loop

1. **Understand** — read `README.md` and `docs/HANDOVER.md` (requirements R01–R12, scenarios A01–A16, known gaps).
2. **Change** — Django 5.2 / HTMX / Procrastinate. Conventions:
   - UI strings: `{% translate %}` / `gettext`; never hard-code English. After adding any, run `/prthub-translate`.
   - Listings and search show only the selected language (`services.in_locale_q`); detail pages may fall back to the original with a notice.
   - Search, browse, favorites, copy never call a model. AI calls go through `apps/ai` with budget reservation.
   - Private content must never reach public pages, sitemaps or search; keep `Item.objects.public()` gating.
   - Secrets only in env files (`.env` locally, `/etc/prthub/prthub.env` on the server). Never commit keys.
3. **Verify** — `.venv/bin/python -m pytest tests -q` (must stay green), then `/prthub-ui-check` for visual work.
4. **Report honestly** — separate live provider calls from test doubles; say what was not measured.
5. **Ship** — commit + push the branch, then `/prthub-deploy` only when the user asks for production.
