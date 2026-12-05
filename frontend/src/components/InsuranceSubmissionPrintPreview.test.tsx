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
  const claim: InsuranceClaim = {
    id: 'claim-test',
    fileNumber: 42,
    patientName: 'بیمار آزمایشی',
    insurerId: 'insurer-test',
    insurerName: 'بیمه آزمایشی',
    referralLetterId: 'referral-test',
    letterOfIntroNumber: '۱۲۳۴۵',
    letterOfIntroDateJalali: '۱۴۰۵/۰۱/۰۱',
    treatmentId: 'treatment-test',
    serviceName: 'خدمت آزمایشی',
    postOpPhotoReceived: false,
    submissionStatus: 'submitted',
    submittedBy: 'کاربر آزمایشی',
    claimedAmount: 125000,
    expectedInsuranceAmount: 75000,
    grossTreatmentAmount: 125000,
    acceptedAmount: 0,
    rejectedAmount: 0,
    status: 'submitted',
  };
  const batch = {
    key: 'batch-test',
    batchNo: 'TEST-001',
    insurerName: 'بیمه آزمایشی',
    date: '1405/01/01',
    submittedBy: 'کاربر آزمایشی',
    claims: [claim],
  };

  render(
    <InsuranceSubmissionPrintPreview
      batch={batch}
      patients={[] as Patient[]}
      treatments={[] as TreatmentRecord[]}
      clinicIdentity={{ name: 'مطب آزمایشی' } as unknown as ClinicIdentity}
    />,
  );

  assert.ok(screen.getByText('آمار صورتحساب‌های ارسال‌شده بیمه‌ها ـ مطب دکتر سعادت'));
  assert.ok(screen.getByText('مطب آزمایشی'));
  assert.ok(screen.getByText('بیمه: بیمه آزمایشی'));
  assert.ok(screen.getByText('شماره ارسال: TEST-001'));
  assert.ok(screen.getByText('ثبت‌کننده ارسال: کاربر آزمایشی'));
  assert.ok(screen.getByText('بیمار آزمایشی'));
  assert.ok(screen.getByText('۱۲۳۴۵'));
  assert.equal(screen.getAllByRole('columnheader').length, 11);
});
