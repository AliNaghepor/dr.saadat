import test, { afterEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import type { PatientFinancialSummary } from '../api/patients';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';

let permissions: string[] = ['patients.read'];
let listResult: { count: number; next: string|null; previous: string|null; results: Array<{ id: string; file_number: number; first_name: string; last_name: string; gender: string; mobile: string; landline: string; national_id: string; primary_doctor: null; organization_name?: string; insurer_name?: string }> } = {
  count: 1,
  next: null,
  previous: null,
  results: [{
    id: 'patient-001',
    file_number: 123,
    first_name: 'آزمایشی',
    last_name: 'بیمار',
    gender: 'unspecified',
    mobile: '09120000000',
    landline: '02100000000', national_id: '0012345679',
    primary_doctor: null,
  }],
};
let listError: Error | null = null;
let financialSummary: PatientFinancialSummary|undefined;
let createCalls: Array<Record<string, unknown>> = [];
let listCalls: Array<Record<string, unknown>> = [];
let medicalCalls = 0;
let importantHistory = false;
let failCreate = false;
let allowedUpdates: Array<Record<string,unknown>>|null = null;

const patientsApi = {
  listAssignmentDoctors: async () => ({results:[{id:'new',full_name:'پزشک فعال'}],next:null}),
  list: async (params: Record<string, unknown>) => {
    listCalls.push(params);
    if (listError) throw listError;
    return listResult;
  },
  get: async (id:string) => ({...listResult.results[0],id,financial_summary:financialSummary,physical_cbct_received:importantHistory,primary_doctor_id:'old',primary_doctor:{full_name:'پزشک قبلی'},organization_id:2,organization_name:'سازمان قبلی',marital_status:'former',birth_date_jalali:'1375/01/15',address:'آدرس تست'}),
  create: async (payload: Record<string, unknown>) => {
    createCalls.push(payload);
    if(failCreate) throw Error('Temporary error');
    return {id: 'patient-new', file_number: 124};
  },
  getMedical: async () => ({ version:'v1', has_opg:importantHistory, allergies:importantHistory?[{substance:"حساسیت نمونه"}]:[], conditions:[], medications:[] }),
  updateMedical: async () => {medicalCalls += 1;},
  update: async (id:string,payload:Record<string,unknown>) => {
    if(!allowedUpdates)throw new Error('Unexpected patientsApi.update call');
    allowedUpdates.push(payload);
    return {...listResult.results[0],id,operation_id:'test-op',tracking_code:'PAT-1'};
  },
};

mock.module('../api/patients', {
  namedExports: {
    patientsApi,
    patientOptionsApi: {list: async () => [{id:1,category:'marital_status',value:'single',label:'مجرد',is_active:true,sort_order:0},{id:2,category:'marital_status',value:'former',label:'گزینه قدیم',is_active:false,sort_order:1}]},
    listPatientOrganizations: async () => ({results:[{id:1,name:'سازمان فعال',is_active:true},{id:2,name:'سازمان قبلی',is_active:false}],next:null}),
  },
});
mock.module('../context/ClinicContext', {
  namedExports: {
    // WindowFrame is imported by the license shell even in a browser test.
    useClinicOptional: () => null,
    useClinic: () => ({
      currentUser: { apiPermissionCodes: permissions },
    }),
  },
});
mock.module('./ApiDentalChartPanel', {
  namedExports: { ApiDentalChartPanel: () => null },
});
mock.module('./ApiTreatmentSessionsPanel', {
  namedExports: { ApiTreatmentSessionsPanel: () => null },
});
mock.module('./ApiPatientPaymentPanel', {
  namedExports: { ApiPatientPaymentPanel: () => null },
});

const { ApiPatientsPage } = await import('./ApiPatientsPage');

afterEach(() => {
  cleanup();
  permissions = ['patients.read'];
  listError = null;
  financialSummary = undefined;
  listCalls = [];
  createCalls = [];
  medicalCalls = 0;
  importantHistory = false;
  failCreate = false;
  allowedUpdates = null;
  listResult = {
    count: 1,
    next: null,
    previous: null,
    results: [{
      id: 'patient-001',
      file_number: 123,
      first_name: 'آزمایشی',
      last_name: 'بیمار',
      gender: 'unspecified',
      mobile: '09120000000',
      landline: '02100000000', national_id: '0012345679',
      primary_doctor: null,
    }],
  };
});

test('blocks the patient directory when patients.read is missing', () => {
  permissions = ['patients.create'];

  render(<ApiPatientsPage />);

  assert.match(screen.getByRole('alert').textContent || '', /patients\.read/);
  assert.equal(listCalls.length, 0);
});

test('initially hides patients and loads the directory only on explicit request', async () => {
  render(<ApiPatientsPage />);
  assert.equal(listCalls.length,0);
  assert.equal(screen.queryByText('آزمایشی بیمار'),null);
  fireEvent.click(screen.getByRole('button',{name:'نمایش همه بیماران'}));

  assert.ok(await screen.findByText('آزمایشی بیمار'));
  assert.ok(screen.getByText('0012345679'));
  assert.ok(screen.getByText('09120000000 - 02100000000'));
  await waitFor(() => assert.equal(listCalls.length, 1));
  assert.deepEqual(listCalls[0], {
    q: undefined,
    page: 1,
    page_size: 10,
    ordering: 'file_number',
  });

  fireEvent.change(screen.getByPlaceholderText(/جستجو بر اساس نام/), {
    target: { value: 'آزمایشی' },
  });
  fireEvent.click(screen.getByRole('button', { name: 'جستجو' }));

  await waitFor(() => assert.equal(listCalls.length, 2));
  assert.equal(listCalls[1].q, 'آزمایشی');
  assert.equal(listCalls[1].page, 1);
  assert.equal(listCalls[1].match, 'first');
  assert.equal(listCalls[1].page_size, 1);
  assert.ok(await screen.findByRole('heading',{name:'آزمایشی بیمار'}));
  fireEvent.click(screen.getByRole('button',{name:'بازگشت به فهرست بیماران'}));
  assert.ok(await screen.findByRole('button',{name:'آزمایشی بیمار'}));
  assert.equal(screen.queryByRole('heading',{name:'آزمایشی بیمار'}),null);
});

test('renders an accessible error when the patient API request fails', async () => {
  listError = new Error('ارتباط با سرور برقرار نشد');

  render(<ApiPatientsPage />);
  fireEvent.click(screen.getByRole('button',{name:'نمایش همه بیماران'}));

  assert.match(
    (await screen.findByRole('alert')).textContent || '',
    /دریافت فهرست بیماران ناموفق بود/,
  );
});


test('opens patient creation in the main workspace without a modal and returns to list', async () => {
  permissions = ['patients.read', 'patients.create'];
  render(<ApiPatientsPage />);
  fireEvent.click(screen.getByRole('button',{name:'نمایش همه بیماران'}));
  await screen.findByText('آزمایشی بیمار');
  fireEvent.click(screen.getByRole('button', {name: 'ایجاد پرونده بیمار'}));
  assert.ok(screen.getByRole('heading', {name: 'ایجاد پرونده بیمار'}));
  assert.equal(screen.queryByRole('dialog'), null);
  const form = screen.getByRole('form', {name: 'ایجاد پرونده بیمار'});
  assert.equal(form.closest('.fixed'), null);
  assert.equal(screen.queryByText('آزمایشی بیمار'), null);
  fireEvent.click(screen.getByRole('button', {name: 'بازگشت به فهرست بیماران'}));
  assert.ok(screen.getByText('آزمایشی بیمار'));
  assert.equal(createCalls.length, 0);
});

test('shows missing identity fields and saves through the real patient API contract', async () => {
  permissions = ['patients.read', 'patients.create'];
  render(<ApiPatientsPage />);
  fireEvent.click(screen.getByRole('button',{name:'نمایش همه بیماران'}));
  await screen.findByText('آزمایشی بیمار');
  fireEvent.click(screen.getByRole('button', {name: 'ایجاد پرونده بیمار'}));
  fireEvent.submit(screen.getByRole('form', {name: 'ایجاد پرونده بیمار'}));
  assert.match(screen.getByRole('alert').textContent || '', /نام بیمار الزامی است/);
  assert.match(screen.getByRole('alert').textContent || '', /تاریخ تولد الزامی است/);
  assert.match(screen.getByRole('alert').textContent || '', /تلفن ثابت الزامی است/);
  assert.equal(createCalls.length, 0);
  fireEvent.change(screen.getByLabelText('نام',{exact:true}), {target:{value:'بیمار'}});
  fireEvent.change(screen.getByLabelText('نام خانوادگی',{exact:true}), {target:{value:'جدید'}});
  fireEvent.change(screen.getByLabelText(/^شناسه جایگزین/), {target:{value:'TEST-001'}});
  fireEvent.change(screen.getByLabelText('جنسیت',{exact:true}), {target:{value:'male'}});
  fireEvent.change(screen.getByLabelText('تاریخ تولد شمسی',{exact:true}), {target:{value:'1375/01/15'}});
  fireEvent.change(screen.getByLabelText('تلفن همراه',{exact:true}), {target:{value:'09120000000'}});
  fireEvent.change(screen.getByLabelText('تلفن ثابت',{exact:true}), {target:{value:'02100000000'}});
  fireEvent.change(screen.getByLabelText('نشانی',{exact:true}), {target:{value:'نشانی آزمایشی'}});
  await screen.findByRole('option',{name:'پزشک فعال'});
  fireEvent.change(screen.getByRole('combobox',{name:/پزشک معالج اصلی/}),{target:{value:'new'}});
  await waitFor(()=>assert.ok(screen.getByRole('option',{name:'مجرد'})));
  const marital = screen.getByLabelText('وضعیت تأهل',{exact:true}) as HTMLSelectElement;
  assert.equal(marital.required,false);
  assert.equal(marital.value,'');
  await waitFor(()=>assert.equal((screen.getByRole('button',{name:'ایجاد پرونده'}) as HTMLButtonElement).disabled,false));
  fireEvent.submit(screen.getByRole('form', {name:'ایجاد پرونده بیمار'}));
  await waitFor(() => assert.equal(createCalls.length,1));
  assert.equal(createCalls[0].alternate_identifier,'TEST-001');
  assert.equal(createCalls[0].primary_doctor_id,'new');
  assert.equal(createCalls[0].marital_status,'');
  assert.ok(await screen.findByText(/پرونده بیمار با موفقیت ایجاد شد/));
});

test('opens a patient record in the workspace and preserves search when returning', async () => {
  render(<ApiPatientsPage />);
  fireEvent.click(screen.getByRole('button',{name:'نمایش همه بیماران'}));
  const button = await screen.findByRole('button',{name:'آزمایشی بیمار'});
  fireEvent.click(button);
  assert.ok(await screen.findByRole('heading',{name:'آزمایشی بیمار'}));
  assert.equal(screen.queryByRole('button',{name:'سوابق پزشکی'}),null);
  fireEvent.click(screen.getByRole('button',{name:'بازگشت به فهرست بیماران'}));
  assert.ok(await screen.findByRole('button',{name:'آزمایشی بیمار'}));
});

test('new patients see only active choices and edits retain disabled historical assignments', async()=>{
  permissions=['patients.read','patients.create','patients.update','patients.assign_primary_doctor','doctors.read'];
  render(<ApiPatientsPage/>);
  fireEvent.click(screen.getByRole('button',{name:'نمایش همه بیماران'}));
  await screen.findByText('آزمایشی بیمار');
  fireEvent.click(screen.getByRole('button',{name:'ایجاد پرونده بیمار'}));
  await screen.findByRole('option',{name:'پزشک فعال'});
  assert.ok(screen.getByRole('option',{name:'سازمان فعال'}));
  for(const name of ['پزشک قبلی','سازمان قبلی','گزینه قدیم'])assert.equal(screen.queryByRole('option',{name}),null);
  fireEvent.click(screen.getByRole('button',{name:'بازگشت به فهرست بیماران'}));
  fireEvent.click(screen.getByRole('button',{name:'ویرایش'}));
  await screen.findByRole('form',{name:'ویرایش پرونده بیمار'});
  for(const name of [/پزشک قبلی/,/سازمان قبلی/,/گزینه قدیم/]){
    const item=await screen.findByRole('option',{name}) as HTMLOptionElement;
    assert.ok(item.disabled && item.selected);
  }
});

test('shows one phone without a missing-number placeholder', async()=>{
  const {formatPatientPhones}=await import('../utils/patientDisplay');
  assert.equal(formatPatientPhones('0123',''),'0123');
  assert.equal(formatPatientPhones(null,'021'),'021');
  assert.equal(formatPatientPhones('',''),'');
});

test('sends medical text in the single create request and keeps the form on failure', async () => {
  permissions = ['patients.read', 'patients.create', 'patients.update', 'clinical.confidential.read', 'settings.manage'];
  failCreate = true;
  render(<ApiPatientsPage />);
  fireEvent.click(screen.getByRole('button', {name:'ایجاد پرونده بیمار'}));
  const form = screen.getByRole('form', {name:'ایجاد پرونده بیمار'});
  const medical = screen.getByLabelText('داروهای مصرفی');
  assert.equal(medical.closest('form'), form);
  assert.equal(screen.queryByRole('button',{name:/مدیریت فهرست/}),null);
  fireEvent.change(screen.getByLabelText('نام',{exact:true}), {target:{value:'بیمار'}});
  fireEvent.change(screen.getByLabelText('نام خانوادگی',{exact:true}), {target:{value:'جدید'}});
  fireEvent.change(screen.getByLabelText(/^شناسه جایگزین/), {target:{value:'TEST-001'}});
  fireEvent.change(screen.getByLabelText('جنسیت',{exact:true}), {target:{value:'male'}});
  fireEvent.change(screen.getByLabelText('تاریخ تولد شمسی',{exact:true}), {target:{value:'1375/01/15'}});
  fireEvent.change(screen.getByLabelText('تلفن همراه',{exact:true}), {target:{value:'09120000000'}});
  fireEvent.change(screen.getByLabelText('تلفن ثابت',{exact:true}), {target:{value:'02100000000'}});
  fireEvent.change(screen.getByLabelText('نشانی',{exact:true}), {target:{value:'نشانی آزمایشی'}});
  await screen.findByRole('option',{name:'پزشک فعال'});
  fireEvent.change(screen.getByRole('combobox',{name:/پزشک معالج اصلی/}),{target:{value:'new'}});
  await waitFor(()=>assert.ok(screen.getByRole('option',{name:'مجرد'})));
  fireEvent.change(screen.getByLabelText('وضعیت تأهل',{exact:true}), {target:{value:'single'}});
  fireEvent.change(medical, {target:{value:'داروی فرضی'}});
  fireEvent.submit(form);
  await screen.findByRole('alert');
  assert.equal((medical as HTMLTextAreaElement).value,'داروی فرضی');
  assert.equal(createCalls.length,1);
  assert.deepEqual(createCalls[0].initial_medical,{allergies:[],conditions:[],medications:[{name:'داروی فرضی'}]});
  assert.equal(medicalCalls,0);
  failCreate = false;
  allowedUpdates = null;
  fireEvent.submit(form);
  await screen.findByText(/پرونده و سابقهٔ پزشکی ذخیره شد/);
  assert.equal(createCalls.length,2);
  assert.equal(medicalCalls,0);
});

test('keeps treatment and payment history but does not offer cross-module writes in the patient chart', async () => {
  permissions = ['patients.read', 'patients.update', 'treatments.read', 'treatments.create',
    'treatments.update', 'finance.patient_payment.record', 'finance.patient_payment.view',
    'finance.create_installment_plan', 'documents.create', 'insurance.referrals.create'];
  render(<ApiPatientsPage />);
  fireEvent.click(screen.getByRole('button',{name:'نمایش همه بیماران'}));
  await screen.findByText('آزمایشی بیمار');
  fireEvent.click(screen.getByRole('button',{name:'مشاهده پرونده'}));
  await screen.findByRole('heading',{name:'آزمایشی بیمار'});
  assert.ok(screen.getByRole('button',{name:'سوابق درمان'}));
  assert.ok(screen.getByRole('button',{name:'سوابق پرداخت'}));
  assert.equal(screen.queryByRole('button',{name:/ثبت دریافت وجه|جلسه جدید|ایجاد برنامه اقساط|افزودن سند|ثبت معرفی‌نامه/}),null);
});


test('directory displays only the insurer and does not offer a gender filter', async () => {
  listResult.results[0] = {
    ...listResult.results[0], organization_name: 'سازمان آزمایشی',
    insurer_name: 'بیمه نمونه',
  };
  render(<ApiPatientsPage />);
  fireEvent.click(screen.getByRole('button', { name: 'نمایش همه بیماران' }));
  assert.ok(await screen.findByText('بیمه نمونه'));
  assert.ok(screen.getByRole('columnheader', { name: 'بیمه' }));
  assert.equal(screen.queryByText('سازمان آزمایشی'), null);
  assert.equal(screen.queryByRole('combobox', { name: 'فیلتر جنسیت' }), null);
});


test('shows overpayment as credit in the record header', async () => {
  permissions = ['patients.read', 'finance.patient_summary.read'];
  financialSummary = {balance_rial:-250000, installment_remaining_rial:0, credit_rial:250000};
  render(<ApiPatientsPage />);
  fireEvent.click(screen.getByRole('button',{name:'نمایش همه بیماران'}));
  fireEvent.click(await screen.findByRole('button',{name:'آزمایشی بیمار'}));
  const card = (await screen.findByText('بستانکاری بیمار')).parentElement;
  assert.ok(card?.closest('.record-finance'));
  assert.match(card?.textContent ?? '', /[۲2][۵5][۰0][٬,][۰0]{3}/);
  assert.equal(screen.queryByText('بدهی بیمار',{exact:true}),null);
});


test('a permitted manager can choose a different active doctor in the shared editor',async()=>{
  permissions=['patients.read','patients.update','patients.assign_primary_doctor'];
  allowedUpdates=[];
  render(<ApiPatientsPage/>);
  fireEvent.click(screen.getByRole('button',{name:'نمایش همه بیماران'}));
  await screen.findByText('آزمایشی بیمار');
  fireEvent.click(screen.getByRole('button',{name:'ویرایش'}));
  const select=await screen.findByRole('combobox',{name:'پزشک معالج اصلی'});
  await screen.findByRole('option',{name:'پزشک فعال'});
  fireEvent.change(select,{target:{value:'new'}});
  fireEvent.change(screen.getByLabelText('جنسیت',{exact:true}),{target:{value:'male'}});
  fireEvent.click(screen.getByRole('button',{name:'ذخیره تغییرات'}));
  await waitFor(()=>assert.equal(allowedUpdates?.[0]?.primary_doctor_id,'new'));
});

test('a user without doctor reassignment permission sees the doctor but cannot change it',async()=>{
  permissions=['patients.read','patients.update'];
  render(<ApiPatientsPage/>);
  fireEvent.click(screen.getByRole('button',{name:'نمایش همه بیماران'}));
  await screen.findByText('آزمایشی بیمار');
  fireEvent.click(screen.getByRole('button',{name:'ویرایش'}));
  const select=await screen.findByRole('combobox',{name:'پزشک معالج اصلی'}) as HTMLSelectElement;
  assert.equal(select.disabled,true);
  assert.equal(select.selectedOptions[0].textContent,'پزشک قبلی');
});

test('shows only flagged notes and opens payment history via both finance cards', async()=>{
  permissions=['patients.read','clinical.confidential.read','finance.patient_summary.read','finance.patient_payment.record'];
  importantHistory=true;
  financialSummary={balance_rial:18000,installment_remaining_rial:6000};
  render(<ApiPatientsPage/>);
  fireEvent.click(screen.getByRole('button',{name:'نمایش همه بیماران'}));
  fireEvent.click(await screen.findByRole('button',{name:'آزمایشی بیمار'}));
  const summary=await screen.findByRole('region',{name:'نکات مهم'});
  await waitFor(()=>assert.match(summary.textContent??'',/حساسیت نمونه/));
  assert.match(summary.textContent??'',/CBCT فیزیکی تحویل شد/);
  assert.match(summary.textContent??'',/تصویر OPG تحویل شد/);
  assert.doesNotMatch(summary.textContent??'',/داروی مصرفی|تحویل ثبت نشده/);
  fireEvent.click(screen.getByRole('button',{name:/بدهی بیمار/}));
  assert.equal(screen.getByRole('button',{name:'سوابق پرداخت'}).getAttribute('aria-current'),'page');
  assert.ok(screen.getByRole('button',{name:'ثبت پرداخت جدید'}));
  fireEvent.click(screen.getByRole('button',{name:'خلاصه و وضعیت سلامت'}));
  fireEvent.click(screen.getByRole('button',{name:/مانده اقساط/}));
  assert.equal(screen.getByRole('button',{name:'سوابق پرداخت'}).getAttribute('aria-current'),'page');
});

test('birth calendar uses ungrouped Jalali years, updates creation and retains date in editing',async()=>{
  permissions=['patients.read','patients.create','patients.update','doctors.read'];
  render(<ApiPatientsPage/>);
  fireEvent.click(screen.getByRole('button',{name:'نمایش همه بیماران'}));
  await screen.findByText('آزمایشی بیمار');
  fireEvent.click(screen.getByRole('button',{name:'ایجاد پرونده بیمار'}));
  fireEvent.click(screen.getByRole('button',{name:'انتخاب تاریخ تولد از تقویم'}));
  const year=screen.getByRole('combobox',{name:'سال'}) as HTMLSelectElement;
  assert.ok(Array.from(year.options).some(option=>option.text==='۱۳۷۵'));
  assert.ok(Array.from(year.options).every(option=>/^[۰-۹]{4}$/.test(option.text)));
  fireEvent.change(year,{target:{value:'1375'}});
  fireEvent.change(screen.getByRole('combobox',{name:'ماه'}),{target:{value:'1'}});
  fireEvent.click(screen.getByRole('button',{name:'۱۳۷۵/۰۱/۱۵'}));
  assert.equal((screen.getByLabelText('تاریخ تولد شمسی',{exact:true}) as HTMLInputElement).value,'۱۳۷۵/۰۱/۱۵');
  fireEvent.click(screen.getByRole('button',{name:'بازگشت به فهرست بیماران'}));
  fireEvent.click(screen.getByRole('button',{name:'ویرایش'}));
  await screen.findByRole('form',{name:'ویرایش پرونده بیمار'});
  fireEvent.click(screen.getByRole('button',{name:'انتخاب تاریخ تولد از تقویم'}));
  assert.equal(screen.getByRole('button',{name:'۱۳۷۵/۰۱/۱۵'}).getAttribute('aria-pressed'),'true');
});

test('submitted Persian file number opens only the returned patient and can be submitted again', async () => {
  render(<ApiPatientsPage />);
  const search = screen.getByLabelText('جستجوی پرونده بیمار');
  fireEvent.change(search, {target:{value:'۱'}});
  fireEvent.submit(search.closest('form')!);
  await screen.findByRole('heading',{name:'آزمایشی بیمار'});
  assert.deepEqual(listCalls[0], {q:'۱',match:'first',page:1,page_size:1,ordering:'file_number'});
  fireEvent.click(screen.getByRole('button',{name:'بازگشت به فهرست بیماران'}));
  fireEvent.submit(screen.getByLabelText('جستجوی پرونده بیمار').closest('form')!);
  await screen.findByRole('heading',{name:'آزمایشی بیمار'});
  assert.equal(listCalls.length,2);
});
