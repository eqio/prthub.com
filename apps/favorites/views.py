from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from apps.core.i18n import content_locale
from apps.core.middleware import mark_private
from apps.library.models import Item
from apps.library.views import decorate

from . import services
from .models import Favorite, Folder, FolderMembership


@login_required
def index(request):
    folders = list(Folder.objects.filter(owner=request.user))
    folder_id = request.GET.get("folder")
    favs = Favorite.objects.filter(user=request.user).select_related("item")
    current = None
    if folder_id:
        current = get_object_or_404(Folder, pk=folder_id, owner=request.user)
        favs = favs.filter(memberships__folder=current)
    favs = list(favs)
    visible = set(Item.objects.visible_to(request.user).filter(pk__in=[f.item_id for f in favs])
                  .values_list("pk", flat=True))
    items = decorate([f.item for f in favs if f.item_id in visible], request.user, content_locale(request))
    by_item = {f.item_id: f for f in favs}
    member = dict(FolderMembership.objects.filter(favorite__in=favs).values_list("favorite_id", "folder_id"))
    for it in items:
        it.fav = by_item[it.pk]
        it.folder_id = member.get(it.fav.pk)
    unavailable = [f for f in favs if f.item_id not in visible]
    return mark_private(render(request, "favorites/index.html", {
        "folders": folders, "current": current, "items": items, "unavailable": unavailable}))


@login_required
@require_POST
def folder_create(request):
    try:
        f = services.create_folder(request.user, request.POST.get("name", ""))
        messages.success(request, _("Folder created."))
        return redirect(reverse("favorites:index") + f"?folder={f.pk}")
    except ValueError:
        messages.error(request, _("Enter a folder name."))
    return redirect("favorites:index")


@login_required
@require_POST
def folder_delete(request, pk):
    get_object_or_404(Folder, pk=pk, owner=request.user).delete()
    messages.success(request, _("Folder deleted. Its favorites remain in your default list."))
    return redirect("favorites:index")


@login_required
@require_POST
def folder_rename(request, pk):
    f = get_object_or_404(Folder, pk=pk, owner=request.user)
    name = request.POST.get("name", "").strip()[:80]
    if name:
        f.name = name
        f.save(update_fields=["name"])
    return redirect(reverse("favorites:index") + f"?folder={f.pk}")


@login_required
@require_POST
def move(request, fav_id):
    fav = get_object_or_404(Favorite, pk=fav_id, user=request.user)
    folder_id = request.POST.get("folder")
    folder = get_object_or_404(Folder, pk=folder_id, owner=request.user) if folder_id else None
    services.move_to_folder(request.user, fav, folder)
    messages.success(request, _("Favorite moved."))
    return redirect(request.POST.get("next") or "favorites:index")
