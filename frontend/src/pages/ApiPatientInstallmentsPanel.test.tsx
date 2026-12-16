import { OperationNoticeContext, type OperationNotice } from '../context/operationNotice';
import test, { afterEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';

const schedules = [{
  id: 'revision-a', plan_id: 'plan-a', revision_number: 1, installment_count: 2,
  installments: [
    { id: 'row-a', sequence: 1, due_date: '2027-01-01', amount_rial: 3000, paid_amount_rial: 1000, remaining_amount_rial: 2000, status: 'partial', is_overdue: true },
    { id: 'row-b', sequence: 2, due_date: '2027-02-01', amount_rial: 3000, paid_amount_rial: 0, remaining_amount_rial: 3000, status: 'unpaid', is_overdue: false },
  ],
}];
const linkCalls:Array<{patientId:string;query:Record<string,string>}>=[],cancelCalls:Array<{patientId:string;planId:string;installmentId:string;input:Record<string,string>}>=[];
const createCalls: Array<{ patientId: string; input: Record<string, unknown> }> = [];
const payCalls: Array<{ patientId: string; planId: string; input: Record<string, unknown> }> = [];
let eligibleCalls = 0;
const discountCalls: Array<{ patientId: string; input: Record<string, unknown> }> = [];
mock.module('../api/finance', {
  namedExports: {
    financeApi: {
      listPaymentChannels: async () => ({ results: [] }),
      recordPatientPayment: async () => { throw new Error('Installment must use scoped payment API'); },
    },
    patientFinanceApi: {
      createDiscount: async (patientId: string, input: Record<string, unknown>) => {
        discountCalls.push({ patientId, input });
        return { id: 'discount-a', amount_rial: input.amount_rial };
      },
      listInstallments: async () => ({ results: schedules, count: 1, next: null, previous: null }),
      listInstallmentPaymentLinks:async(patientId:string,query:Record<string,string>)=>{
        linkCalls.push({patientId,query});
        return {count:1,next:null,previous:null,results:[{id:'map-a',tracking_serial:42,receipt_id:'ledger-1',amount_rial:1000,receipt_created_at:'2027-01-01T08:30:00Z',cash_amount_rial:1000}]};
      },
      cancelInstallment:async(patientId:string,planId:string,installmentId:string,input:Record<string,string>)=>{
        cancelCalls.push({patientId,planId,installmentId,input});return {cancelled_amount_rial:2000};
      },
      getInstallmentCapacity: async () => {
        eligibleCalls++;
        return { non_installment_debt_rial: 6001, balance_rial: 11001, installment_remaining_rial: 5000 };
      },
      createInstallments: async (patientId: string, input: Record<string, unknown>) => {
        createCalls.push({ patientId, input });
        return { plan_id: 'plan-new' };
      },
      payInstallment: async (patientId: string, planId: string, input: Record<string, unknown>) => {
        payCalls.push({ patientId, planId, input });
        return { ledger_entry_id: 'ledger-1', tracking_serial: 42, amount_rial: Number(input.cash_amount_rial) + Number(input.salary_amount_rial ?? 0), mapping_ids: ['mapping-1'] };
      },
    },
  },
});
mock.module('../api/patients', { namedExports: { patientsApi: { get: async (id: string) => ({
  id, file_number: '000245', primary_doctor: { full_name: 'پزشک آزمایشی' },
  financial_summary: { non_installment_debt_rial: 6001, installment_remaining_rial: 5000 },
}) } } });
mock.module('../components/common/JalaliDateControl',{namedExports:{JalaliDateControl:({label,value,onChange}:{label:string;value:string;onChange:(value:string)=>void})=><label>{label}<input value={value} onChange={event=>onChange(event.target.value)}/></label>}});
mock.module('./PatientPrint', { namedExports: { PatientPrint: () => null } });
const { ApiPatientInstallmentsPanel } = await import('./ApiPatientInstallmentsPanel');
const { ApiPatientPaymentPanel } = await import('./ApiPatientPaymentPanel');
afterEach(() => {
  cleanup();
  createCalls.length = 0;linkCalls.length=0;cancelCalls.length=0;
  payCalls.length = 0;
  discountCalls.length = 0;
  eligibleCalls = 0;
});
const read = 'finance.view_installment_plan';
const create = 'finance.create_installment_plan';
const pay = ['finance.allocate_installment_payment', 'finance.patient_payment.record'];

test('read permission alone shows overdue schedule but no write controls', async () => {
  render(<ApiPatientInstallmentsPanel patientId="patient-a" patientName="بیمار" grants={[read]}/>);
  await screen.findByText('پرداخت ناقص');
  assert.equal(screen.queryByRole('button', { name: 'پرداخت کل برنامه' }), null);
  assert.equal(screen.queryByRole('button', { name: 'ایجاد برنامه اقساط' }), null);
  assert.equal(eligibleCalls, 0);
});

test('creates a patient-specific plan with validated chronological Jalali due dates', async () => {
  let refreshed = 0;
  render(<ApiPatientInstallmentsPanel patientId="patient-a" patientName="بیمار" grants={[read, create, 'patients.read']} onRecorded={() => { refreshed++; }}/>);
  fireEvent.click(screen.getByRole('button', { name: 'ایجاد برنامه اقساط' }));
  await waitFor(() => assert.equal(eligibleCalls, 1));
  await waitFor(()=>assert.equal((screen.getByRole('button',{name:'ثبت برنامه اقساط'}) as HTMLButtonElement).disabled,false));
  await waitFor(() => assert.equal(screen.queryByLabelText('انتخاب بدهی'), null));
  fireEvent.change(screen.getByLabelText('تعداد اقساط ماهانه'), { target: { value: '3' } });
  const first = screen.getByLabelText('تاریخ سررسید قسط اول (شمسی)');
  fireEvent.change(first, { target: { value: '۱۴۰۵/۱۳/۰۱' } });
  fireEvent.click(screen.getByRole('button', { name: 'ثبت برنامه اقساط' }));
  await screen.findByRole('alert');
  assert.equal(createCalls.length, 0);
  fireEvent.change(first, { target: { value: '۱۴۰۵/۱۰/۰۱' } });
  await screen.findByText('پزشک آزمایشی');
  fireEvent.change(screen.getByLabelText('مبلغ کل طرح اقساط (ریال)'),{target:{value:'۵۰۰۱'}});
  const preview = screen.getByRole('table', { name: 'جدول پیش‌نمایش سررسیدها' });
  assert.equal(preview.querySelectorAll('tbody tr').length, 3);
  assert.match(preview.textContent ?? '', /۱[٬,]۶۶۷/);
  fireEvent.change(screen.getByLabelText('یادداشت طرح (اختیاری)'), { target: { value: 'یادداشت نمونه' } });
  fireEvent.click(screen.getByRole('button', { name: 'ثبت برنامه اقساط' }));
  await waitFor(() => assert.equal(refreshed, 1));
  const {creation_key,...input}=createCalls[0].input;
  assert.equal(typeof creation_key,'string');
  assert.deepEqual({patientId:createCalls[0].patientId,input}, { patientId: 'patient-a', input: {
    principal_rial:5001, due_dates: ['2026-12-22', '2027-01-21', '2027-02-20'], notes: 'یادداشت نمونه',
  } });
});

for (const [label, expectedRow, amount] of [
  ['پرداخت قسط ۱', 'row-a', 2000],
  ['پرداخت کل برنامه', null, 5000],
] as const) {
  test('uses the installment payment API for ' + label, async () => {
    let refreshed = 0;
    const notices: OperationNotice[]=[];
    render(<OperationNoticeContext.Provider value={notice=>notices.push(notice)}><ApiPatientInstallmentsPanel patientId="patient-a" patientName="بیمار" grants={[read, ...pay]} onRecorded={() => { refreshed++; }}/></OperationNoticeContext.Provider>);
    fireEvent.click(await screen.findByRole('button', { name: label }));
    await waitFor(() => assert.equal((screen.getByRole('button', { name: 'ثبت دریافت وجه' }) as HTMLButtonElement).disabled, false));
    assert.deepEqual(notices,[]);
    fireEvent.click(screen.getByRole('button', { name: 'ثبت دریافت وجه' }));
    await screen.findByText('دریافت وجه با موفقیت در سرور ثبت شد.');
    assert.ok(await screen.findByText('\u06f4\u06f2', { exact: true }));
    assert.equal(payCalls.length, 1);
    assert.equal(payCalls[0].patientId, 'patient-a');
    assert.equal(payCalls[0].planId, 'plan-a');
    assert.equal(payCalls[0].input.revision_id, 'revision-a');
    assert.equal(payCalls[0].input.installment_id, expectedRow);
    assert.equal(payCalls[0].input.cash_amount_rial, amount);
    assert.ok(payCalls[0].input.source_key);
    assert.equal('patient_id' in payCalls[0].input, false);
    assert.equal(refreshed, 1);
    assert.deepEqual(notices,[{title:"پرداخت قسط ثبت شد",referenceLabel:"شمارهٔ پیگیری",reference:"PAY-42"}]);
  });
}

test('the ordinary discount field accepts exact outstanding debt without a special option', async () => {
  render(<ApiPatientPaymentPanel patientId="patient-a" patientName="بیمار" canReadChannels={false}
    receiptWorkspace ordinaryDebtRial={5000} accountBalanceRial={5000} grants={['finance.apply_patient_discount']} onClose={() => undefined}/>);
  const amount = screen.getByLabelText('تخفیف (ریال، اختیاری)');
  fireEvent.change(amount, { target: { value: '۵۰۰۱' } });
  fireEvent.change(screen.getByLabelText('دلیل تخفیف *'), { target: { value: 'تأیید مدیر' } });
  assert.ok(screen.getByRole('alert'));
  const save = screen.getByRole('button', { name: 'ثبت دریافت وجه' }) as HTMLButtonElement;
  assert.equal(save.disabled, true);
  assert.equal(screen.queryByText(/رسید صفر|تخفیف کامل/), null);
  fireEvent.change(amount, { target: { value: '۵۰۰۰' } });
  assert.equal(save.disabled, false);
  const summary = screen.getByRole('complementary', { name: 'خلاصه دریافت' });
  assert.match(summary.textContent ?? '', /مانده پس از ثبت۰ ریال/);
  fireEvent.click(save);
  await screen.findByText('تخفیف با موفقیت ثبت شد.');
  assert.equal(discountCalls.length, 1);
  assert.equal(discountCalls[0].patientId, 'patient-a');
  assert.equal(discountCalls[0].input.amount_rial, 5000);
});

test('the same field can apply a smaller discount without recording payment', async () => {
  render(<ApiPatientPaymentPanel patientId="patient-a" patientName="بیمار" canReadChannels={false}
    ordinaryDebtRial={5000} grants={['finance.apply_patient_discount']} onClose={() => undefined}/>);
  fireEvent.change(screen.getByLabelText('تخفیف (ریال، اختیاری)'), {target:{value:'۳۰۰۰'}});
  fireEvent.change(screen.getByLabelText('دلیل تخفیف *'), {target:{value:'توافق مطب'}});
  fireEvent.click(screen.getByRole('button',{name:'ثبت تخفیف'}));
  await screen.findByText('تخفیف با موفقیت ثبت شد.');
  assert.equal(discountCalls.length, 1);
  assert.equal(discountCalls[0].input.amount_rial, 3000);
});

test('can pay an installment from salary without entering bank tracking', async () => {
  render(<ApiPatientInstallmentsPanel patientId="patient-a" patientName="بیمار" grants={[read,...pay]}/>);
  fireEvent.click(await screen.findByRole('button', {name:'پرداخت قسط ۱'}));
  fireEvent.change(screen.getByLabelText('مبلغ پرداخت (ریال)'), {target:{value:'۵۰۰'}});
  fireEvent.click(screen.getByRole('button',{name:'افزودن روش پرداخت'}));
  fireEvent.change(screen.getAllByLabelText('مبلغ پرداخت (ریال)')[1], {target:{value:'۷۰۰'}});
  assert.equal(screen.queryByLabelText(/پیگیری کارت‌خوان|پیگیری واریز/),null);
  fireEvent.click(screen.getByRole('button',{name:'ثبت دریافت وجه'}));
  await screen.findByText('دریافت وجه با موفقیت در سرور ثبت شد.');
  assert.equal(payCalls[0].input.salary_amount_rial,700);
  assert.equal(payCalls[0].input.cash_amount_rial,500);
  assert.equal(payCalls[0].input.tracking_number,'');
  assert.equal(payCalls[0].input.payment_reference,'');
});

test('ordinary patient payment form does not offer salary', () => {
  render(<ApiPatientPaymentPanel patientId="patient-a" patientName="بیمار" canReadChannels={false}
    ordinaryDebtRial={5000} onClose={()=>undefined}/>);
  assert.ok(screen.getByLabelText('نقدی (ریال)'));
  assert.equal(screen.queryByLabelText('از حقوق (ریال)'),null);
  assert.doesNotMatch(screen.getByText(/در این نشست/).textContent??'',/از حقوق/);
});


test('links show the receipt share in a dedicated column and cancellation sends exact scoped identifiers',async()=>{
  render(<ApiPatientInstallmentsPanel patientId="patient-a" patientName="بیمار" grants={[read,'patients.read','finance.patient_payment.view','finance.revise_installment_plan']}/>);
  await screen.findByRole('columnheader',{name:'پرداخت‌ها'});
  fireEvent.click(await screen.findByRole('button',{name:'پرداخت‌ها'}));
  await screen.findByText('PAY-42');
  assert.deepEqual(linkCalls,[{patientId:'patient-a',query:{installment_id:'row-a'}}]);
  fireEvent.click(screen.getByRole('button',{name:'بستن'}));
  fireEvent.click(screen.getByRole('button',{name:'لغو قسط ۱'}));
  fireEvent.change(screen.getByLabelText('دلیل لغو'),{target:{value:'آزمایش لغو'}});
  fireEvent.click(screen.getByRole('button',{name:'تأیید لغو قسط'}));
  await screen.findByText(/به بدهی عادی برگشت/);
  assert.deepEqual(cancelCalls,[{patientId:'patient-a',planId:'plan-a',installmentId:'row-a',input:{revision_id:'revision-a',reason:'آزمایش لغو'}}]);
});
