# PRTHub

Find an industry-specific AI prompt, copy it at once, save fragments, combine them (optionally fuse them with AI) and keep a private clipboard.
Django 5.2 · PostgreSQL (pg_trgm) · Django templates + HTMX · Procrastinate worker (same codebase). Independent of eCatHub.

## Clean start (Docker Compose)

```bash
cp .env.example .env            # set DJANGO_SECRET_KEY, POSTGRES_PASSWORD, PRTHUB_MASTER_KEY
docker compose up --build -d    # db, migrate, web (:8000), worker
docker compose exec web python manage.py createadmin --username admin
docker compose exec web python manage.py seed_demo
```

## Clean start (local, no Docker)

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
export DATABASE_URL=postgres://prthub:prthub@127.0.0.1:5433/prthub DJANGO_SETTINGS_MODULE=prthub.settings.dev
.venv/bin/python manage.py migrate
.venv/bin/python manage.py createadmin --username admin
.venv/bin/python manage.py seed_demo          # taxonomy, glossary, prompts.chat source, 12 original examples (electronics + marketing)
.venv/bin/python manage.py runserver          # web
.venv/bin/python manage.py procrastinate worker --queues interactive,backfill --concurrency 4   # worker (second terminal)
```

The database role needs `CREATE EXTENSION pg_trgm` (migration `search.0002`) and, for tests, `CREATEDB`.

## Configure a provider

Nothing AI-related is needed to browse, search, favorite, copy or use the clipboard. For extraction, fusion and translation:

1. Sign in as the administrator → **Manage → AI settings**.
2. Paste the API key in the write-only field (stored with AES-GCM using `PRTHUB_MASTER_KEY`; only `…last4` is ever shown), or set `OPENAI_API_KEY` in the environment.
3. **Test** the key, then **Check provider catalog**. Model routes (extraction / classification / fusion / translation) accept only models the account verifiably offers; `gpt-6-luna` can be selected only after the catalog check shows it available with structured output.
4. Confirm prices (the defaults are placeholders), the monthly budget (default USD 200), guest allowance (default 1 trial per session; 0 disables) and publication policy.

Operators (role *operator*) can run moderation, taxonomy, glossary, sources, translations and jobs but cannot see keys, prices, budgets or usage.

## Operations

```bash
python manage.py check_locales                      # interface catalog coverage per launch locale
python scripts/build_locales.py                     # rebuild .po/.mo after editing scripts/core_strings.tsv
python manage.py makemessages -l en --no-obsolete --no-location -i .venv -i static   # re-extract msgids
# backup / restore (compose)
docker compose exec -T db pg_dump -U prthub -Fc prthub > backups/prthub-$(date +%F).dump
docker compose exec -T db pg_restore -U prthub -d prthub --clean --if-exists < backups/prthub-YYYY-MM-DD.dump
```

## Tests

```bash
.venv/bin/playwright install chromium     # once, for the browser tests
.venv/bin/python -m pytest tests          # 81 tests; uses prthub.settings.test (explicit AI test double)
```

`prthub/settings/test.py` is the only place the AI test double is enabled; production settings cannot import it.

See [docs/HANDOVER.md](docs/HANDOVER.md) for the requirement-by-requirement acceptance status and known gaps.
