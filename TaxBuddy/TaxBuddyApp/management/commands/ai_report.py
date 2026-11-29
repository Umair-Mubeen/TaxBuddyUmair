"""
python manage.py ai_report            # last 7 days
python manage.py ai_report --days 30

Weekly TaxBuddy Umair AI report: usage, cost, 👍/👎, unconfirmed citations,
routing and the Golden Set score trend. The same report is in admin:
AI usage -> "Weekly report".
"""
from django.core.management.base import BaseCommand

from TaxBuddyApp import ai_report


class Command(BaseCommand):
    help = "TaxBuddy Umair AI weekly report"

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=7)

    def handle(self, *args, **o):
        self.stdout.write(ai_report.as_text(ai_report.build(o["days"])))
