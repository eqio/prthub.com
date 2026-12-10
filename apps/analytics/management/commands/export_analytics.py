import json
import sys

from django.core.management.base import BaseCommand
from django.utils import timezone
from django.utils.dateparse import parse_date

from apps.analytics.services import export_rows


class Command(BaseCommand):
    help = "Export usage sessions (requests + events) as JSON Lines, one session per line."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=7, help="sessions started in the last N days")
        parser.add_argument("--since", help="YYYY-MM-DD (overrides --days)")
        parser.add_argument("--until", help="YYYY-MM-DD, exclusive")
        parser.add_argument("--bots", action="store_true", help="include bot, staff, synthetic and internal traffic")
        parser.add_argument("-o", "--output", help="file path (default: stdout)")

    def handle(self, *args, **o):
        tz = timezone.get_current_timezone()
        since = (timezone.make_aware(timezone.datetime.combine(parse_date(o["since"]), timezone.datetime.min.time()), tz)
                 if o["since"] else timezone.now() - timezone.timedelta(days=o["days"]))
        until = (timezone.make_aware(timezone.datetime.combine(parse_date(o["until"]), timezone.datetime.min.time()), tz)
                 if o["until"] else None)
        out = open(o["output"], "w", encoding="utf-8") if o["output"] else sys.stdout
        n = 0
        for row in export_rows(since, until, traffic=None if o["bots"] else ("human",)):
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
            n += 1
        if o["output"]:
            out.close()
        self.stderr.write(f"exported {n} sessions")
