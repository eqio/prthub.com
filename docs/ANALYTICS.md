# PRTHub analytics (R13): metric and event dictionary

First-party only. There are no third-party scripts or external resources. Viewing the analytics is restricted to operators. CSV export and recent request samples are restricted to admins, and every export or samples view is written to the audit log.

## Where things live

| Piece | File |
|---|---|
| Event allowlist, traffic classes, route normalisation, referrer and campaign handling | `apps/analytics/schema.py` |
| Request samples and sessions (cookies `prt_sid` / `prt_vid`, opt-out) | `apps/analytics/middleware.py` |
| Event ingestion `POST /api/v1/events`, server events, export, purge | `apps/analytics/services.py` |
| Every metric definition (cards, series, breakdowns, rollups, exports) | `apps/analytics/metrics.py` |
| Reports `/manage/analytics/<section>/` and `…/export.csv` | `apps/manage/analytics_views.py`, `templates/manage/analytics.html` |
| Browser observers (web app) | `web/src/lib/analytics.ts`, `web/src/components/Trackers.tsx` |
| Browser observers (Django pages) | `static/js/prthub.js` (the "usage analytics" block) |
| Hourly rollup and retention | Procrastinate periodic task `prthub.analytics` (`apps/jobs/tasks.py`); manual runs with `manage.py rollup_analytics --from --to` and `manage.py purge_analytics` |

## Settings (environment)

| Variable | Default | Meaning |
|---|---|---|
| `PRTHUB_ANALYTICS_MODE` | `full` | `full` means pseudonymous sessions and events. `aggregate` means sanitized request counters only: no ids, no events. `off` means nothing is recorded. The Next service needs the same value (`deploy/prthub-next.service`). |
| `PRTHUB_ANALYTICS_HONOR_DNT` | on | Do Not Track counts as an opt-out. Global Privacy Control (`Sec-GPC: 1`) and the footer opt-out cookie `prt_optout=1` always do. |
| `PRTHUB_ANALYTICS_TZ` | `Asia/Shanghai` | IANA reporting timezone. Storage is always UTC. |
| `PRTHUB_ANALYTICS_RETENTION_DAYS` | 90 | Sessions and events. |
| `PRTHUB_ANALYTICS_REQUEST_RETENTION_DAYS` | 7 | Sanitized request samples. |
| `PRTHUB_ANALYTICS_AGGREGATE_RETENTION_DAYS` | 396 | Daily rollups (about 13 months). |
| `PRTHUB_ANALYTICS_MIN_COHORT` | 5 | Small-cell suppression threshold. |
| `PRTHUB_ANALYTICS_CAMPAIGNS` | empty | Comma-separated approved campaign codes. Any other value is stored as `other`. |
| `PRTHUB_ANALYTICS_INTERNAL_NETS` | empty | CIDRs classed as internal traffic. The IP is checked in memory only and never stored. |

## Counting rules

- **Requests.** A request is counted once at the origin server (Django middleware), separately from page views. A request stores:
  - the route pattern (for example `/:locale/p/:id`);
  - method, status, duration and source (page, htmx, api or ssr);
  - allowlisted query fields, with free text stored as `<text>`;
  - the traffic class and a random request id.

  It never stores the raw path, query text, referrer URL, user agent or IP address.
- **Page view.** A page view is emitted only by the browser observer, never by the server. It is counted for:
  - the initial load;
  - a committed client navigation or `htmx:pushedIntoHistory`;
  - Back/Forward;
  - a reload;
  - a back-forward-cache restore.

  These add zero page views: `replaceState` updates (live filters), prefetch, autocomplete, polling, 404 pages (`data-pv-skip`), and replays (event ids are unique).
- **UV (unique browsers).** The count of distinct `prt_vid` values with a page view in the interval. It is always recomputed across the whole interval and never summed from daily values. Beyond raw retention it shows as *unavailable*.
- **Session.** A session starts on first activity, or after 30 or more minutes idle. Midnight and sign-in do not split it. A session counts on its start date and only if it has at least one page view.
- **Acquisition.** Channel, referring domain, campaign and landing route come from the session's first page view: the server page load, or the first `page_view` event for web-app sessions. They are never reassigned later in the session.
- **Engaged session.** At least 10 s of visible foreground time, or at least 2 page views, or at least 1 successful use. Foreground time is measured per page view, only while the page is visible, and capped at 30 minutes. Bounce rate = non-engaged ÷ eligible sessions.
- **Online.** Distinct browsers with a client event in the last 5 minutes.
- **Successful use.** `copy_succeeded`, `composer_item_added`, `composer_saved` or `favorite_added`.
- **Copy success.** `copy_succeeded` ÷ `copy_attempt`.
- **Search.**
  - Zero-result rate = searches with 0 results ÷ completed searches.
  - Search-to-use rate = distinct completed searches with a successful copy or Composer add carrying the same search id ÷ completed searches.
  - A bare listing with no query and no filter is not counted as a search.
  - Reload and Back reuse the same search id.
- **Composer completion.**
  - The cohort is drafts whose first input (`composer_item_added` or `composer_text_added`) falls in the period.
  - A draft is complete if it gets a composer/fused `copy_succeeded` or `composer_saved` within 24 h. A draft that is both copied and saved counts once.
  - Drafts still inside their 24 h window are reported as in progress and left out of the rate.
- **Retention D1/D7/D30.**
  - A cohort is the day of the first *observed* successful use, by browser or by signed-in account.
  - Day N = members with another successful use on exactly calendar day N in the reporting timezone.
  - Days that have not happened yet are shown as *immature*.
  - Cohorts with fewer than 5 members are suppressed on screen and in exports.
- **Coverage.** Each period gets one of these labels:
  - *no coverage*: before the first schema-v1 event, or after raw expiry without a rollup;
  - *partial*;
  - *unfinished*: the period includes today;
  - *healthy zero*: complete coverage, no activity.
- **Stale data.** Flagged when any of these is true:
  - pages are served but no events arrive for 30 minutes;
  - event storage failed in the last hour with nothing accepted;
  - rollups are more than 3 h old.
- **Traffic classes.**
  - Human is the default view.
  - `bot`: a known crawler or headless/automation user agent, or an empty user agent.
  - `staff`: an operator or admin signed in during the session.
  - `synthetic`: the `X-Prthub-Synthetic: 1` header or a `PRTHubSynthetic` user agent.
  - `internal`: the request comes from a configured internal network.
- **Suppression.** Breakdown rows with fewer than 5 browsers are merged into one "small groups" row. If that row would hold a single group, the next-smallest row joins it so the hidden value cannot be recovered by subtraction. Site-wide totals are not suppressed.
- **Country.** Always `unknown`. No geolocation database is installed, and none is derived.

## Events (schema v1)

The client sends `POST /api/v1/events` with `{events: [{id, name, ts, nav, search, flow, props}]}`, up to 25 per batch, same origin only.
- Unknown names or fields are dropped before storage.
- Item ids are kept only if the item is public.
- Duplicate ids are stored once.
- Events older than 72 h are rejected.
- A storage failure answers 503, and the browser keeps the batch in `localStorage` (`prthub:evq`, at most 200) and retries later.
- Opted-out browsers get `200 {unmeasured}` and nothing is stored.

| Event | Producer | Fields |
|---|---|---|
| `page_view` | browser | path (normalized server-side to route and UI locale; the item id is kept only if public), ref (domain only), utm_source / utm_medium / utm_campaign (approved codes or `other`) |
| `page_engagement` | browser | ms (visible time, capped) |
| `search_completed` | browser | results, qclass (`identifier`, `alias`, `text` or `none`), category, tags, kind, sort, all_langs, page |
| `search_result_open` | browser | content, position |
| `copy_attempt` / `copy_succeeded` / `copy_failed` | browser | placement (`card`, `detail`, `preview`, `composer`, `clipboard`, `fused` or `other`), mode (`template`, `values`, `plain`, `composition`, `ai_result` or `entry`), content, position, content_locale, output_locale, draft |
| `composer_item_added` | browser, after the API confirmed | content, placement, position, content_locale, with_values, draft |
| `composer_insert` | browser | placement |
| `signin_prompt` / `flow_completed` | browser | action; linked by an opaque flow id |
| `favorite_added` / `favorite_removed` | server, on commit | content |
| `composer_text_added`, `composer_item_removed`, `composer_reordered`, `composer_saved` | server, on commit | draft (and parts for `composer_saved`) |
| `clipboard_action` | server, on commit | action only: create, update, pin, unpin, delete or convert |
| `signup_completed` / `signin_completed` | server | none |
| `ai_task` | worker | task, outcome, duration_ms, job (correlation id; charges stay in the AI ledger) |
| `record.create` / `record.update` / `record.delete` | server (model signals) | model, id, changed field names |

**Never stored anywhere in analytics:** full IP addresses, user agents, search text, query strings, full referrer URLs, email addresses, credentials, prompt bodies, clipboard text, variable values, and AI inputs or outputs.

## Retention and deletion

- The hourly task does the following:
  - recomputes yesterday's and today's rollups;
  - deletes request samples older than 7 days;
  - deletes sessions and events older than 90 days;
  - deletes rollups and ingest counters older than 396 days.
- Rollups are replay-safe: a day's rows are replaced in full.
- To backfill, run `manage.py rollup_analytics --from YYYY-MM-DD --to YYYY-MM-DD`.
- Account deletion should call `services.forget_user(user_id)`, which detaches the account from sessions, events and requests at once. The browser id expires with retention. Rollups never identify anyone.
- "Data available since" is the first schema-v1 event. Data from before R13 was scrubbed by migration `0003_r13_scrub` and is not counted as R13 coverage.

## Known limits

- **Country:** not derived (no GeoIP), so it is always shown as `unknown`.
- **Daily unique-IP estimate:** not implemented. No IP digests are kept.
- **Large exports:** streamed straight away, with no queued exports and no expiring download links. Cancelling a download stops the stream.
- **`aggregate` mode:**
  - the dashboard still shows request counters;
  - page views, UV and sessions are empty;
  - unmeasured requests are counted separately.
