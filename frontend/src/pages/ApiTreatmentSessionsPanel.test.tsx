import test, { afterEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';

const createItemCalls: Array<{ sessionId: string; input: Record<string, unknown> }> = [];
const session = {
  id: 'session-001',
  session_number: 'TR-000001',
  patient_id: 'patient-001',
  appointment_id: null,
  session_date: '2026-12-08',
  status: 'open' as const,
  note: '',
  items: [],
  created_by_id: 1,
  updated_by_id: 1,
  created_at: '2026-12-08T08:00:00Z',
  updated_at: '2026-12-08T08:00:00Z',
};
const treatmentsApi = {
  listSessions: async () => ({ count: 1, next: null, previous: null, results: [session] }),
  getToothCatalog: async () => [{ fdi_code: '11', display_code: '۱۱', tooth_name: 'دندان پیشین مرکزی بالا راست' }],
  createItem: async (sessionId: string, input: Record<string, unknown>) => {
    createItemCalls.push({ sessionId, input });
    return {
      id: 'item-001',
      session_id: sessionId,
      tariff_id: null,
      tariff_reference_id: null,
      tariff_snapshot: {},
      treatment_name_snapshot: String(input.treatment_name_snapshot ?? 'خدمت'),
      treatment_code_snapshot: '',
      treatment_price_snapshot: String(input.treatment_price_snapshot ?? '1000'),
      insurance_alternative_id: null,
      insurance_alternative_snapshot: {},
      insurance_alternative_mapping_id: null,
      insurance_alternative_tariff_snapshot: {},
      insurance_alternative_tariff_item_id: null,
      insurance_letter_id: null,
      insurance_referral_id: null,
      insurance_letter_snapshot: {},
      insurance_only: false,
      insurance_only_waiver_amount: '0',
      doctor_id: 'doctor-001',
      assistant_user_id: null,
      discount_amount: '0',
      discount_reason: '',
      insurance_share: '0',
      patient_share: String(input.treatment_price_snapshot ?? '1000'),
      status: 'planned' as const,
      note: '',
      is_manual: true,
      tooth_links: [{ fdi_code: '11', palmer_code: '۱', tooth_name: 'دندان پیشین مرکزی بالا راست', surface_code: '', note: '' }],
      created_by_id: 1,
      updated_by_id: 1,
      created_at: '2026-12-08T08:00:00Z',
      updated_at: '2026-12-08T08:00:00Z',
    };
  },
};
mock.module('../api/treatments', { namedExports: { treatmentsApi } });
mock.module('../api/doctors', {
  namedExports: { doctorsApi: { list: async () => ({ results: [{ id: 'doctor-001', is_active: true, first_name: 'دکتر', last_name: 'آزمایشی', specialty: '' }] }) } },
});
mock.module('../api/insurance', {
  namedExports: { insuranceApi: { listTariffs: async () => ({ results: [] }), listPatientReferrals: async () => [], resolveTariffVersion: async () => { throw new Error('not used'); }, listInsurerTariffVersions: async () => ({ results: [] }) } },
});
const { ApiTreatmentSessionsPanel } = await import('./ApiTreatmentSessionsPanel');

afterEach(() => {
  cleanup();
  createItemCalls.length = 0;
});

test('adds selected tooth links to the treatment item payload', async () => {
  render(
    <ApiTreatmentSessionsPanel
      patientId="patient-001"
      patientName="بیمار آزمایشی"
      canRead
      canCreate
      canUpdate
      canApprove
      canReadHistory={false}
      canCreateItem
      canUseTariffs={false}
      canUseReferrals={false}
      canUseInsurerTariffItems={false}
    />,
  );

  await screen.findByText('TR-000001');
  fireEvent.click(screen.getByRole('button', { name: /TR-000001/ }));
  fireEvent.click(await screen.findByRole('button', { name: 'ثبت خدمت' }));

  fireEvent.change(await screen.findByLabelText('عنوان خدمت *'), { target: { value: 'ترمیم' } });
  fireEvent.change(screen.getByLabelText('مبلغ خدمت (ریال) *'), { target: { value: '1000' } });
  fireEvent.change(await screen.findByLabelText('انتخاب دندان'), { target: { value: '11' } });
  fireEvent.click(screen.getByRole('button', { name: 'افزودن دندان' }));
  assert.ok(screen.getByText(/۱۱ · دندان پیشین مرکزی بالا راست/));

  fireEvent.click(screen.getByRole('button', { name: 'ثبت خدمت در سرور' }));
  await waitFor(() => assert.equal(createItemCalls.length, 1));
  assert.equal(createItemCalls[0].sessionId, 'session-001');
  assert.deepEqual(createItemCalls[0].input.tooth_links, [{ fdi_code: '11' }]);
});
