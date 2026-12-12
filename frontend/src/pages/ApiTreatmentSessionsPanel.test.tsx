import test, { afterEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';

const registrations: Record<string, unknown>[] = [];
const searches: Array<{ q?: string; page?: number }> = [];
const insurerSearches: Array<{ q:string; insurer_id?:string; max_price_rial?:number }> = [];
const first = { id: 'item-x', treatment_name_snapshot: 'ترمیم اول', tooth_links: [{fdi_code:'16',palmer_code:'6 UR'}],
  doctor_name:'پزشک نمونه', treatment_price_snapshot:'10000', patient_share:'10000', insurance_share:'0', status:'completed', note:'یادداشت اول' };
const second = {...first,id:'item-y',treatment_price_snapshot:'1250000', patient_share:'530000', insurance_share:'720000',
  insurance_alternative_tariff_item_id:'eq-1', insurance_alternative_tariff_snapshot:{ code:'EQUIV', price_rial:900000 },
  insurance_letter_snapshot:{ insurance_base_amount_rial:900000, franchise_percent:'20.00', franchise_amount_rial:180000, tariff_difference_patient_rial:350000 },treatment_name_snapshot:'درمان دوم',note:'یادداشت دوم'};
const session = { id: 'session-a', session_number: 'SESSION-A', session_date: '2026-12-01', status: 'open', note: '', items: [first,second] };
let notation: 'fdi' | 'palmer' = 'fdi';
mock.module('../context/ClinicContext', { namedExports: { useClinic: () => ({ currentUser: { toothNumberDisplay:notation } }) } });
mock.module('../components/auth/ApiLicenseActivation', { namedExports: { useApiLicenseStatus: () => ({ read_only: false }) } });
mock.module('../api/doctors', { namedExports: { doctorsApi: {
  list: async () => ({ results: [{ id: 'doctor-a', first_name: 'پزشک', last_name: 'آزمایشی', is_active: true }] }),
} } });
mock.module('../api/insurance', { namedExports: { insuranceApi: {
  listTariffs: async (query: { q?: string; page?: number }) => {
    searches.push(query);
    return { results: [{ id: 'real-a', code: 'REAL', name: 'خدمت واقعی' }], next: null };
  },
  resolveTariffVersion: async () => ({ version_number: 1, price_rial: 10000, valid_from: '2026-01-01' }),
  listPatientReferrals: async () => [{ id: 'ref-a', insurer_id: 'insurer-a', insurer_name: 'بیمه آزمایشی', referral_number: 'REF-A',
    issued_on: '2026-01-01', expires_at: '2099-01-01', available_for_service: true, cap_amount_rial: 50000, remaining_cap_rial: 50000, franchise_percent: 10 }],
  searchInsurerTariffs: async (query: { q:string; insurer_id?:string; max_price_rial?:number }) => {
    insurerSearches.push(query);
    const rows = [
      {id:'primary-a',code:'MAIN',description:'خدمت بیمه',price_rial:10000,insurer_id:'insurer-a'},
      {id:'other',code:'OTHER',description:'بیمه دیگر',price_rial:4000,insurer_id:'insurer-b'},
      {id:'too-high',code:'TOO-HIGH',description:'Expensive alternative',price_rial:11000,insurer_id:'insurer-a'},
      {id:'equivalent-a',code:'EQUIV',description:'خدمت معادل',price_rial:8000,insurer_id:'insurer-a'},
    ].map(row => ({...row, insurer_name:row.insurer_id,version_number:1}));
    return {results: rows.filter(row => row.code.toLowerCase().includes(query.q.toLowerCase()) &&
      (!query.insurer_id || row.insurer_id === query.insurer_id) &&
      (query.max_price_rial === undefined || row.price_rial <= query.max_price_rial)), next:null};
  },
} } });
mock.module('../api/treatments', { namedExports: { treatmentsApi: {
  listSessions: async () => ({ results: [session], count: 1 }),
  createSession: async (input: Record<string, unknown>) => { registrations.push(input); return session; },
} } });
const { ApiTreatmentSessionsPanel } = await import('./ApiTreatmentSessionsPanel');
afterEach(() => { cleanup(); notation = 'fdi'; searches.length = 0; insurerSearches.length = 0; registrations.length = 0; });

for (const manager of [false, true]) {
  test('submits separate tariff identifiers and honors flag grants: ' + manager, async () => {
    let refreshed = 0;
    render(<ApiTreatmentSessionsPanel patientId="patient-a" patientName="بیمار" canRead canCreate canCreateItem
      canUpdate={manager} canReadHistory={false} canUseTariffs canUseReferrals canUseInsurerTariffItems
      canManageVisibility={manager} canCreateInsuranceOnly={manager} onFinancialChange={() => { refreshed++; }}/>);
    fireEvent.click(screen.getByRole('button', { name: 'ثبت خدمت جدید' }));
    fireEvent.change(screen.getByLabelText('جستجوی کد یا نام خدمت'), { target: { value: ' REAL ۱۲ ' } });
    await waitFor(() => assert.ok(searches.some(query => query.q === 'real 12')));
    const hit = await screen.findByRole('button', { name: /REAL/ });
    if (manager) fireEvent.click(hit);
    else fireEvent.keyDown(screen.getByRole('searchbox', { name: 'جستجوی کد یا نام خدمت' }), { key: 'Enter' });
    await screen.findByRole('option', { name: /REF-A/ });
    fireEvent.change(screen.getByLabelText('معرفی‌نامه بیمه'), { target: { value: 'ref-a' } });
    assert.equal(screen.queryByText(/خدمت انتخاب‌شده:/), null);
    fireEvent.click(screen.getByRole('button',{name:'بیمه با خدمت جایگزین'}));
    fireEvent.change(screen.getByLabelText('جستجوی کد یا نام خدمت'), {target:{value:'MAIN'}});
    fireEvent.click(await screen.findByRole('button',{name:/MAIN/}));
    const equivalentSearch = screen.getByRole('searchbox', {name:'جستجوی خدمت معادل بیمه'});
    fireEvent.change(equivalentSearch, {target:{value:'TOO-HIGH'}});
    await screen.findByText(/در محدودهٔ قیمت خدمت اصلی پیدا نشد/);
    assert.equal(screen.queryByRole('button',{name:/TOO-HIGH/}), null);
    fireEvent.change(equivalentSearch, {target:{value:'EQUIV'}});
    const result = await screen.findByRole('button', {name:/EQUIV/});
    if (manager) fireEvent.click(result);
    else fireEvent.keyDown(equivalentSearch,{key:'Enter'});
    assert.ok(insurerSearches.some(query => query.q === 'main' && query.insurer_id === 'insurer-a'));
    assert.ok(insurerSearches.some(query => query.q === 'equiv' && query.insurer_id === 'insurer-a' && query.max_price_rial === 10000));
    if (manager) {
      fireEvent.click(screen.getByRole('checkbox', { name: 'مخفی از منشی' }));
      fireEvent.click(screen.getByRole('button', { name: 'صرفاً بیمه‌ای' }));
    } else {
      assert.equal(screen.queryByRole('checkbox', { name: 'مخفی از منشی' }), null);
      assert.equal(screen.queryByRole('button', { name: 'صرفاً بیمه‌ای' }), null);
    }
    fireEvent.click(screen.getByTitle('دندان 26'));
    const submit = screen.getByRole('button', { name: 'ثبت درمان' }) as HTMLButtonElement;
    await waitFor(() => assert.equal(submit.disabled, false));
    fireEvent.click(submit);
    await waitFor(() => assert.equal(refreshed, 1));
    assert.equal(registrations.length, 1);
    const item = registrations[0].initial_item as Record<string, unknown>;
    assert.equal('tariff_reference_id' in item, false);
    assert.equal(item.primary_insurer_tariff_item_id, 'primary-a');
    assert.equal(item.insurance_alternative_tariff_item_id, 'equivalent-a');
    assert.equal(item.insurance_referral_id, 'ref-a');
    assert.equal('confirm_referral_cap_overflow' in item, false);
    assert.equal('patient_share' in item, false);
    assert.equal('insurance_share' in item, false);
    assert.equal(item.hidden_from_reception, manager ? true : undefined);
    assert.equal(item.insurance_only, manager ? true : undefined);
  });
}


test('registers new treatment and selected teeth in one request after validation', async () => {
  render(<ApiTreatmentSessionsPanel patientId="patient-a" patientName="بیمار آزمایشی" canRead canCreate canCreateItem
    canUpdate={false} canReadHistory={false} canUseTariffs={false} canUseReferrals={false} canUseInsurerTariffItems={false}/>);
  fireEvent.click(screen.getByRole('button', { name: 'ثبت خدمت جدید' }));
  const submit=await screen.findByRole('button',{name:'ثبت درمان'});
  await waitFor(()=>assert.ok(!(submit as HTMLButtonElement).disabled));
  fireEvent.click(submit);
  assert.match((await screen.findByRole('alert')).textContent??'',/شمارهٔ دندان/);
  assert.equal(registrations.length,0);
  fireEvent.change(screen.getByLabelText(/عنوان خدمت/),{target:{value:'ترمیم آزمایشی'}});
  fireEvent.change(screen.getByLabelText(/مبلغ خدمت/),{target:{value:'۱۲۵۰۰۰۰'}});
  const first = screen.getByTitle('دندان 16');
  const second = screen.getByTitle('دندان 26');
  fireEvent.click(submit);
  assert.match((await screen.findByRole('alert')).textContent ?? '', /شمارهٔ دندان/);
  assert.equal(registrations.length, 0);
  fireEvent.click(first);
  fireEvent.click(second);
  assert.equal(first.getAttribute('aria-pressed'),'false');
  assert.equal(second.getAttribute('aria-pressed'),'true');
  assert.equal(screen.queryByRole('button',{name:/تاریخ درمان/}),null);
  fireEvent.click(submit);
  await waitFor(()=>assert.equal(registrations.length,1));
  assert.equal('session_date' in registrations[0],false);
  assert.deepEqual(registrations[0].initial_item,{
    doctor_id:'doctor-a', note:'', tooth_links:[{fdi_code:'26'}],
    treatment_name_snapshot:'ترمیم آزمایشی', treatment_price_snapshot:'1250000',
  });
});


test('lists each historical treatment as its own row and opens only that treatment', async () => {
  render(<ApiTreatmentSessionsPanel patientId="patient-a" patientName="بیمار" canRead canCreate canCreateItem
    canUpdate={false} canReadHistory={false} canUseTariffs={false} canUseReferrals={false} canUseInsurerTariffItems={false}/>);
  const table = await screen.findByRole('table',{name:'فهرست درمان‌های بیمار'});
  assert.equal(within(table).getAllByRole('row').length,3);
  assert.equal(screen.queryByText(/SESSION-A|جلسه/),null);
  fireEvent.click(within(table).getByRole('button',{name:'جزئیات درمان: ترمیم اول'}));
  const dialog=screen.getByRole('dialog',{name:'جزئیات درمان'});
  assert.ok(within(dialog).getByText(/یادداشت اول/));
  assert.equal(within(dialog).queryByText(/درمان دوم|یادداشت دوم|جلسه/),null);
});


test('patient opens on history and registration is explicit; permanent tooth survives dentition switch', async () => {
  render(<ApiTreatmentSessionsPanel patientId="patient-a" patientName="بیمار" canRead canCreate canCreateItem
    canUpdate={false} canReadHistory={false} canUseTariffs={false} canUseReferrals={false} canUseInsurerTariffItems={false}/>);
  await screen.findByRole('table',{name:'فهرست درمان‌های بیمار'});
  assert.equal(screen.queryByTitle('دندان 16'), null);
  fireEvent.click(screen.getByRole('button',{name:'ثبت خدمت جدید'}));
  const tooth=await screen.findByTitle('دندان 16');
  fireEvent.click(tooth);
  assert.equal(tooth.getAttribute('aria-pressed'),'true');
  fireEvent.click(screen.getByRole('button',{name:'شیری'}));
  assert.ok(screen.getByTitle('دندان 55'));
  assert.ok(screen.getAllByRole('group',{name:'راست بیمار'}).length === 2);
  assert.ok(screen.getAllByRole('group',{name:'چپ بیمار'}).length === 2);
  assert.ok(screen.getByRole('button',{name:'برداشتن انتخاب دندان ۱۶'}));
  fireEvent.click(screen.getByRole('button',{name:'دائم'}));
  assert.equal(screen.getByTitle('دندان 16').getAttribute('aria-pressed'),'true');
  assert.equal(screen.queryByRole('table',{name:'فهرست درمان‌های بیمار'}),null);
  fireEvent.click(screen.getByRole('button',{name:'انصراف',exact:true}));
  assert.ok(screen.getByRole('table',{name:'فهرست درمان‌های بیمار'}));
});

test('shows actual amounts and recorded equivalent breakdown without treatment status', async () => {
  render(<ApiTreatmentSessionsPanel patientId="patient-a" patientName="بیمار" canRead canCreate={false}
    canCreateItem={false} canUpdate={false} canReadHistory={false} canUseTariffs={false} canUseReferrals={false} canUseInsurerTariffItems={false}/>);
  await screen.findByRole('columnheader', { name: 'قیمت کل (ریال)' });
  assert.equal(screen.queryByRole('columnheader', {name:'وضعیت'}), null);
  const number = new Intl.NumberFormat('fa-IR');
  const row = screen.getAllByRole('row')[2];
  for (const amount of [1250000, 720000, 530000]) assert.ok(within(row).getByText(number.format(amount), {exact:true}));
  assert.ok(within(row).getByText('معادل بیمه · ریز محاسبه'));
  for (const amount of [900000, 180000, 350000]) assert.match(row.textContent ?? '', new RegExp(number.format(amount)));
});

test('empty or cleared service search does not show or request catalog results', async () => {
  render(<ApiTreatmentSessionsPanel patientId="patient-a" patientName="بیمار" canRead canCreate canCreateItem canUseTariffs
    canUpdate={false} canReadHistory={false} canUseReferrals={false} canUseInsurerTariffItems={false}/>);
  fireEvent.click(screen.getByRole('button',{name:'ثبت خدمت جدید'}));
  const input = screen.getByRole('searchbox',{name:'جستجوی کد یا نام خدمت'});
  await new Promise(resolve => setTimeout(resolve,240));
  assert.equal(searches.length, 0);
  assert.equal(screen.queryByRole('list',{name:'نتیجهٔ جست‌وجوی خدمت'}), null);
  fireEvent.change(input, { target: { value: 'REAL' } });
  await screen.findByRole('button',{name:/REAL/});
  fireEvent.change(input, { target: { value: '  ' } });
  await new Promise(resolve => setTimeout(resolve,240));
  assert.deepEqual(searches.map(query => query.q), ['real']);
  assert.equal(screen.queryByRole('list',{name:'نتیجهٔ جست‌وجوی خدمت'}), null);
});

test('free registration selects an insurer catalogue without adding coverage or a referral', async () => {
  render(<ApiTreatmentSessionsPanel patientId="patient-a" patientName="بیمار" canRead canCreate canCreateItem canUseTariffs canUseInsurerTariffItems
    canUpdate={false} canReadHistory={false} canUseReferrals={false}/>);
  fireEvent.click(screen.getByRole('button',{name:'ثبت خدمت جدید'}));
  fireEvent.change(screen.getByLabelText('منبع تعرفهٔ خدمت اصلی'),{target:{value:'insurer'}});
  fireEvent.change(screen.getByLabelText('جستجوی کد یا نام خدمت'),{target:{value:'OTHER'}});
  fireEvent.click(await screen.findByRole('button',{name:/OTHER/}));
  fireEvent.click(screen.getByTitle('دندان 26'));
  fireEvent.click(screen.getByRole('button',{name:'ثبت درمان'}));
  await waitFor(()=>assert.equal(registrations.length,1));
  assert.deepEqual(registrations[0].initial_item,{doctor_id:'doctor-a',note:'',tooth_links:[{fdi_code:'26'}],primary_insurer_tariff_item_id:'other'});
  assert.equal(insurerSearches[0].insurer_id, undefined);
});

test('uses the same isolated Palmer glyph in list and treatment details', async () => {
  notation = 'palmer';
  render(<ApiTreatmentSessionsPanel patientId="patient-a" patientName="بیمار" canRead canCreate={false}
    canCreateItem={false} canUpdate={false} canReadHistory={false} canUseTariffs={false} canUseReferrals={false} canUseInsurerTariffItems={false}/>);
  const table = await screen.findByRole('table',{name:'فهرست درمان‌های بیمار'});
  const displayed = within(table).getAllByTitle(/Palmer upper-right.*FDI 16/)[0];
  assert.equal(displayed.textContent, '۶');
  assert.equal(displayed.querySelector('path')?.getAttribute('d'), 'M1 15H15V1');
  assert.equal(displayed.getAttribute('dir'), 'ltr');
  fireEvent.click(within(table).getAllByRole('button',{name:/جزئیات درمان/})[0]);
  const dialog = screen.getByRole('dialog',{name:'جزئیات درمان'});
  const detailTooth = within(dialog).getByTitle(/Palmer upper-right.*FDI 16/);
  assert.equal(detailTooth.textContent, '۶');
  assert.equal(detailTooth.querySelector('path')?.getAttribute('d'), 'M1 15H15V1');
});

test('draws readable Palmer corners in the adult and primary treatment picker and still selects canonical FDI', async () => {
  notation = 'palmer';
  const {container} = render(<ApiTreatmentSessionsPanel patientId="patient-a" patientName="Test" canRead canCreate canCreateItem
    canUpdate={false} canReadHistory={false} canUseTariffs canUseReferrals={false} canUseInsurerTariffItems={false}/>);
  fireEvent.click(screen.getByRole('button', { name: 'ثبت خدمت جدید' }));
  const chart = container.querySelector<HTMLElement>('.treatment-chart');
  assert.ok(chart);
  for (const [notation, quadrant, path] of [
    ['16', 'upper-right', 'M1 15H15V1'], ['26', 'upper-left', 'M1 1V15H15'],
    ['36', 'lower-left', 'M1 15V1H15'], ['46', 'lower-right', 'M1 1H15V15'],
  ]) {
    const display: HTMLElement = within(chart).getByTitle(new RegExp('FDI '+notation+'$'));
    assert.equal(display.textContent, '۶');
    assert.equal(display.getAttribute('dir'), 'ltr');
    assert.equal(display.querySelector('[data-quadrant]')?.getAttribute('data-quadrant'), quadrant);
    assert.equal(display.querySelector('path')?.getAttribute('d'), path);
  }
  const adultTooth = within(chart).getByTitle(/FDI 16$/).closest('button');
  assert.ok(adultTooth);
  fireEvent.click(adultTooth);
  assert.equal(adultTooth.getAttribute('aria-pressed'), 'true');
  fireEvent.click(within(chart).getByRole('button', { name: 'شیری' }));
  const primaryTooth = within(chart).getByTitle(/FDI 55$/);
  assert.equal(primaryTooth.textContent, 'E');
  assert.equal(primaryTooth.querySelector('[data-label]')?.getAttribute('data-label'), 'E');
  assert.equal(primaryTooth.querySelector('path')?.getAttribute('d'), 'M1 15H15V1');
  fireEvent.click(within(chart).getByRole('button', { name: 'دائم' }));
  assert.equal(adultTooth.getAttribute('aria-pressed'), 'true');
});
