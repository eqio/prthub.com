from django.conf import settings
from django.db import models


class JobRecord(models.Model):
    """Ledger for every background job. Written in the same transaction as the change that caused it."""

    KINDS = [("extract", "Extraction + classification"), ("classify", "Classification"), ("fuse", "Fusion"),
             ("translate", "Translation"), ("translate_batch", "Translation batch"), ("import", "Import"),
             ("reconcile", "Reconciliation")]
    QUEUED, RUNNING, SUBMITTED, SUCCEEDED, FAILED, CANCELLED, AMBIGUOUS, SKIPPED = (
        "queued", "running", "submitted", "succeeded", "failed", "cancelled", "ambiguous", "skipped")
    STATES = [(s, s) for s in (QUEUED, RUNNING, SUBMITTED, SUCCEEDED, FAILED, CANCELLED, AMBIGUOUS, SKIPPED)]
    PRIORITY_INTERACTIVE, PRIORITY_BACKFILL = 100, 0

    kind = models.CharField(max_length=20, choices=KINDS, db_index=True)
    state = models.CharField(max_length=16, choices=STATES, default=QUEUED, db_index=True)
    priority = models.IntegerField(default=PRIORITY_INTERACTIVE)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                              related_name="+")
    guest_key = models.CharField(max_length=64, blank=True)
    revision = models.ForeignKey("library.Revision", null=True, blank=True, on_delete=models.SET_NULL,
                                 related_name="+")
    target_locale = models.CharField(max_length=16, blank=True)
    rules_version = models.CharField(max_length=16, blank=True)
    fingerprint = models.CharField(max_length=64, unique=True)   # dedupes accidental repeats
    request_identity = models.CharField(max_length=64, blank=True)
    attempts = models.PositiveIntegerField(default=0)
    max_attempts = models.PositiveIntegerField(default=3)
    provider = models.CharField(max_length=40, blank=True)
    model = models.CharField(max_length=80, blank=True)
    provider_request_id = models.CharField(max_length=120, blank=True, db_index=True)
    batch = models.ForeignKey("ProviderBatch", null=True, blank=True, on_delete=models.SET_NULL,
                              related_name="jobs")
    custom_id = models.CharField(max_length=120, blank=True, db_index=True)
    procrastinate_id = models.BigIntegerField(null=True, blank=True)
    payload = models.JSONField(default=dict, blank=True)  # ids and options only — no private text
    result = models.JSONField(default=dict, blank=True)
    error = models.CharField(max_length=300, blank=True)
    cancel_reason = models.CharField(max_length=120, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["state", "kind"])]

    @property
    def is_open(self):
        return self.state in (self.QUEUED, self.RUNNING, self.SUBMITTED, self.AMBIGUOUS)


class ProviderBatch(models.Model):
    provider = models.CharField(max_length=40)
    model = models.CharField(max_length=80)
    provider_batch_id = models.CharField(max_length=120, blank=True, db_index=True)
    input_file_id = models.CharField(max_length=120, blank=True)
    output_file_id = models.CharField(max_length=120, blank=True)
    error_file_id = models.CharField(max_length=120, blank=True)
    state = models.CharField(max_length=24, default="preparing")
    item_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    completed_at = models.DateTimeField(null=True, blank=True)
