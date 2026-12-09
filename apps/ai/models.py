from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils import timezone

TASKS = [("extraction", "Extraction"), ("classification", "Classification"), ("fusion", "Fusion"),
         ("translation", "Translation")]


class ProviderKey(models.Model):
    """Encrypted provider API key (AES-256-GCM, master key from the environment)."""

    provider = models.CharField(max_length=40, default="openai")
    label = models.CharField(max_length=80)
    ciphertext = models.BinaryField()
    nonce = models.BinaryField()
    last4 = models.CharField(max_length=8)
    fingerprint = models.CharField(max_length=16)
    enabled = models.BooleanField(default=True)
    is_active = models.BooleanField(default=False)  # the selected key for its provider
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    rotated_from = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    last_test_at = models.DateTimeField(null=True, blank=True)
    last_test_ok = models.BooleanField(null=True)
    last_test_message = models.CharField(max_length=200, blank=True)

    @property
    def masked(self):
        return f"••••{self.last4}"


class ProviderModel(models.Model):
    """Models verified against the deployed account (filled by provider_check)."""

    provider = models.CharField(max_length=40, default="openai")
    model = models.CharField(max_length=80)
    available = models.BooleanField(default=False)
    supports_structured = models.BooleanField(default=False)
    supports_batch = models.BooleanField(default=False)
    checked_at = models.DateTimeField(null=True, blank=True)
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        unique_together = [("provider", "model")]


class ModelRoute(models.Model):
    task = models.CharField(max_length=20, choices=TASKS, unique=True)
    provider = models.CharField(max_length=40, default="openai")
    model = models.CharField(max_length=80)
    max_output_tokens = models.PositiveIntegerField(default=2000)
    enabled = models.BooleanField(default=True)
    use_batch = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)


class ModelPrice(models.Model):
    """Price snapshot. A change adds a row; charges keep the row they used."""

    provider = models.CharField(max_length=40, default="openai")
    model = models.CharField(max_length=80, db_index=True)
    input_per_mtok = models.DecimalField(max_digits=10, decimal_places=4)
    output_per_mtok = models.DecimalField(max_digits=10, decimal_places=4)
    batch_discount = models.DecimalField(max_digits=4, decimal_places=2, default=Decimal("0.50"))
    effective_from = models.DateTimeField(default=timezone.now)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")

    class Meta:
        ordering = ["model", "-effective_from"]

    @classmethod
    def current(cls, provider, model):
        return (cls.objects.filter(provider=provider, model=model, effective_from__lte=timezone.now())
                .order_by("-effective_from", "-id").first())

    def cost(self, input_tokens, output_tokens, batch=False):
        c = (Decimal(input_tokens) * self.input_per_mtok + Decimal(output_tokens) * self.output_per_mtok) / Decimal(
            1_000_000)
        if batch:
            c *= self.batch_discount
        return c.quantize(Decimal("0.000001"))


class BudgetPeriod(models.Model):
    period = models.CharField(max_length=7, unique=True)  # YYYY-MM
    limit_usd = models.DecimalField(max_digits=10, decimal_places=2)
    settled_usd = models.DecimalField(max_digits=12, decimal_places=6, default=Decimal("0"))
    reserved_usd = models.DecimalField(max_digits=12, decimal_places=6, default=Decimal("0"))

    @property
    def available_usd(self):
        return max(Decimal("0"), self.limit_usd - self.settled_usd - self.reserved_usd)


class Reservation(models.Model):
    RESERVED, SETTLED, RELEASED, AMBIGUOUS = "reserved", "settled", "released", "ambiguous"
    period = models.ForeignKey(BudgetPeriod, on_delete=models.PROTECT, related_name="reservations")
    job = models.ForeignKey("jobs.JobRecord", null=True, on_delete=models.SET_NULL, related_name="reservations")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                             related_name="+")
    pool = models.CharField(max_length=16, default="user")  # user | guest | system
    task = models.CharField(max_length=20, choices=TASKS)
    provider = models.CharField(max_length=40)
    model = models.CharField(max_length=80)
    price = models.ForeignKey(ModelPrice, on_delete=models.PROTECT, related_name="+")
    price_snapshot = models.JSONField(default=dict)
    batch = models.BooleanField(default=False)
    estimated_usd = models.DecimalField(max_digits=12, decimal_places=6)
    actual_usd = models.DecimalField(max_digits=12, decimal_places=6, null=True, blank=True)
    input_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    retries = models.PositiveIntegerField(default=0)
    state = models.CharField(max_length=16, default=RESERVED, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    settled_at = models.DateTimeField(null=True, blank=True)


class GuestUsage(models.Model):
    """Guest AI-fusion allowance per anonymous session and per UTC day."""

    session_key = models.CharField(max_length=64)
    day = models.DateField()
    ip = models.GenericIPAddressField(null=True, blank=True)
    count = models.PositiveIntegerField(default=0)

    class Meta:
        unique_together = [("session_key", "day")]
