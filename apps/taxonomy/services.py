from django.core.exceptions import ValidationError
from django.db import transaction

from apps.core.audit import audit

from .models import Alias, Category, Tag, TermName


def names_map(kind, ids, locale):
    rows = TermName.objects.filter(kind=kind, term_id__in=list(ids), locale__in=[locale, "en"])
    out = {}
    for r in rows:
        if r.locale == locale or r.term_id not in out:
            out[r.term_id] = r.name
    return out


def category_tree(locale):
    cats = list(Category.objects.filter(is_active=True).order_by("depth", "sort_order", "id"))
    names = names_map("category", [c.pk for c in cats], locale)
    by_parent = {}
    for c in cats:
        c.display = names.get(c.pk, c.pk)
        by_parent.setdefault(c.parent_id, []).append(c)
    for c in cats:
        c.kids = by_parent.get(c.pk, [])
    return by_parent.get(None, []), {c.pk: c for c in cats}


@transaction.atomic
def move_category(cat, new_parent, actor=None, sort_order=None):
    if new_parent is not None and (new_parent.pk == cat.pk or new_parent.path.startswith(cat.path)):
        audit(actor, "taxonomy.move_rejected", cat, result="denied", reason="cycle",
              new_parent=new_parent.pk)
        raise ValidationError("Moving a category under itself or its descendant would create a cycle.")
    old_path = cat.path
    cat.parent = new_parent
    if sort_order is not None:
        cat.sort_order = sort_order
    cat.save()
    for d in Category.objects.filter(path__startswith=old_path).exclude(pk=cat.pk).order_by("depth"):
        d.save()  # recompute path/depth from (already updated) parent
    audit(actor, "taxonomy.move", cat, new_parent=getattr(new_parent, "pk", None))
    return cat


@transaction.atomic
def merge_category(src, dst, actor=None):
    from apps.library.models import Item, ItemCategory

    if src.pk == dst.pk or dst.path.startswith(src.path):
        raise ValidationError("Cannot merge a category into itself or one of its descendants.")
    moved = 0
    for ic in ItemCategory.objects.filter(category=src):
        if ItemCategory.objects.filter(item_id=ic.item_id, category=dst).exists():
            ic.delete()
        else:
            ic.category = dst
            ic.save(update_fields=["category"])
        moved += 1
    Item.objects.filter(primary_category=src).update(primary_category=dst)
    for child in Category.objects.filter(parent=src):
        move_category(child, dst, actor)
    for n in TermName.objects.filter(kind="category", term_id=src.pk):
        _add_alias(n.name, n.locale, "category", dst.pk)
    src.is_active = False
    src.merged_into = dst
    src.save()
    audit(actor, "taxonomy.merge_category", src, into=dst.pk, affected=moved)
    return moved


@transaction.atomic
def merge_tag(src, dst, actor=None):
    from apps.library.models import ItemTag

    if src.pk == dst.pk:
        raise ValidationError("Cannot merge a tag into itself.")
    moved = 0
    for it in ItemTag.objects.filter(tag=src):
        if ItemTag.objects.filter(item_id=it.item_id, tag=dst).exists():
            it.delete()
        else:
            it.tag = dst
            it.save(update_fields=["tag"])
        moved += 1
    for n in TermName.objects.filter(kind="tag", term_id=src.pk):
        _add_alias(n.name, n.locale, "tag", dst.pk)
    src.is_active = False
    src.merged_into = dst
    src.save()
    audit(actor, "taxonomy.merge_tag", src, into=dst.pk, affected=moved)
    return moved


def _add_alias(term, locale, target_kind, target_id):
    if not Alias.objects.filter(kind="alias", target_kind=target_kind, target_id=target_id, term=term).exists():
        Alias(kind="alias", term=term, locale=locale, target_kind=target_kind, target_id=target_id).save()


def reorder(cat, sort_order, actor=None):
    Category.objects.filter(pk=cat.pk).update(sort_order=sort_order)
    audit(actor, "taxonomy.reorder", cat, sort_order=sort_order)


def resolve_tag(tag_id):
    """Follow merges so old references keep working."""
    seen = set()
    tag = Tag.objects.filter(pk=tag_id).first()
    while tag and tag.merged_into_id and tag.pk not in seen:
        seen.add(tag.pk)
        tag = tag.merged_into
    return tag


def resolve_category(cat_id):
    seen = set()
    cat = Category.objects.filter(pk=cat_id).first()
    while cat and cat.merged_into_id and cat.pk not in seen:
        seen.add(cat.pk)
        cat = cat.merged_into
    return cat

