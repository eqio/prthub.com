"""Authorized source connectors + import job."""
import re
from dataclasses import dataclass, field
from urllib.parse import quote, urlparse

from django.db import transaction
from django.utils import timezone

from apps.core.audit import audit
from apps.core.utils import sha256
from apps.jobs.runner import Fail, Retry, finish_ok

from .models import ImportRequest, Item, SourceConfig, SourceRecord, SourceRevision
from .netfetch import FetchError, fetch_json

PROMPTS_CHAT_ID = re.compile(r"/prompts/(c[a-z0-9]{15,40})(?:_[\w\-]*)?/?$")


@dataclass
class Fetched:
    external_id: str
    title: str
    body: str
    summary: str
    author: str
    author_url: str
    canonical_url: str
    license: str
    redistribution: str
    attribution: str
    tags: list = field(default_factory=list)
    metadata: dict = field(default_factory=dict)


def config_for(platform):
    return SourceConfig.objects.filter(platform=platform, enabled=True).first()


def match_url(url):
    """Return (platform, external_id) for a supported source URL, else (None, None)."""
    u = urlparse(url)
    host = (u.hostname or "").lower()
    for cfg in SourceConfig.objects.filter(enabled=True, connector="prompts_chat"):
        if host in [h.lower() for h in cfg.allowed_hosts]:
            m = PROMPTS_CHAT_ID.search(u.path)
            if m:
                return cfg.platform, m.group(1)
    return None, None


class PromptsChatConnector:
    """Official prompts.chat REST API: GET /api/prompts?q= (search) and GET /api/prompts/{id} (item).

    Contract and licence verified 2026-12-09: items expose id, title, description, content,
    author{name, username}, tags[]; prompt content is dedicated to the public domain (CC0 1.0).
    """

    def __init__(self, cfg):
        self.cfg = cfg
        self.base = (cfg.api_base or "https://prompts.chat").rstrip("/")

    def search(self, q, per_page=10):
        data = fetch_json(f"{self.base}/api/prompts?q={quote(q)}&perPage={per_page}", self.cfg.allowed_hosts,
                          self.cfg.rate_per_minute)
        return [{"id": p["id"], "title": p.get("title", ""), "author": (p.get("author") or {}).get("name", ""),
                 "description": (p.get("description") or "")[:200]} for p in data.get("prompts", [])]

    def fetch(self, external_id):
        if not re.fullmatch(r"c[a-z0-9]{15,40}", external_id):
            raise FetchError("Invalid prompts.chat item id.")
        p = fetch_json(f"{self.base}/api/prompts/{external_id}", self.cfg.allowed_hosts, self.cfg.rate_per_minute)
        if p.get("id") != external_id or not p.get("content"):
            raise FetchError("Unexpected response from prompts.chat.")
        author = p.get("author") or {}
        name = author.get("name") or author.get("username") or "unknown"
        canonical = f"{self.base}/prompts/{external_id}" + (f"_{p['slug']}" if p.get("slug") else "")
        lic = self.cfg.default_license or "cc0-1.0"
        return Fetched(
            external_id=external_id, title=p.get("title") or "Untitled", body=p["content"],
            summary=(p.get("description") or "")[:600], author=name,
            author_url=f"{self.base}/@{author['username']}" if author.get("username") else "",
            canonical_url=canonical, license=lic, redistribution=self.cfg.default_redistribution or "allowed",
            attribution=f"“{p.get('title')}” by {name} via prompts.chat ({canonical}) — {lic.upper()}",
            tags=[t["tag"]["name"] for t in p.get("tags", []) if t.get("tag")],
            metadata={"updatedAt": p.get("updatedAt"), "type": p.get("type")})


CONNECTORS = {"prompts_chat": PromptsChatConnector}


def connector_for(platform):
    cfg = config_for(platform)
    if cfg is None or cfg.connector not in CONNECTORS:
        return None
    return CONNECTORS[cfg.connector](cfg)


def run_job(job):
    req = ImportRequest.objects.filter(job=job).select_related("owner").first()
    if req is None:
        raise Fail("import request missing")
    if req.state in (ImportRequest.DONE, ImportRequest.DUPLICATE):
        finish_ok(job, {"state": req.state})
        return
    ImportRequest.objects.filter(pk=req.pk).update(state=ImportRequest.FETCHING)
    conn = connector_for(req.platform)
    if conn is None:
        raise Fail("This source is not supported by a connector. Use manual paste.")
    try:
        fetched = conn.fetch(req.external_id)
    except FetchError as e:
        msg = str(e)
        if "rate limit" in msg or "timed out" in msg.lower():
            raise Retry(msg, delay=60)
        raise Fail(msg)
    except Exception as e:  # network errors are transient
        raise Retry(f"{type(e).__name__}")
    outcome = store_fetched(req, fetched, acquisition="connector")
    finish_ok(job, outcome)


@transaction.atomic
def store_fetched(req, f, acquisition):
    from .services import create_item, new_revision

    owner = req.owner
    body_hash = sha256(f.body)
    src, created = SourceRecord.objects.select_for_update().get_or_create(
        owner=owner, platform=req.platform, external_id=f.external_id,
        defaults=dict(canonical_url=f.canonical_url, author=f.author, author_url=f.author_url,
                      acquisition=acquisition, license=f.license, attribution=f.attribution,
                      redistribution=f.redistribution))
    existing = SourceRevision.objects.filter(source=src, content_hash=body_hash).select_related("revision").first()
    if existing is not None:
        # same source id + same content: return the existing revision, reuse its completed work
        req.state, req.item_id, req.revision_id = ImportRequest.DUPLICATE, existing.revision.item_id, existing.revision_id
        req.finished_at = timezone.now()
        req.save()
        audit(owner, "import.duplicate", existing.revision.item, platform=req.platform, external_id=f.external_id)
        return {"state": "duplicate", "item": existing.revision.item_id, "revision": existing.revision_id}
    item = Item.objects.filter(source=src, owner=owner).first()
    if item is None:
        item = create_item(owner, Item.PROMPT, f.title, f.body, summary=f.summary, origin="import",
                           license=f.license, redistribution=f.redistribution, attribution=f.attribution, source=src)
        rev = item.current_revision
    else:
        rev = new_revision(item, owner, title=f.title, body=f.body, summary=f.summary, origin="import")
    SourceRevision.objects.create(source=src, content_hash=body_hash, revision=rev, metadata=f.metadata)
    req.state, req.item, req.revision, req.finished_at = ImportRequest.DONE, item, rev, timezone.now()
    req.save()
    audit(owner, "import.done", item, platform=req.platform, external_id=f.external_id, revision=rev.pk)
    return {"state": "done", "item": item.pk, "revision": rev.pk}
