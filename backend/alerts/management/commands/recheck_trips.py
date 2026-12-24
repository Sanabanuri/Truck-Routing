"""Re-check the weather on every trip that is due: `manage.py recheck_trips`.

The same as the hourly Celery beat job, for hosts that run cron instead of a
beat process. Runs inline, one trip after another.
"""

from django.core.management.base import BaseCommand

from alerts.services import due_trips
from alerts.tasks import MAX_PER_RUN, recheck_trip
from routing.providers import ProviderError


class Command(BaseCommand):
    help = "Re-plan trips whose weather is due for a check, and raise alerts where the risk changed."

    def handle(self, *args, **options) -> None:
        ids = [str(pk) for pk in due_trips().values_list("pk", flat=True)[:MAX_PER_RUN]]
        planned = failed = 0
        for trip_id in ids:
            try:
                planned += bool(recheck_trip.run(trip_id))
            except ProviderError as exc:
                failed += 1
                self.stderr.write(f"trip {trip_id}: {exc}")
        self.stdout.write(f"{len(ids)} due, {planned} re-checked, {failed} failed")
