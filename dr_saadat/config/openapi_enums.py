"""Stable, explicitly named enum sources for the generated OpenAPI schema.

This module is imported lazily by drf-spectacular after Django's app registry is ready.
Keeping the aliases here avoids fragile nested-class import paths in settings.
"""

from dr_saadat.apps.appointments.models import Appointment, AppointmentHistory
from dr_saadat.apps.documents.models import PatientDocument
from dr_saadat.apps.finance.extra_models import CashboxMovement, ClinicExpense
from dr_saadat.apps.finance.models import PatientLedgerEntry
from dr_saadat.apps.insurance.models import (
    InsuranceClaimBatch,
    InsuranceClaimLine,
    InsuranceContract,
)
from dr_saadat.apps.inventory.models import InventoryMovement
from dr_saadat.apps.licensing.models import LicenseState
from dr_saadat.apps.patients.models.patient import Patient, PatientAllergy, PatientOption
from dr_saadat.apps.treatments.models import (
    DentalNotationPreference,
    PatientToothStatus,
    Tooth,
    TreatmentItem,
    TreatmentItemTooth,
    TreatmentSession,
    TreatmentSessionHistory,
)
from dr_saadat.apps.workdays.models import Workday, WorkdayEvent
from dr_saadat.apps.workforce.models import (
    DoctorCommissionAccrual,
    DoctorCommissionPayment,
    DoctorCommissionRate,
    PayrollAdjustment,
    PayrollPayment,
    PayrollPeriod,
    StaffCompensationTerm,
    StaffMember,
    StaffShift,
)

APPOINTMENT_STATUS = Appointment.Status
APPOINTMENT_FOLLOWUP_STATUS = Appointment.FollowupStatus
APPOINTMENT_HISTORY_CHANGE_TYPE = AppointmentHistory.ChangeType
PATIENT_DOCUMENT_SOURCE_TYPE = PatientDocument.SourceType
PATIENT_DOCUMENT_CATEGORY = PatientDocument.Category
PATIENT_DOCUMENT_SCAN_STATUS = PatientDocument.ScanStatus
CLINIC_EXPENSE_PAYMENT_METHOD = ClinicExpense.PaymentMethod
CASHBOX_DIRECTION = CashboxMovement.Direction
PATIENT_LEDGER_ENTRY_TYPE = PatientLedgerEntry.EntryType
INSURANCE_CONTRACT_STATUS = InsuranceContract.Status
INSURANCE_CLAIM_BATCH_STATUS = InsuranceClaimBatch.Status
INSURANCE_CLAIM_LINE_STATUS = InsuranceClaimLine.Status
INVENTORY_MOVEMENT_KIND = InventoryMovement.Kind
LICENSE_STATUS = LicenseState.Status
PATIENT_GENDER = Patient.Gender
PATIENT_OPTION_CATEGORY = PatientOption.Category
PATIENT_ALLERGY_SEVERITY = PatientAllergy.Severity
TOOTH_DENTITION = Tooth.Dentition
TOOTH_QUADRANT = Tooth.Quadrant
TREATMENT_SESSION_STATUS = TreatmentSession.Status
TREATMENT_ITEM_STATUS = TreatmentItem.Status
TREATMENT_ITEM_SURFACE = TreatmentItemTooth.Surface
TREATMENT_HISTORY_CHANGE_TYPE = TreatmentSessionHistory.ChangeType
PATIENT_TOOTH_STATUS = PatientToothStatus.Status
DENTAL_NOTATION = DentalNotationPreference.Notation
WORKDAY_STATE = Workday.State
WORKDAY_EVENT_KIND = WorkdayEvent.Kind
STAFF_STATUS = StaffMember.Status
STAFF_SHIFT_STATUS = StaffShift.Status
STAFF_SHIFT_ATTENDANCE_STATE = StaffShift.AttendanceState
STAFF_COMPENSATION_MODEL = StaffCompensationTerm.CompensationModel
PAYROLL_ADJUSTMENT_DIRECTION = PayrollAdjustment.Direction
PAYROLL_PERIOD_STATUS = PayrollPeriod.Status
STAFF_PAYMENT_METHOD = PayrollPayment.Method
DOCTOR_COMMISSION_CADENCE = DoctorCommissionRate.Cadence
DOCTOR_COMMISSION_INSURANCE_BASIS = DoctorCommissionRate.InsuranceBasis
DOCTOR_COMMISSION_BUCKET = DoctorCommissionAccrual.Bucket
DOCTOR_COMMISSION_ACCRUAL_STATE = DoctorCommissionAccrual.State
DOCTOR_COMMISSION_PAYMENT_METHOD = DoctorCommissionPayment.Method

CASHBOX_ADJUSTMENT_DIRECTION = (("in", "Cash in"), ("out", "Cash out"))
INSURANCE_REFERRAL_ACTION = (("sent", "Sent"), ("reverted", "Reverted"))
LICENSE_SUPPORT_ACTION = ("transfer",)
HEALTH_CONFIGURED_STATUS = ("configured",)
