from rest_framework import serializers

from dr_saadat.apps.audit.models import AuditEvent


class AuditEventSerializer(serializers.ModelSerializer):
    actor_id = serializers.IntegerField(read_only=True, allow_null=True)
    actor_username = serializers.SerializerMethodField()

    class Meta:
        model = AuditEvent
        fields = [
            "event_id",
            "tracking_code",
            "actor_id",
            "actor_username",
            "action",
            "module",
            "object_type",
            "object_id",
            "occurred_at",
            "before_data",
            "after_data",
            "description",
            "outcome",
            "request_id",
        ]
        read_only_fields = fields

    def get_actor_username(self, obj: AuditEvent) -> str | None:
        actor = obj.actor
        return actor.get_username() if actor is not None else None


class AuditEventPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = AuditEventSerializer(many=True)
