from rest_framework import serializers

from .models import AuditEvent


class AuditEventSerializer(serializers.ModelSerializer):
    actor = serializers.SerializerMethodField()

    class Meta:
        model = AuditEvent
        fields = ["id", "created_at", "actor", "action", "target_type", "target_id", "target_label", "changes", "ip"]
        read_only_fields = fields

    def get_actor(self, event: AuditEvent) -> dict | None:
        if event.actor is None and not event.actor_label:
            return None
        name = event.actor.display_name if event.actor else ""
        return {"name": name, "email": event.actor_label}
