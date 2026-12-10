---
name: prthub-deploy
description: Deploy the pushed PRTHub branch to the production server (www.prthub.com). Use ONLY when the user explicitly asks to deploy or release.
---

# Production deploy (explicit authorization required)

Layout on the server: code `/srv/prthub/app` (owner `prthub`), venv `/srv/prthub/venv`, env `/etc/prthub/prthub.env`
(root:prthub 640, holds secrets — never print or commit it), services `prthub-web` (gunicorn 127.0.0.1:8001) and
`prthub-worker` (Procrastinate), nginx vhost `/etc/nginx/sites-enabled/prthub`, cert `www.prthub.com` (certbot, webroot,
renewed by `certbot.timer` + deploy hook). Database: docker container `prthub-db-1` on 127.0.0.1:5433.

```bash
cd /home/ubuntu/prthub.com && git push origin feat/prthub-initial          # tests green first
sudo git -c safe.directory='*' -C /srv/prthub/app pull -q origin feat/prthub-initial
sudo chown -R prthub:prthub /srv/prthub/app
sudo -u prthub bash -c 'cd /srv/prthub/app && set -a && . /etc/prthub/prthub.env && set +a && \
  /srv/prthub/venv/bin/python manage.py collectstatic --noinput -v0 && /srv/prthub/venv/bin/python manage.py migrate --noinput'
sudo systemctl restart prthub-web prthub-worker
```
(The `prthub` user cannot read `/home/ubuntu`, so pull as root and re-chown. New dependencies: run pip from `/srv/prthub/venv`.)

Verify: `systemctl is-active prthub-web prthub-worker`; `curl -s -o /dev/null -w '%{http_code}' https://www.prthub.com/en/` is 200;
check a changed page's markup. Report what was actually observed. Roll back with `git reset --hard <prev>` in
`/srv/prthub/app` then restart (migrations are not auto-reverted).

## Web app (Next.js)
Live since 2026-12-10 (`prthub-next`, include `/etc/nginx/snippets/prthub-next.conf`). On every deploy that touches
`web/`, rebuild it as `prthub` (below) and `sudo systemctl restart prthub-next`. Server-side API calls send
`X-Forwarded-Host` (Node fetch cannot set Host); Django's `location /` must overwrite that header. Templates: `deploy/prthub-next.service` (Next on 127.0.0.1:3100) and `deploy/nginx-prthub-next.conf`
(include inside the 443 server block before `location /`; only rebuilt routes go to Next, removing the include rolls back).
Build on the server as `prthub` after the pull: `cd /srv/prthub/app/web && npm ci && npm run build && npm run audit:assets`
(prod build uses the default `API_ORIGIN=http://127.0.0.1:8001`), then `pip install -r requirements.txt` for django-ninja,
`sudo systemctl restart prthub-web prthub-next`, `sudo nginx -t && sudo systemctl reload nginx`.
Verify `/en/`, `/ar/`, `/en/search?q=rs-485`, a `/en/p/<id>/` page `/en/composer/`, `/en/favorites/` and `/en/clipboard/` over HTTPS
(after nginx reload: the include must be reinstalled from `deploy/nginx-prthub-next.conf` when its routes change).

