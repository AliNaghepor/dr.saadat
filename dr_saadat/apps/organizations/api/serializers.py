from rest_framework import serializers

from dr_saadat.apps.core.api.serializers import StrictModelSerializer

from dr_saadat.apps.organizations.models import Organization


class OrganizationSerializer(StrictModelSerializer):
    patient_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Organization
        fields = [
            "id",
            "name",
            "code",
            "phone",
            "address",
            "contact_person",
            "notes",
            "is_active",
            "patient_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "patient_count", "created_at", "updated_at"]

    def validate_name(self, value: str) -> str:
        value = value.strip()
        duplicates = Organization.objects.filter(name__iexact=value)
        if self.instance:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if not value or duplicates.exists():
            raise serializers.ValidationError(
                "An organization with this name already exists or the name is blank."
            )
        return value

    def validate_code(self, value: str) -> str:
        value = value.strip()
        if value:
            duplicates = Organization.objects.filter(code=value)
            if self.instance:
                duplicates = duplicates.exclude(pk=self.instance.pk)
            if duplicates.exists():
                raise serializers.ValidationError("This organization code is already in use.")
        return value
