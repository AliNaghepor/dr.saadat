import React from 'react';
import test, { afterEach } from 'node:test';
import assert from 'node:assert/strict';
import { cleanup, render, screen } from '@testing-library/react';
import { InsuranceSubmissionPrintPreview } from './InsuranceSubmissionPrintPreview';
import type { ClinicIdentity, InsuranceClaim, Patient, TreatmentRecord } from '../types';

afterEach(() => {
  cleanup();
  window.localStorage.clear();
});

test('renders the insurance submission report using supplied clinic and batch data', () => {
  const batch = {
    key: 'batch-test',
    batchNo: 'TEST-001',
    insurerName: 'بیمه آزمایشی',
    date: '1405/01/01',
    submittedBy: 'کاربر آزمایشی',
    claims: [],
  };

  render(
    <InsuranceSubmissionPrintPreview
      batch={batch}
      patients={[] as Patient[]}
      treatments={[] as TreatmentRecord[]}
      clinicIdentity={{ name: 'مطب آزمایشی' } as ClinicIdentity}
    />,
  );

  assert.ok(screen.getByText('آمار صورتحساب‌های ارسال‌شده بیمه‌ها ـ مطب دکتر سعادت'));
  assert.ok(screen.getByText('مطب آزمایشی'));
  assert.ok(screen.getByText('بیمه: بیمه آزمایشی'));
  assert.ok(screen.getByText('شماره ارسال: TEST-001'));
  assert.ok(screen.getByText('ثبت‌کننده ارسال: کاربر آزمایشی'));
  assert.equal(screen.getAllByRole('columnheader').length, 11);
});
