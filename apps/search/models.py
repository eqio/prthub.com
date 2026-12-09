from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.db import models


class SearchDoc(models.Model):
    """One row per (item, language) of eligible text.

    Public rows come only from a live publication and its ready translations; private rows only
    from the owner's current revision. Every query re-checks access against Item at read time.
    """

    item = models.ForeignKey("library.Item", on_delete=models.CASCADE, related_name="search_docs")
    revision = models.ForeignKey("library.Revision", on_delete=models.CASCADE, related_name="+")
    locale = models.CharField(max_length=16)
    is_original = models.BooleanField(default=False)
    is_public = models.BooleanField(default=False, db_index=True)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    title = models.CharField(max_length=300)
    summary = models.TextField(blank=True)
    body = models.TextField(blank=True)
    title_norm = models.CharField(max_length=300)
    terms_norm = models.TextField(blank=True)  # category/tag names + aliases (all locales)
    text_norm = models.TextField(blank=True)   # summary + body
    identifiers = ArrayField(models.CharField(max_length=80), default=list)
    ngrams = ArrayField(models.CharField(max_length=4), default=list)
    category_ids = ArrayField(models.CharField(max_length=64), default=list)
    tag_ids = ArrayField(models.CharField(max_length=64), default=list)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("item", "locale", "is_public")]
