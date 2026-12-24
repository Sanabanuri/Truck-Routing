"""Send the morning digests that are due now: for a cron job where there is no Celery beat."""

from __future__ import annotations

from django.core.management.base import BaseCommand

from alerts import digest


class Command(BaseCommand):
    help = "Send the morning digest to companies whose digest hour (DIGEST_HOUR, local time) it is. Run hourly."

    def handle(self, *args, **options):
        orgs = digest.due()
        people = sum(digest.send(org) for org in orgs)
        self.stdout.write(f"{len(orgs)} compan{'y' if len(orgs) == 1 else 'ies'} due, {people} digest(s) sent")
