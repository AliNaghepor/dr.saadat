"""Strict API serializers for treatment sessions and the dental chart."""

from decimal import Decimal
from typing import Any

from django.utils import timezone
from rest_framework import serializers

from dr_saadat.apps.core.api.serializers import StrictSerializer
from dr_saadat.apps.identity.application_reception import is_reception
from dr_saadat.apps.treatments.models import (
    DentalNotationPreference,
    PatientToothStatus,
    PatientToothStatusHistory,
    PatientToothSurfaceStatus,
    PatientToothSurfaceStatusHistory,
    Tooth,
    TreatmentItem,
    TreatmentItemHistory,
    TreatmentItemTooth,
    TreatmentSession,
    TreatmentSessionHistory,
)


class TreatmentSessionCreateSerializer(StrictSerializer):
    patient_id = serializers.UUIDField()
    appointment_id = serializers.UUIDField(required=False, allow_null=True)
    session_date = serializers.DateField(required=False)
    note = serializers.CharField(required=False, allow_blank=True, max_length=4000)


class TreatmentSessionUpdateSerializer(StrictSerializer):
    status = serializers.ChoiceField(choices=TreatmentSession.Status.choices, required=False)
    note = serializers.CharField(required=False, allow_blank=True, max_length=4000)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if not attrs:
            raise serializers.ValidationError("At least one field is required.")
        return attrs


class TreatmentToothLinkInputSerializer(StrictSerializer):
    fdi_code = serializers.RegexField(regex=r"^[1-8][1-8]$", min_length=2, max_length=2)
    surfaces = serializers.ListField(
        child=serializers.ChoiceField(choices=TreatmentItemTooth.Surface.choices),
        required=False,
        allow_empty=True,
    )
    note = serializers.CharField(required=False, allow_blank=True, max_length=250)


class TreatmentItemCreateSerializer(StrictSerializer):
    primary_insurer_tariff_item_id = serializers.UUIDField(required=False, allow_null=True)
    tariff_reference_id = serializers.UUIDField(required=False, allow_null=True)
    insurance_alternative_mapping_id = serializers.UUIDField(required=False, allow_null=True)
    insurance_alternative_tariff_item_id = serializers.UUIDField(required=False, allow_null=True)
    treatment_name_snapshot = serializers.CharField(max_length=250, required=False)
    treatment_code_snapshot = serializers.CharField(required=False, allow_blank=True, max_length=64)
    treatment_price_snapshot = serializers.DecimalField(
        max_digits=14, decimal_places=2, min_value=Decimal("0"), required=False
    )
    insurance_letter_id = serializers.UUIDField(required=False, allow_null=True)
    insurance_referral_id = serializers.UUIDField(required=False, allow_null=True)
    confirm_referral_cap_overflow = serializers.BooleanField(required=False, default=False)
    insurance_only = serializers.BooleanField(required=False, default=False)
    hidden_from_reception = serializers.BooleanField(required=False)
    insurance_letter_snapshot = serializers.JSONField(required=False)
    doctor_id = serializers.UUIDField()
    assistant_user_id = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    discount_amount = serializers.DecimalField(
        max_digits=14, decimal_places=2, min_value=Decimal("0"), required=False
    )
    discount_reason = serializers.CharField(required=False, allow_blank=True, max_length=250)
    insurance_share = serializers.DecimalField(
        max_digits=14, decimal_places=2, min_value=Decimal("0"), required=False
    )
    patient_share = serializers.DecimalField(
        max_digits=14, decimal_places=2, min_value=Decimal("0"), required=False
    )
    note = serializers.CharField(required=False, allow_blank=True, max_length=4000)
    tooth_links = TreatmentToothLinkInputSerializer(many=True, required=False)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        tariff_reference_id = attrs.get("tariff_reference_id")
        primary_insurer_tariff_item_id = attrs.get("primary_insurer_tariff_item_id")
        if tariff_reference_id is not None and primary_insurer_tariff_item_id is not None:
            raise serializers.ValidationError(
                {"primary_insurer_tariff_item_id": "Choose only one primary tariff source."}
            )
        has_primary_tariff = (
            tariff_reference_id is not None or primary_insurer_tariff_item_id is not None
        )
        referral_id = attrs.get("insurance_referral_id")
        if attrs.get("insurance_only", False) and referral_id is None:
            raise serializers.ValidationError(
                {"insurance_only": "Insurance-only treatment requires an insurance referral."}
            )
        if attrs.get("insurance_only", False) and (
            attrs.get("discount_amount", Decimal("0")) != 0
            or attrs.get("discount_reason", "").strip()
        ):
            raise serializers.ValidationError(
                {"discount_amount": "Insurance-only treatment cannot include a patient discount."}
            )
        if referral_id is not None and ("insurance_share" in attrs or "patient_share" in attrs):
            raise serializers.ValidationError(
                "Referral-backed shares are calculated by the server."
            )
        if attrs.get("insurance_alternative_mapping_id") is not None:
            raise serializers.ValidationError(
                {
                    "insurance_alternative_mapping_id": (
                        "Use insurance_alternative_tariff_item_id from the active insurer tariff."
                    )
                }
            )
        if (
            attrs.get("insurance_alternative_mapping_id") is not None
            or attrs.get("insurance_alternative_tariff_item_id") is not None
        ) and referral_id is None:
            raise serializers.ValidationError(
                {
                    "insurance_alternative_mapping_id": (
                        "A replacement insurance service requires an insurance referral (Mode C)."
                    )
                }
            )
        if (
            attrs.get("insurance_alternative_mapping_id") is not None
            and attrs.get("insurance_alternative_tariff_item_id") is not None
        ):
            raise serializers.ValidationError(
                "Select either an insurance mapping or an insurer tariff item, not both."
            )
        if not has_primary_tariff:
            missing = {
                field: "This field is required for a manual treatment."
                for field in ("treatment_name_snapshot", "treatment_price_snapshot")
                if field not in attrs
            }
            if missing:
                raise serializers.ValidationError(missing)
            price = attrs["treatment_price_snapshot"]
        else:
            price = attrs.get("treatment_price_snapshot", Decimal("0"))
        discount = attrs.get("discount_amount", Decimal("0"))
        discount_reason = attrs.get("discount_reason", "")
        insurance_share = attrs.get("insurance_share", Decimal("0"))
        if not has_primary_tariff and discount > price:
            raise serializers.ValidationError(
                {"discount_amount": "Discount cannot exceed the treatment price."}
            )
        if discount > 0 and not discount_reason.strip():
            raise serializers.ValidationError(
                {"discount_reason": "A reason is required when a discount is applied."}
            )
        if not has_primary_tariff:
            net_price = price - discount
            if referral_id is not None:
                attrs["insurance_share"] = Decimal("0")
                attrs["patient_share"] = net_price
            else:
                patient_share = attrs.get("patient_share", net_price - insurance_share)
                attrs["patient_share"] = patient_share
                if patient_share < 0 or insurance_share + patient_share != net_price:
                    raise serializers.ValidationError(
                        "Insurance and patient shares must equal the net treatment price."
                    )
        if (
            attrs.get("insurance_alternative_mapping_id")
            or attrs.get("insurance_alternative_tariff_item_id")
        ) and not has_primary_tariff:
            raise serializers.ValidationError(
                {"insurance_alternative_mapping_id": "An insurance mapping requires a tariff."}
            )

        letter_id = attrs.get("insurance_letter_id")
        letter_snapshot = attrs.get("insurance_letter_snapshot", {})
        if referral_id is not None and (letter_id is not None or letter_snapshot):
            raise serializers.ValidationError(
                {
                    "insurance_referral_id": (
                        "Use the referral identifier instead of a legacy letter snapshot."
                    )
                }
            )
        if referral_id is None and (letter_id is not None or letter_snapshot):
            raise serializers.ValidationError(
                {
                    "insurance_referral_id": (
                        "New treatments must reference a registered insurance referral."
                    )
                }
            )
        if not isinstance(letter_snapshot, dict):
            raise serializers.ValidationError(
                {"insurance_letter_snapshot": "The insurance letter snapshot must be an object."}
            )
        if letter_id is not None and not letter_snapshot:
            raise serializers.ValidationError(
                {"insurance_letter_snapshot": "An insurance letter requires a snapshot."}
            )
        if letter_id is None and letter_snapshot:
            raise serializers.ValidationError(
                {"insurance_letter_id": "An insurance letter snapshot requires its identifier."}
            )

        tooth_links = attrs.get("tooth_links", [])
        codes = [link["fdi_code"] for link in tooth_links]
        if len(codes) != len(set(codes)):
            raise serializers.ValidationError(
                {"tooth_links": "A tooth may appear only once in a treatment item."}
            )
        for link in tooth_links:
            surfaces = link.get("surfaces", [])
            if len(surfaces) != len(set(surfaces)):
                raise serializers.ValidationError(
                    {"tooth_links": "A surface may appear only once for a tooth."}
                )
        return attrs


class TreatmentSessionWithInitialItemSerializer(TreatmentSessionCreateSerializer):
    initial_item = TreatmentItemCreateSerializer(required=False)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        item = attrs.get("initial_item")
        if item is None:
            return attrs
        if len(item.get("tooth_links", ())) != 1:
            raise serializers.ValidationError(
                {"initial_item": {"tooth_links": "برای هر درمان فقط یک دندان انتخاب کنید."}}
            )
        # Direct treatment registration always belongs to today's clinic workday.
        # Older flows and already stored multi-tooth rows are not changed.
        today = timezone.localdate()
        if attrs.get("session_date", today) != today:
            raise serializers.ValidationError(
                {"session_date": "تاریخ ثبت درمان به‌صورت خودکار و بر اساس تاریخ مطب تعیین می‌شود."}
            )
        attrs["session_date"] = today
        return attrs


class TreatmentItemUpdateSerializer(StrictSerializer):
    status = serializers.ChoiceField(choices=TreatmentItem.Status.choices, required=False)
    doctor_id = serializers.UUIDField(required=False)
    assistant_user_id = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    discount_amount = serializers.DecimalField(
        max_digits=14, decimal_places=2, min_value=Decimal("0"), required=False
    )
    discount_reason = serializers.CharField(required=False, allow_blank=True, max_length=250)
    insurance_share = serializers.DecimalField(
        max_digits=14, decimal_places=2, min_value=Decimal("0"), required=False
    )
    patient_share = serializers.DecimalField(
        max_digits=14, decimal_places=2, min_value=Decimal("0"), required=False
    )
    confirm_referral_cap_overflow = serializers.BooleanField(required=False, default=False)
    insurance_only = serializers.BooleanField(required=False)
    hidden_from_reception = serializers.BooleanField(required=False)
    note = serializers.CharField(required=False, allow_blank=True, max_length=4000)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if not attrs:
            raise serializers.ValidationError("At least one field is required.")
        instance = self.instance
        if not isinstance(instance, TreatmentItem):
            raise AssertionError("TreatmentItemUpdateSerializer requires an item instance.")
        if attrs.get("insurance_only", False) and instance.insurance_referral_id is None:
            raise serializers.ValidationError(
                {"insurance_only": "Insurance-only treatment requires an insurance referral."}
            )
        if instance.insurance_referral_id is not None and (
            {"insurance_share", "patient_share"} & attrs.keys()
        ):
            raise serializers.ValidationError(
                "Referral-backed shares are calculated by the server."
            )
        discount = attrs.get("discount_amount", instance.discount_amount)
        reason = attrs.get("discount_reason", instance.discount_reason)
        insurance_share = attrs.get("insurance_share", instance.insurance_share)
        patient_share = attrs.get("patient_share", instance.patient_share)
        if discount > instance.treatment_price_snapshot:
            raise serializers.ValidationError(
                {"discount_amount": "Discount cannot exceed the treatment price."}
            )
        if discount > 0 and not reason.strip():
            raise serializers.ValidationError(
                {"discount_reason": "A reason is required when a discount is applied."}
            )
        if attrs.get("insurance_only", instance.insurance_only) and (
            discount != 0 or reason.strip()
        ):
            raise serializers.ValidationError(
                {"discount_amount": "Insurance-only treatment cannot include a patient discount."}
            )
        if instance.insurance_referral_id is not None:
            return attrs
        net_price = instance.treatment_price_snapshot - discount
        if "patient_share" not in attrs and {"discount_amount", "insurance_share"} & attrs.keys():
            patient_share = net_price - insurance_share
            attrs["patient_share"] = patient_share
        if patient_share < 0 or insurance_share + patient_share != net_price:
            raise serializers.ValidationError(
                "Insurance and patient shares must equal the net treatment price."
            )
        return attrs


class DentalNotationPreferenceSerializer(StrictSerializer):
    notation = serializers.ChoiceField(choices=DentalNotationPreference.Notation.choices)


class ToothReadSerializer(serializers.ModelSerializer):
    palmer_code = serializers.CharField(read_only=True)
    tooth_name = serializers.CharField(read_only=True)
    display_code = serializers.SerializerMethodField()
    display_notation = serializers.SerializerMethodField()

    class Meta:
        model = Tooth
        fields = (
            "fdi_code",
            "dentition",
            "quadrant",
            "position",
            "palmer_code",
            "tooth_name",
            "display_code",
            "display_notation",
        )

    def get_display_code(self, obj: Tooth) -> str:
        notation = self.context.get("notation", DentalNotationPreference.Notation.FDI)
        return (
            obj.palmer_code
            if notation == DentalNotationPreference.Notation.PALMER
            else obj.fdi_code
        )

    def get_display_notation(self, obj: Tooth) -> str:
        return self.context.get("notation", DentalNotationPreference.Notation.FDI)


class TreatmentItemToothReadSerializer(serializers.ModelSerializer):
    fdi_code = serializers.CharField(source="tooth.fdi_code", read_only=True)
    palmer_code = serializers.CharField(source="tooth.palmer_code", read_only=True)
    tooth_name = serializers.CharField(source="tooth.tooth_name", read_only=True)

    class Meta:
        model = TreatmentItemTooth
        fields = ("fdi_code", "palmer_code", "tooth_name", "surface_code", "note")


class TreatmentItemReadSerializer(serializers.ModelSerializer):
    doctor_name = serializers.CharField(read_only=True)
    session_id = serializers.UUIDField(read_only=True)
    tariff_reference_id = serializers.UUIDField(read_only=True)
    primary_insurer_tariff_item_id = serializers.SerializerMethodField()
    insurance_referral_id = serializers.UUIDField(read_only=True)
    insurance_alternative_mapping_id = serializers.UUIDField(read_only=True)
    insurance_alternative_tariff_item_id = serializers.UUIDField(read_only=True)
    created_by_id = serializers.IntegerField(read_only=True)
    updated_by_id = serializers.IntegerField(read_only=True)
    tooth_links = TreatmentItemToothReadSerializer(many=True, read_only=True)
    is_manual = serializers.BooleanField(read_only=True)

    def get_primary_insurer_tariff_item_id(self, obj: TreatmentItem) -> str | None:
        return obj.primary_insurer_tariff_item_id

    def to_representation(self, instance: TreatmentItem) -> dict[str, Any]:
        data = super().to_representation(instance)
        request = self.context.get("request")
        if request is not None and is_reception(request.user):
            data.pop("hidden_from_reception", None)
            data.pop("insurance_only", None)
            data.pop("insurance_only_waiver_amount", None)
            snapshot = data.get("insurance_letter_snapshot")
            if isinstance(snapshot, dict):
                data["insurance_letter_snapshot"] = {
                    key: value
                    for key, value in snapshot.items()
                    if not key.startswith("insurance_only")
                }
        return data

    class Meta:
        model = TreatmentItem
        fields = (
            "id",
            "session_id",
            "tariff_id",
            "tariff_reference_id",
            "primary_insurer_tariff_item_id",
            "tariff_snapshot",
            "treatment_name_snapshot",
            "treatment_code_snapshot",
            "treatment_price_snapshot",
            "insurance_alternative_id",
            "insurance_alternative_snapshot",
            "insurance_alternative_mapping_id",
            "insurance_alternative_tariff_item_id",
            "insurance_alternative_tariff_snapshot",
            "insurance_letter_id",
            "insurance_referral_id",
            "insurance_letter_snapshot",
            "insurance_only",
            "hidden_from_reception",
            "insurance_only_waiver_amount",
            "doctor_name",
            "doctor_id",
            "assistant_user_id",
            "discount_amount",
            "discount_reason",
            "insurance_share",
            "patient_share",
            "status",
            "note",
            "is_manual",
            "tooth_links",
            "created_by_id",
            "updated_by_id",
            "created_at",
            "updated_at",
        )


class TreatmentSessionReadSerializer(serializers.ModelSerializer):
    created_by_id = serializers.IntegerField(read_only=True)
    updated_by_id = serializers.IntegerField(read_only=True)
    items = TreatmentItemReadSerializer(many=True, read_only=True)

    class Meta:
        model = TreatmentSession
        fields = (
            "id",
            "session_number",
            "patient_id",
            "appointment_id",
            "session_date",
            "status",
            "note",
            "items",
            "created_by_id",
            "updated_by_id",
            "created_at",
            "updated_at",
        )


class TreatmentSessionHistorySerializer(serializers.ModelSerializer):
    changed_by_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = TreatmentSessionHistory
        fields = (
            "id",
            "change_type",
            "before_data",
            "after_data",
            "note",
            "changed_by_id",
            "changed_at",
        )


class TreatmentItemHistorySerializer(serializers.ModelSerializer):
    changed_by_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = TreatmentItemHistory
        fields = (
            "id",
            "change_type",
            "before_data",
            "after_data",
            "note",
            "changed_by_id",
            "changed_at",
        )


class TreatmentItemHistoryGroupSerializer(serializers.Serializer):
    treatment_item_id = serializers.UUIDField()
    history = TreatmentItemHistorySerializer(many=True)


class TreatmentSessionHistoryResponseSerializer(serializers.Serializer):
    session_history = TreatmentSessionHistorySerializer(many=True)
    item_history = TreatmentItemHistoryGroupSerializer(many=True)


class PatientToothStatusUpdateSerializer(StrictSerializer):
    status = serializers.ChoiceField(choices=PatientToothStatus.Status.choices)
    recorded_on = serializers.DateField(required=False)
    note = serializers.CharField(required=False, allow_blank=True, max_length=4000)


class PatientToothSurfaceStatusUpdateSerializer(StrictSerializer):
    status = serializers.ChoiceField(choices=PatientToothStatus.Status.choices)
    recorded_on = serializers.DateField(required=False)
    note = serializers.CharField(required=False, allow_blank=True, max_length=4000)


class PatientToothSurfaceStatusChartItemSerializer(serializers.Serializer):
    surface_code = serializers.ChoiceField(choices=TreatmentItemTooth.Surface.choices)
    status = serializers.ChoiceField(choices=PatientToothStatus.Status.choices)
    recorded_on = serializers.DateField()
    note = serializers.CharField(allow_blank=True)


class PatientToothChartItemSerializer(serializers.Serializer):
    fdi_code = serializers.CharField()
    palmer_code = serializers.CharField()
    display_code = serializers.CharField()
    display_notation = serializers.CharField()
    tooth_name = serializers.CharField()
    dentition = serializers.CharField()
    quadrant = serializers.CharField()
    position = serializers.IntegerField()
    status = serializers.CharField()
    recorded_on = serializers.DateField(allow_null=True)
    note = serializers.CharField(allow_blank=True)
    surfaces = PatientToothSurfaceStatusChartItemSerializer(many=True)


class PatientToothStatusHistorySerializer(serializers.ModelSerializer):
    fdi_code = serializers.CharField(source="tooth.fdi_code", read_only=True)
    changed_by_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = PatientToothStatusHistory
        fields = (
            "id",
            "fdi_code",
            "old_status",
            "new_status",
            "before_data",
            "after_data",
            "note",
            "changed_by_id",
            "changed_at",
        )


class PatientToothSurfaceStatusHistorySerializer(serializers.ModelSerializer):
    fdi_code = serializers.CharField(source="tooth.fdi_code", read_only=True)
    changed_by_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = PatientToothSurfaceStatusHistory
        fields = (
            "id",
            "fdi_code",
            "surface_code",
            "old_status",
            "new_status",
            "before_data",
            "after_data",
            "note",
            "changed_by_id",
            "changed_at",
        )


class PatientToothSurfaceStatusReadSerializer(serializers.ModelSerializer):
    fdi_code = serializers.CharField(source="tooth.fdi_code", read_only=True)

    class Meta:
        model = PatientToothSurfaceStatus
        fields = ("fdi_code", "surface_code", "status", "recorded_on", "note")


class PatientToothStatusReadSerializer(serializers.ModelSerializer):
    fdi_code = serializers.CharField(source="tooth.fdi_code", read_only=True)

    class Meta:
        model = PatientToothStatus
        fields = ("fdi_code", "status", "recorded_on", "note")


class TreatmentSessionPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = TreatmentSessionReadSerializer(many=True)
