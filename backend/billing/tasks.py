from celery import shared_task

from .retention import purge


@shared_task(name="billing.purge_old_data")
def purge_old_data() -> dict[str, int]:
    return purge()
