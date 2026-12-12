export function canReadRecordPayments(grants: readonly string[]): boolean {
  return ['finance.patient_payment.view','finance.view_installment_plan','finance.apply_patient_discount','finance.view_zero_receipt'].some(grant=>grants.includes(grant));
}
