"""Activity logging for the CRUD viewsets under /api/orgs/<id>/."""

from __future__ import annotations

from typing import ClassVar

from django.db import transaction

from . import services


class AuditedMixin:
    """Records "<audit_name>.created / .updated / .deleted" for an OrgScopedViewSet.

    Subclasses add fields to every create through `create_extra()` and delete through
    `delete_instance()`, instead of overriding perform_*, so no path skips the log.
    """

    audit_name: ClassVar[str]
    audit_fields: ClassVar[tuple[str, ...]]

    def audit_label(self, instance) -> str:
        return str(instance)

    def audit(self, verb: str, instance, changes: dict | None = None, label: str = "") -> None:
        services.record(
            self.org,
            f"{self.audit_name}.{verb}",
            target=instance,
            label=label or self.audit_label(instance),
            changes=changes,
            request=self.request,
        )

    def create_extra(self) -> dict:
        return {}

    def delete_instance(self, instance) -> None:
        instance.delete()

    def perform_create(self, serializer) -> None:
        with transaction.atomic():
            serializer.save(organization=self.org, **self.create_extra())
            self.audit("created", serializer.instance)

    def perform_update(self, serializer) -> None:
        before = services.snapshot(serializer.instance, self.audit_fields)
        with transaction.atomic():
            serializer.save()
            changes = services.diff(before, services.snapshot(serializer.instance, self.audit_fields))
            if changes:
                self.audit("updated", serializer.instance, changes)

    def perform_destroy(self, instance) -> None:
        label, pk = self.audit_label(instance), instance.pk
        with transaction.atomic():
            self.delete_instance(instance)
            instance.pk = pk  # Django clears it on delete; the log keeps the id
            self.audit("deleted", instance, label=label)
