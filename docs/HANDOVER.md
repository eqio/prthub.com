# PRTHub handover — acceptance status

Environment of every result below: local Postgres, `prthub.settings.test` (AI **test double**), Chromium via Playwright.
**No real provider or prompts.chat call has been made.** Items needing credentials/network are marked *awaiting live verification*.
Reproduce everything with `.venv/bin/python -m pytest tests` (80 passed on 2026-12-09).

## Requirements → entry points → evidence

| Req | User / admin entry point | Acceptance evidence | Status |
|---|---|---|---|
| R01 | `docker compose up`, `/manage/ai/` (budget, guest allowance, policy) | Compose + worker start verified locally (worker boots; Docker itself not runnable in this sandbox → **compose unverified**). `moderation_enabled` bug fixed. | passed (code/tests); compose awaiting live verification |
| R02 | `/accounts/*`, `/favorites/`, `/library/`, card ★ buttons | `test_two_account_isolation`, favorites folders **not covered by an automated test** | partial |
| R03 | `/` library, `/c/<id>`, `/t/<id>` | `test_category_tree_tags_and_dedup`, browser tests (tree, drawer) | passed |
| R04 | search box, `/suggest/` | `tests/test_search.py` (485, RS485, R17, VREF±, 运放, 电源, schemtic, German→Chinese, JA/TH, zero model calls); `tests/test_browser.py` (last-click-wins, IME, Back/Forward, reload) | passed; scroll-restore untested |
| R05 | `/new/`, `/import/*` | paste + extraction (double) passed; **connector import + re-import dedupe against real prompts.chat not run** | partial / awaiting live verification |
| R06 | `/composer/` | `tests/test_ai_workflows.py` (reorder, lock, literals, conflict, timeout, regeneration identity) | passed (double) |
| R07 | language switcher, `/edit/<id>/translations/` | 16-target count + idempotence, private-target rules, locked edit vs late result, failed-language retry; `check_locales` | **passed (catalog level)**: all 572 msgids × 17 locales translated (core 100%, overall 100%, `check_locales --min-overall 100`, tested). Translations are written by Claude, not native-reviewed; visual RTL (ar) not inspected |
| R08 | `/edit/<id>/publish/`, `withdraw` | `test_publication_blocked…cascade`, unknown-rights block | passed |
| R09 | `/clipboard/`, side panel | `test_clipboard_fidelity_and_zero_jobs` (server side); character-exact **cursor insert** is JS and not browser-tested | partial |
| R10 | `/manage/*` | all 16 management pages render for admin (test_every_manage_page_renders_for_admin); role denial, key masking, audit, bulk counts tested | passed |
| R11 | worker, `/manage/ai/usage/`, `/capacity/` | concurrent reservation test (5 granted / 3 denied), price snapshot, duplicate settle, capacity fixtures | passed (double); real OpenAI adapter + Batch API **awaiting live verification** |
| R12 | `/sitemap.xml`, `/<loc>/p/<id>` | canonical/hreflang, sitemap eligibility, noindex variants, no-store on private pages | passed |

## Acceptance scenarios

A01 passed (HTTP-level, not manual UI) · A02 partial (tree/tags passed; composer selection surviving a category change not tested) · A03 passed · A04 passed in Chromium (desktop + 375 px) · A05 partial · A06 passed (double) · A07 passed (double) · A08 passed · A09 partial · A10 passed (double; concurrency via threads) · A11 partial (failed language, locked/late result, withdrawal tested; **worker restart, duplicate/out-of-order batch callbacks, ambiguous timeout-after-submit reconciliation not exercised in tests** though the code paths exist) · A12 passed at catalog level; visual RTL inspection and native-speaker review not done (see R07) · A13 **not tested** · A14 partial (suspend/quota/bulk/audit tested; tag-merge and cycle tested at service level; moderation + report flow not tested) · A15 passed (fixtures: 100,000 / 20,000 / 25,000; price-change snapshot) · A16 partial.

### A16 measured observations (seeded 12 items, local Postgres)
Median search latency 4.4 ms, max 5.5 ms over 14 queries (service layer, 5 runs each; tiny corpus, not a load test).
Top results were correct for exact/typo/CJK/TH/DE-via-ZH queries; one ranking defect (`回路`) was found and fixed (title match now outranks category-name-only match).
**Not measured:** ordered assembly vs AI fusion quality, editing time, lost constraints — needs a real key.

## Defects found and fixed during this pass
- `SiteSettings.moderation_enabled` used `@classmethod @property` (broken on Python 3.14 → always truthy).
- `request_batch_submission` could abort the caller's transaction on a queueing-lock conflict (publish would fail) — now in a savepoint.
- Category drawer left `aria-expanded="true"` on the visible toggle after closing.
- All 18 `templates/manage/*` pages were missing (admin returned 500) — written.
- `*.mo` was git-ignored; catalogs are now committed so a clean checkout has translations.

## Known gaps / next work
1. Native-speaker review of the 17 translated catalogs (done by Claude; unreviewed) and visual RTL check. New strings must be added via `scripts/ui_*.tsv` / `core_strings.tsv`; a test enforces 100% coverage.
2. Live verification with credentials: OpenAI structured calls, Batch API, catalog check for `gpt-6-luna`, prompts.chat contract/licence.
3. Worker-restart / ambiguous-submission / duplicate-callback tests (A11), favorites/revision-upgrade tests (A13), moderation/report flow (A14).
4. Translation `apply_result` does not re-check withdrawal for public backfill jobs (harmless to exposure — reads are gated — but wastes spend); cancel-on-withdraw covers queued jobs only.
5. Docker image build and compose not run here (no Docker socket access).
