"""PRTHub JSON API v1 for the web app (and later the browser extension).

Every read goes through the same access gates and services as the server-rendered site:
`Item.objects.public()`, `can_view`, `display_revision`, `rendition`, `in_locale_q`.  Search makes no model calls.
Session auth with CSRF for writes; anonymous reads are cacheable only for public data."""
from typing import Optional

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.core.paginator import Paginator
from django.http import Http404
from django.middleware.csrf import get_token
from django.utils import translation
from django.views.decorators.csrf import csrf_exempt, csrf_protect, ensure_csrf_cookie
from ninja import NinjaAPI, Router, Schema
from ninja.decorators import decorate_view
from ninja.errors import HttpError
from ninja.security import django_auth

from apps.clipboard.models import ClipEntry
from apps.core.i18n import CONTENT_LANGS, lang_name
from apps.favorites import services as fav_services
from apps.favorites.models import Favorite
from apps.library import services as lib
from apps.library.models import Item, ItemCategory, ItemTag
from apps.library.views import _popular_tags, decorate
from apps.search.query import search, search_clipboard, suggest
from apps.taxonomy.services import category_tree, names_map
from prthub import launch

api = NinjaAPI(title="PRTHub API", version="1.0", urls_namespace="api-v1", docs_url="/docs")
PAGE_SIZE = 20


def _loc(locale: Optional[str]) -> str:
    return locale if locale in CONTENT_LANGS else launch.DEFAULT_LOCALE


def query_class(q):
    from apps.analytics.schema import query_class as qc
    return qc(q)


def track_server(name, request, **kw):
    from apps.analytics.services import server_event
    server_event(name, request, **kw)


# ---------- schemas ----------
class UserOut(Schema):
    id: int
    username: str
    role: str


class MetaOut(Schema):
    user: Optional[UserOut]
    csrf_token: str
    locales: list[dict]
    default_locale: str


class TagOut(Schema):
    id: str
    name: str


class CardOut(Schema):
    id: str
    kind: str
    title: str
    summary: str
    snippet: str
    body: str
    lang: str
    lang_name: str
    fallback: bool
    category: Optional[TagOut]
    tags: list[TagOut]
    favorite_count: int
    is_favorite: bool
    is_owner: bool
    state: str


class FilterLabel(Schema):
    id: str
    name: str


class FiltersOut(Schema):
    category: Optional[FilterLabel] = None
    tags: list[FilterLabel] = []


class PageOut(Schema):
    results: list[CardOut]
    count: int
    page: int
    pages: int
    elapsed_ms: Optional[float] = None
    filters: FiltersOut = FiltersOut()
    all_langs: bool = False
    query_class: str = "none"  # identifier | alias | text | none — for search analytics (the text is never logged)


class CategoryNode(Schema):
    id: str
    name: str
    count: int = 0  # public items readable in the requested language, this category and below
    children: list["CategoryNode"] = []


class VariableOut(Schema):
    name: str
    description: str = ""
    default: str = ""


class DetailOut(CardOut):
    revision: int
    variables: list[dict]
    languages: list[dict]
    license: str
    attribution: str
    author: str
    source: Optional[dict]
    categories: list[TagOut]
    needs_review: bool = False
    requested_locale: Optional[str] = None


class Credentials(Schema):
    username: str
    password: str


class ClipIn(Schema):
    title: str = ""
    body: str
    tags: list[str] = []


class ClipOut(Schema):
    id: int
    title: str
    body: str
    tags: list[str]
    pinned: bool
    updated_at: str = ""
    converted_item_id: Optional[str] = None


def _card(it) -> dict:
    r = it.r or {}
    body = r.get("body", "")
    return {
        "id": it.pk, "kind": it.kind, "title": r.get("title", ""), "summary": r.get("summary", ""),
        "snippet": (r.get("summary") or body)[:240], "body": body, "lang": r.get("lang", ""),
        "lang_name": r.get("lang_name", ""), "fallback": bool(r.get("fallback")),
        "category": {"id": it.primary_category_id, "name": it.category_name} if it.primary_category_id else None,
        "tags": [{"id": t, "name": n} for t, n in it.tag_list], "favorite_count": it.favorite_count,
        "is_favorite": it.is_favorite, "is_owner": it.is_owner, "state": it.state,
    }


# ---------- meta & auth ----------
@api.get("/meta", response=MetaOut)
@decorate_view(ensure_csrf_cookie)
def meta(request):
    u = request.user
    return {"user": {"id": u.pk, "username": u.username, "role": u.role} if u.is_authenticated else None,
            "csrf_token": get_token(request), "default_locale": launch.DEFAULT_LOCALE,
            "locales": [{"code": c, "name": launch.LOCALE_NAMES[c], "tag": launch.LOCALE_TAGS[c],
                         "rtl": c in launch.RTL_LOCALES} for c in launch.LOCALE_CODES]}


@api.post("/auth/login", response=UserOut)
@decorate_view(csrf_protect)
def do_login(request, creds: Credentials):
    user = authenticate(request, username=creds.username, password=creds.password)
    if user is None or not user.is_active:
        raise HttpError(400, "invalid_credentials")
    login(request, user)
    return {"id": user.pk, "username": user.username, "role": user.role}


@api.post("/auth/logout", auth=django_auth)
def do_logout(request):
    logout(request)
    return {"ok": True}


# ---------- taxonomy ----------
def _node(c, counts) -> dict:
    return {"id": c.pk, "name": c.display, "count": counts.get(c.pk, 0), "children": [_node(k, counts) for k in c.kids]}


def _category_counts(loc, by_id) -> dict:
    """Distinct public items readable in `loc`, per category including its descendants."""
    items = Item.objects.public().filter(lib.in_locale_q(loc)).values("pk")
    direct = {}
    for item_id, cat_id in ItemCategory.objects.filter(item_id__in=items).values_list("item_id", "category_id"):
        direct.setdefault(cat_id, set()).add(item_id)
    seen = {}
    for cat_id, ids in direct.items():
        c = by_id.get(cat_id)
        for anc in (c.path.strip("/").split("/") if c else []):
            seen.setdefault(anc, set()).update(ids)
    return {k: len(v) for k, v in seen.items()}


@api.get("/categories", response=list[CategoryNode])
def categories(request, locale: str = "en"):
    loc = _loc(locale)
    roots, by_id = category_tree(loc)
    counts = _category_counts(loc, by_id)
    return [_node(c, counts) for c in roots]


@api.get("/tags/popular", response=list[dict])
def popular_tags(request, locale: str = "en"):
    from django.utils import translation
    with translation.override(_loc(locale)):
        return [{"id": t, "name": n, "count": c} for t, n, c in _popular_tags()]


# ---------- items ----------
@api.get("/items", response=PageOut)
def items(request, locale: str = "en", q: str = "", category: str = "", tag: str = "", kind: str = "",
          sort: str = "", page: int = 1, langs: str = ""):
    """Browse or search public items. Listings are in one language (`locale`); `langs=all` also lists items not yet
    readable in it (cards then show the original). Several tags (comma-separated) must all match."""
    user, loc = request.user, _loc(locale)
    all_langs = langs == "all"
    q = q.strip()[:200]
    elapsed = None
    tags = list(dict.fromkeys(t for t in tag.split(",") if t))[:5]
    if q:
        hits, elapsed = search(user, q, scope="public", category_id=category or None, tag_ids=tags, locale=loc)
        ok = {h.item_id for h in hits} if all_langs else lib.ready_item_ids({h.item_id for h in hits}, loc)
        ids = [h.item_id for h in hits if h.item_id in ok]
        if kind:
            kinds = dict(Item.objects.filter(pk__in=ids).values_list("pk", "kind"))
            ids = [i for i in ids if kinds.get(i) == kind]
        pager = Paginator(ids, PAGE_SIZE)
        pg = pager.get_page(page)
        objs = {i.pk: i for i in Item.objects.filter(pk__in=list(pg.object_list))
                .select_related("current_revision", "published_revision")}
        rows = [objs[i] for i in pg.object_list if i in objs]
    else:
        qs = Item.objects.public() if all_langs else Item.objects.public().filter(lib.in_locale_q(loc))
        if category:
            from apps.taxonomy.services import resolve_category
            cat = resolve_category(category)
            if cat is None:
                raise Http404
            qs = qs.filter(pk__in=ItemCategory.objects.filter(category_id__in=cat.descendant_ids()).values("item_id"))
        for t in tags:
            qs = qs.filter(pk__in=ItemTag.objects.filter(tag_id=t).values("item_id"))
        if kind in ("prompt", "fragment", "composition"):
            qs = qs.filter(kind=kind)
        order = {"popular": ["-favorite_count", "-published_at"], "title": ["published_revision__title"]}.get(
            sort, ["-published_at", "-created_at"])
        pager = Paginator(qs.select_related("current_revision", "published_revision").order_by(*order, "pk"),
                          PAGE_SIZE)
        pg = pager.get_page(page)
        rows = list(pg.object_list)
    from django.utils import translation
    with translation.override(loc if loc in launch.LOCALE_CODES else launch.DEFAULT_LOCALE):
        cards = [_card(it) for it in decorate(rows, user, loc, q) if it.r]
    return {"results": cards, "count": pager.count, "page": pg.number, "pages": pager.num_pages,
            "elapsed_ms": round(elapsed, 1) if elapsed is not None else None, "all_langs": all_langs,
            "query_class": query_class(q),
            "filters": _filter_labels(loc, category, tags)}


def _filter_labels(loc, category, tags) -> dict:
    """Display names for the active category and tags (so the page can show and remove them)."""
    from apps.taxonomy.models import Tag
    from apps.taxonomy.services import names_map, resolve_category
    cat = resolve_category(category) if category else None
    out = {"category": None, "tags": []}
    if cat is not None:
        out["category"] = {"id": cat.pk, "name": names_map("category", [cat.pk], loc).get(cat.pk, cat.pk)}
    if tags:
        known = set(Tag.objects.filter(pk__in=tags).values_list("pk", flat=True))
        names = names_map("tag", list(known), loc)
        out["tags"] = [{"id": t, "name": names.get(t, t)} for t in tags if t in known]
    return out


@api.get("/items/{item_id}", response=DetailOut)
def item_detail(request, item_id: str, locale: str = "en"):
    user, loc = request.user, _loc(locale)
    item = lib.get_viewable_item(user, item_id)
    rev = lib.display_revision(user, item)
    if rev is None:
        raise Http404
    from django.utils import translation
    with translation.override(loc if loc in launch.LOCALE_CODES else launch.DEFAULT_LOCALE):
        it = decorate([item], user, loc)[0]
        cats = [{"id": c.pk, "name": c.name()} for c in item.categories.all()]
    langs = lib.available_languages(rev)
    src = item.source
    out = _card(it)
    out.update({
        "revision": rev.number, "variables": rev.variables or [], "license": item.get_license_display(),
        "languages": [{"code": c, "name": lang_name(c), "status": s} for c, s in langs.items()],
        "attribution": item.attribution, "author": item.owner.username, "categories": cats,
        "source": {"platform": src.platform, "url": src.canonical_url, "author": src.author} if src else None,
        "needs_review": bool(it.r.get("needs_review")), "requested_locale": it.r.get("requested"),
    })
    return out


@api.get("/suggest", response=list[dict])
def suggestions(request, q: str, locale: str = "en"):
    hits = suggest(request.user, q[:120], scope="public", locale=_loc(locale))
    ok = lib.ready_item_ids({h.item_id for h in hits}, _loc(locale))
    return [{"id": h.item_id, "title": h.title} for h in hits if h.item_id in ok][:8]


@api.post("/items/{item_id}/favorite", auth=django_auth)
def favorite(request, item_id: str):
    item = lib.get_viewable_item(request.user, item_id)
    on = fav_services.toggle(request.user, item)
    track_server("favorite_added" if on else "favorite_removed", request, content=item.pk)
    item.refresh_from_db(fields=["favorite_count"])
    return {"favorite": on, "count": item.favorite_count}


@api.get("/favorites", response=PageOut, auth=django_auth)
def favorites(request, locale: str = "en", page: int = 1):
    loc = _loc(locale)
    qs = (Item.objects.visible_to(request.user)
          .filter(pk__in=Favorite.objects.filter(user=request.user).values("item_id"))
          .select_related("current_revision", "published_revision").order_by("-favorite_count", "pk"))
    pager = Paginator(qs, PAGE_SIZE)
    pg = pager.get_page(page)
    cards = [_card(it) for it in decorate(list(pg.object_list), request.user, loc) if it.r]
    return {"results": cards, "count": pager.count, "page": pg.number, "pages": pager.num_pages}


# ---------- clipboard (private) ----------
def _clip(c) -> dict:
    return {"id": c.pk, "title": c.title, "body": c.body, "tags": c.tags, "pinned": c.pinned,
            "updated_at": c.updated_at.isoformat(), "converted_item_id": c.converted_item_id}


def _clip_tags(tags) -> list[str]:
    return sorted({t.strip()[:40] for t in tags if t.strip()})[:12]


def _own_clip(request, clip_id):
    c = ClipEntry.objects.filter(owner=request.user, pk=clip_id).first()
    if c is None:
        raise Http404
    return c


@api.get("/clipboard", response=list[ClipOut], auth=django_auth)
def clipboard(request, q: str = "", tag: str = ""):
    rows = search_clipboard(request.user, q) if q else list(ClipEntry.objects.filter(owner=request.user))
    if tag:
        rows = [c for c in rows if tag in c.tags]
    return [_clip(c) for c in rows]


@api.post("/clipboard", response=ClipOut, auth=django_auth)
def clipboard_add(request, data: ClipIn):
    body = data.body.replace("\r\n", "\n")  # never strip: whitespace is part of the entry
    if not body.strip():
        raise HttpError(400, "empty")
    c = ClipEntry.objects.create(owner=request.user, title=data.title.strip()[:200], body=body,
                                 tags=_clip_tags(data.tags))
    track_server("clipboard_action", request, action="create")
    return _clip(c)


@api.get("/clipboard/{clip_id}", response=ClipOut, auth=django_auth)
def clipboard_get(request, clip_id: int):
    return _clip(_own_clip(request, clip_id))


@api.put("/clipboard/{clip_id}", response=ClipOut, auth=django_auth)
def clipboard_update(request, clip_id: int, data: ClipIn):
    c = _own_clip(request, clip_id)
    body = data.body.replace("\r\n", "\n")
    if not body.strip():
        raise HttpError(400, "empty")
    c.title, c.body, c.tags = data.title.strip()[:200], body, _clip_tags(data.tags)
    c.save()
    track_server("clipboard_action", request, action="update")
    return _clip(c)


@api.post("/clipboard/{clip_id}/pin", response=ClipOut, auth=django_auth)
def clipboard_pin(request, clip_id: int):
    c = _own_clip(request, clip_id)
    c.pinned = not c.pinned
    c.save(update_fields=["pinned", "updated_at"])
    track_server("clipboard_action", request, action="pin" if c.pinned else "unpin")
    return _clip(c)


@api.post("/clipboard/{clip_id}/convert", auth=django_auth)
def clipboard_convert(request, clip_id: int, locale: str = "en"):
    """A separate private fragment (the usual extraction + translation workflow starts); the entry is unchanged."""
    from django.db import transaction
    from django.urls import reverse
    from apps.core.audit import audit
    c = _own_clip(request, clip_id)
    with transaction.atomic():
        item = lib.create_item(request.user, "fragment", c.title, c.body, origin="clipboard", request=request)
        c.converted_item = item
        c.save(update_fields=["converted_item"])
    audit(request.user, "clipboard.convert", item, request=request, clip=c.pk)
    track_server("clipboard_action", request, action="convert")
    with translation.override(_ui(locale)):
        return {"item_id": item.pk, "edit_url": reverse("editor:edit", args=[item.pk])}


@api.delete("/clipboard/{clip_id}", auth=django_auth)
def clipboard_delete(request, clip_id: int):
    _own_clip(request, clip_id).delete()
    track_server("clipboard_action", request, action="delete")
    return {"ok": True}


# ---------- favorites: folders ----------
class FolderIn(Schema):
    name: str


class MoveFavIn(Schema):
    folder: Optional[int] = None


def _own_folder(request, folder_id):
    from apps.favorites.models import Folder
    f = Folder.objects.filter(owner=request.user, pk=folder_id).first()
    if f is None:
        raise Http404
    return f


@api.get("/favorites/overview", auth=django_auth)
def favorites_overview(request, locale: str = "en", folder: Optional[int] = None):
    """Everything the favorites page shows: folders (with counts), the selected folder's favorites as cards
    (each with its favorite id and folder), and how many favorites are no longer viewable."""
    from django.db.models import Count
    from apps.favorites.models import Folder, FolderMembership
    user, loc = request.user, _loc(locale)
    folders = list(Folder.objects.filter(owner=user).annotate(n=Count("memberships")))
    current = _own_folder(request, folder) if folder else None
    favs = Favorite.objects.filter(user=user).select_related("item")
    total = favs.count()
    if current:
        favs = favs.filter(memberships__folder=current)
    favs = list(favs)
    visible = set(Item.objects.visible_to(user).filter(pk__in=[f.item_id for f in favs]).values_list("pk", flat=True))
    member = dict(FolderMembership.objects.filter(favorite__in=favs).values_list("favorite_id", "folder_id"))
    by_item = {f.item_id: f for f in favs}
    with translation.override(_ui(locale)):
        rows = decorate([f.item for f in favs if f.item_id in visible], user, loc)
        cards = []
        for it in rows:
            if not it.r:
                continue
            fav = by_item[it.pk]
            cards.append({**_card(it), "fav_id": fav.pk, "folder_id": member.get(fav.pk),
                          "author": it.owner.username})
    return {"folders": [{"id": f.pk, "name": f.name, "count": f.n} for f in folders], "total": total,
            "current": {"id": current.pk, "name": current.name} if current else None, "items": cards,
            "unavailable": sum(1 for f in favs if f.item_id not in visible)}


@api.post("/favorites/folders", auth=django_auth)
def favorites_folder_create(request, data: FolderIn):
    from apps.favorites import services as favs
    try:
        f = favs.create_folder(request.user, data.name)
    except ValueError:
        raise HttpError(400, "empty")
    return {"id": f.pk, "name": f.name}


@api.patch("/favorites/folders/{folder_id}", auth=django_auth)
def favorites_folder_rename(request, folder_id: int, data: FolderIn):
    f = _own_folder(request, folder_id)
    name = data.name.strip()[:80]
    if not name:
        raise HttpError(400, "empty")
    f.name = name
    f.save(update_fields=["name"])
    return {"id": f.pk, "name": f.name}


@api.delete("/favorites/folders/{folder_id}", auth=django_auth)
def favorites_folder_delete(request, folder_id: int):
    _own_folder(request, folder_id).delete()  # memberships go; the favorites stay in the default list
    return {"ok": True}


@api.post("/favorites/{fav_id}/move", auth=django_auth)
def favorites_move(request, fav_id: int, data: MoveFavIn):
    fav = Favorite.objects.filter(user=request.user, pk=fav_id).first()
    if fav is None:
        raise Http404
    folder = _own_folder(request, data.folder) if data.folder else None
    fav_services.move_to_folder(request.user, fav, folder)
    return {"ok": True, "folder": folder.pk if folder else None}


# ---------- composer ----------
# The visitor's current fuser lives in the Django session (guests too). Every call returns the whole composer state,
# so the web app never has to merge partial updates. Text of private fragments is only returned to someone who can
# view them (parts are pinned to revisions the visitor could see when adding them).
from django.utils.translation import gettext_noop  # noqa: E402

from apps.composer import services as composer  # noqa: E402
from apps.composer.models import ComposerPart, FusionRun  # noqa: E402

REFUSALS = {
    "empty": gettext_noop("Add at least one fragment first."),
    "unavailable": gettext_noop("AI fusion is unavailable right now. The ordered original below is ready to edit and copy."),
    "guest_allowance": gettext_noop("The guest AI-fusion trial is used up. Sign in to continue; your selection is kept."),
    "guest_daily_quota": gettext_noop("Today's guest AI quota is used up. Sign in to continue; your selection is kept."),
    "guest_rate": gettext_noop("Too many guest requests from this network. Try again later or sign in."),
    "user_quota": gettext_noop("You reached your daily AI limit. The ordered original remains available."),
}


class TextIn(Schema):
    text: str


class PartPatch(Schema):
    text: Optional[str] = None
    keep_verbatim: Optional[bool] = None


class MoveIn(Schema):
    direction: str


class ReorderIn(Schema):
    ids: list[int]


class SettingsIn(Schema):
    title: str = ""
    goal: str = ""
    variables: list[VariableOut] = []


class FuseIn(Schema):
    decisions: dict[str, str] = {}
    regenerate: bool = False


class SaveIn(Schema):
    use: str = "assembly"
    title: str = ""
    confirm_flagged: bool = False


class ShareIn(Schema):
    on: bool


def _ui(locale: Optional[str]) -> str:
    return locale if locale in launch.LOCALE_CODES else launch.DEFAULT_LOCALE


def _run_out(run):
    if run is None:
        return None
    return {"id": run.pk, "state": run.state, "result_text": run.result_text, "error": run.error,
            "validation": run.validation or {}, "conflicts": run.conflicts or [],
            "conflict_choices": run.conflict_choices or {}, "languages": run.languages or []}


def _state(request, loc, notice="", draft=None):
    from django.urls import reverse
    from apps.ai.providers import provider_available
    user = request.user
    draft = draft if draft is not None else composer.get_draft(request)
    out = {"signed_in": user.is_authenticated, "ai_available": provider_available(), "notice": notice,
           "draft": None, "parts": [], "assembled": "", "conflicts": [], "upgrades": [], "run": None, "fusers": []}
    if user.is_authenticated:
        out["fusers"] = [{"id": d.pk, "title": d.title, "favorite": d.favorite, "parts": d.n_parts}
                         for d in composer.list_drafts(user)[:50]]
    if draft is None:
        return out
    parts = composer.parts_of(draft)
    with translation.override(loc):
        share_url = reverse("composer:shared", args=[draft.share_token]) if draft.share_token else ""
    run = draft.fusion_run
    out.update({
        "draft": {"id": draft.pk, "title": draft.title, "goal": draft.goal, "variables": draft.variables or [],
                  "favorite": draft.favorite, "share_url": share_url, "item_id": draft.item_id,
                  "fused_text": draft.fused_text, "fused_ok": composer.fused_ok(draft),
                  "owned": draft.owner_id is not None},
        "parts": [{"id": p.pk, "kind": p.kind, "keep_verbatim": p.keep_verbatim,
                   "text": composer.part_text(p), "title": composer.part_title(p),
                   "lang": composer.part_rendition(p)["lang"] if p.revision_id else "",
                   "item_id": p.revision.item_id if p.revision_id else None,
                   "revision": p.revision.number if p.revision_id else None,
                   "author": p.revision.item.owner.username if p.revision_id else ""} for p in parts],
        "assembled": composer.assemble(draft),
        "conflicts": composer.conflicts_for(draft),
        "upgrades": [{"part": u["part"].pk, "title": u["part"].revision.title, "from": u["part"].revision.number,
                      "to": u["latest"].number, "diff": u["diff"]}
                     for u in (composer.upgrades_for(draft, user) if user.is_authenticated else [])],
        "run": _run_out(run),
    })
    return out


def _draft(request):
    d = composer.get_draft(request)
    if d is None:
        raise Http404
    return d


def _part(draft, part_id):
    p = draft.parts.filter(pk=part_id).first()
    if p is None:
        raise Http404
    return p


@api.get("/composer")
def composer_state(request, locale: str = "en"):
    return _state(request, _ui(locale))


@api.post("/composer/add/{item_id}")
@decorate_view(csrf_protect)
def composer_add(request, item_id: str, locale: str = "en", lang: str = ""):
    """Add a viewable item to the visitor's current fuser (works signed out too: the draft lives in the session).
    `lang` is the content language the visitor was reading; the part keeps it (if that translation is ready)."""
    item = lib.get_viewable_item(request.user, item_id)
    draft = composer.get_draft(request, create=True)
    part = composer.add_item(draft, request.user, item, lang=_loc(lang or locale))
    return {"ok": True, "parts": draft.parts.count(), "draft": draft.pk, "lang": part.lang}


@api.post("/composer/text")
@decorate_view(csrf_protect)
def composer_text(request, data: TextIn, locale: str = "en"):
    draft = composer.get_draft(request, create=True)
    if data.text.strip():
        composer.add_text(draft, data.text[:20000])
        track_server("composer_text_added", request, draft=draft.pk)
    return _state(request, _ui(locale), draft=draft)


@api.patch("/composer/parts/{part_id}")
@decorate_view(csrf_protect)
def composer_part_update(request, part_id: int, data: PartPatch, locale: str = "en"):
    draft = _draft(request)
    p = _part(draft, part_id)
    upd = {}
    if data.text is not None and p.kind == ComposerPart.TEXT:
        upd["text"] = data.text[:20000]
    if data.keep_verbatim is not None:
        upd["keep_verbatim"] = data.keep_verbatim
    if upd:
        ComposerPart.objects.filter(pk=p.pk).update(**upd)
    return _state(request, _ui(locale), draft=draft)


@api.delete("/composer/parts/{part_id}")
@decorate_view(csrf_protect)
def composer_part_delete(request, part_id: int, locale: str = "en"):
    draft = _draft(request)
    _part(draft, part_id).delete()
    track_server("composer_item_removed", request, draft=draft.pk)
    return _state(request, _ui(locale), draft=draft)


@api.post("/composer/parts/{part_id}/move")
@decorate_view(csrf_protect)
def composer_move(request, part_id: int, data: MoveIn, locale: str = "en"):
    draft = _draft(request)
    if data.direction not in ("up", "down"):
        raise HttpError(400, "direction")
    composer.move(draft, part_id, data.direction)
    return _state(request, _ui(locale), draft=draft)


@api.post("/composer/reorder")
@decorate_view(csrf_protect)
def composer_reorder(request, data: ReorderIn, locale: str = "en"):
    draft = _draft(request)
    composer.reorder(draft, data.ids)
    track_server("composer_reordered", request, draft=draft.pk)
    return _state(request, _ui(locale), draft=draft)


@api.post("/composer/parts/{part_id}/upgrade", auth=django_auth)
def composer_upgrade(request, part_id: int, locale: str = "en"):
    draft = _draft(request)
    composer.upgrade_part(draft, request.user, part_id)
    with translation.override(_ui(locale)):
        notice = translation.gettext("Fragment upgraded to the newer revision.")
    return _state(request, _ui(locale), notice=notice, draft=draft)


@api.put("/composer/settings")
@decorate_view(csrf_protect)
def composer_settings(request, data: SettingsIn, locale: str = "en"):
    draft = composer.get_draft(request, create=True)
    seen, variables = set(), []
    for v in data.variables:
        n = v.name.strip().strip("{} ")[:60]
        if n and n not in seen:
            seen.add(n)
            variables.append({"name": n, "description": v.description.strip()[:200]})
    draft.title, draft.goal, draft.variables = data.title[:300], data.goal[:4000], variables
    draft.save()
    return _state(request, _ui(locale), draft=draft)


@api.post("/composer/fuse")
@decorate_view(csrf_protect)
def composer_fuse(request, data: FuseIn, locale: str = "en"):
    """Queue an AI fusion (budget-checked). Output is the UI language plus English; English alone for English."""
    loc = _ui(locale)
    draft = _draft(request)
    decisions = {k: v for k, v in data.decisions.items() if v in ("a", "b")}
    with translation.override(loc):
        try:
            run, created = composer.request_fusion(request, draft, decisions=decisions, regenerate=data.regenerate)
        except composer.FusionRefused as e:
            return _state(request, loc, notice=translation.gettext(REFUSALS.get(str(e), "AI fusion is unavailable.")),
                          draft=draft)
        notice = (translation.gettext("Same request as before: showing the existing result.")
                  if not created and run.state == FusionRun.READY else "")
    return _state(request, loc, notice=notice, draft=draft)


@api.post("/composer/accept")
@decorate_view(csrf_protect)
def composer_accept(request, data: TextIn, locale: str = "en"):
    loc = _ui(locale)
    draft = _draft(request)
    report = composer.accept_text(draft, data.text[:60000])
    with translation.override(loc):
        notice = translation.gettext(
            "Fused prompt accepted. You can still edit, copy or save it." if report["ok"] else
            "Check the flagged items before saving: some protected text is missing or a locked passage changed.")
    return _state(request, loc, notice=notice, draft=draft)


@api.post("/composer/save", auth=django_auth)
def composer_save(request, data: SaveIn, locale: str = "en"):
    draft = _draft(request)
    use_fused = data.use == "fused"
    if use_fused and not composer.fused_ok(draft) and not data.confirm_flagged:
        raise HttpError(409, "flagged")
    item = composer.save_composition(draft, request.user, use_fused, data.title)
    track_server("composer_saved", request, draft=draft.pk, parts=draft.parts.count())
    return {"id": item.pk}


@api.post("/composer/new")
@decorate_view(csrf_protect)
def composer_new(request, locale: str = "en"):
    return _state(request, _ui(locale), draft=composer.new_draft(request))


@api.post("/composer/clear")
@decorate_view(csrf_protect)
def composer_clear(request, locale: str = "en"):
    request.session.pop(composer.SESSION_KEY, None)
    return _state(request, _ui(locale))


@api.post("/composer/fusers/{draft_id}/switch", auth=django_auth)
def composer_switch(request, draft_id: int, locale: str = "en"):
    d = composer.own_draft_or_404(request, draft_id)
    request.session[composer.SESSION_KEY] = d.pk
    return _state(request, _ui(locale), draft=d)


@api.post("/composer/fusers/{draft_id}/favorite", auth=django_auth)
def composer_favorite(request, draft_id: int, locale: str = "en"):
    d = composer.own_draft_or_404(request, draft_id)
    d.favorite = not d.favorite
    d.save(update_fields=["favorite"])
    return _state(request, _ui(locale))


@api.post("/composer/fusers/{draft_id}/share", auth=django_auth)
def composer_share(request, draft_id: int, data: ShareIn, locale: str = "en"):
    loc = _ui(locale)
    d = composer.own_draft_or_404(request, draft_id)
    try:
        composer.set_shared(d, data.on)
    except composer.FusionRefused:
        with translation.override(loc):
            return _state(request, loc, notice=translation.gettext(
                "This fuser contains fragments that are not public, so it cannot be shared."))
    return _state(request, loc)


@api.get("/composer/find")
def composer_find(request, q: str = "", locale: str = "en"):
    """Quick find for the composer: library items (public + own) and clipboard entries. No model calls."""
    hits, clips = composer.quick_find(request.user, q, _loc(locale))
    return {"items": [{"id": h["item"].pk, "title": h["title"], "body": h["body"], "kind": h["kind"]} for h in hits],
            "clips": [{"id": c.pk, "title": c.title, "body": c.body} for c in clips]}


# ---------- analytics (R13) ----------
class EventBatchIn(Schema):
    events: list[dict] = []
    # pre-R13 single-event shape (pages cached before the update)
    kind: str = ""
    object_id: str = ""
    data: dict = {}


def _same_origin(request):
    """Same host, or an origin already trusted for CSRF (the web app's own origin behind a proxy)."""
    origin = request.headers.get("Origin")
    if origin and origin.split("://", 1)[-1] != request.get_host() and origin not in settings.CSRF_TRUSTED_ORIGINS:
        raise HttpError(403, "cross_origin")


@api.post("/events")
@decorate_view(csrf_exempt)
def events(request, data: EventBatchIn):
    """Client events, schema v1 (`{events: [{id, name, ts, nav, search, flow, props}]}`, at most 25). Same-origin
    only. Unknown names and fields are dropped before storage; repeated ids are stored once. Opted-out visitors
    get 200 with nothing stored. A storage failure answers 503 so the browser keeps the batch and retries."""
    from apps.analytics.services import ingest
    _same_origin(request)
    batch = data.events
    if not batch and data.kind:
        import uuid
        batch = [{"id": uuid.uuid4().hex, "name": data.kind, "object_id": data.object_id, "props": data.data}]
    try:
        out = ingest(request, batch)
    except Exception:
        raise HttpError(503, "unavailable")
    if data.kind and not out.get("accepted") and out.get("rejected"):
        raise HttpError(400, "unknown_event")
    return {"ok": True, **out}


@api.get("/analytics/status")
def analytics_status(request):
    from apps.analytics.middleware import measured
    return {"measured": getattr(request, "analytics_session", None) is not None and measured(request),
            "mode": settings.ANALYTICS_MODE}


@api.post("/analytics/optout")
@decorate_view(csrf_protect)
def analytics_optout(request):
    """Stop pseudonymous measurement in this browser: the ids are deleted and no behavioural events are kept."""
    from django.http import JsonResponse
    from apps.analytics.middleware import OPTOUT, SID, VID
    resp = JsonResponse({"measured": False})
    resp.set_cookie(OPTOUT, "1", max_age=365 * 86400, httponly=False, samesite="Lax", secure=not settings.DEBUG)
    resp.delete_cookie(SID)
    resp.delete_cookie(VID)
    return resp


@api.post("/analytics/optin")
@decorate_view(csrf_protect)
def analytics_optin(request):
    from django.http import JsonResponse
    from apps.analytics.middleware import OPTOUT
    resp = JsonResponse({"measured": True})
    resp.delete_cookie(OPTOUT)
    return resp
