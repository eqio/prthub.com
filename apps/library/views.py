from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.http import Http404, HttpResponse, HttpResponsePermanentRedirect
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import translation
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from apps.core.audit import audit
from apps.core.i18n import content_locale, lang_name
from apps.core.middleware import mark_private
from apps.favorites.models import Favorite
from apps.favorites.services import favorite_ids, toggle
from apps.search.query import search, search_clipboard, suggest
from apps.taxonomy.models import Category, Tag
from apps.taxonomy.services import category_tree, names_map, resolve_category, resolve_tag
from prthub import launch

from . import services
from .models import Item, ItemCategory, ItemTag, Report, Translation

PAGE_SIZE = 20


def _is_partial(request):
    h = getattr(request, "htmx", None)
    return bool(h) and not h.history_restore_request and h.target == "results"


def decorate(items, user, locale, q=""):
    """Attach the exact rendition (language + text) that the card previews and copies."""
    items = list(items)
    favs = favorite_ids(user, [i.pk for i in items])
    cat_ids = {i.primary_category_id for i in items if i.primary_category_id}
    tag_rows = ItemTag.objects.filter(item__in=items).values_list("item_id", "tag_id")
    tag_ids = {t for _, t in tag_rows}
    cnames = names_map("category", cat_ids, translation.get_language())
    tnames = names_map("tag", tag_ids, translation.get_language())
    tags_by_item = {}
    for iid, tid in tag_rows:
        tags_by_item.setdefault(iid, []).append((tid, tnames.get(tid, tid)))
    for it in items:
        rev = services.display_revision(user, it)
        it.rev = rev
        it.r = services.rendition(rev, locale) if rev else None
        if it.r:
            it.r["lang_name"] = lang_name(it.r["lang"])
        it.is_favorite = it.pk in favs
        it.category_name = cnames.get(it.primary_category_id, "")
        it.tag_list = sorted(tags_by_item.get(it.pk, []), key=lambda x: x[1])
        it.is_owner = user.is_authenticated and it.owner_id == user.pk
    return items


def browse(request, fixed_category=None, fixed_tag=None, template="library/home.html", seo=None):
    user = request.user
    locale = content_locale(request)
    q = request.GET.get("q", "").strip()[:200]
    scope = request.GET.get("scope", "public")
    if scope not in ("public", "category", "favorites", "private", "clipboard"):
        scope = "public"
    if scope in ("favorites", "private", "clipboard") and not user.is_authenticated:
        scope = "public"
    cat_id = request.GET.get("cat") or (fixed_category.pk if fixed_category else None)
    category = resolve_category(cat_id) if cat_id else None
    tag_ids = [t.pk for t in (resolve_tag(x) for x in request.GET.getlist("tag") if x) if t]
    if fixed_tag and fixed_tag.pk not in tag_ids:
        tag_ids.insert(0, fixed_tag.pk)
    sort = request.GET.get("sort", "relevance" if q else "new")
    try:
        page_no = max(1, int(request.GET.get("page", "1")))
    except ValueError:
        page_no = 1
    elapsed = None
    clips = None
    if scope == "clipboard":
        clips = search_clipboard(user, q)
        page = Paginator(clips, PAGE_SIZE).get_page(page_no)
        results = list(page.object_list)
    elif q:
        hits, elapsed = search(user, q, scope=scope if scope != "category" or category else "public",
                               category_id=category.pk if category else None, tag_ids=tag_ids, locale=locale)
        if scope != "private":  # only the selected language is shown; no cross-language fallback in listings
            ok = services.ready_item_ids({h.item_id for h in hits}, locale)
            hits = [h for h in hits if h.item_id in ok]
        page = Paginator(hits, PAGE_SIZE).get_page(page_no)
        ids = [h.item_id for h in page.object_list]
        objs = {i.pk: i for i in Item.objects.filter(pk__in=ids).select_related("current_revision",
                                                                                "published_revision")}
        results = decorate([objs[i] for i in ids if i in objs], user, locale, q)
        hit_by_id = {h.item_id: h for h in page.object_list}
        for it in results:
            it.hit = hit_by_id[it.pk]
    else:
        if scope == "private":
            qs = Item.objects.filter(owner=user, trashed_at__isnull=True)
        elif scope == "favorites":
            qs = Item.objects.visible_to(user).filter(pk__in=Favorite.objects.filter(user=user).values("item_id"))
        else:
            qs = Item.objects.public().filter(services.in_locale_q(locale))
        if category:
            qs = qs.filter(pk__in=ItemCategory.objects.filter(category_id__in=category.descendant_ids())
                           .values("item_id"))
        for t in tag_ids:
            qs = qs.filter(pk__in=ItemTag.objects.filter(tag_id=t).values("item_id"))
        order = {"popular": ["-favorite_count", "-published_at"], "title": ["published_revision__title"]}.get(
            sort, ["-published_at", "-created_at"])
        if scope == "private":
            order = ["-updated_at"]
        qs = qs.select_related("current_revision", "published_revision").order_by(*order, "pk")
        page = Paginator(qs, PAGE_SIZE).get_page(page_no)
        results = decorate(page.object_list, user, locale)
    roots, cat_index = category_tree(translation.get_language())
    tag_names = names_map("tag", tag_ids, translation.get_language())
    noindex = bool(q) or sort not in ("new", "relevance") or len(tag_ids) > 1 or scope != "public" or (
        tag_ids and not fixed_tag) or request.GET.get("lang")
    ctx = {
        "q": q, "scope": scope, "category": category, "category_path": category.ancestors() if category else [],
        "cat_index": cat_index, "tree": roots, "tag_ids": tag_ids,
        "active_tags": [(t, tag_names.get(t, t)) for t in tag_ids], "sort": sort, "page": page,
        "results": results, "clips": clips is not None, "elapsed_ms": elapsed, "content_locale": locale,
        "noindex": noindex, "seo": seo, "fixed_category": fixed_category, "fixed_tag": fixed_tag,
        "popular_tags": _popular_tags(),
    }
    tpl = "library/_results.html" if _is_partial(request) else template
    response = render(request, tpl, ctx)
    if scope != "public" or user.is_authenticated:
        mark_private(response)
    return response


def _popular_tags():
    from django.db.models import Count
    rows = (ItemTag.objects.filter(item__in=Item.objects.public()).values("tag_id").annotate(n=Count("id"))
            .order_by("-n")[:16])
    ids = [r["tag_id"] for r in rows]
    names = names_map("tag", ids, translation.get_language())
    return [(r["tag_id"], names.get(r["tag_id"], r["tag_id"]), r["n"]) for r in rows]


def home(request):
    return browse(request)


def category_page(request, cat_id):
    cat = get_object_or_404(Category, pk=cat_id)
    if cat.merged_into_id:
        target = resolve_category(cat.pk)
        return HttpResponsePermanentRedirect(reverse("library:category", args=[target.pk]))
    return browse(request, fixed_category=cat, template="library/category.html", seo="category")


def tag_page(request, tag_id):
    tag = get_object_or_404(Tag, pk=tag_id)
    if tag.merged_into_id:
        return HttpResponsePermanentRedirect(reverse("library:tag", args=[resolve_tag(tag.pk).pk]))
    return browse(request, fixed_tag=tag, template="library/tag.html", seo="tag" if tag.curated else None)


def share(request, item_id):
    """/p/{id}: general share entry → stable locale URL (explicit locale preserved)."""
    lang = translation.get_language_from_request(request, check_path=False) or launch.DEFAULT_LOCALE
    with translation.override(lang):
        return redirect(reverse("library:detail", args=[item_id]))


def _detail_context(request, item):
    user = request.user
    locale = request.GET.get("lang") or translation.get_language()
    rev = services.display_revision(user, item)
    if rev is None:
        raise Http404
    item_dec = decorate([item], user, locale)[0]
    langs = services.available_languages(rev)
    ready_ui = [loc for loc in launch.LOCALE_CODES if loc in langs]
    statuses = {t.locale: t.state for t in rev.translations.all()}
    is_public = Item.objects.public().filter(pk=item.pk).exists()
    return {
        "item": item_dec, "rev": rev, "r": item_dec.r, "langs": [(c, lang_name(c), langs[c]) for c in langs],
        "ready_ui_locales": ready_ui if is_public and item.published_revision_id == rev.pk else [],
        "statuses": statuses, "is_public": is_public, "is_owner": item_dec.is_owner,
        "category_path": item.primary_category.ancestors() if item.primary_category_id else [],
        "categories": [(c.pk, c.name()) for c in item.categories.all()],
        "source": item.source, "copied_from": item.copied_from_revision,
        "dependencies": rev.dependencies.select_related("depends_on__item").all(),
        "variables": rev.variables, "lang_names": launch.LOCALE_NAMES,
    }


def detail(request, item_id):
    item = services.get_viewable_item(request.user, item_id)
    ctx = _detail_context(request, item)
    cur = translation.get_language()
    ctx["noindex"] = not ctx["is_public"] or cur not in ctx["ready_ui_locales"] or bool(request.GET)
    ctx["canonical_locale"] = cur if cur in ctx["ready_ui_locales"] else (
        ctx["ready_ui_locales"][0] if ctx["ready_ui_locales"] else None)
    response = render(request, "library/detail.html", ctx)
    if not ctx["is_public"] or request.user.is_authenticated:
        mark_private(response)
    return response


def preview(request, item_id):
    item = services.get_viewable_item(request.user, item_id)
    ctx = _detail_context(request, item)
    response = render(request, "library/_preview.html", ctx)
    if not ctx["is_public"] or request.user.is_authenticated:
        mark_private(response)
    return response


def raw(request, item_id):
    """Plain-text export of exactly the rendition shown for ?lang=."""
    item = services.get_viewable_item(request.user, item_id)
    rev = services.display_revision(request.user, item)
    r = services.rendition(rev, content_locale(request))
    resp = HttpResponse(r["body"], content_type="text/plain; charset=utf-8")
    resp["Content-Language"] = r["lang"]
    resp["X-Robots-Tag"] = "noindex"
    if item.owner_id == getattr(request.user, "pk", None) or not Item.objects.public().filter(pk=item.pk).exists():
        mark_private(resp)
    return resp


def suggestions(request):
    q = request.GET.get("q", "")
    scope = request.GET.get("scope", "public")
    if scope in ("private", "favorites") and not request.user.is_authenticated:
        scope = "public"
    hits = suggest(request.user, q, scope=scope, locale=content_locale(request)) if scope != "clipboard" else []
    resp = render(request, "library/_suggestions.html", {"hits": hits, "q": q})
    return mark_private(resp) if request.user.is_authenticated else resp


@require_POST
def favorite(request, item_id):
    if not request.user.is_authenticated:
        login = reverse("accounts:login") + "?next=" + reverse("library:detail", args=[item_id])
        if request.htmx:
            r = HttpResponse(status=204)
            r["HX-Redirect"] = login
            return r
        return redirect(login)
    item = services.get_viewable_item(request.user, item_id)
    state = toggle(request.user, item)
    item.refresh_from_db(fields=["favorite_count"])
    audit(request.user, "favorite.add" if state else "favorite.remove", item, request=request)
    if request.htmx:
        return mark_private(render(request, "library/_fav_button.html", {"it": item, "is_favorite": state,
                                                                         "announce": True}))
    return redirect(request.POST.get("next") or reverse("library:detail", args=[item_id]))


@login_required
@require_POST
def save_copy(request, item_id):
    item = services.get_viewable_item(request.user, item_id)
    try:
        copy = services.save_copy(request.user, item, request=request)
    except PermissionDenied:
        messages.error(request, _("The author does not permit copies of this item."))
        return redirect("library:detail", item_id)
    messages.success(request, _("Saved a private copy. The original and its author are unchanged."))
    return redirect("editor:edit", copy.pk)


@require_POST
def report(request, item_id):
    item = services.get_viewable_item(request.user, item_id)
    reason = request.POST.get("reason", "other")
    Report.objects.create(item=item, reporter=request.user if request.user.is_authenticated else None,
                          reason=reason if reason in dict(Report._meta.get_field("reason").choices) else "other",
                          detail=request.POST.get("detail", "")[:2000])
    messages.success(request, _("Thank you. An operator will review this report."))
    return redirect("library:detail", item_id)


@login_required
def my_library(request):
    user = request.user
    kind = request.GET.get("kind", "")
    state = request.GET.get("state", "")
    show_trash = request.GET.get("trash") == "1"
    qs = Item.objects.filter(owner=user)
    qs = qs.filter(trashed_at__isnull=not show_trash)
    if kind in ("prompt", "fragment", "composition"):
        qs = qs.filter(kind=kind)
    if state in ("private", "published", "withdrawn"):
        qs = qs.filter(state=state)
    page = Paginator(qs.select_related("current_revision").order_by("-updated_at"), 30).get_page(
        request.GET.get("page"))
    items = decorate(page.object_list, user, content_locale(request))
    pending = {t["revision__item_id"] for t in Translation.objects.filter(
        revision__item__in=items, state=Translation.PENDING).values("revision__item_id")}
    return mark_private(render(request, "library/my_library.html", {
        "items": items, "page": page, "kind": kind, "state": state, "show_trash": show_trash, "pending": pending}))
