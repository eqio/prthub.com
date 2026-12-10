"""Composer: ordered fragments pinned to revisions, own text, variables, fusion requests."""
import difflib
import uuid

from django.contrib.auth.signals import user_logged_in
from django.db import transaction
from django.db.models import Max, Sum
from django.dispatch import receiver
from django.http import Http404
from django.utils import timezone, translation

from apps.ai.providers import provider_available
from apps.ai.routes import get_route
from apps.ai.validation import LOCK_TOKEN, detect_conflicts, protected_literals, validate_draft
from apps.core.audit import audit
from apps.core.models import SiteSettings
from apps.core.utils import fingerprint
from apps.jobs.dispatch import enqueue
from apps.jobs.models import JobRecord
from apps.library.models import Item, Revision, RevisionDependency
from apps.library.services import can_view, create_item, display_revision, new_revision
from prthub import launch

from .models import ComposerDraft, ComposerPart, FusionRun

SESSION_KEY = "composer_draft_id"


class FusionRefused(Exception):
    pass


# --- draft lifecycle ---------------------------------------------------------------

def get_draft(request, create=False):
    did = request.session.get(SESSION_KEY)
    draft = None
    if did:
        draft = ComposerDraft.objects.filter(pk=did).first()
        if draft is not None:
            if request.user.is_authenticated:
                if draft.owner_id not in (None, request.user.pk):
                    draft = None
                elif draft.owner_id is None:
                    draft.owner = request.user  # adopt guest selection after sign-in
                    draft.save(update_fields=["owner"])
            elif draft.owner_id is not None:
                draft = None
    if draft is None and create:
        if not request.session.session_key:
            request.session.save()
        draft = ComposerDraft.objects.create(owner=request.user if request.user.is_authenticated else None,
                                             session_key=request.session.session_key or "")
        request.session[SESSION_KEY] = draft.pk
    return draft


@receiver(user_logged_in)
def _adopt_guest_draft(sender, request, user, **kwargs):
    did = request.session.get(SESSION_KEY) if request is not None else None
    if did:
        ComposerDraft.objects.filter(pk=did, owner__isnull=True).update(owner=user)


def open_composition(request, item):
    """Edit a saved composition: load (or reuse) its draft and select it."""
    draft = ComposerDraft.objects.filter(item=item).first()
    if draft is None:
        rev = item.current_revision
        draft = ComposerDraft.objects.create(owner=item.owner, item=item, title=rev.title,
                                             goal=rev.meta.get("goal", ""), variables=rev.variables,
                                             fused_text=rev.body if rev.origin == "fusion" else "")
        for p in rev.meta.get("parts", []):
            ComposerPart.objects.create(draft=draft, position=p["position"], kind=p["kind"],
                                        revision_id=p.get("revision"), text=p.get("text", ""),
                                        keep_verbatim=p.get("keep_verbatim", False))
    request.session[SESSION_KEY] = draft.pk
    return draft


def _next_pos(draft):
    return (draft.parts.aggregate(m=Max("position"))["m"] or 0) + 1


def add_item(draft, user, item, lang=""):
    """Adds the revision the visitor sees, in the content language they saw it in (`lang`), so the composer, copy,
    fusion and save use that text. An unknown or not-ready language keeps the original."""
    if not can_view(user, item):
        raise Http404
    rev = display_revision(user, item)
    if rev is None:
        raise Http404
    return ComposerPart.objects.create(draft=draft, position=_next_pos(draft), kind=ComposerPart.FRAGMENT,
                                       revision=rev, lang=_ready_lang(rev, lang))


def _ready_lang(rev, lang):
    from apps.library.services import rendition
    if not lang or lang == rev.language:
        return rev.language
    return lang if not rendition(rev, lang)["fallback"] else rev.language


def add_text(draft, text):
    return ComposerPart.objects.create(draft=draft, position=_next_pos(draft), kind=ComposerPart.TEXT, text=text)


def move(draft, part_id, direction):
    parts = list(draft.parts.order_by("position", "id"))
    idx = next((i for i, p in enumerate(parts) if p.pk == part_id), None)
    if idx is None:
        raise Http404
    j = idx - 1 if direction == "up" else idx + 1
    if 0 <= j < len(parts):
        parts[idx], parts[j] = parts[j], parts[idx]
    for i, p in enumerate(parts, start=1):
        if p.position != i:
            ComposerPart.objects.filter(pk=p.pk).update(position=i)


def reorder(draft, ordered_ids):
    ids = [int(x) for x in ordered_ids]
    own = set(draft.parts.values_list("pk", flat=True))
    if set(ids) != own:
        raise Http404
    for i, pk in enumerate(ids, start=1):
        ComposerPart.objects.filter(pk=pk).update(position=i)


def part_rendition(part, revision=None):
    """Title/body/lang of a fragment part in the language it was added in (cached on the instance)."""
    rev = revision or part.revision
    cache = part.__dict__.setdefault("_rend", {})
    if rev.pk not in cache:
        from apps.library.services import rendition
        r = rendition(rev, part.lang) if part.lang and part.lang != rev.language else None
        if r is None or r["fallback"]:
            r = {"lang": rev.language, "title": rev.title, "body": rev.body}
        cache[rev.pk] = r
    return cache[rev.pk]


def part_text(part):
    return part_rendition(part)["body"] if part.kind == ComposerPart.FRAGMENT else part.text


def part_title(part):
    return part_rendition(part)["title"] if part.kind == ComposerPart.FRAGMENT else ""


def part_label(part, index):
    if part.kind == ComposerPart.FRAGMENT:
        return f"#{index} {part_title(part)}"
    return f"#{index} (own text)"


def parts_of(draft):
    return list(draft.parts.select_related("revision__item__owner").order_by("position", "id"))


def assemble(draft):
    """The ordered original: always available, never needs a model."""
    chunks = []
    if draft.goal.strip():
        chunks.append(draft.goal.strip())
    chunks += [part_text(p).strip("\n") for p in parts_of(draft)]
    return "\n\n".join(c for c in chunks if c)


def conflicts_for(draft):
    parts = parts_of(draft)
    return detect_conflicts([(f"p{p.pk}", part_label(p, i), part_text(p)) for i, p in enumerate(parts, 1)])


def upgrades_for(draft, user):
    """Parts whose source has a newer revision visible to this user."""
    out = []
    for p in parts_of(draft):
        if p.kind != ComposerPart.FRAGMENT:
            continue
        latest = display_revision(user, p.revision.item)
        if latest is not None and latest.pk != p.revision_id and latest.number > p.revision.number:
            diff = "\n".join(difflib.unified_diff(part_text(p).splitlines(),
                                                  part_rendition(p, latest)["body"].splitlines(),
                                                  f"r{p.revision.number}", f"r{latest.number}", lineterm=""))
            out.append({"part": p, "latest": latest, "diff": diff})
    return out


def upgrade_part(draft, user, part_id):
    p = draft.parts.filter(pk=part_id, kind=ComposerPart.FRAGMENT).first()
    if p is None:
        raise Http404
    latest = display_revision(user, p.revision.item)
    if latest is None:
        raise Http404
    old = p.revision_id
    p.revision = latest
    p.save(update_fields=["revision"])
    audit(user, "composer.upgrade_part", draft, part=p.pk, from_revision=old, to_revision=latest.pk)
    return p


# --- fusion ------------------------------------------------------------------------------

def output_languages(ui_locale):
    """Generated prompts always include English; a non-English interface also gets its own language, first."""
    loc = ui_locale if ui_locale in launch.LOCALE_CODES else "en"
    return ["en"] if loc == "en" else [loc, "en"]


def _guest_allowed(request):
    s = SiteSettings.get()
    from apps.ai.models import GuestUsage
    key = request.session.session_key or ""
    used_session = GuestUsage.objects.filter(session_key=key).aggregate(n=Sum("count"))["n"] or 0
    if s.guest_fusion_allowance == 0 or used_session >= s.guest_fusion_allowance:
        return False, "guest_allowance"
    today = timezone.now().date()
    if (GuestUsage.objects.filter(day=today).aggregate(n=Sum("count"))["n"] or 0) >= s.guest_daily_quota:
        return False, "guest_daily_quota"
    from django.core.cache import cache
    key = f"guest-fuse-ip:{request.META.get('REMOTE_ADDR')}"
    if (cache.get(key) or 0) >= s.guest_rate_per_ip_hour:
        return False, "guest_rate"
    try:
        cache.incr(key)
    except ValueError:
        cache.set(key, 1, 3600)
    return True, ""


def _user_allowed(user):
    s = SiteSettings.get()
    limit = user.daily_ai_jobs if user.daily_ai_jobs is not None else s.user_daily_ai_jobs
    since = timezone.now() - timezone.timedelta(days=1)
    n = JobRecord.objects.filter(owner=user, kind__in=["fuse", "extract"], created_at__gte=since).count()
    return n < limit


def build_fusion_payload(draft, decisions):
    parts = parts_of(draft)
    fragments, locks, literals, authored, ordered = [], [], [], [], []
    for i, p in enumerate(parts, 1):
        text = part_text(p)
        literals += protected_literals(text, extra=(p.revision.protected_terms if p.revision_id else []))
        if p.keep_verbatim:
            token = LOCK_TOKEN.format(n=len(locks))
            locks.append(text)
            text = token
        fid = f"p{p.pk}"
        fragments.append({"id": fid, "label": part_label(p, i), "text": text})
        authored.append({"id": fid, "kind": p.kind, "revision": p.revision_id, "lang": p.lang,
                         "text": p.text if p.kind == ComposerPart.TEXT else ""})
        if p.revision_id:
            ordered.append(p.revision_id)
    literals += protected_literals(draft.goal)
    seen = []
    for lit in literals:
        if lit not in seen:
            seen.append(lit)
    decision_list = []
    for cid, choice in sorted(decisions.items()):
        c = next((x for x in conflicts_for(draft) if x["id"] == cid), None)
        if c and choice in ("a", "b"):
            keep, drop = (c["a"], c["b"]) if choice == "a" else (c["b"], c["a"])
            decision_list.append({"conflict": cid, "keep": keep["part"], "drop": drop["part"],
                                  "rule_kept": keep.get("text", ""), "rule_dropped": drop.get("text", "")})
    return fragments, locks, seen, authored, ordered, decision_list


@transaction.atomic
def request_fusion(request, draft, decisions=None, regenerate=False):
    user = request.user if request.user.is_authenticated else None
    decisions = {**(draft.fusion_run.conflict_choices if draft.fusion_run else {}), **(decisions or {})}
    if not draft.parts.exists():
        raise FusionRefused("empty")
    if not provider_available():
        raise FusionRefused("unavailable")
    route = get_route("fusion")
    fragments, locks, literals, authored, ordered, decision_list = build_fusion_payload(draft, decisions)
    unresolved = [c for c in conflicts_for(draft) if c["id"] not in decisions]
    languages = output_languages(translation.get_language())
    fp = fingerprint("fuse", ordered, authored, draft.goal, locks, sorted(decisions.items()), route.model,
                     launch.FUSION_RULES_VERSION, languages)
    if unresolved:
        run = FusionRun.objects.create(
            draft=draft, owner=user, guest_key="" if user else request.session.session_key or "",
            fingerprint=fp, request_identity=uuid.uuid4().hex, ordered_revision_ids=ordered,
            authored_text=authored, goal=draft.goal, locked_clauses=locks, conflict_choices=decisions,
            conflicts=unresolved, model=route.model, state=FusionRun.NEEDS_CHOICE, validation={"literals": literals},
            languages=languages)
        draft.fusion_run = run
        draft.save(update_fields=["fusion_run"])
        return run, False
    identity = uuid.uuid4().hex if regenerate else fp
    if not regenerate:
        reuse = FusionRun.objects.filter(request_identity=identity).first()
        if reuse is not None and reuse.state not in (FusionRun.FAILED, FusionRun.CANCELLED):
            draft.fusion_run = reuse
            draft.save(update_fields=["fusion_run"])
            return reuse, False  # accidental repeat: same request, no new charge
        if reuse is not None:
            identity = uuid.uuid4().hex
    if user is None:
        ok, reason = _guest_allowed(request)
        if not ok:
            raise FusionRefused(reason)
    elif not _user_allowed(user):
        raise FusionRefused("user_quota")
    run = FusionRun.objects.create(
        draft=draft, owner=user, guest_key="" if user else request.session.session_key or "", fingerprint=fp,
        request_identity=identity, ordered_revision_ids=ordered, authored_text=authored, goal=draft.goal,
        locked_clauses=locks, conflict_choices=decisions, model=route.model, validation={"literals": literals},
        languages=languages)
    job, _ = enqueue("fuse", fingerprint("fuse-job", identity), owner=user,
                     guest_key=run.guest_key, rules_version=launch.FUSION_RULES_VERSION,
                     payload={"goal": draft.goal, "fragments": fragments, "decisions": decision_list,
                              "run": run.pk, "languages": languages}, request_identity=identity)
    run.job = job
    run.save(update_fields=["job"])
    draft.fusion_run = run
    draft.save(update_fields=["fusion_run"])
    if user is None:
        from apps.ai.models import GuestUsage
        gu, _ = GuestUsage.objects.get_or_create(session_key=request.session.session_key or "",
                                                 day=timezone.now().date(),
                                                 defaults={"ip": request.META.get("REMOTE_ADDR")})
        GuestUsage.objects.filter(pk=gu.pk).update(count=gu.count + 1)
    audit(user, "composer.fuse", draft, request=request, run=run.pk, regenerate=regenerate,
          decisions=decisions)
    return run, True


def accept_text(draft, text):
    """Author edits/accepts the fused draft; re-validate before it can be saved."""
    run = draft.fusion_run
    literals = run.validation.get("literals", []) if run else []
    locks = run.locked_clauses if run else []
    checked, report = validate_draft(text, literals, locks)
    draft.fused_text = checked
    draft.save(update_fields=["fused_text"])
    return report


def fused_ok(draft):
    """Is the fused text that would be saved free of validation flags? The unedited run result keeps the run's own
    report (which also checks the English version); accepted edits are re-checked for protected text and locks."""
    run = draft.fusion_run
    if run is None or run.state != FusionRun.READY:
        return False
    if not draft.fused_text or draft.fused_text == run.result_text:
        return bool(run.validation.get("ok", False))
    _, report = validate_draft(draft.fused_text, run.validation.get("literals", []), run.locked_clauses)
    return bool(report["ok"])


@transaction.atomic
def save_composition(draft, user, use_fused, title):
    parts = parts_of(draft)
    body = draft.fused_text if use_fused and draft.fused_text else assemble(draft)
    origin = "fusion" if use_fused and draft.fused_text else "assembly"
    run = draft.fusion_run
    meta = {"goal": draft.goal,
            "parts": [{"position": i, "kind": p.kind, "revision": p.revision_id,
                       "text": p.text if p.kind == ComposerPart.TEXT else "", "keep_verbatim": p.keep_verbatim}
                      for i, p in enumerate(parts, 1)],
            "fusion_run": run.pk if (run and origin == "fusion") else None,
            "conflict_choices": run.conflict_choices if (run and origin == "fusion") else {},
            "validation": (run.validation if (run and origin == "fusion") else {})}
    locked = [part_text(p) for p in parts if p.keep_verbatim]
    title = (title or draft.title or "Untitled composition").strip()
    if draft.item_id:
        item = Item.objects.get(pk=draft.item_id)
        rev = new_revision(item, user, title=title, body=body, origin=origin, variables=draft.variables,
                           locked_passages=locked, meta=meta, run_ai=False)
    else:
        item = create_item(user, Item.COMPOSITION, title, body, origin=origin, variables=draft.variables,
                           locked_passages=locked, meta=meta, run_ai=False)
        draft.item = item
        rev = item.current_revision
    draft.title = title
    draft.save(update_fields=["item", "title"])
    if not rev.dependencies.exists():
        for i, p in enumerate([p for p in parts if p.revision_id], 1):
            RevisionDependency.objects.create(revision=rev, depends_on_id=p.revision_id, position=i)
    audit(user, "composer.save", item, revision=rev.pk, origin=origin)
    return item


def revision_or_404(pk):
    r = Revision.objects.filter(pk=pk).first()
    if r is None:
        raise Http404
    return r


# --- several fusers per user: list, create, switch, favorite, share ---------------------------------

def list_drafts(user):
    """The signed-in user's fusers: favorites first, then most recently updated."""
    from django.db.models import Count
    return (ComposerDraft.objects.filter(owner=user).annotate(n_parts=Count("parts"))
            .order_by("-favorite", "-updated_at"))


def new_draft(request):
    if not request.session.session_key:
        request.session.save()
    draft = ComposerDraft.objects.create(owner=request.user if request.user.is_authenticated else None,
                                         session_key=request.session.session_key or "")
    request.session[SESSION_KEY] = draft.pk
    return draft


def own_draft_or_404(request, draft_id):
    if not request.user.is_authenticated:
        raise Http404
    draft = ComposerDraft.objects.filter(pk=draft_id, owner=request.user).first()
    if draft is None:
        raise Http404
    return draft


def share_blockers(draft):
    """Fragments that are not public — a shared link must never expose private text."""
    bad = []
    for p in draft.parts.filter(kind=ComposerPart.FRAGMENT).select_related("revision__item"):
        it = p.revision.item
        if not (Item.objects.public().filter(pk=it.pk).exists()):
            bad.append(p)
    return bad


def set_shared(draft, on):
    import secrets
    if not on:
        draft.share_token = ""
    else:
        if share_blockers(draft):
            raise FusionRefused("not_public")
        draft.share_token = draft.share_token or secrets.token_urlsafe(18)
    draft.save(update_fields=["share_token"])
    return draft


def clone_shared(request, token):
    src = ComposerDraft.objects.filter(share_token=token).exclude(share_token="").first()
    if src is None:
        raise Http404
    with transaction.atomic():
        draft = new_draft(request)
        draft.title = src.title
        draft.goal = src.goal
        draft.variables = src.variables
        draft.save()
        for p in src.parts.all():
            if p.kind == ComposerPart.FRAGMENT and not Item.objects.public().filter(pk=p.revision.item_id).exists():
                continue
            ComposerPart.objects.create(draft=draft, position=p.position, kind=p.kind, revision=p.revision,
                                        text=p.text, keep_verbatim=p.keep_verbatim)
    return draft


def quick_find(user, q, locale, limit=8):
    """Terms/fragments/prompts (public + the user's own) and clipboard entries matching `q`, no model calls."""
    from apps.library.services import ready_item_ids, rendition
    from apps.search.query import search, search_clipboard
    q = (q or "").strip()[:120]
    if not q:
        return [], []
    hits = list(search(user, q, scope="public", locale=locale)[0])
    if user.is_authenticated:
        seen = {h.item_id for h in hits}
        hits += [h for h in search(user, q, scope="private", locale=locale)[0] if h.item_id not in seen]
    ids = [h.item_id for h in hits]
    own = set(Item.objects.filter(pk__in=ids, owner=user).values_list("pk", flat=True)) if user.is_authenticated else set()
    ok = ready_item_ids([i for i in ids if i not in own], locale) | own
    items = {i.pk: i for i in Item.objects.filter(pk__in=[i for i in ids if i in ok])
             .select_related("current_revision", "published_revision")}
    out = []
    for h in hits:
        it = items.get(h.item_id)
        if it is None:
            continue
        rev = display_revision(user, it)
        if rev is None:
            continue
        r = rendition(rev, locale)
        out.append({"item": it, "title": r["title"], "body": r["body"], "kind": it.kind})
        if len(out) >= limit:
            break
    clips = search_clipboard(user, q)[:limit] if user.is_authenticated else []
    return out, clips
