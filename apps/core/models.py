from decimal import Decimal

from django.conf import settings
from django.db import models

from prthub import launch


class SiteSettings(models.Model):
    """Singleton row holding operator-adjustable launch values (defaults from prthub.launch)."""

    monthly_budget_usd = models.DecimalField(max_digits=10, decimal_places=2, default=launch.MONTHLY_AI_BUDGET_USD)
    retry_reserve_pct = models.DecimalField(max_digits=5, decimal_places=2, default=launch.RETRY_RESERVE_PCT)
    guest_fusion_allowance = models.PositiveIntegerField(default=launch.GUEST_FUSION_ALLOWANCE_PER_SESSION)
    guest_daily_quota = models.PositiveIntegerField(default=launch.GUEST_DAILY_SITE_QUOTA)
    guest_rate_per_ip_hour = models.PositiveIntegerField(default=launch.GUEST_RATE_LIMIT_PER_IP_PER_HOUR)
    user_daily_ai_jobs = models.PositiveIntegerField(default=launch.USER_DAILY_AI_JOBS_DEFAULT)
    publication_policy = models.CharField(
        max_length=32,
        default=launch.PUBLICATION_POLICY,
        choices=[("author_confirmed", "Author-confirmed"), ("pre_moderation", "Pre-publication moderation")],
    )
    paid_ai_enabled = models.BooleanField(default=True)
    # capacity estimator assumptions (operator-editable)
    capacity_assumptions = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "site settings"

    @classmethod
    def get(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    @property
    def moderation_enabled(self):
        return self.publication_policy == "pre_moderation"


class AuditLog(models.Model):
    """Who changed what, when and with what result. Never stores secrets or private bodies."""

    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                              related_name="+")
    action = models.CharField(max_length=80, db_index=True)
    target_type = models.CharField(max_length=40, blank=True, db_index=True)
    target_id = models.CharField(max_length=64, blank=True, db_index=True)
    result = models.CharField(max_length=16, default="ok")
    detail = models.JSONField(default=dict, blank=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]


def zero():
    return Decimal("0")
