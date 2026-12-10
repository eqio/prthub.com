# PRTHub revamp plan

## Context
PRTHub works end to end (library, search, composer/fusers, AI fusion/translation, admin, 18 locales, deployed at www.prthub.com), but it still feels rough. The UI is server-rendered Django + HTMX with many edge cases. The core loop of find → adapt → use is shallow, and there is no way to *run* a prompt, judge its quality, or use it where people actually work.

Decisions you made:
- **Audience:** industry practitioners.
- **First-class capabilities:** run and compare, quality and evals, insert anywhere, community.
- **Frontend:** SPA + API.
- **Business model:** free / community, with AI cost capped by budgets plus bring-your-own-key.

### Objectives (proposed)
- **North-star metric:** weekly *prompt uses* per active user. A use is a copy, a run or an extension insert.
- **Supporting metrics:**
  - time to first use under 30 s for a new visitor;
  - search success (a result is used) of at least 60%;
  - 30-day returning users;
  - contribution rate (forks, ratings, published prompts);
  - AI spend kept inside the monthly cap.
- **Positioning:** "The industry-deep, multilingual prompt library you can run, trust and insert anywhere — free."

### Landscape (what leaders do and what we take from each)
| Site | Strength | Take |
|---|---|---|
| prompts.chat (awesome-chatgpt-prompts) | Huge CC0 community library | Open licence, simple contribution, plus our industry depth |
| AIPRM / Text Blaze / Raycast snippets | Prompts inside ChatGPT and any text field | Browser extension, command palette, variables filled in place |
| PromptBase / FlowGPT | Creator profiles, ratings, "run it" demos, trending | Social proof, remix, creator pages (without selling) |
| PromptHub / LangSmith Hub / PromptLayer / Langfuse | Versioning, environments, playground, diffs | Version diff with measured before/after, multi-model playground |
| Braintrust / Promptfoo / Maxim | Evals: test sets, scorers, comparisons | Per-prompt test cases, rule + LLM-judge scoring, quality badge |
| Anthropic Console / OpenAI Playground | Prompt generator and improver, structured outputs | "Improve this prompt" assistant producing a reviewable diff |
| Claude Agent Skills / GPT instructions | Prompts as portable agent assets | Export as SKILL.md, Claude Project, GPT instructions or Markdown |

**Advanced concepts to adopt:**
- typed template variables (text, enum, number, file) with defaults;
- forks with lineage;
- semantic versions with diffs;
- test suites and evals;
- LLM-as-judge plus deterministic checks;
- multi-model comparison with cost and latency;
- prompt improver;
- structured-output schemas;
- chaining (composer, then workflow);
- portable export to skills and agents;
- extension insertion;
- reputation-weighted ranking;
- hybrid search (existing lexical plus embeddings).

## Architecture
- **Backend:** keep Django, models and services. Add a JSON API at `/api/v1` with **Django Ninja** (typed schemas, OpenAPI).
  - Auth uses session cookie + CSRF for the web app, and personal access tokens for the extension.
  - The existing custom admin stays at `/manage/`.
- **Frontend:** a new `web/` app using **Next.js (App Router) + TypeScript + Tailwind + shadcn/ui (Radix)**.
  - Server-side rendering for public pages keeps SEO and hreflang.
  - **next-intl** handles i18n. Its message JSON is generated from the existing gettext catalogs with a converter script, so the 18-locale work is reused.
  - All assets are bundled and self-hosted, including fonts via `next/font/local`. There are no CDNs. A CI check scans the build output.
- **Deploy:** a `prthub-next` systemd service on 127.0.0.1:3100. nginx routes `/api`, `/manage`, `/static` and sitemaps to Django and everything else to Next. Same server, same cert.
- **Cut-over:** behind a feature flag. Old HTMX pages stay until each area reaches parity, then are removed.

### Reuse (do not rewrite)
- **Search:** `apps/search/query.py` (`search`, `suggest`, `search_clipboard`, alias expansion).
- **Library:** `apps/library/services.py` (`rendition`, `in_locale_q`, `ready_item_ids`, `create_item`, `new_revision`, `can_view`) and `Item.objects.public()` gating.
- **Composer:** `apps/composer/services.py` (fusers, share, `quick_find`, fusion requests).
- **AI:** `apps/ai/*` (providers, routes, budget reservation, validation, crypto for keys); `apps/jobs/dispatch.py` (Procrastinate).
- **i18n:** `scripts/build_locales.py`, `manage.py check_locales`.

## Phases (each ships independently)
1. **Foundation (2–3 wk).**
   - Ninja API for items, search, taxonomy, auth, favorites, clipboard and fusers.
   - Next.js scaffold with the design system (tokens, buttons, inputs, cards, dialogs, command palette, toasts), locale routing and RTL.
   - Deploy pipeline and the asset audit. Update the project skills (`.claude/skills/*`) for the new stack.
2. **Discovery parity + polish (3 wk).**
   - Home with industry hubs, instant search with filters and keyboard navigation.
   - Prompt detail with a variable form and live preview, copy with values.
   - Favorites and collections, clipboard, composer/fusers rebuilt in React with drag-and-drop.
   - Accounts and settings.
   - Retire the matching HTMX pages.
3. **Run & compare (2 wk).**
   - Playground on every prompt: fill variables, then run on one to three models side by side.
   - Streaming over SSE, showing tokens, cost and latency.
   - Budget reservation via the existing `apps/ai` path. Guest trial limits.
   - **Bring-your-own-key**: per-user OpenAI or Anthropic keys, encrypted with `apps/ai/crypto.py`. When a user's own key is used, the site budget is not charged.
   - The run history is private to the user.
4. **Quality & evals (3 wk).**
   - Test cases per prompt: inputs plus expectations (contains, regex, JSON schema, or an LLM-judge rubric).
   - Eval runs as Procrastinate jobs, with a score history per revision.
   - "Improve this prompt" assistant that returns a diff for the author to accept or reject.
   - Revision compare showing scores, and a quality badge on cards.
5. **Community (2–3 wk).**
   - Ratings ("worked for me"), forks with visible lineage (extends `save_copy`), public collections and creator profiles.
   - Trending and "most used" ranking based on real usage events.
   - Comments with moderation (the existing report flow and operator queue), and reputation.
6. **Insert anywhere (2–3 wk).**
   - Manifest V3 browser extension for ChatGPT, Claude, Gemini and generic textareas: search, fill variables, insert. It uses a personal access token.
   - Export a prompt or fuser as an Agent Skill (SKILL.md), a Claude Project instruction, GPT instructions or Markdown.
7. **Content & industry depth (ongoing).**
   - Curated starter packs per industry, a glossary, and more CC0 or owned content.
   - Budgeted backfill of translations so listings are full in every locale.
   - Hybrid semantic search using pgvector embeddings, behind a budget.

## Prerequisites and risks
- **OpenAI credits are exhausted.** Phases 3, 4 and the translation backfill need a funded account or bring-your-own-key.
- **Budget:** a free service needs a firm monthly cap (already in `SiteSettings`) and per-user quotas.
- **Effort:** the SPA rewrite is the largest piece. Parity must be reached area by area so the live site never regresses.
- **Licences:** community content needs a licence default (CC0 or CC BY) chosen up front.

## Verification (every phase)
- `pytest` for the backend, including new API tests for access gating: no private text in any public endpoint.
- Vitest and Playwright for the web app at 1280 px and 375 px, in `en`, `ar` (RTL) and `zh-hans`.
- Lighthouse budgets: LCP < 2.5 s, accessibility ≥ 95.
- The asset-origin audit on the build output, and the `check_locales --min-overall 100` equivalent for next-intl.
- After deploy, smoke-test the live URLs. Report live provider calls separately from mocked ones.
- Phase 1 ends with a written UX review against the objectives above before Phase 2 starts.

## Status — Phase 1 (2026-12-10)
Done (local, not deployed):
- `/api/v1` (Django Ninja 1.8): meta + CSRF, login/logout, categories, popular tags, items list/search (selected
  language only), item detail, suggestions, favorite toggle, favorites list, clipboard list/add/delete, add-to-composer.
  OpenAPI docs at `/api/v1/docs`. Tests: `tests/test_api.py` (private items never in public list/search/detail,
  writes need session + CSRF).
- `web/` Next.js 16.5 + React 19 + Tailwind 4 + lucide icons + self-hosted Inter. Pages: home, search (filters,
  sort, pagination, instant suggestions, `/` and Ctrl/⌘K), prompt detail (variable form with live preview, copy
  with values, favorite, languages, provenance), login. Locale routing for all 18 locales with RTL; language switch
  is immediate. Everything else falls through to Django.
- i18n reuse: `scripts/export_web_messages.py` exports the gettext catalogs; `tests/test_web.py` fails on stale
  exports or untranslated web strings.
- Asset audit (`npm run audit:assets`): 0 external references in the build. Browser smoke (`web/scripts/smoke.py`):
  en/ar/zh-hans × 1280/375 — no console errors, no external requests, no horizontal overflow.
- Deploy templates: `deploy/prthub-next.service`, `deploy/nginx-prthub-next.conf` (route-level feature flag).

## Status — Phase 2: composer (2026-12-10, local)
- API: `GET /api/v1/composer` returns the whole composer state (current fuser, parts, ordered original, conflicts,
  newer revisions, fusion run, the user's fusers); every mutation returns the new state. Writes: add item / own text,
  edit / lock / remove / move / reorder parts, upgrade, goal+variables, fuse (UI locale → native + English),
  accept edits, save, new / clear / switch / favorite / share fuser, quick find. CSRF on all writes (guests too);
  fuser operations need sign-in and ownership. Tests: `tests/test_api_composer.py`.
- Web: `/<locale>/composer/` (`web/src/components/composer/*`): build column (quick find with Add/Insert, ordered
  parts with drag-and-drop plus move buttons, keep verbatim, own text, goal and named variables) and result column
  (Original / AI fusion tabs, polling while a fusion runs, conflict choices, local-only variable values, save).
- Fixed on the way: refusal notices were never translated (now `gettext_noop`); saving accepted edits that lost
  protected text skipped the "flagged" confirmation (`services.fused_ok`, Django view too).
- Still on Django: the fuser list (`/composer/fusers/`, rename/delete) and shared-fuser pages (`/composer/s/<token>/`).

## Status — Phase 2: favorites and clipboard (2026-12-10, local)
- API: `GET /api/v1/favorites/overview?folder=` (folders with counts, the folder's favorites as cards with
  `fav_id`/`folder_id`, count of favorites no longer viewable); `POST /favorites/folders`, `PATCH|DELETE
  /favorites/folders/{id}`, `POST /favorites/{fav_id}/move`. Clipboard: `GET /clipboard?q=&tag=` (same search as
  Django), `GET|PUT|DELETE /clipboard/{id}`, `POST /clipboard/{id}/pin`, `POST /clipboard/{id}/convert` (private
  fragment, returns the editor URL). All owner-only (others get 404), CSRF on writes, bodies stored byte-exact.
  Tests: `tests/test_api_favorites_clipboard.py`.
- Web: `/<locale>/favorites/` (folder sidebar, create/rename/delete, move per favorite, copy / favorite / add to
  composer) and `/<locale>/clipboard/` (instant search, tag filter, pin, copy, edit, convert, delete) with
  `/clipboard/new` and `/clipboard/<id>` editors. Signed-out visitors are sent to sign-in and back.
- Still on Django: the clipboard side panel in the prompt editor and quick "Save to My Clipboard" (`/clipboard/panel/`,
  `/clipboard/save/`), and the old form endpoints under `/favorites/folders/…` and `/clipboard/<id>/…/`.

## Status — UX review fixes (2026-12-10, local)
See `docs/R13-R14-INVENTORY.md` for the full list and the R13/R14 inventory. Deploy notes: migration
`composer/0005_part_lang` (has a database default, so the running code keeps working during the deploy), then
`manage.py seed_public_prompts --repair --dry-run` followed by `--repair` (fixes two imported items; no model calls).

Still open in Phase 1: personal access tokens personal access tokens (needed by the extension in Phase 6),
the written UX review. Found during the smoke test: listings in locales with no translated content (e.g. `ar`)
are empty and category names there fall back to English — Phase 2/7 should add an "also show originals" option
and translate taxonomy names.
