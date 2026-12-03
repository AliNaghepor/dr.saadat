"""Staff directory API serialization and validation."""

from typing import Any

from django.contrib.auth import get_user_model
from rest_framework import serializers

from dr_saadat.apps.core.api.serializers import StrictModelSerializer
from dr_saadat.apps.workforce.models import StaffMember


class StaffMemberSerializer(StrictModelSerializer):
    linked_user = serializers.PrimaryKeyRelatedField(
        queryset=get_user_model().objects.all(),
        required=False,
        allow_null=True,
        validators=[],
    )

    class Meta:
        model = StaffMember
        fields = [
            "id",
            "full_name",
            "phone",
            "mobile",
            "position_code",
            "status",
            "start_date",
            "end_date",
            "linked_user",
            "notes",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_full_name(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Staff member name is required.")
        return value

    def validate_position_code(self, value: str) -> str:
        value = value.strip().lower()
        if not value:
            raise serializers.ValidationError("Operational position is required.")
        return value

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        start_date = attrs.get("start_date", getattr(self.instance, "start_date", None))
        end_date = attrs.get("end_date", getattr(self.instance, "end_date", None))
        if start_date and end_date and end_date < start_date:
            raise serializers.ValidationError(
                {"end_date": "End date cannot be earlier than start date."}
            )
        return attrs
