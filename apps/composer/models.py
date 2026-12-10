from django.conf import settings
from django.db import models


class ComposerDraft(models.Model):
    """The working composition. Guests own a draft through their session; it moves to the user on sign-in."""

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE,
                              related_name="composer_drafts")
    session_key = models.CharField(max_length=64, blank=True, db_index=True)
    item = models.OneToOneField("library.Item", null=True, blank=True, on_delete=models.SET_NULL,
                                related_name="composer_draft")
    title = models.CharField(max_length=300, blank=True)
    goal = models.TextField(blank=True)
    variables = models.JSONField(default=list, blank=True)  # [{name, description, default}] — never per-use values
    fused_text = models.TextField(blank=True)               # editable accepted fusion result
    fusion_run = models.ForeignKey("FusionRun", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    favorite = models.BooleanField(default=False)
    share_token = models.CharField(max_length=40, blank=True, db_index=True)  # empty = not shared
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class ComposerPart(models.Model):
    FRAGMENT, TEXT = "fragment", "text"
    draft = models.ForeignKey(ComposerDraft, on_delete=models.CASCADE, related_name="parts")
    position = models.PositiveIntegerField()
    kind = models.CharField(max_length=16, choices=[(FRAGMENT, "Fragment"), (TEXT, "Own text")])
    revision = models.ForeignKey("library.Revision", null=True, blank=True, on_delete=models.PROTECT,
                                 related_name="+")
    text = models.TextField(blank=True)
    keep_verbatim = models.BooleanField(default=False)
    # Content language the visitor added it in (a ready translation of the revision, or its original). Empty = original.
    lang = models.CharField(max_length=16, blank=True, default="", db_default="")  # db_default: old code can still insert

    class Meta:
        ordering = ["position", "id"]

    @property
    def display_title(self):
        from .services import part_title
        return part_title(self)

    @property
    def display_body(self):
        from .services import part_text
        return part_text(self)


class FusionRun(models.Model):
    QUEUED, RUNNING, NEEDS_CHOICE, READY, FAILED, CANCELLED = (
        "queued", "running", "needs_choice", "ready", "failed", "cancelled")
    draft = models.ForeignKey(ComposerDraft, null=True, on_delete=models.SET_NULL, related_name="runs")
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                              related_name="+")
    guest_key = models.CharField(max_length=64, blank=True)
    fingerprint = models.CharField(max_length=64, db_index=True)
    request_identity = models.CharField(max_length=64, unique=True)
    ordered_revision_ids = models.JSONField(default=list)
    authored_text = models.JSONField(default=list)
    goal = models.TextField(blank=True)
    locked_clauses = models.JSONField(default=list)
    # Output languages, native first: [ui_locale, "en"] for non-English interfaces, ["en"] otherwise.
    languages = models.JSONField(default=list, blank=True)
    conflict_choices = models.JSONField(default=dict, blank=True)
    conflicts = models.JSONField(default=list, blank=True)
    model = models.CharField(max_length=80, blank=True)
    state = models.CharField(max_length=16, default=QUEUED)
    result_text = models.TextField(blank=True)
    validation = models.JSONField(default=dict, blank=True)
    error = models.CharField(max_length=300, blank=True)
    job = models.ForeignKey("jobs.JobRecord", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
