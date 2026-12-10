# R13 / R14 inventory (Section 7, step 1) — 2026-12-10

What exists today for **R13 (first-party analytics)** and **R14 (administration console)**, measured against the
review of 2026-12-10. Status: **done** = meets the requirement, **partial** = some of it exists, **missing** = nothing
yet. Evidence is a file or a command you can run. Nothing here has been built for R13/R14 yet; the UX fixes
from Sections 1–4 are listed at the end.

## R13 — analytics

| Requirement | Status | Evidence / gap |
|---|---|---|
| Session per browser, 30-min idle split, midnight does not split | partial | `apps/analytics/middleware.py` (`prt_sid` cookie, `ANALYTICS_SESSION_IDLE_MINUTES = 30`); idle split is right. Sign-in does not split. No "online in last 5 min" view. |
| Browser id (UV) | partial | `prt_vid` cookie → `VisitSession.visitor_id`. No consent / measurement modes: it is always set. |
| Request totals, status, latency | partial | `RequestLog` per request (route, status, `duration_ms`, source page/htmx/api/ssr). No p50/p95 report, no 404/5xx view, no ingestion-lag metric. |
| Pageviews by the R13 rules | missing | Pageviews are not separated from requests: SSR API calls, HTMX swaps, autocomplete and polling are all `RequestLog` rows. A browser `page_view` observer with a navigation id is needed (A17). |
| Event schema (versioned, allowlisted, unique ids, dedupe) | partial | `EventLog` + `CLIENT_EVENTS` allowlist (`apps/analytics/services.py`). No event id / dedupe, no schema version, no `copy_attempt`/`copy_failed`, no `search_completed` with search id, no sign-in flow id. |
| **Forbidden fields kept out** | **gap — fix first** | `RequestLog.query` stores raw query strings (search text `q`); `VisitSession.user_agent` and `referrer` store full values; `landing_path` keeps the path. R13 forbids raw search text, full UA, full referrer and query strings. `ip_hash` is a salted hash (OK) but not rotated daily. |
| Acquisition (channel, referrer domain, UTM, landing/exit) | missing | Only the raw referrer and landing path are stored. |
| Audience dimensions (device/browser/OS family, coarse country) | missing | Raw UA only. |
| Search quality, funnels, retention cohorts | missing | — |
| Reports UI, period comparison, timezone, CSV export | partial | `/manage/sessions/` (24 h counts, session list, per-session drill-down), `/manage/sessions/export/` and `manage.py export_analytics`. No date ranges, charts, comparison or report timezone; export is raw rows, not aggregates. |
| Retention / purge | partial | `purge_analytics` + `ANALYTICS_RETENTION_DAYS` (365). R13 proposes 90 d events / 13 mo aggregates / 7 d request samples; no scheduled purge, no "data since" date. |
| Rollups, late arrivals, backfill | missing | Reports query raw rows. |
| Small-cohort suppression, consent/opt-out | missing | — |
| Bot / staff / synthetic classification | partial | `is_bot` from a UA regex; staff and synthetic traffic are not flagged. |

## R14 — administration console

| Module | Status | Evidence / gap |
|---|---|---|
| Console frame (sidebar, filters, pagination, batch scope) | partial | `/manage/` (`apps/manage/urls.py`, 24 routes, Django + HTMX), paginated lists, `content/bulk/`. No breadcrumbs or batch-scope confirmation with per-item results. |
| Workbench | partial | `manage.views.dashboard`: pending moderation, open reports, failed/open jobs, translations to review, taxonomy suggestions, budget. No traffic cards, storage/worker alerts, or empty-category list. |
| Users, roles, sessions, quotas | partial | `/manage/users/`, role change limited to admins with audit (`user.role`, `user.role_denied`). **Missing:** session revocation, last-admin protection, quota editing per user, MFA/re-auth. Roles: user / operator / admin only (no editor / reviewer / analyst / support / auditor split). |
| Public content lifecycle | partial | States private / published / withdrawn + moderation state (`apps/library/models.py`); revisions are immutable; editor has diff and restore (`editor_views.py`). **Missing:** draft → review → publish workflow, scheduled publication, trash/restore in the console, stale-write detection. |
| Taxonomy | partial | `/manage/taxonomy/`; `move_category` rejects cycles with audit (`apps/taxonomy/services.py`); tag `merged_into`. Missing: preview of affected items, sample-search test before activating, index rebuild progress. |
| Homepage & localization | partial | `/manage/translations/` review and edit. Homepage curation (featured items, order) is missing. |
| Imports / exports | partial | `/manage/import/`, `/manage/export/`, `/manage/sources/`; `seed_public_prompts --repair --dry-run` (added today). No row-level dry-run preview in the UI, no expiring download links. |
| Moderation & reports | partial | `/manage/moderation/`, `/manage/reports/`. No assignment, appeal, or propagation status. |
| AI providers, jobs, finance | mostly done | `/manage/ai/`, `/manage/ai/usage/`, `/manage/ai/capacity/`, reservation release, budget reservation with ambiguous charges kept reserved (`apps/ai/budget.py`), `/manage/jobs/`. Keys are stored encrypted (`apps/ai/crypto.py`). |
| Operations, settings, audit | partial | `AuditLog` (actor, action, target, result, detail, ip) with `/manage/audit/`. **Missing:** backup/restore drill records, alerting, worker/queue health page, settings change history. Audit rows are not write-protected against admins at the DB level. |

## Fixed today from the review (Sections 1–4)

- **P0 tags drop the query:** tag links on result cards add to the active filters (`web/src/lib/searchUrl.ts`); the
  search box keeps the filters; removable filter chips; several tags must all match. Test: `tests/test_review_fixes.py`.
- **P0 Composer turns Chinese into English:** composer parts remember the content language they were added in
  (`ComposerPart.lang`, migration `composer/0005`); display, assembly, conflicts, fusion input and save all use it.
  Detail pages offer **Add template to Composer** and **Add with current values** (values stay in this browser).
- **P1:** the same card actions everywhere (Copy template, Preview, Add to Composer, Favorite); per-language counts in
  the industry tree and home page; "View other languages" / "Browse all" on empty lists; a working template card in
  the first screen of the home page with example searches; one search box on the home page; Favorites and
  My Clipboard explain themselves to signed-out visitors; a Favorite clicked while signed out completes after sign-in.
- **Content:** import frontmatter is parsed out of the body (its `description` becomes the summary); industries are
  assigned by priority with word-start matching. `manage.py seed_public_prompts --repair` fixes the two live items
  (dry run against the live database: *Business Legal Assistant* text, *Senior Python Code Auditor* industry).
- **SEO:** template pages declare a canonical URL in the trailing-slash form the sitemaps use; all web links use it.

Not done from Sections 1–4: the industry pages (`/<locale>/c/<slug>/`) are still Django pages with their own cards;
restoring list scroll position on return; a published Chinese three-fragment example; physical-phone testing.

## Status (2026-12-10)

Steps 1–3 below are built and pass locally: the privacy fixes, collection foundation, rollups and reports. They are **not deployed**. See `docs/ANALYTICS.md` for the metric and event dictionary.
- **Tests:** A17–A22, A26 and A28 are covered in `tests/test_analytics_r13.py`.
- **Browser check:** A17 was also checked in a browser on a local Next.js + Django stack.
- **Still open:**
  - R14 (A23–A25, A27);
  - country (needs GeoIP);
  - the optional daily unique-IP estimate;
  - queued exports with expiring links.

## Suggested order for R13/R14

1. **Privacy fixes in the existing recorder** (strip raw query text, full UA and referrer; keep only derived
   dimensions) — small, and it stops collecting data R13 forbids.
2. R13 collection foundation: event schema v1 with event ids and dedupe, `page_view` observer, `search_completed` /
   copy attempt-success-failure, traffic classes, consent modes, report timezone.
3. Daily rollups + Overview / Acquisition / Pages / Search reports with CSV export (A17–A22, A26, A28).
4. R14 roles split (editor, reviewer, analyst, support, auditor) with server-side checks, last-admin protection,
   session revocation, staff MFA (A23, A27).
5. Content lifecycle (review workflow, scheduled publish, trash/restore, stale-write detection) and import dry-run UI
   (A24, A25).
