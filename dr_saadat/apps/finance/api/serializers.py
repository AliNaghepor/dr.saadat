"""Strict API serializers for clinic payments, cashbox and operating expenses."""

from typing import cast

from django.core.exceptions import ObjectDoesNotExist
from rest_framework import serializers

from dr_saadat.apps.core.api.serializers import StrictSerializer
from dr_saadat.apps.finance.application.cashbox import MAX_RIAL
from dr_saadat.apps.finance.models import ClinicExpense, PaymentChannel


class PaymentChannelCreateSerializer(StrictSerializer):
    name = serializers.CharField(min_length=2, max_length=120)
    channel_type = serializers.ChoiceField(choices=PaymentChannel.ChannelType.choices)
    terminal_identifier = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=64,
    )
    bank_name = serializers.CharField(required=False, allow_blank=True, max_length=120)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=250)

    def validate_name(self, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise serializers.ValidationError("Channel name must contain at least two characters.")
        return value

    def validate(self, attrs: dict[str, object]) -> dict[str, object]:
        channel_type = attrs["channel_type"]
        terminal_identifier = str(attrs.get("terminal_identifier", "")).strip()
        bank_name = str(attrs.get("bank_name", "")).strip()
        if channel_type == PaymentChannel.ChannelType.CARD_TERMINAL and bank_name:
            raise serializers.ValidationError(
                {"bank_name": "A card terminal cannot be configured as a bank account."}
            )
        if channel_type == PaymentChannel.ChannelType.BANK_ACCOUNT:
            if not bank_name:
                raise serializers.ValidationError(
                    {"bank_name": "A bank name is required for a bank account."}
                )
            if terminal_identifier:
                raise serializers.ValidationError(
                    {"terminal_identifier": "A bank account cannot have a terminal identifier."}
                )
        return attrs


class PaymentChannelReadSerializer(serializers.ModelSerializer):
    created_by_id = serializers.IntegerField(read_only=True)
    updated_by_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = PaymentChannel
        fields = (
            "id",
            "name",
            "channel_type",
            "terminal_identifier",
            "bank_name",
            "is_active",
            "notes",
            "created_by_id",
            "updated_by_id",
            "created_at",
            "updated_at",
        )


class PaymentChannelListResponseSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = PaymentChannelReadSerializer(many=True)


class PatientPaymentCreateSerializer(StrictSerializer):
    patient_id = serializers.UUIDField()
    cash_amount_rial = serializers.IntegerField(min_value=0)
    card_amount_rial = serializers.IntegerField(min_value=0)
    transfer_amount_rial = serializers.IntegerField(min_value=0, required=False, default=0)
    salary_amount_rial = serializers.IntegerField(min_value=0, required=False, default=0)
    payment_channel_id = serializers.UUIDField(required=False, allow_null=True)
    tracking_number = serializers.CharField(required=False, allow_blank=True, max_length=120)
    bank_account_channel_id = serializers.UUIDField(required=False, allow_null=True)
    payment_reference = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=120,
    )
    source_key = serializers.CharField(min_length=1, max_length=128)
    description = serializers.CharField(required=False, default="Patient payment", max_length=250)

    def _allow_zero_tender(self, attrs: dict[str, object]) -> bool:
        return False

    def validate(self, attrs: dict[str, object]) -> dict[str, object]:
        cash_amount = cast(int, attrs["cash_amount_rial"])
        card_amount = cast(int, attrs["card_amount_rial"])
        transfer_amount = cast(int, attrs.get("transfer_amount_rial", 0))
        salary_amount = cast(int, attrs.get("salary_amount_rial", 0))
        channel_id = attrs.get("payment_channel_id")
        tracking_number = str(attrs.get("tracking_number", "")).strip()
        bank_account_id = attrs.get("bank_account_channel_id")
        payment_reference = str(attrs.get("payment_reference", "")).strip()
        if (
            cash_amount + card_amount + transfer_amount + salary_amount <= 0
            and not self._allow_zero_tender(attrs)
        ):
            raise serializers.ValidationError(
                "A patient payment must contain a positive cash, card, bank transfer or salary amount."
            )
        if card_amount > 0 and (channel_id is None or not tracking_number):
            raise serializers.ValidationError(
                {
                    "card_amount_rial": (
                        "Card payments require an active card terminal and tracking number."
                    )
                }
            )
        if card_amount == 0 and (channel_id is not None or tracking_number):
            raise serializers.ValidationError(
                {
                    "payment_channel_id": (
                        "Payments without a card amount cannot contain card metadata."
                    )
                }
            )
        if transfer_amount > 0 and (bank_account_id is None or not payment_reference):
            raise serializers.ValidationError(
                {
                    "transfer_amount_rial": (
                        "Bank transfers require an active bank account and payment reference."
                    )
                }
            )
        if transfer_amount == 0 and (bank_account_id is not None or payment_reference):
            raise serializers.ValidationError(
                {
                    "bank_account_channel_id": (
                        "Payments without a transfer amount cannot contain bank metadata."
                    )
                }
            )
        return attrs


class PatientReceiptCreateSerializer(PatientPaymentCreateSerializer):
    discount_amount_rial = serializers.IntegerField(min_value=0, max_value=MAX_RIAL, default=0)
    discount_reason = serializers.CharField(required=False, allow_blank=True, max_length=500)

    def _allow_zero_tender(self, attrs: dict[str, object]) -> bool:
        return bool(attrs.get("discount_amount_rial"))

    def validate(self, attrs: dict[str, object]) -> dict[str, object]:
        if attrs.get("salary_amount_rial"):
            raise serializers.ValidationError(
                {"salary_amount_rial": "پرداخت از حقوق فقط برای اقساط مجاز است."}
            )
        if bool(attrs.get("discount_amount_rial")) != bool(attrs.get("discount_reason")):
            raise serializers.ValidationError(
                {
                    "discount_reason": "A reason and positive amount are both required for a discount."
                }
            )
        return super().validate(attrs)


class ClinicExpenseCreateSerializer(StrictSerializer):
    expense_date = serializers.DateField()
    category = serializers.CharField(min_length=2, max_length=100)
    payee = serializers.CharField(required=False, allow_blank=True, max_length=160)
    description = serializers.CharField(min_length=2, max_length=500)
    amount_rial = serializers.IntegerField(min_value=1)
    payment_method = serializers.ChoiceField(choices=ClinicExpense.PaymentMethod.choices)
    payment_channel_id = serializers.UUIDField(required=False, allow_null=True)
    payment_reference = serializers.CharField(required=False, allow_blank=True, max_length=120)
    source_key = serializers.CharField(min_length=1, max_length=128)

    def validate_category(self, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise serializers.ValidationError(
                "Expense category must contain at least two characters."
            )
        return value

    def validate_description(self, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise serializers.ValidationError("Expense description cannot be blank.")
        return value

    def validate(self, attrs: dict[str, object]) -> dict[str, object]:
        method = attrs["payment_method"]
        channel_id = attrs.get("payment_channel_id")
        if method in {ClinicExpense.PaymentMethod.CARD, ClinicExpense.PaymentMethod.TRANSFER}:
            if channel_id is None:
                raise serializers.ValidationError(
                    {"payment_channel_id": "This payment method requires a payment channel."}
                )
        if (
            method == ClinicExpense.PaymentMethod.TRANSFER
            and not str(attrs.get("payment_reference", "")).strip()
        ):
            raise serializers.ValidationError(
                {"payment_reference": "A bank transfer reference is required."}
            )
        elif (
            method
            not in {
                ClinicExpense.PaymentMethod.CARD,
                ClinicExpense.PaymentMethod.TRANSFER,
            }
            and channel_id is not None
        ):
            raise serializers.ValidationError(
                {
                    "payment_channel_id": (
                        "Cash and other expenses cannot reference a payment channel."
                    )
                }
            )
        return attrs


class ClinicExpenseReversalCreateSerializer(StrictSerializer):
    reversal_date = serializers.DateField()
    amount_rial = serializers.IntegerField(min_value=1)
    reason = serializers.CharField(min_length=3, max_length=500)
    source_key = serializers.CharField(min_length=1, max_length=128)

    def validate_reason(self, value: str) -> str:
        value = value.strip()
        if len(value) < 3:
            raise serializers.ValidationError("A reversal reason is required.")
        return value


class CashboxAdjustmentCreateSerializer(StrictSerializer):
    direction = serializers.ChoiceField(choices=(("in", "Cash in"), ("out", "Cash out")))
    amount_rial = serializers.IntegerField(min_value=1)
    reason = serializers.CharField(min_length=3, max_length=500)
    source_key = serializers.CharField(min_length=1, max_length=160)
    opening_balance = serializers.BooleanField(required=False, default=False)

    def validate(self, attrs: dict[str, object]) -> dict[str, object]:
        if attrs.get("opening_balance") and attrs["direction"] != "in":
            raise serializers.ValidationError(
                {"direction": "An opening cash balance must be an inflow."}
            )
        return attrs


class ClinicExpenseReadSerializer(serializers.ModelSerializer):
    payment_channel_name = serializers.CharField(
        source="payment_channel.name",
        read_only=True,
        allow_null=True,
    )
    created_by_id = serializers.IntegerField(read_only=True)
    cashbox_movement_id = serializers.SerializerMethodField()

    def get_cashbox_movement_id(self, obj: ClinicExpense) -> str | None:
        try:
            movement = obj.cashbox_movement
        except ObjectDoesNotExist:
            return None
        return str(movement.pk)

    class Meta:
        model = ClinicExpense
        fields = (
            "id",
            "expense_date",
            "category_label",
            "payee_label",
            "description",
            "amount_rial",
            "payment_method",
            "payment_channel_id",
            "payment_channel_name",
            "payment_reference",
            "cashbox_movement_id",
            "created_by_id",
            "created_at",
        )


class CashboxMovementReadSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    direction = serializers.CharField(read_only=True)
    movement_type = serializers.CharField(read_only=True)
    amount_rial = serializers.IntegerField(read_only=True)
    patient_payment_id = serializers.UUIDField(read_only=True, allow_null=True)
    expense_id = serializers.UUIDField(read_only=True, allow_null=True)
    expense_reversal_id = serializers.UUIDField(read_only=True, allow_null=True)
    reason = serializers.CharField(read_only=True, allow_blank=True)
    created_by_id = serializers.IntegerField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)


class PatientPaymentReadSerializer(serializers.Serializer):
    tracking_serial = serializers.IntegerField(allow_null=True)
    ledger_entry_id = serializers.UUIDField(allow_null=True)
    discount_ledger_entry_id = serializers.UUIDField(required=False)
    discount_amount_rial = serializers.IntegerField(required=False)
    zero_receipt_id = serializers.UUIDField(required=False)
    patient_id = serializers.UUIDField()
    amount_rial = serializers.IntegerField()
    cash_amount_rial = serializers.IntegerField()
    card_amount_rial = serializers.IntegerField()
    transfer_amount_rial = serializers.IntegerField()
    salary_amount_rial = serializers.IntegerField()
    payment_channel_id = serializers.UUIDField(allow_null=True)
    tracking_number = serializers.CharField(allow_blank=True)
    bank_account_channel_id = serializers.UUIDField(allow_null=True)
    payment_reference = serializers.CharField(allow_blank=True)
    cashbox_movement_id = serializers.UUIDField(allow_null=True)
    created_at = serializers.DateTimeField()


class CashboxBalanceSerializer(serializers.Serializer):
    cash_in_rial = serializers.IntegerField()
    cash_out_rial = serializers.IntegerField()
    balance_rial = serializers.IntegerField()


class CashboxMovementListResponseSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    limit = serializers.IntegerField()
    offset = serializers.IntegerField()
    next_offset = serializers.IntegerField(allow_null=True)
    results = CashboxMovementReadSerializer(many=True)


class ClinicExpenseReversalListEntrySerializer(serializers.Serializer):
    id = serializers.UUIDField()
    reversal_date = serializers.DateField()
    amount_rial = serializers.IntegerField()
    reason = serializers.CharField()
    created_by = serializers.CharField()
    created_at = serializers.DateTimeField()


class ClinicExpenseListEntrySerializer(serializers.Serializer):
    expense_id = serializers.UUIDField()
    expense_date = serializers.DateField()
    category = serializers.CharField()
    payee = serializers.CharField(allow_blank=True)
    description = serializers.CharField()
    amount_rial = serializers.IntegerField()
    reversed_amount_rial = serializers.IntegerField()
    net_amount_rial = serializers.IntegerField()
    payment_method = serializers.CharField()
    payment_channel_id = serializers.UUIDField(allow_null=True)
    payment_channel = serializers.CharField(allow_null=True)
    payment_reference = serializers.CharField(allow_blank=True)
    reversals = ClinicExpenseReversalListEntrySerializer(many=True)
    created_by = serializers.CharField()
    created_at = serializers.DateTimeField()


class ClinicExpenseListResponseSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    limit = serializers.IntegerField()
    offset = serializers.IntegerField()
    next_offset = serializers.IntegerField(allow_null=True)
    results = ClinicExpenseListEntrySerializer(many=True)
    page_gross_amount_rial = serializers.IntegerField()
    page_reversed_amount_rial = serializers.IntegerField()
    page_net_amount_rial = serializers.IntegerField()


class ClinicExpenseReversalReadSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    expense_id = serializers.UUIDField()
    reversal_date = serializers.DateField()
    amount_rial = serializers.IntegerField()
    reason = serializers.CharField()
    cashbox_movement_id = serializers.UUIDField(allow_null=True)
    created_at = serializers.DateTimeField()


class ReceiptDiscountSummarySerializer(serializers.Serializer):
    amount_rial = serializers.IntegerField()
    reason = serializers.CharField()


class PatientPaymentListEntrySerializer(serializers.Serializer):
    can_correct = serializers.BooleanField(default=False)
    has_installment_allocations = serializers.BooleanField()
    tracking_serial = serializers.IntegerField()
    ledger_entry_id = serializers.UUIDField()
    patient_id = serializers.UUIDField()
    patient_file_number = serializers.CharField()
    patient_name = serializers.CharField(allow_null=True, allow_blank=True)
    receipt_discount = ReceiptDiscountSummarySerializer(allow_null=True)
    amount_rial = serializers.IntegerField()
    cash_amount_rial = serializers.IntegerField()
    card_amount_rial = serializers.IntegerField()
    transfer_amount_rial = serializers.IntegerField()
    salary_amount_rial = serializers.IntegerField()
    payment_channel_id = serializers.UUIDField(allow_null=True)
    payment_channel_name = serializers.CharField(allow_null=True)
    tracking_number = serializers.CharField(allow_blank=True)
    bank_account_channel_id = serializers.UUIDField(allow_null=True)
    bank_account_name = serializers.CharField(allow_null=True)
    payment_reference = serializers.CharField(allow_blank=True)
    created_by = serializers.CharField()
    created_at = serializers.DateTimeField()


class PatientPaymentListResponseSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    limit = serializers.IntegerField()
    offset = serializers.IntegerField()
    next_offset = serializers.IntegerField(allow_null=True)
    results = PatientPaymentListEntrySerializer(many=True)


class PaymentBreakdownPatientReceiptsSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    cash_amount_rial = serializers.IntegerField()
    card_amount_rial = serializers.IntegerField()
    bank_transfer_amount_rial = serializers.IntegerField()
    salary_amount_rial = serializers.IntegerField()
    unclassified_count = serializers.IntegerField()
    unclassified_amount_rial = serializers.IntegerField()
    total_amount_rial = serializers.IntegerField()


class PaymentBreakdownDiscountsSerializer(serializers.Serializer):
    treatment_item_count = serializers.IntegerField()
    treatment_amount_rial = serializers.IntegerField()
    ledger_entry_count = serializers.IntegerField()
    ledger_amount_rial = serializers.IntegerField()
    total_amount_rial = serializers.IntegerField()


class PaymentBreakdownWaiversSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    amount_rial = serializers.IntegerField()


class PaymentBreakdownInsuranceReceiptsSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    amount_rial = serializers.IntegerField()
    allocated_amount_rial = serializers.IntegerField()
    unallocated_amount_rial = serializers.IntegerField()


class PaymentBreakdownReportSerializer(serializers.Serializer):
    date_from = serializers.DateField(allow_null=True)
    date_to = serializers.DateField(allow_null=True)
    patient_receipts = PaymentBreakdownPatientReceiptsSerializer()
    discounts = PaymentBreakdownDiscountsSerializer()
    insurance_only_waivers = PaymentBreakdownWaiversSerializer()
    insurance_receipts = PaymentBreakdownInsuranceReceiptsSerializer()


class ClinicReportResponseSerializer(serializers.Serializer):
    """Aggregate-only clinic report response; section shape depends on permissions."""

    date_from = serializers.DateField(allow_null=True)
    date_to = serializers.DateField(allow_null=True)
    sections = serializers.DictField(child=serializers.JSONField())
