from django.db import models
from django.utils import translation

from apps.search.normalize import normalize_text


class TermNameMixin:
    term_kind = ""

    def name(self, locale=None):
        locale = locale or translation.get_language() or "en"
        names = getattr(self, "_names_cache", None)
        if names is None:
            names = {n.locale: n.name for n in TermName.objects.filter(kind=self.term_kind, term_id=self.pk)}
            self._names_cache = names
        return names.get(locale) or names.get("en") or self.pk

    def __str__(self):
        return self.name()


class Category(TermNameMixin, models.Model):
    term_kind = "category"
    id = models.SlugField(primary_key=True, max_length=64)  # stable ID, never reused
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="children")
    path = models.CharField(max_length=600, db_index=True, editable=False)  # "/root/child/"
    depth = models.PositiveSmallIntegerField(default=0, editable=False)
    sort_order = models.IntegerField(default=0)
    is_active = models.BooleanField(default=True)
    merged_into = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["path"]
        verbose_name_plural = "categories"

    def compute_path(self):
        return (self.parent.path if self.parent_id else "/") + f"{self.pk}/"

    def save(self, *args, **kwargs):
        self.path = self.compute_path()
        self.depth = self.path.count("/") - 2
        super().save(*args, **kwargs)

    def descendant_ids(self):
        return list(Category.objects.filter(path__startswith=self.path).values_list("id", flat=True))

    def ancestors(self):
        ids = [p for p in self.path.strip("/").split("/") if p]
        cats = {c.pk: c for c in Category.objects.filter(pk__in=ids)}
        return [cats[i] for i in ids if i in cats]


class Tag(TermNameMixin, models.Model):
    term_kind = "tag"
    id = models.SlugField(primary_key=True, max_length=64)
    curated = models.BooleanField(default=False, help_text="Curated tags get indexable tag pages.")
    is_active = models.BooleanField(default=True)
    merged_into = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")


class TaskType(TermNameMixin, models.Model):
    term_kind = "task"
    id = models.SlugField(primary_key=True, max_length=64)
    sort_order = models.IntegerField(default=0)
    is_active = models.BooleanField(default=True)


class TermName(models.Model):
    KINDS = [("category", "category"), ("tag", "tag"), ("task", "task")]
    kind = models.CharField(max_length=16, choices=KINDS)
    term_id = models.CharField(max_length=64)
    locale = models.CharField(max_length=16)
    name = models.CharField(max_length=120)

    class Meta:
        unique_together = [("kind", "term_id", "locale")]
        indexes = [models.Index(fields=["kind", "term_id"])]


class Alias(models.Model):
    """Industry aliases and short terms.

    kind='alias'     : another name for a taxonomy term (target kind/term_id)
    kind='shorthand' : a search short-term that expands to ``expansion`` (e.g. 运放 → 运算放大器)
    """

    KINDS = [("alias", "alias"), ("shorthand", "shorthand")]
    kind = models.CharField(max_length=16, choices=KINDS, default="alias")
    term = models.CharField(max_length=120)
    normalized = models.CharField(max_length=120, db_index=True, editable=False)
    locale = models.CharField(max_length=16, blank=True)
    target_kind = models.CharField(max_length=16, blank=True)
    target_id = models.CharField(max_length=64, blank=True)
    expansion = models.CharField(max_length=200, blank=True)
    industry = models.CharField(max_length=64, blank=True)

    class Meta:
        unique_together = [("kind", "normalized", "target_kind", "target_id", "expansion")]

    def save(self, *args, **kwargs):
        self.normalized = normalize_text(self.term)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.term} → {self.expansion or self.target_id}"
