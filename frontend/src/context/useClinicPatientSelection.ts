/**
 * @license
 * SPDX-License-Identifier: Apache-2.0
 */

import { useCallback, useRef } from 'react';
import type { InstallmentPlan, Patient, User } from '../types';
import { canViewAllInstallments, hasPermission } from '../utils/authorization';

interface ClinicPatientSelectionOptions {
  canExposeClinicData: boolean;
  currentUser: User | null;
  patients: Patient[];
  setActivePatient: (patient: Patient | null) => void;
  setActiveReferralLetterId: (referralLetterId: string | null) => void;
  setTransientInstallmentPlans: (plans: InstallmentPlan[]) => void;
  getLocalInstallmentPlans: (fileNumber: number) => InstallmentPlan[];
  loadPatientInstallmentPlans: (fileNumber: number) => Promise<string> | null;
  clearPatientInstallmentSelection: () => void;
}

function isStoredRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value);
}

/** Owns active-patient selection and the patient-scoped installment projection. */
export function useClinicPatientSelection({
  canExposeClinicData,
  currentUser,
  patients,
  setActivePatient,
  setActiveReferralLetterId,
  setTransientInstallmentPlans,
  getLocalInstallmentPlans,
  loadPatientInstallmentPlans,
  clearPatientInstallmentSelection,
}: ClinicPatientSelectionOptions): (candidate: Patient | null) => void {
  const stateRef = useRef({ canExposeClinicData, currentUser, patients });
  stateRef.current = { canExposeClinicData, currentUser, patients };
  const selectedFileNumberRef = useRef<number | null>(null);

  return useCallback((candidate: Patient | null) => {
    const state = stateRef.current;
    const user = state.currentUser;
    const canOpenPatientRecord = Boolean(user &&
      hasPermission(user, 'access_patients_page') &&
      hasPermission(user, 'view_patients') &&
      hasPermission(user, 'open_patient_record'));

    if (!state.canExposeClinicData || !candidate || !canOpenPatientRecord) {
      setActivePatient(null);
      setActiveReferralLetterId(null);
      selectedFileNumberRef.current = null;
      if (user?.role !== 'manager' && !canViewAllInstallments(user)) {
        setTransientInstallmentPlans([]);
        if (state.canExposeClinicData && user) clearPatientInstallmentSelection();
      }
      return;
    }

    const storedPatient = state.patients.find((patient) => patient.id === candidate.id && patient.isActive);
    setActivePatient(storedPatient || null);
    setActiveReferralLetterId(null);

    const needsPatientScopedPlans = Boolean(user && !canViewAllInstallments(user) && (
      hasPermission(user, 'view_patient_installments') ||
      hasPermission(user, 'manage_installments_restricted') ||
      hasPermission(user, 'pay_installments') ||
      hasPermission(user, 'create_installment_plans') ||
      hasPermission(user, 'delete_payments')
    ));

    if (!storedPatient || !needsPatientScopedPlans) {
      selectedFileNumberRef.current = null;
      if (!canViewAllInstallments(user)) setTransientInstallmentPlans([]);
      return;
    }

    const fileNumber = storedPatient.fileNumber;
    selectedFileNumberRef.current = fileNumber;
    setTransientInstallmentPlans([]);
    const pending = loadPatientInstallmentPlans(fileNumber);
    if (pending) {
      pending.then((serialized) => {
        if (selectedFileNumberRef.current !== fileNumber) return;
        const parsed: unknown = JSON.parse(serialized || '[]');
        if (Array.isArray(parsed) && parsed.every(isStoredRecord)) {
          setTransientInstallmentPlans(parsed as unknown as InstallmentPlan[]);
        }
      }).catch((error) => {
        if (selectedFileNumberRef.current === fileNumber) setTransientInstallmentPlans([]);
        console.error('Could not load the selected patient installment plans:', error);
      });
      return;
    }

    setTransientInstallmentPlans(getLocalInstallmentPlans(fileNumber));
  }, [
    clearPatientInstallmentSelection,
    getLocalInstallmentPlans,
    loadPatientInstallmentPlans,
    setActivePatient,
    setActiveReferralLetterId,
    setTransientInstallmentPlans,
  ]);
}
