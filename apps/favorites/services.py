from django.db import IntegrityError, transaction
from django.db.models import F
from django.http import Http404

from apps.library.services import can_view

from .models import Favorite, Folder, FolderMembership


@transaction.atomic
def toggle(user, item):
    fav = Favorite.objects.filter(user=user, item=item).first()
    if fav:
        fav.delete()
        type(item).objects.filter(pk=item.pk, favorite_count__gt=0).update(favorite_count=F("favorite_count") - 1)
        return False
    if not can_view(user, item):
        raise Http404
    try:
        with transaction.atomic():
            Favorite.objects.create(user=user, item=item)
    except IntegrityError:
        return True  # concurrent duplicate: unique constraint keeps one row
    type(item).objects.filter(pk=item.pk).update(favorite_count=F("favorite_count") + 1)
    return True


def favorite_ids(user, item_ids):
    if not user.is_authenticated:
        return set()
    return set(Favorite.objects.filter(user=user, item_id__in=list(item_ids)).values_list("item_id", flat=True))


@transaction.atomic
def move_to_folder(user, favorite, folder):
    """A favorite lives in at most one named folder; the default list always shows every favorite."""
    if favorite.user_id != user.pk or (folder is not None and folder.owner_id != user.pk):
        raise Http404
    FolderMembership.objects.filter(favorite=favorite).exclude(folder=folder).delete()
    if folder is not None:
        FolderMembership.objects.get_or_create(folder=folder, favorite=favorite)


def create_folder(user, name):
    name = name.strip()[:80]
    if not name:
        raise ValueError("empty")
    return Folder.objects.get_or_create(owner=user, name=name)[0]
