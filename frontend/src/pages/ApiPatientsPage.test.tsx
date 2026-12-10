import test, { afterEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';

let permissions: string[] = ['patients.read'];
let listResult = {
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
let createCalls: Array<Record<string, unknown>> = [];
let listCalls: Array<Record<string, unknown>> = [];

const patientsApi = {
  list: async (params: Record<string, unknown>) => {
    listCalls.push(params);
    if (listError) throw listError;
    return listResult;
  },
  get: async (id:string) => ({...listResult.results[0],id,primary_doctor_id:'old',primary_doctor:{full_name:'پزشک قبلی'},organization_id:2,organization_name:'سازمان قبلی',marital_status:'former',birth_date_jalali:'1375/01/15',address:'آدرس تست'}),
  create: async (payload: Record<string, unknown>) => {
    createCalls.push(payload);
    return {id: 'patient-new', file_number: 124};
  },
  update: async () => { throw new Error('Unexpected patientsApi.update call'); },
};

mock.module('../api/patients', {
  namedExports: {
    patientsApi,
    patientOptionsApi: {list: async () => [{id:1,category:'marital_status',value:'single',label:'مجرد',is_active:true,sort_order:0},{id:2,category:'marital_status',value:'former',label:'گزینه قدیم',is_active:false,sort_order:1}]},
    listPatientOrganizations: async () => ({results:[{id:1,name:'سازمان فعال',is_active:true},{id:2,name:'سازمان قبلی',is_active:false}],next:null}),
  },
});
mock.module('../api/doctors',{namedExports:{doctorsApi:{
  list:async()=>({results:[{id:'new',first_name:'پزشک',last_name:'فعال',is_active:true},
    {id:'old',first_name:'پزشک',last_name:'قبلی',is_active:false}],next:null}),
}}});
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
  listCalls = [];
  createCalls = [];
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
  await waitFor(()=>assert.ok(screen.getByRole('option',{name:'مجرد'})));
  fireEvent.change(screen.getByLabelText('وضعیت تأهل',{exact:true}), {target:{value:'single'}});
  await waitFor(()=>assert.equal((screen.getByRole('button',{name:'ایجاد پرونده'}) as HTMLButtonElement).disabled,false));
  fireEvent.submit(screen.getByRole('form', {name:'ایجاد پرونده بیمار'}));
  await waitFor(() => assert.equal(createCalls.length,1));
  assert.equal(createCalls[0].alternate_identifier,'TEST-001');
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
