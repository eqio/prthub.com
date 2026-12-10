import datetime as dt

from django.core.management.base import BaseCommand
from django.utils.dateparse import parse_date

from apps.analytics import metrics


class Command(BaseCommand):
    help = ("Recompute daily analytics rollups (reporting timezone). Default: yesterday and today, which also picks up "
            "late events. Re-running a day replaces its rows, so backfills and replays are safe.")

    def add_arguments(self, parser):
        parser.add_argument("--from", dest="first", help="YYYY-MM-DD")
        parser.add_argument("--to", dest="last", help="YYYY-MM-DD (inclusive)")

    def handle(self, *args, **o):
        t = metrics.today()
        first = parse_date(o["first"]) if o["first"] else t - dt.timedelta(days=1)
        last = parse_date(o["last"]) if o["last"] else t
        d = first
        while d <= last:
            n = metrics.rollup_day(d)
            self.stdout.write(f"{d}: {n} rows")
            d += dt.timedelta(days=1)
