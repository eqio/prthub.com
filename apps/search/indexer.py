"""Maintains SearchDoc rows. Only eligible text is indexed; queries re-check access anyway."""
from django.db import transaction

from apps.library.models import Item, ItemCategory, ItemTag, Translation
from apps.taxonomy.models import Alias, TermName

from .models import SearchDoc
from .normalize import identifier_keys, ngrams, normalize_text


def _terms_text(item):
    cat_ids = list(ItemCategory.objects.filter(item=item).values_list("category_id", flat=True))
    tag_ids = list(ItemTag.objects.filter(item=item).values_list("tag_id", flat=True))
    names = list(TermName.objects.filter(kind="category", term_id__in=cat_ids).values_list("name", flat=True))
    names += list(TermName.objects.filter(kind="tag", term_id__in=tag_ids).values_list("name", flat=True))
    names += list(Alias.objects.filter(target_kind="category", target_id__in=cat_ids).values_list("term", flat=True))
    names += list(Alias.objects.filter(target_kind="tag", target_id__in=tag_ids).values_list("term", flat=True))
    return " | ".join(sorted(set(names))), cat_ids, tag_ids


def _docs_for(item, revision, is_public, terms, cat_ids, tag_ids):
    rows = [(revision.language, True, revision.title, revision.summary, revision.body)]
    for t in revision.translations.filter(state__in=[Translation.READY, Translation.REVIEWED]):
        if t.locale != revision.language:
            rows.append((t.locale, False, t.title, t.summary, t.body))
    docs = []
    for locale, original, title, summary, body in rows:
        full = f"{title}\n{summary}\n{body}"
        docs.append(SearchDoc(
            item=item, revision=revision, locale=locale, is_original=original, is_public=is_public,
            owner_id=item.owner_id, title=title, summary=summary, body=body, title_norm=normalize_text(title),
            terms_norm=normalize_text(terms), text_norm=normalize_text(f"{summary}\n{body}"),
            identifiers=sorted(identifier_keys(full) | identifier_keys(terms))[:400],
            ngrams=sorted(ngrams(full + " " + terms))[:4000], category_ids=cat_ids, tag_ids=tag_ids))
    return docs


@transaction.atomic
def reindex_item(item_id):
    item = Item.objects.filter(pk=item_id).select_related("current_revision", "published_revision").first()
    SearchDoc.objects.filter(item_id=item_id).delete()
    if item is None or item.trashed_at is not None:
        return 0
    terms, cat_ids, tag_ids = _terms_text(item)
    docs = []
    if item.current_revision_id:
        docs += _docs_for(item, item.current_revision, False, terms, cat_ids, tag_ids)
    if item.published_revision_id and Item.objects.public().filter(pk=item.pk).exists():
        docs += _docs_for(item, item.published_revision, True, terms, cat_ids, tag_ids)
    SearchDoc.objects.bulk_create(docs)
    return len(docs)


def reindex_all():
    n = 0
    for pk in Item.objects.values_list("pk", flat=True):
        n += reindex_item(pk)
    return n
