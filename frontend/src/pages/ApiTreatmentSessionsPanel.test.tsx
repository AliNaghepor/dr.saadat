import test, { afterEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';

const calls: Record<string, unknown>[] = [];
const searches: Array<{ q?: string; page?: number }> = [];
const session = { id: 'session-a', session_number: 'SESSION-A', session_date: '2026-12-01', status: 'open', note: '', items: [] };
mock.module('../context/ClinicContext', { exports: { useClinic: () => ({ currentUser: null }) } });
mock.module('../components/auth/ApiLicenseActivation', { exports: { useApiLicenseStatus: () => ({ read_only: false }) } });
mock.module('../api/doctors', { exports: { doctorsApi: {
  list: async () => ({ results: [{ id: 'doctor-a', first_name: 'پزشک', last_name: 'آزمایشی', is_active: true }] }),
} } });
mock.module('../api/insurance', { exports: { insuranceApi: {
  listTariffs: async (query: { q?: string; page?: number }) => {
    searches.push(query);
    return { results: [{ id: 'real-a', code: 'REAL', name: 'خدمت واقعی' }], next: null };
  },
  resolveTariffVersion: async () => ({ version_number: 1, price_rial: 10000, valid_from: '2026-01-01' }),
  listPatientReferrals: async () => [{ id: 'ref-a', insurer_id: 'insurer-a', insurer_name: 'بیمه آزمایشی', referral_number: 'REF-A',
    issued_on: '2026-01-01', expires_at: '2027-01-01', available_for_service: true, cap_amount_rial: 50000, remaining_cap_rial: 50000, franchise_percent: 10 }],
  listInsurerTariffVersions: async () => ({ results: [{ is_active: true, items: [{ id: 'equivalent-a', code: 'EQUIV', description: 'خدمت معادل', price_rial: 8000 }] }] }),
} } });
mock.module('../api/treatments', { exports: { treatmentsApi: {
  listSessions: async () => ({ results: [session], count: 1 }),
  createItem: async (_sessionId: string, input: Record<string, unknown>) => {
    calls.push(input);
    return { id: 'item-a', treatment_name_snapshot: 'خدمت واقعی', tooth_links: [], doctor_name: 'پزشک', treatment_price_snapshot: '10000',
      insurance_share: '7200', patient_share: input.insurance_only ? '0' : '2800', status: 'planned', hidden_from_reception: input.hidden_from_reception,
      insurance_only: input.insurance_only, insurance_referral_id: 'ref-a', insurance_alternative_tariff_item_id: 'equivalent-a',
      insurance_letter_snapshot: { insurer_name: 'بیمه آزمایشی', insurance_base_amount_rial: 8000 } };
  },
} } });
const { ApiTreatmentSessionsPanel } = await import('./ApiTreatmentSessionsPanel');
afterEach(() => { cleanup(); calls.length = 0; searches.length = 0; });

for (const manager of [false, true]) {
  test('submits separate tariff identifiers and honors flag grants: ' + manager, async () => {
    let refreshed = 0;
    render(<ApiTreatmentSessionsPanel patientId="patient-a" patientName="بیمار" canRead canCreate canCreateItem
      canUpdate={manager} canApprove={manager} canReadHistory={false} canUseTariffs canUseReferrals canUseInsurerTariffItems
      canManageVisibility={manager} canCreateInsuranceOnly={manager} onFinancialChange={() => { refreshed++; }}/>);
    fireEvent.click(await screen.findByRole('button', { name: /SESSION-A/ }));
    fireEvent.click(screen.getByRole('button', { name: 'ثبت خدمت' }));
    fireEvent.change(screen.getByLabelText('جستجوی کد یا نام خدمت'), { target: { value: 'REAL' } });
    await waitFor(() => assert.ok(searches.some(query => query.q === 'REAL')));
    await screen.findByRole('option', { name: /REAL/ });
    fireEvent.change(screen.getByLabelText('تعرفه واقعی'), { target: { value: 'real-a' } });
    await screen.findByRole('option', { name: /REF-A/ });
    fireEvent.change(screen.getByLabelText('معرفی‌نامه بیمه'), { target: { value: 'ref-a' } });
    await screen.findByRole('option', { name: /EQUIV/ });
    fireEvent.change(screen.getByLabelText('تعرفه معادل بیمه'), { target: { value: 'equivalent-a' } });
    if (manager) {
      fireEvent.click(screen.getByRole('checkbox', { name: 'مخفی از منشی' }));
      fireEvent.click(screen.getByRole('checkbox', { name: /فقط بیمه‌ای/ }));
    } else {
      assert.equal(screen.queryByRole('checkbox', { name: 'مخفی از منشی' }), null);
      assert.equal(screen.queryByRole('checkbox', { name: /فقط بیمه‌ای/ }), null);
    }
    const submit = screen.getByRole('button', { name: 'ثبت خدمت در سرور' }) as HTMLButtonElement;
    await waitFor(() => assert.equal(submit.disabled, false));
    fireEvent.click(submit);
    await waitFor(() => assert.equal(refreshed, 1));
    assert.equal(calls.length, 1);
    assert.equal(calls[0].tariff_reference_id, 'real-a');
    assert.equal(calls[0].insurance_alternative_tariff_item_id, 'equivalent-a');
    assert.equal(calls[0].insurance_referral_id, 'ref-a');
    assert.equal('patient_share' in calls[0], false);
    assert.equal('insurance_share' in calls[0], false);
    assert.equal(calls[0].hidden_from_reception, manager ? true : undefined);
    assert.equal(calls[0].insurance_only, manager ? true : undefined);
  });
}
