from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import translation
from django.utils.translation import gettext as _
from django.utils.translation import gettext_noop
from django.views.decorators.http import require_POST

from apps.ai.providers import provider_available
from apps.core.middleware import mark_private
from apps.library.models import Item
from apps.library.services import get_editable_item, get_viewable_item

from . import services
from .models import ComposerPart, FusionRun

REFUSAL_TEXT = {
    "empty": gettext_noop("Add at least one fragment first."),
    "unavailable": gettext_noop("AI fusion is unavailable right now. The ordered original below is ready to edit and copy."),
    "guest_allowance": gettext_noop("The guest AI-fusion trial is used up. Sign in to continue; your selection is kept."),
    "guest_daily_quota": gettext_noop("Today's guest AI quota is used up. Sign in to continue; your selection is kept."),
    "guest_rate": gettext_noop("Too many guest requests from this network. Try again later or sign in."),
    "user_quota": gettext_noop("You reached your daily AI limit. The ordered original remains available."),
}


def _ctx(request, draft):
    user = request.user
    parts = services.parts_of(draft) if draft else []
    run = draft.fusion_run if draft else None
    return {
        "my_drafts": list(services.list_drafts(user)[:30]) if user.is_authenticated else [],
        "draft": draft, "parts": parts, "assembled": services.assemble(draft) if draft else "",
        "conflicts": services.conflicts_for(draft) if draft else [],
        "upgrades": services.upgrades_for(draft, user) if (draft and user.is_authenticated) else [],
        "run": run, "ai_available": provider_available(),
        "variables": draft.variables if draft else [],
        "part_labels": {f"p{p.pk}": services.part_label(p, i) for i, p in enumerate(parts, 1)},
    }


def _render(request, draft, partial=True, status=200, notice=""):
    tpl = "composer/_workspace.html" if (partial and request.htmx) else "composer/composer.html"
    ctx = _ctx(request, draft)
    ctx["notice"] = notice
    resp = render(request, tpl, ctx, status=status)
    return mark_private(resp)


def composer(request):
    return _render(request, services.get_draft(request), partial=False)


@require_POST
def add(request, item_id):
    draft = services.get_draft(request, create=True)
    item = get_viewable_item(request.user, item_id)
    # the content language the visitor was reading: listings and detail pages show the interface language when ready
    services.add_item(draft, request.user, item, lang=request.POST.get("lang") or translation.get_language())
    if request.htmx and request.POST.get("from") == "card":
        resp = HttpResponse(f'<span class="added" role="status">{_("Added to Composer")} '
                            f'({draft.parts.count()})</span>')
        resp["HX-Trigger"] = "composerChanged"
        return mark_private(resp)
    if request.htmx:
        return _render(request, draft)
    return redirect("composer:index")


@require_POST
def add_text(request):
    draft = services.get_draft(request, create=True)
    text = request.POST.get("text", "")
    if text.strip():
        services.add_text(draft, text)
    return _render(request, draft)


def _draft_or_404(request):
    draft = services.get_draft(request)
    if draft is None:
        raise Http404
    return draft


@require_POST
def remove(request, part_id):
    draft = _draft_or_404(request)
    draft.parts.filter(pk=part_id).delete()
    return _render(request, draft)


@require_POST
def move(request, part_id, direction):
    draft = _draft_or_404(request)
    services.move(draft, part_id, direction)
    return _render(request, draft)


@require_POST
def reorder(request):
    draft = _draft_or_404(request)
    services.reorder(draft, request.POST.getlist("part"))
    return _render(request, draft)


@require_POST
def verbatim(request, part_id):
    draft = _draft_or_404(request)
    p = draft.parts.filter(pk=part_id).first()
    if p is None:
        raise Http404
    ComposerPart.objects.filter(pk=p.pk).update(keep_verbatim=not p.keep_verbatim)
    return _render(request, draft)


@require_POST
def edit_text(request, part_id):
    draft = _draft_or_404(request)
    ComposerPart.objects.filter(pk=part_id, draft=draft, kind=ComposerPart.TEXT).update(
        text=request.POST.get("text", ""))
    return _render(request, draft)


@require_POST
def settings_(request):
    draft = services.get_draft(request, create=True)
    draft.goal = request.POST.get("goal", "")[:4000]
    names = request.POST.getlist("var_name")
    descs = request.POST.getlist("var_desc")
    seen, variables = set(), []
    for n, d in zip(names, descs):
        n = n.strip().strip("{} ")[:60]
        if n and n not in seen:
            seen.add(n)
            variables.append({"name": n, "description": d.strip()[:200]})
    draft.variables = variables
    draft.title = request.POST.get("title", draft.title)[:300]
    draft.save()
    return _render(request, draft)


@require_POST
def fuse(request):
    draft = _draft_or_404(request)
    decisions = {k[len("choice:"):]: v for k, v in request.POST.items() if k.startswith("choice:")}
    try:
        run, created = services.request_fusion(request, draft, decisions=decisions,
                                               regenerate=request.POST.get("regenerate") == "1")
    except services.FusionRefused as e:
        return _render(request, draft, notice=_(REFUSAL_TEXT.get(str(e), "AI fusion is unavailable.")))
    if not created and run.state == FusionRun.READY:
        return _render(request, draft, notice=_("Same request as before: showing the existing result."))
    return _render(request, draft)


def run_status(request, run_id):
    draft = _draft_or_404(request)
    if draft.fusion_run_id != run_id:
        raise Http404
    return _render(request, draft)


@require_POST
def accept(request):
    draft = _draft_or_404(request)
    report = services.accept_text(draft, request.POST.get("text", ""))
    if not report["ok"]:
        return _render(request, draft, notice=_("Check the flagged items before saving: some protected text "
                                                "is missing or a locked passage changed."))
    return _render(request, draft, notice=_("Fused prompt accepted. You can still edit, copy or save it."))


@require_POST
def upgrade(request, part_id):
    draft = _draft_or_404(request)
    if not request.user.is_authenticated:
        raise Http404
    services.upgrade_part(draft, request.user, part_id)
    return _render(request, draft, notice=_("Fragment upgraded to the newer revision."))


@login_required
def drafts(request):
    return mark_private(render(request, "composer/drafts.html", {"my_drafts": services.list_drafts(request.user),
                                                                 "current": services.get_draft(request)}))


@require_POST
def new(request):
    services.new_draft(request)
    return redirect("composer:index")


@require_POST
def switch(request, draft_id=None):
    did = draft_id or request.POST.get("draft")
    request.session[services.SESSION_KEY] = services.own_draft_or_404(request, did).pk
    return redirect("composer:index")


@require_POST
def delete(request, draft_id):
    d = services.own_draft_or_404(request, draft_id)
    if request.session.get(services.SESSION_KEY) == d.pk:
        request.session.pop(services.SESSION_KEY, None)
    d.delete()
    return redirect("composer:drafts")


@require_POST
def favorite(request, draft_id):
    d = services.own_draft_or_404(request, draft_id)
    d.favorite = not d.favorite
    d.save(update_fields=["favorite"])
    if request.htmx:
        return mark_private(render(request, "composer/_fav.html", {"d": d}))
    return redirect(request.POST.get("next") or "composer:drafts")


@require_POST
def share(request, draft_id):
    d = services.own_draft_or_404(request, draft_id)
    notice = ""
    try:
        services.set_shared(d, request.POST.get("on") == "1")
    except services.FusionRefused as e:
        notice = _("This fuser contains fragments that are not public, so it cannot be shared.")
    if request.htmx:
        return mark_private(render(request, "composer/_share.html", {"d": d, "notice": notice, "request": request}))
    if notice:
        messages.error(request, notice)
    return redirect(request.POST.get("next") or "composer:drafts")


def shared(request, token):
    from .models import ComposerDraft
    d = ComposerDraft.objects.filter(share_token=token).exclude(share_token="").first()
    if d is None:
        raise Http404
    parts = [p for p in services.parts_of(d) if p.kind != "fragment" or
             Item.objects.public().filter(pk=p.revision.item_id).exists()]
    resp = render(request, "composer/shared.html", {"d": d, "parts": parts, "noindex": True,
                  "assembled": "\n\n".join(services.part_text(p) for p in parts)})
    resp["X-Robots-Tag"] = "noindex"
    return resp


@require_POST
def shared_copy(request, token):
    services.clone_shared(request, token)
    messages.success(request, _("Shared fuser copied to your composer."))
    return redirect("composer:index")


def find(request):
    from apps.core.i18n import content_locale
    q = request.GET.get("q", "")
    hits, clips = services.quick_find(request.user, q, content_locale(request))
    return mark_private(render(request, "composer/_find.html", {"hits": hits, "clips": clips, "q": q.strip()}))


@require_POST
def clear(request):
    request.session.pop(services.SESSION_KEY, None)
    return redirect("composer:index")


@require_POST
def save(request):
    draft = _draft_or_404(request)
    if not request.user.is_authenticated:
        return redirect(reverse("accounts:login") + "?next=" + reverse("composer:index"))
    use_fused = request.POST.get("use") == "fused"
    if use_fused and not services.fused_ok(draft) and request.POST.get("confirm_flagged") != "1":
        return _render(request, draft, notice=_("The fused draft is flagged. Fix it, or confirm saving anyway."))
    item = services.save_composition(draft, request.user, use_fused, request.POST.get("title", ""))
    messages.success(request, _("Composition saved privately."))
    return redirect("library:detail", item.pk)


@login_required
def open_saved(request, item_id):
    item = get_editable_item(request.user, item_id)
    if item.kind != Item.COMPOSITION:
        raise Http404
    services.open_composition(request, item)
    return redirect("composer:index")
