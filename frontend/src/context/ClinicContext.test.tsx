import test from 'node:test';
import assert from 'node:assert/strict';
import type { Staff } from '../types';
import { normalizeAndValidateStaffRecord } from '../utils/staffValidation';

const validStaff = (overrides: Partial<Omit<Staff, 'id'>> = {}): Omit<Staff, 'id'> => ({
  fullName: 'کارمند آزمایشی',
  nationalId: '1234567891',
  phone: '09120000000',
  role: 'receptionist',
  payModel: 'fixed',
  baseRate: 0,
  status: 'active',
  startDateJalali: '1405/08/29',
  ...overrides,
});

test('accepts supported staff roles and normalizes name and Persian digits', () => {
  for (const role of ['doctor', 'assistant', 'receptionist', 'insurance_manager', 'accountant', 'manager', 'tech_admin'] as const) {
    const result = normalizeAndValidateStaffRecord(
      validStaff({ fullName: '  کارمند آزمایشی  ', nationalId: '۱۲۳۴۵۶۷۸۹۱', role }),
      [],
    );
    assert.ok(result, `role ${role} should remain accepted`);
    assert.equal(result.role, role);
    assert.equal(result.fullName, 'کارمند آزمایشی');
    assert.equal(result.nationalId, '1234567891');
    assert.equal(result.startDateJalali, '1405/08/29');
  }
});

test('rejects empty names, invalid roles, statuses, pay models and invalid national IDs', () => {
  assert.equal(normalizeAndValidateStaffRecord(validStaff({ fullName: '  ' }), []), null);
  assert.equal(normalizeAndValidateStaffRecord(validStaff({ role: 'unknown' as Staff['role'] }), []), null);
  assert.equal(normalizeAndValidateStaffRecord(validStaff({ status: 'pending' as Staff['status'] }), []), null);
  assert.equal(normalizeAndValidateStaffRecord(validStaff({ payModel: 'unknown' as Staff['payModel'] }), []), null);
  assert.equal(normalizeAndValidateStaffRecord(validStaff({ nationalId: '0000000000' }), []), null);
});

test('rejects invalid Jalali dates and negative or unsafe fixed compensation', () => {
  assert.equal(normalizeAndValidateStaffRecord(validStaff({ startDateJalali: 'not-a-date' }), []), null);
  assert.equal(normalizeAndValidateStaffRecord(validStaff({ baseRate: -1 }), []), null);
  assert.equal(normalizeAndValidateStaffRecord(validStaff({ baseRate: Number.MAX_SAFE_INTEGER + 1 }), []), null);
});

test('requires a positive overtime rate for fixed_overtime compensation', () => {
  assert.equal(normalizeAndValidateStaffRecord(validStaff({ payModel: 'fixed_overtime' }), []), null);
  assert.equal(normalizeAndValidateStaffRecord(validStaff({ payModel: 'fixed_overtime', overtimeRate: 0 }), []), null);
  assert.ok(normalizeAndValidateStaffRecord(validStaff({ payModel: 'fixed_overtime', overtimeRate: 100 }), []));
});

test('percentage compensation is restricted to doctors and a 0..100 commission rate', () => {
  assert.equal(normalizeAndValidateStaffRecord(validStaff({ payModel: 'percentage', role: 'receptionist', doctorCommissionRate: 20 }), []), null);
  assert.equal(normalizeAndValidateStaffRecord(validStaff({ payModel: 'percentage', role: 'doctor', doctorCommissionRate: 101 }), []), null);
  assert.ok(normalizeAndValidateStaffRecord(validStaff({ payModel: 'percentage', role: 'doctor', doctorCommissionRate: 0 }), []));
});

test('rejects duplicate national IDs but allows updating the same record', () => {
  const existing = [{ ...validStaff(), id: 'staff-1' }] as Staff[];
  assert.equal(normalizeAndValidateStaffRecord(validStaff(), existing), null);
  assert.ok(normalizeAndValidateStaffRecord(validStaff(), existing, 'staff-1'));
});

test('validates doctor commission rates, basis and schedules', () => {
  assert.equal(normalizeAndValidateStaffRecord(validStaff({
    role: 'doctor',
    doctorCommissionRates: { free: 10, franchise: 20, insurance: 101 },
  }), []), null);
  assert.equal(normalizeAndValidateStaffRecord(validStaff({
    role: 'doctor',
    insuranceCommissionBasis: 'unknown' as Staff['insuranceCommissionBasis'],
  }), []), null);
  assert.equal(normalizeAndValidateStaffRecord(validStaff({
    role: 'doctor',
    doctorCommissionSchedules: { free: 'weekly', franchise: 'monthly', insurance: 'monthly' } as unknown as Staff['doctorCommissionSchedules'],
  }), []), null);
});
