from django.conf import settings
from django.core.management.base import BaseCommand

from apps.analytics.services import purge


class Command(BaseCommand):
    help = "Delete usage sessions (and their requests/events) older than the retention period."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=settings.ANALYTICS_RETENTION_DAYS)

    def handle(self, *args, **o):
        s, e = purge(o["days"])
        self.stdout.write(f"deleted {s} rows from sessions (incl. cascades) and {e} unattributed events")
