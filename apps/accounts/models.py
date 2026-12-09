from django.contrib.auth.models import AbstractUser
from django.db import models

from prthub import launch


def language_choices():
    return [(code, name) for _, code, name, _ in launch.LAUNCH_LOCALES] + sorted(
        launch.EXTRA_CONTENT_LANGUAGES.items())


class User(AbstractUser):
    ROLE_USER, ROLE_OPERATOR, ROLE_ADMIN = "user", "operator", "admin"
    ROLES = [(ROLE_USER, "User"), (ROLE_OPERATOR, "Content operator"), (ROLE_ADMIN, "Site administrator")]

    email = models.EmailField(blank=True)
    email_verified = models.BooleanField(default=False)
    role = models.CharField(max_length=16, choices=ROLES, default=ROLE_USER, db_index=True)
    suspended_at = models.DateTimeField(null=True, blank=True)
    suspended_reason = models.CharField(max_length=200, blank=True)
    # quotas: null means "use site default"
    daily_ai_jobs = models.PositiveIntegerField(null=True, blank=True)
    monthly_ai_usd = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    # three independent language preferences
    authoring_language = models.CharField(max_length=16, default="en", choices=language_choices)
    ui_locale = models.CharField(max_length=16, default="", blank=True)
    content_language = models.CharField(max_length=16, default="", blank=True)

    def save(self, *args, **kwargs):
        self.is_staff = self.role in (self.ROLE_OPERATOR, self.ROLE_ADMIN) or self.is_superuser
        super().save(*args, **kwargs)
