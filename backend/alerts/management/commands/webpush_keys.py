"""Make a VAPID key pair for browser push notifications."""

from __future__ import annotations

from django.core.management.base import BaseCommand

from alerts import push


class Command(BaseCommand):
    help = "Print a new VAPID private key for WEBPUSH_VAPID_PRIVATE_KEY, and its public key."

    def handle(self, *args, **options):
        private = push.new_private_key()
        public = push.public_from(private)
        self.stdout.write(f"WEBPUSH_VAPID_PRIVATE_KEY={private}")
        self.stdout.write(f"# public key (served at /api/push/config): {public}")
        self.stdout.write(
            "# Keep the private key secret and stable: a new key makes every browser turn notifications on again."
        )
