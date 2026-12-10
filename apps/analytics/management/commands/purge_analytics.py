from django.core.management.base import BaseCommand

from apps.analytics.services import purge


class Command(BaseCommand):
    help = ("Apply analytics retention: sessions and events (ANALYTICS_RETENTION_DAYS, 90), request samples "
            "(ANALYTICS_REQUEST_RETENTION_DAYS, 7) and daily aggregates (ANALYTICS_AGGREGATE_RETENTION_DAYS, 396).")

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, help="sessions/events override")
        parser.add_argument("--request-days", type=int)
        parser.add_argument("--aggregate-days", type=int)

    def handle(self, *args, **o):
        out = purge(o["days"], o["request_days"], o["aggregate_days"])
        self.stdout.write(" ".join(f"{k}={v}" for k, v in out.items()))
