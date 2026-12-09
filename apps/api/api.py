"""PRTHub JSON API v1 for the web app (and later the browser extension).

Every read goes through the same access gates and services as the server-rendered site:
`Item.objects.public()`, `can_view`, `display_revision`, `rendition`, `in_locale_q`.  Search makes no model calls.
Session auth with CSRF for writes; anonymous reads are cacheable only for public data."""
from typing import Optional

from django.contrib.auth import authenticate, login, logout
from django.core.paginator import Paginator
from django.http import Http404
from django.middleware.csrf import get_token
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


class PageOut(Schema):
    results: list[CardOut]
    count: int
    page: int
    pages: int
    elapsed_ms: Optional[float] = None


class CategoryNode(Schema):
    id: str
    name: str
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
def _node(c) -> dict:
    return {"id": c.pk, "name": c.display, "children": [_node(k) for k in c.kids]}


@api.get("/categories", response=list[CategoryNode])
def categories(request, locale: str = "en"):
    roots, _ = category_tree(_loc(locale))
    return [_node(c) for c in roots]


@api.get("/tags/popular", response=list[dict])
def popular_tags(request, locale: str = "en"):
    from django.utils import translation
    with translation.override(_loc(locale)):
        return [{"id": t, "name": n, "count": c} for t, n, c in _popular_tags()]


# ---------- items ----------
@api.get("/items", response=PageOut)
def items(request, locale: str = "en", q: str = "", category: str = "", tag: str = "", kind: str = "",
          sort: str = "", page: int = 1):
    """Browse or search public items in one language (no cross-language fallback in listings)."""
    user, loc = request.user, _loc(locale)
    q = q.strip()[:200]
    elapsed = None
    tags = [t for t in tag.split(",") if t][:5]
    if q:
        hits, elapsed = search(user, q, scope="public", category_id=category or None, tag_ids=tags, locale=loc)
        ok = lib.ready_item_ids({h.item_id for h in hits}, loc)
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
        qs = Item.objects.public().filter(lib.in_locale_q(loc))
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
            "elapsed_ms": round(elapsed, 1) if elapsed is not None else None}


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
@api.get("/clipboard", response=list[ClipOut], auth=django_auth)
def clipboard(request, q: str = ""):
    rows = search_clipboard(request.user, q) if q else ClipEntry.objects.filter(owner=request.user)
    return [{"id": c.pk, "title": c.title, "body": c.body, "tags": c.tags, "pinned": c.pinned} for c in rows]


@api.post("/clipboard", response=ClipOut, auth=django_auth)
def clipboard_add(request, data: ClipIn):
    if not data.body.strip():
        raise HttpError(400, "empty")
    c = ClipEntry.objects.create(owner=request.user, title=(data.title or data.body.strip().splitlines()[0])[:200],
                                 body=data.body, tags=[t.strip()[:40] for t in data.tags if t.strip()][:12])
    return {"id": c.pk, "title": c.title, "body": c.body, "tags": c.tags, "pinned": c.pinned}


@api.delete("/clipboard/{clip_id}", auth=django_auth)
def clipboard_delete(request, clip_id: int):
    n, _ = ClipEntry.objects.filter(owner=request.user, pk=clip_id).delete()
    if not n:
        raise Http404
    return {"ok": True}


# ---------- composer ----------
@api.post("/composer/add/{item_id}")
@decorate_view(csrf_protect)
def composer_add(request, item_id: str):
    """Add a viewable item to the visitor's current fuser (works signed out too: the draft lives in the session)."""
    from apps.composer import services as composer
    item = lib.get_viewable_item(request.user, item_id)
    draft = composer.get_draft(request, create=True)
    composer.add_item(draft, request.user, item)
    return {"ok": True, "parts": draft.parts.count()}


# ---------- analytics ----------
class EventIn(Schema):
    kind: str
    object_id: str = ""
    data: dict = {}


@api.post("/events")
@decorate_view(csrf_exempt)
def event(request, ev: EventIn):
    """Client-side usage events (copies, inserts). Same-origin only; nothing but ids and small fields is kept."""
    from apps.analytics.services import client_event
    origin = request.headers.get("Origin")
    if origin and origin.split("://", 1)[-1] != request.get_host():
        raise HttpError(403, "cross_origin")
    if not client_event(request, ev.kind, ev.object_id, ev.data):
        raise HttpError(400, "unknown_event")
    return {"ok": True}
