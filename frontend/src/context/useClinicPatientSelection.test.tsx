import test, { afterEach } from 'node:test';
import assert from 'node:assert/strict';
import React, { useState } from 'react';
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import type { InstallmentPlan, Patient, User } from '../types';
import { useClinicPatientSelection } from './useClinicPatientSelection';

afterEach(cleanup);

const manager: User = {
  id: 'manager-1', username: 'manager', fullName: 'مدیر', role: 'manager',
  roleTitle: 'مدیر', permissions: [], isActive: true,
};
const patient: Patient = {
  id: 'patient-1',
  fileNumber: 101,
  nationalId: '1234567891',
  firstName: 'بیمار',
  lastName: 'آزمایشی',
  gender: '',
  mobile: '09120000000',
  primaryDoctorId: '',
  primaryDoctorName: '',
  imagingHandedToReception: false,
  isActive: true,
  registrationDateJalali: '1405/09/01',
  lastVisitJalali: '1405/09/01',
  balance: 0,
  referralLetters: [],
};

const SelectionProbe: React.FC<{
  user: User | null;
  canExposeClinicData: boolean;
  patients: Patient[];
  localPlans?: InstallmentPlan[];
  onClear?: () => void;
  loadPatientInstallmentPlans?: (fileNumber: number) => Promise<string> | null;
}> = ({ user, canExposeClinicData, patients, localPlans = [], onClear = () => undefined, loadPatientInstallmentPlans = () => null }) => {
  const [activePatient, setActivePatient] = useState<Patient | null>(null);
  const [activeReferralLetterId, setActiveReferralLetterId] = useState<string | null>('referral-1');
  const [plans, setPlans] = useState<InstallmentPlan[]>(localPlans);
  const selectPatient = useClinicPatientSelection({
    canExposeClinicData,
    currentUser: user,
    patients,
    setActivePatient,
    setActiveReferralLetterId,
    setTransientInstallmentPlans: setPlans,
    getLocalInstallmentPlans: (fileNumber) => localPlans.filter((plan) => plan.fileNumber === fileNumber),
    loadPatientInstallmentPlans,
    clearPatientInstallmentSelection: onClear,
  });

  return (
    <>
      <output data-testid="patient">{activePatient?.id || 'none'}</output>
      <output data-testid="referral">{activeReferralLetterId || 'none'}</output>
      <output data-testid="plans">{plans.map((plan) => plan.id).join(',')}</output>
      <button type="button" onClick={() => selectPatient(patient)}>Select patient</button>
      <button type="button" onClick={() => selectPatient(null)}>Clear patient</button>
    </>
  );
};

test('selects only an active patient present in the current clinic collection', () => {
  render(<SelectionProbe user={manager} canExposeClinicData patients={[patient]} />);
  fireEvent.click(screen.getByRole('button', { name: 'Select patient' }));
  assert.equal(screen.getByTestId('patient').textContent, patient.id);
  assert.equal(screen.getByTestId('referral').textContent, 'none');
});

test('does not expose patient selection before clinic data is available', () => {
  render(<SelectionProbe user={manager} canExposeClinicData={false} patients={[patient]} />);
  fireEvent.click(screen.getByRole('button', { name: 'Select patient' }));
  assert.equal(screen.getByTestId('patient').textContent, 'none');
  assert.equal(screen.getByTestId('referral').textContent, 'none');
});

test('clears patient-scoped state when selection is cleared', () => {
  let clearCount = 0;
  render(<SelectionProbe user={manager} canExposeClinicData patients={[patient]} onClear={() => { clearCount += 1; }} />);
  fireEvent.click(screen.getByRole('button', { name: 'Select patient' }));
  fireEvent.click(screen.getByRole('button', { name: 'Clear patient' }));
  assert.equal(screen.getByTestId('patient').textContent, 'none');
  assert.equal(screen.getByTestId('referral').textContent, 'none');
  assert.equal(clearCount, 0, 'manager-wide installment access must not clear global selection');
});


test('clears restricted patient installment storage when a receptionist selection is cleared', () => {
  let clearCount = 0;
  const receptionist: User = {
    ...manager,
    id: 'receptionist-1',
    username: 'receptionist',
    role: 'receptionist',
    roleTitle: 'منشی',
    permissions: [],
  };
  render(
    <SelectionProbe
      user={receptionist}
      canExposeClinicData
      patients={[patient]}
      onClear={() => { clearCount += 1; }}
    />,
  );
  fireEvent.click(screen.getByRole('button', { name: 'Clear patient' }));
  assert.equal(screen.getByTestId('patient').textContent, 'none');
  assert.equal(screen.getByTestId('referral').textContent, 'none');
  assert.equal(clearCount, 1);
});


test('does not select a patient when the user lacks patient-record permissions', () => {
  const receptionist: User = {
    ...manager,
    id: 'receptionist-no-patient-access',
    username: 'receptionist-no-access',
    role: 'receptionist',
    roleTitle: 'منشی',
    permissions: [],
  };
  render(<SelectionProbe user={receptionist} canExposeClinicData patients={[patient]} />);
  fireEvent.click(screen.getByRole('button', { name: 'Select patient' }));
  assert.equal(screen.getByTestId('patient').textContent, 'none');
  assert.equal(screen.getByTestId('referral').textContent, 'none');
});


test('ignores a late installment response after the patient selection is cleared', async () => {
  let resolveResponse!: (serialized: string) => void;
  const pending = new Promise<string>((resolve) => { resolveResponse = resolve; });
  const restrictedUser: User = {
    ...manager,
    id: 'receptionist-installments',
    username: 'receptionist-installments',
    role: 'receptionist',
    roleTitle: 'منشی',
    permissions: [
      'access_patients_page',
      'view_patients',
      'open_patient_record',
      'view_patient_installments',
    ] as User['permissions'],
  };
  render(
    <SelectionProbe
      user={restrictedUser}
      canExposeClinicData
      patients={[patient]}
      loadPatientInstallmentPlans={() => pending}
    />,
  );

  fireEvent.click(screen.getByRole('button', { name: 'Select patient' }));
  fireEvent.click(screen.getByRole('button', { name: 'Clear patient' }));
  await act(async () => {
    resolveResponse('[{"id":"stale-installment-plan"}]');
    await pending;
  });

  assert.equal(screen.getByTestId('patient').textContent, 'none');
  assert.equal(screen.getByTestId('plans').textContent, '');
});


test('does not select an inactive patient even when its identifier matches', () => {
  const inactivePatient = { ...patient, isActive: false };
  render(<SelectionProbe user={manager} canExposeClinicData patients={[inactivePatient]} />);
  fireEvent.click(screen.getByRole('button', { name: 'Select patient' }));
  assert.equal(screen.getByTestId('patient').textContent, 'none');
});
