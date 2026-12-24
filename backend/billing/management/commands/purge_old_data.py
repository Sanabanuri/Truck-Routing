"""Delete what we no longer need to keep: `manage.py purge_old_data [--dry-run]`.

Celery beat runs the same purge daily. Periods come from RETENTION_DAYS; invoices are kept (tax records).
"""

from django.conf import settings
from django.core.management.base import BaseCommand

from billing.retention import purge


class Command(BaseCommand):
    help = "Delete old alerts, activity and payment-gateway messages, as RETENTION_DAYS says."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--dry-run", action="store_true", help="Count what would go; delete nothing.")

    def handle(self, *args, **options) -> None:
        dry_run = options["dry_run"]
        for name, count in purge(dry_run=dry_run).items():
            verb = "would delete" if dry_run else "deleted"
            self.stdout.write(f"{name}: {verb} {count} older than {settings.RETENTION_DAYS[name]} days")
