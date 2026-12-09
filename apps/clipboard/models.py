from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.db import models

from apps.core.utils import first_line_title


class ClipEntry(models.Model):
    """Private clipboard entry. Body is stored byte-exact (tabs, indentation, line breaks)."""

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="clips")
    title = models.CharField(max_length=200, blank=True)
    body = models.TextField()
    pinned = models.BooleanField(default=False)
    tags = ArrayField(models.CharField(max_length=40), default=list, blank=True)
    converted_item = models.ForeignKey("library.Item", null=True, blank=True, on_delete=models.SET_NULL,
                                       related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-pinned", "-updated_at"]

    def save(self, *args, **kwargs):
        if not self.title.strip():
            self.title = first_line_title(self.body) or "Untitled"
        super().save(*args, **kwargs)
