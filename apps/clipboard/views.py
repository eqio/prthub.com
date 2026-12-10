from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from apps.core.audit import audit
from apps.core.middleware import mark_private
from apps.library.services import create_item
from apps.search.query import search_clipboard

from .models import ClipEntry


def _tags(raw):
    return sorted({t.strip()[:40] for t in (raw or "").split(",") if t.strip()})


@login_required
def index(request):
    q = request.GET.get("q", "")
    entries = search_clipboard(request.user, q)
    tag = request.GET.get("tag")
    if tag:
        entries = [e for e in entries if tag in e.tags]
    tpl = "clipboard/_list.html" if request.htmx and request.htmx.target == "clip-list" else "clipboard/index.html"
    return mark_private(render(request, tpl, {"entries": entries, "q": q, "tag": tag}))


@login_required
def panel(request):
    """Side panel inside the prompt editor."""
    entries = search_clipboard(request.user, request.GET.get("q", ""))
    return mark_private(render(request, "clipboard/_panel.html", {"entries": entries, "q": request.GET.get("q", "")}))


@login_required
def edit(request, pk=None):
    entry = get_object_or_404(ClipEntry, pk=pk, owner=request.user) if pk else None
    if request.method == "POST":
        body = request.POST.get("body", "")
        # never strip: tabs, indentation and trailing line breaks are part of the entry
        body = body.replace("\r\n", "\n")
        if not body:
            messages.error(request, _("The entry is empty."))
        else:
            if entry is None:
                entry = ClipEntry(owner=request.user)
            entry.title = request.POST.get("title", "").strip()[:200]
            entry.body = body
            entry.tags = _tags(request.POST.get("tags"))
            entry.save()
            messages.success(request, _("Saved to My Clipboard."))
            return redirect("clipboard:index")
    return mark_private(render(request, "clipboard/edit.html", {"entry": entry}))


@login_required
@require_POST
def quick_save(request):
    """'Save to My Clipboard' from any text area (user-initiated)."""
    body = request.POST.get("body", "").replace("\r\n", "\n")
    if body:
        ClipEntry.objects.create(owner=request.user, body=body, title=request.POST.get("title", "")[:200])
        from apps.analytics.services import server_event
        server_event("clipboard_action", request, action="create")
    if request.htmx:
        return mark_private(render(request, "clipboard/_saved.html", {}))
    messages.success(request, _("Saved to My Clipboard."))
    return redirect(request.POST.get("next") or "clipboard:index")


@login_required
@require_POST
def delete(request, pk):
    get_object_or_404(ClipEntry, pk=pk, owner=request.user).delete()
    messages.success(request, _("Deleted."))
    return redirect("clipboard:index")


@login_required
@require_POST
def pin(request, pk):
    e = get_object_or_404(ClipEntry, pk=pk, owner=request.user)
    e.pinned = not e.pinned
    e.save(update_fields=["pinned", "updated_at"])
    return redirect(request.POST.get("next") or "clipboard:index")


@login_required
@require_POST
def convert(request, pk):
    """Creates a separate private fragment and starts the usual extraction + bilingual workflow."""
    e = get_object_or_404(ClipEntry, pk=pk, owner=request.user)
    with transaction.atomic():
        item = create_item(request.user, "fragment", e.title, e.body, origin="clipboard", request=request)
        e.converted_item = item
        e.save(update_fields=["converted_item"])
    audit(request.user, "clipboard.convert", item, request=request, clip=e.pk)
    messages.success(request, _("Converted to a private fragment. Your clipboard entry is unchanged."))
    return redirect("editor:edit", item.pk)
