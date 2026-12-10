---
name: prthub-iterate
description: Entry point for any change to PRTHub (prthub.com). Use at the start of a feature, fix, or UI tweak to follow the project's conventions and pick the right follow-up skill.
---

# PRTHub iteration loop

1. **Understand** — read `README.md` and `docs/HANDOVER.md` (requirements R01–R12, scenarios A01–A16, known gaps).
2. **Change** — two front ends during the revamp (see the plan in `docs/REVAMP.md`):
   - **web/** — Next.js 16 (App Router, TS, Tailwind 4). Owns `/<locale>`, `/<locale>/search`, `/<locale>/p/<id>`,
     `/<locale>/login`, `/<locale>/composer/`, `/<locale>/favorites/`, `/<locale>/clipboard/[new|<id>]` (routes listed in `deploy/nginx-prthub-next.conf`). Reads Django through the JSON API (`apps/api/api.py`, `/api/v1`, docs at `/api/v1/docs`).
     Node: `export PATH=/opt/node-v24.21.0-linux-x64/bin:$PATH` (npm registry is the Tencent mirror).
     Strings: `t("English msgid")` from `useI18n()` / `makeT()` — same msgids as Django. Web-only strings go in
     `apps/api/web_strings.py`, then `/prthub-translate` and `scripts/export_web_messages.py`.
     No external URLs in source or build (fonts via `@fontsource-variable`, icons via `lucide-react`).
   - **Django 5.2 / HTMX / Procrastinate** — everything not yet rebuilt (fuser list + shared-fuser pages, clipboard panel + quick save, accounts,
     editor, /manage). Retire an HTMX page only once its web/ replacement reaches parity.
   Conventions for both:
   - UI strings: `{% translate %}` / `gettext`; never hard-code English. After adding any, run `/prthub-translate`.
   - Listings and search show only the selected language (`services.in_locale_q`); detail pages may fall back to the original with a notice.
   - Search, browse, favorites, copy never call a model. AI calls go through `apps/ai` with budget reservation.
   - Private content must never reach public pages, sitemaps or search; keep `Item.objects.public()` gating.
   - Django styling lives in one design system, `static/css/prthub.css` (tokens: type `--t-*`, spacing `--s-*`,
     controls `--h-sm` 32 / `--h-md` 40). Reuse its components (`.page-head`, `.panel`, `.card`, `.toolbar`, `.kind`,
     `.pin`, `.seg`, `.parts`). **No inline `style=`**: the CSP (`style-src 'self'`) silently drops them. No emoji as
     icons (missing glyphs on many systems); use inline SVG with `class="ico"`. Per-page findings: `docs/LAYOUT_AUDIT.md`.
   - Counts are phrased "Label: n". Never use `{% blocktranslate count %}` / `ngettext` (the catalog builder writes
     singular entries only; a test enforces this).
   - Analytics (`apps/analytics`): every request and record change is logged per browsing session (`prt_sid`).
     Never log prompt or clipboard text; add new client actions to `CLIENT_EVENTS` and call `track()` in JS.
   - AI fusion output is bilingual for non-English UIs (`### <native>` + `### English`, see `apps/ai/fusion.py`);
     English is always included.
   - Secrets only in env files (`.env` locally, `/etc/prthub/prthub.env` on the server). Never commit keys.
3. **Verify** — `.venv/bin/python -m pytest tests -q` (must stay green; includes API gating and web catalog checks).
   For web/: `cd web && npx tsc --noEmit && npm run build && npm run audit:assets`, then `/prthub-ui-check`.
4. **Report honestly** — separate live provider calls from test doubles; say what was not measured.
5. **Ship** — commit + push the branch, then `/prthub-deploy` only when the user asks for production.

## Analytics (R13)
New user actions get a schema-v1 event: add the name and its allowlisted fields to `EVENTS` in
`apps/analytics/schema.py`. A browser event is emitted with `emit()` (`web/src/lib/analytics.ts`), and only after the
action succeeded. A persisted action is recorded with `server_event()` (`apps/analytics/services.py`), which runs on commit.
Never put free text, URLs, emails or values in event props. Metric definitions live only in `apps/analytics/metrics.py`.
For the full dictionary, see `docs/ANALYTICS.md`.
