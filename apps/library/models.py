from django.conf import settings
from django.db import models
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from apps.core.utils import new_public_id, sha256

LICENSES = [
    ("owned", "Author's own work (PRTHub terms)"),
    ("cc0-1.0", "CC0 1.0 (public domain)"),
    ("cc-by-4.0", "CC BY 4.0"),
    ("cc-by-sa-4.0", "CC BY-SA 4.0"),
    ("mit", "MIT"),
    ("unknown", "Unknown"),
    ("all-rights-reserved", "All rights reserved"),
]
SHAREABLE_LICENSES = {"owned", "cc0-1.0", "cc-by-4.0", "cc-by-sa-4.0", "mit"}
ATTRIBUTION_REQUIRED = {"cc-by-4.0", "cc-by-sa-4.0", "mit"}


class ItemQuerySet(models.QuerySet):
    def live(self):
        return self.filter(trashed_at__isnull=True)

    def public(self):
        """Items whose published revision may be shown to anyone *right now*.

        Evaluated at read time: item state, trash, moderation, live publication of the
        item itself and of every revision its published revision depends on.
        """
        live_pub = Publication.objects.filter(
            revision=OuterRef("depends_on"), withdrawn_at__isnull=True,
            item__state=Item.PUBLISHED, item__trashed_at__isnull=True)
        bad_dep = RevisionDependency.objects.filter(revision=OuterRef("published_revision")).filter(
            ~Exists(live_pub))
        own_pub = Publication.objects.filter(item=OuterRef("pk"), revision=OuterRef("published_revision"),
                                             withdrawn_at__isnull=True)
        return (self.filter(state=Item.PUBLISHED, trashed_at__isnull=True, published_revision__isnull=False,
                            moderation_state__in=[Item.MOD_NONE, Item.MOD_APPROVED])
                .filter(Exists(own_pub)).exclude(Exists(bad_dep)))

    def visible_to(self, user):
        public_ids = self.model.objects.public().values("pk")
        if user is not None and user.is_authenticated:
            return self.filter(Q(pk__in=public_ids) | Q(owner=user, trashed_at__isnull=True))
        return self.filter(pk__in=public_ids)


class Item(models.Model):
    PROMPT, FRAGMENT, COMPOSITION = "prompt", "fragment", "composition"
    KINDS = [(PROMPT, "Complete prompt"), (FRAGMENT, "Fragment"), (COMPOSITION, "Composition")]
    PRIVATE, PUBLISHED, WITHDRAWN = "private", "published", "withdrawn"
    STATES = [(PRIVATE, "Private"), (PUBLISHED, "Published"), (WITHDRAWN, "Withdrawn")]
    MOD_NONE, MOD_PENDING, MOD_APPROVED, MOD_REJECTED = "none", "pending", "approved", "rejected"
    MOD_STATES = [(MOD_NONE, "n/a"), (MOD_PENDING, "Pending review"), (MOD_APPROVED, "Approved"),
                  (MOD_REJECTED, "Rejected")]

    id = models.CharField(primary_key=True, max_length=16, default=new_public_id, editable=False)
    kind = models.CharField(max_length=16, choices=KINDS, db_index=True)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="items")
    state = models.CharField(max_length=16, choices=STATES, default=PRIVATE, db_index=True)
    moderation_state = models.CharField(max_length=16, choices=MOD_STATES, default=MOD_NONE)
    trashed_at = models.DateTimeField(null=True, blank=True, db_index=True)
    primary_category = models.ForeignKey("taxonomy.Category", null=True, blank=True, on_delete=models.SET_NULL,
                                         related_name="primary_items")
    categories = models.ManyToManyField("taxonomy.Category", through="ItemCategory", related_name="items")
    tags = models.ManyToManyField("taxonomy.Tag", through="ItemTag", related_name="items")
    task_type = models.ForeignKey("taxonomy.TaskType", null=True, blank=True, on_delete=models.SET_NULL)
    current_revision = models.ForeignKey("Revision", null=True, blank=True, on_delete=models.SET_NULL,
                                         related_name="+")
    published_revision = models.ForeignKey("Revision", null=True, blank=True, on_delete=models.SET_NULL,
                                           related_name="+")
    published_at = models.DateTimeField(null=True, blank=True)
    withdrawn_at = models.DateTimeField(null=True, blank=True)
    license = models.CharField(max_length=32, choices=LICENSES, default="owned")
    redistribution = models.CharField(max_length=16, default="allowed",
                                      choices=[("allowed", "Allowed"), ("unknown", "Unknown"),
                                               ("denied", "Not allowed")])
    allow_copies = models.BooleanField(default=True)
    attribution = models.CharField(max_length=500, blank=True)
    source = models.ForeignKey("SourceRecord", null=True, blank=True, on_delete=models.SET_NULL,
                               related_name="items")
    copied_from_revision = models.ForeignKey("Revision", null=True, blank=True, on_delete=models.SET_NULL,
                                             related_name="copies")
    favorite_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = ItemQuerySet.as_manager()

    class Meta:
        indexes = [models.Index(fields=["owner", "state"]), models.Index(fields=["state", "trashed_at"])]

    def __str__(self):
        rev = self.current_revision
        return rev.title if rev else self.pk

    @property
    def is_public_state(self):
        return self.state == self.PUBLISHED

    def shareable_rights(self):
        return self.license in SHAREABLE_LICENSES and self.redistribution == "allowed"


class ItemCategory(models.Model):
    item = models.ForeignKey(Item, on_delete=models.CASCADE)
    category = models.ForeignKey("taxonomy.Category", on_delete=models.CASCADE)
    is_primary = models.BooleanField(default=False)

    class Meta:
        unique_together = [("item", "category")]


class ItemTag(models.Model):
    item = models.ForeignKey(Item, on_delete=models.CASCADE)
    tag = models.ForeignKey("taxonomy.Tag", on_delete=models.CASCADE)

    class Meta:
        unique_together = [("item", "tag")]


class Revision(models.Model):
    """Immutable content revision. Edits always create a new row."""

    ORIGINS = [("manual", "Manual"), ("paste", "Pasted"), ("import", "Imported"), ("fusion", "AI fusion"),
               ("assembly", "Ordered assembly"), ("copy", "Saved copy"), ("clipboard", "From clipboard"),
               ("edit", "Edit")]
    item = models.ForeignKey(Item, on_delete=models.CASCADE, related_name="revisions")
    number = models.PositiveIntegerField()
    title = models.CharField(max_length=300)
    summary = models.TextField(blank=True)
    body = models.TextField()
    language = models.CharField(max_length=16)
    content_hash = models.CharField(max_length=64, db_index=True)
    origin = models.CharField(max_length=16, choices=ORIGINS, default="manual")
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(default=timezone.now)
    variables = models.JSONField(default=list, blank=True)        # [{name, description, default}]
    protected_terms = models.JSONField(default=list, blank=True)  # literals that must survive AI work
    conditions = models.JSONField(default=list, blank=True)       # applicability conditions
    locked_passages = models.JSONField(default=list, blank=True)  # verbatim passages
    meta = models.JSONField(default=dict, blank=True)             # composition: goal, parts, fusion run id ...

    class Meta:
        unique_together = [("item", "number")]
        ordering = ["item", "-number"]

    def save(self, *args, **kwargs):
        if self.pk and not kwargs.pop("allow_update", False):
            raise ValueError("Revisions are immutable; create a new revision instead.")
        kwargs.pop("allow_update", None)
        self.content_hash = self.compute_hash()
        super().save(*args, **kwargs)

    def compute_hash(self):
        return sha256("\x1f".join([self.title, self.summary, self.body, self.language]))

    def __str__(self):
        return f"{self.item_id} r{self.number}"


class RevisionDependency(models.Model):
    """A composition revision pinned to specific fragment revisions, in order."""

    revision = models.ForeignKey(Revision, on_delete=models.CASCADE, related_name="dependencies")
    depends_on = models.ForeignKey(Revision, on_delete=models.PROTECT, related_name="dependents")
    position = models.PositiveIntegerField()

    class Meta:
        unique_together = [("revision", "position")]
        ordering = ["position"]


class Publication(models.Model):
    """A published snapshot of one revision. Withdrawal sets withdrawn_at; history is kept."""

    item = models.ForeignKey(Item, on_delete=models.CASCADE, related_name="publications")
    revision = models.ForeignKey(Revision, on_delete=models.PROTECT, related_name="publications")
    published_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL,
                                     related_name="+")
    published_at = models.DateTimeField(default=timezone.now)
    withdrawn_at = models.DateTimeField(null=True, blank=True, db_index=True)
    license = models.CharField(max_length=32, choices=LICENSES)
    attribution = models.CharField(max_length=500, blank=True)
    public_fields = models.JSONField(default=dict)

    class Meta:
        indexes = [models.Index(fields=["revision", "withdrawn_at"])]


class Translation(models.Model):
    PENDING, READY, FAILED, REVIEWED, CANCELLED = "pending", "ready", "failed", "human_reviewed", "cancelled"
    STATES = [(PENDING, "Pending"), (READY, "Ready"), (FAILED, "Failed"), (REVIEWED, "Human-reviewed"),
              (CANCELLED, "Cancelled")]
    revision = models.ForeignKey(Revision, on_delete=models.CASCADE, related_name="translations")
    locale = models.CharField(max_length=16)
    state = models.CharField(max_length=16, choices=STATES, default=PENDING, db_index=True)
    title = models.CharField(max_length=300, blank=True)
    summary = models.TextField(blank=True)
    body = models.TextField(blank=True)
    locked = models.BooleanField(default=False)
    supplied_by_import = models.BooleanField(default=False)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    needs_review = models.BooleanField(default=False)
    review_flags = models.JSONField(default=list, blank=True)
    model = models.CharField(max_length=80, blank=True)
    glossary_version = models.PositiveIntegerField(default=0)
    rules_version = models.CharField(max_length=16, blank=True)
    job = models.ForeignKey("jobs.JobRecord", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    error = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    ready_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = [("revision", "locale")]

    @property
    def is_available(self):
        return self.state in (self.READY, self.REVIEWED)


class SourceRecord(models.Model):
    """Provenance of external material, per owner library."""

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="sources")
    platform = models.CharField(max_length=40)
    external_id = models.CharField(max_length=120, blank=True)
    canonical_url = models.URLField(max_length=500, blank=True)
    author = models.CharField(max_length=200, blank=True)
    author_url = models.URLField(max_length=500, blank=True)
    acquisition = models.CharField(max_length=20, choices=[("connector", "Connector"),
                                                           ("manual_paste", "Manual paste"),
                                                           ("url", "URL")])
    imported_at = models.DateTimeField(default=timezone.now)
    license = models.CharField(max_length=32, choices=LICENSES, default="unknown")
    attribution = models.CharField(max_length=500, blank=True)
    redistribution = models.CharField(max_length=16, default="unknown")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["owner", "platform", "external_id"],
                                               condition=~Q(external_id=""), name="uniq_source_per_library")]


class SourceRevision(models.Model):
    source = models.ForeignKey(SourceRecord, on_delete=models.CASCADE, related_name="revisions")
    content_hash = models.CharField(max_length=64)
    revision = models.ForeignKey(Revision, on_delete=models.CASCADE, related_name="+")
    fetched_at = models.DateTimeField(default=timezone.now)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        unique_together = [("source", "content_hash")]


class ImportRequest(models.Model):
    QUEUED, FETCHING, DONE, FAILED, DUPLICATE = "queued", "fetching", "done", "failed", "duplicate"
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="imports")
    url = models.URLField(max_length=500)
    platform = models.CharField(max_length=40, blank=True)
    external_id = models.CharField(max_length=120, blank=True)
    state = models.CharField(max_length=16, default=QUEUED)
    item = models.ForeignKey(Item, null=True, blank=True, on_delete=models.SET_NULL)
    revision = models.ForeignKey(Revision, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    error = models.CharField(max_length=300, blank=True)
    job = models.ForeignKey("jobs.JobRecord", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)


class Suggestion(models.Model):
    KINDS = ["language", "title", "summary", "category", "task_type", "tag", "fragment", "condition", "variable",
             "protected_term", "new_category", "new_tag"]
    PROPOSED, ACCEPTED, EDITED, DISCARDED = "proposed", "accepted", "edited", "discarded"
    revision = models.ForeignKey(Revision, on_delete=models.CASCADE, related_name="suggestions")
    kind = models.CharField(max_length=20)
    value = models.JSONField()
    span_start = models.IntegerField(null=True, blank=True)
    span_end = models.IntegerField(null=True, blank=True)
    state = models.CharField(max_length=16, default=PROPOSED)
    needs_review = models.BooleanField(default=False)  # unfamiliar taxonomy → operator review
    result_item = models.ForeignKey(Item, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    job = models.ForeignKey("jobs.JobRecord", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["kind", "span_start", "id"]

    def passage(self):
        if self.span_start is None or self.span_end is None:
            return ""
        return self.revision.body[self.span_start:self.span_end]


class Report(models.Model):
    item = models.ForeignKey(Item, on_delete=models.CASCADE, related_name="reports")
    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                 related_name="+")
    reason = models.CharField(max_length=40, choices=[("copyright", "Copyright / license"), ("spam", "Spam"),
                                                      ("harmful", "Harmful content"), ("wrong", "Wrong or broken"),
                                                      ("other", "Other")])
    detail = models.TextField(blank=True)
    state = models.CharField(max_length=16, default="open",
                             choices=[("open", "Open"), ("resolved", "Resolved"), ("dismissed", "Dismissed")])
    handled_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)


class GlossaryEntry(models.Model):
    term = models.CharField(max_length=120)
    locale = models.CharField(max_length=16, default="en")
    translations = models.JSONField(default=dict, blank=True)  # {locale: preferred rendering}
    protected = models.BooleanField(default=False, help_text="Never translate (part numbers, identifiers).")
    industry = models.CharField(max_length=64, blank=True)
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        unique_together = [("term", "locale")]
        verbose_name_plural = "glossary entries"


class GlossaryState(models.Model):
    version = models.PositiveIntegerField(default=1)

    @classmethod
    def current(cls):
        return cls.objects.get_or_create(pk=1)[0].version

    @classmethod
    def bump(cls):
        obj, _ = cls.objects.select_for_update().get_or_create(pk=1)
        obj.version += 1
        obj.save()
        return obj.version


class SourceConfig(models.Model):
    """Operator-configured external sources and their network limits."""

    platform = models.CharField(max_length=40, unique=True)
    name = models.CharField(max_length=80)
    enabled = models.BooleanField(default=True)
    connector = models.CharField(max_length=40, default="manual",
                                 help_text="'prompts_chat' for the API connector, 'manual' for paste-only sources")
    allowed_hosts = models.JSONField(default=list)
    api_base = models.URLField(blank=True)
    default_license = models.CharField(max_length=32, choices=LICENSES, default="unknown")
    default_redistribution = models.CharField(max_length=16, default="unknown")
    rate_per_minute = models.PositiveIntegerField(default=30)
    license_note = models.CharField(max_length=300, blank=True)
    verified_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return self.name
