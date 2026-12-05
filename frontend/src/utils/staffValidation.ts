import type { Staff } from '../types';
import { isValidIranianNationalId, jalaliToGregorian, toEnglishDigits } from './jalali';
import { DEFAULT_DOCTOR_COMMISSION_RATE } from './financialCalculations';

export function normalizeAndValidateStaffRecord(
  input: Omit<Staff, 'id'>,
  existing: readonly Staff[],
  excludeId?: string,
): Omit<Staff, 'id'> | null {
  const fullName = typeof input.fullName === 'string' ? input.fullName.trim() : '';
  const nationalId = toEnglishDigits(String(input.nationalId || '')).trim();
  const validRoles = ['doctor', 'assistant', 'receptionist', 'insurance_manager', 'accountant', 'manager', 'tech_admin'];
  const validPayModels = ['fixed', 'shift', 'hourly', 'fixed_overtime', 'percentage'];
  const validStatuses = ['active', 'inactive'];
  const startDateJalali = toEnglishDigits(String(input.startDateJalali || '')).trim();
  const [year, month, day] = startDateJalali.split('/').map(Number);
  try {
    jalaliToGregorian(year, month, day);
  } catch {
    return null;
  }

  if (
    !fullName ||
    !validRoles.includes(input.role) ||
    !validPayModels.includes(input.payModel) ||
    !validStatuses.includes(input.status) ||
    (input.payModel !== 'percentage' && (!Number.isSafeInteger(input.baseRate) || input.baseRate < 0)) ||
    (input.overtimeRate !== undefined && (!Number.isSafeInteger(input.overtimeRate) || input.overtimeRate < 0)) ||
    (input.payModel === 'fixed_overtime' && (!Number.isSafeInteger(input.overtimeRate) || (input.overtimeRate ?? 0) <= 0)) ||
    (input.payModel === 'percentage' && (
      input.role !== 'doctor' ||
      !Number.isSafeInteger(input.doctorCommissionRate) ||
      (input.doctorCommissionRate ?? -1) < 0 ||
      (input.doctorCommissionRate ?? 101) > 100
    )) ||
    !isValidIranianNationalId(nationalId) ||
    existing.some((member) =>
      member.id !== excludeId && toEnglishDigits(String(member.nationalId || '')).trim() === nationalId
    )
  ) {
    return null;
  }

  const commissionRate = input.role === 'doctor'
    ? input.doctorCommissionRate ?? DEFAULT_DOCTOR_COMMISSION_RATE
    : undefined;
  const rates = input.doctorCommissionRates;
  const validRates = !rates || [rates.free, rates.franchise, rates.insurance].every(
    (value) => Number.isSafeInteger(value) && value >= 0 && value <= 100,
  );
  const validBasis = input.insuranceCommissionBasis === undefined ||
    ['receipts', 'services'].includes(input.insuranceCommissionBasis);
  const schedules = input.doctorCommissionSchedules;
  const validSchedules = !schedules || (
    ['monthly', 'quarterly'].includes(schedules.free) &&
    ['monthly', 'quarterly'].includes(schedules.franchise) &&
    ['monthly', 'quarterly'].includes(schedules.insurance)
  );

  if (
    !validRates ||
    !validBasis ||
    !validSchedules ||
    (input.role === 'doctor' && (
      !Number.isSafeInteger(commissionRate) ||
      (commissionRate ?? -1) < 0 ||
      (commissionRate ?? 101) > 100
    ))
  ) {
    return null;
  }

  return {
    ...input,
    fullName,
    nationalId,
    startDateJalali,
    doctorCommissionRate: commissionRate,
  };
}
