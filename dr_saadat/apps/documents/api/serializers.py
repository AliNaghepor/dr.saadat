from rest_framework import serializers

from dr_saadat.apps.documents.models import PatientDocument


class PatientDocumentUploadSerializer(serializers.Serializer):
    file = serializers.FileField()
    category = serializers.ChoiceField(choices=PatientDocument.Category.choices, default="other")
    source_type = serializers.ChoiceField(choices=PatientDocument.SourceType.choices)
    source_id = serializers.UUIDField(required=False, allow_null=True)


class PatientDocumentReadSerializer(serializers.ModelSerializer):
    uploaded_by_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = PatientDocument
        fields: tuple[str, ...] = (
            "id",
            "source_type",
            "source_id",
            "category",
            "original_filename",
            "content_type",
            "size_bytes",
            "sha256",
            "scan_status",
            "uploaded_by_id",
            "uploaded_at",
        )
        read_only_fields = fields


class PatientDocumentUploadResultSerializer(PatientDocumentReadSerializer):
    tracking_code = serializers.CharField(read_only=True)

    class Meta(PatientDocumentReadSerializer.Meta):
        fields: tuple[str, ...] = (*PatientDocumentReadSerializer.Meta.fields, "tracking_code")


class PatientDocumentPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = PatientDocumentReadSerializer(many=True)
