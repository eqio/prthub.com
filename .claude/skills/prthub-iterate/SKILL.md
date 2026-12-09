---
name: prthub-iterate
description: Entry point for any change to PRTHub (prthub.com). Use at the start of a feature, fix, or UI tweak to follow the project's conventions and pick the right follow-up skill.
---

# PRTHub iteration loop

1. **Understand** — read `README.md` and `docs/HANDOVER.md` (requirements R01–R12, scenarios A01–A16, known gaps).
2. **Change** — two front ends during the revamp (see the plan in `docs/REVAMP.md`):
   - **web/** — Next.js 16 (App Router, TS, Tailwind 4). Owns `/<locale>`, `/<locale>/search`, `/<locale>/p/<id>`,
     `/<locale>/login`. Reads Django through the JSON API (`apps/api/api.py`, `/api/v1`, docs at `/api/v1/docs`).
     Node: `export PATH=/opt/node-v24.21.0-linux-x64/bin:$PATH` (npm registry is the Tencent mirror).
     Strings: `t("English msgid")` from `useI18n()` / `makeT()` — same msgids as Django. Web-only strings go in
     `apps/api/web_strings.py`, then `/prthub-translate` and `scripts/export_web_messages.py`.
     No external URLs in source or build (fonts via `@fontsource-variable`, icons via `lucide-react`).
   - **Django 5.2 / HTMX / Procrastinate** — everything not yet rebuilt (composer, favorites, clipboard, accounts,
     editor, /manage). Retire an HTMX page only once its web/ replacement reaches parity.
   Conventions for both:
   - UI strings: `{% translate %}` / `gettext`; never hard-code English. After adding any, run `/prthub-translate`.
   - Listings and search show only the selected language (`services.in_locale_q`); detail pages may fall back to the original with a notice.
   - Search, browse, favorites, copy never call a model. AI calls go through `apps/ai` with budget reservation.
   - Private content must never reach public pages, sitemaps or search; keep `Item.objects.public()` gating.
   - Secrets only in env files (`.env` locally, `/etc/prthub/prthub.env` on the server). Never commit keys.
3. **Verify** — `.venv/bin/python -m pytest tests -q` (must stay green; includes API gating and web catalog checks).
   For web/: `cd web && npx tsc --noEmit && npm run build && npm run audit:assets`, then `/prthub-ui-check`.
4. **Report honestly** — separate live provider calls from test doubles; say what was not measured.
5. **Ship** — commit + push the branch, then `/prthub-deploy` only when the user asks for production.
