import test, { afterEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import type { CommissionAccrual, CommissionPayment, CommissionPaymentInput, CommissionRateInput, CommissionReversalInput } from '../api/doctorReports';

const rateCalls:CommissionRateInput[]=[];
const generationCalls:Array<{doctor_id:string;period_key:string}>=[];
const paymentCalls:CommissionPaymentInput[]=[];
const reversalCalls:CommissionReversalInput[]=[];
let failPayment=false;
mock.module('../api/doctorReports',{namedExports:{doctorReportsApi:{
  createRate:async(input:CommissionRateInput)=>{rateCalls.push(input);return {id:'rate-1',doctor_id:input.doctor_id};},
  generate:async(input:typeof generationCalls[number])=>{generationCalls.push(input);return {period_key:input.period_key,inserted_count:2,already_generated_count:0,missing_rate_count:1,totals_rial:{free:1000,franchise:500,insurance:0}};},
  recordPayment:async(input:CommissionPaymentInput)=>{paymentCalls.push(input);if(failPayment)throw new Error('Connection interrupted');return {id:input.request_id,expense_id:'expense-1',amount_rial:input.amount_rial,outstanding_amount_rial:700};},
  reversePayment:async(_id:string,input:CommissionReversalInput)=>{reversalCalls.push(input);return {id:input.request_id,reverses_payment_id:'payment-1',amount_rial:input.amount_rial};},
}}});
mock.module('../api/finance',{namedExports:{financeApi:{listPaymentChannels:async()=>({results:[]})}}});
const {ApiDoctorCommissionCommands}=await import('./ApiDoctorCommissionCommands');
afterEach(()=>{cleanup();mock.restoreAll();rateCalls.length=0;generationCalls.length=0;paymentCalls.length=0;reversalCalls.length=0;failPayment=false;});
const manage='payroll.doctor.commission.manage';
const pay='payroll.doctor.commission.pay';
const reverse='payroll.doctor.commission.reverse';
const accrual:CommissionAccrual={id:'accrual-1',doctor_id:'doctor-a',doctor_name:'پزشک',period_key:'J1405-09',bucket:'insurance',basis_amount_rial:10000,applied_rate:'10',calculated_amount_rial:1000,paid_amount_rial:0,outstanding_amount_rial:1000,payout_cadence:'quarterly',source_snapshot:{treatment_name:'روکش'}};
const payment:CommissionPayment={id:'payment-1',doctor_id:'doctor-a',doctor_name:'پزشک',period_key:'J1405-07',payment_date:'2026-12-22',amount_rial:500,payment_method:'cash',tracking_reference:'',reverses_payment_id:null,reversal_reason:'',allocations:[{id:'allocation-1',bucket:'insurance',amount_rial:500,remaining_reversible_amount_rial:200}]};
function setup(mode:'rates'|'accruals'|'payments',grants:string[],onRecorded:(period?:string)=>void=()=>{}){
  return render(<ApiDoctorCommissionCommands doctorId="doctor-a" grants={grants} mode={mode} accruals={[accrual]} payments={[payment]} onRecorded={onRecorded}/>);
}
const input=(label:string,value:string)=>fireEvent.change(screen.getByLabelText(label),{target:{value}});
const submit=()=>fireEvent.click(screen.getByRole('button',{name:'تأیید و ثبت'}));
test('commission read-only grants expose no financial command',()=>{
  setup('accruals',['payroll.doctor.commission.view']);
  assert.equal(screen.queryByRole('button',{name:'ثبت پرداخت کمیسیون'}),null);
  assert.equal(screen.queryByRole('button',{name:'محاسبه دوره شمسی'}),null);
});
test('rate form sends independent percentages and explicit insurance basis',async()=>{
  mock.method(window,'confirm',()=>true);
  setup('rates',[manage]);
  fireEvent.click(screen.getByRole('button',{name:'تعریف نرخ جدید'}));
  input('تاریخ شروع اثر (شمسی)','۱۴۰۵/۰۹/۰۱');
  input('درصد آزاد','۱۰');input('درصد فرانشیز','۲۰');input('درصد سهم بیمه','۳۰');
  submit();
  await waitFor(()=>assert.equal(rateCalls.length,1));
  assert.deepEqual(rateCalls[0],{doctor_id:'doctor-a',effective_from:'2026-11-22',effective_to:null,free_rate:'10',franchise_rate:'20',insurance_rate:'30',insurance_basis:'insurer_received',free_payout_cadence:'monthly',franchise_payout_cadence:'monthly',insurance_payout_cadence:'quarterly'});
});
test('generates only the chosen doctor and Jalali period and exposes missing rates',async()=>{
  mock.method(window,'confirm',()=>true);
  let period:string|undefined;
  setup('accruals',[manage],value=>{period=value;});
  fireEvent.click(screen.getByRole('button',{name:'محاسبه دوره شمسی'}));
  input('سال-ماه شمسی','۱۴۰۵-۰۹');
  submit();
  await screen.findByText(/خدمات فاقد نرخ/);
  assert.deepEqual(generationCalls,[{doctor_id:'doctor-a',period_key:'J1405-09'}]);
  assert.equal(period,'J1405-09');
});
test('payment caps amount and reuses request ID after ambiguous network failure',async()=>{
  mock.method(window,'confirm',()=>true);
  setup('accruals',[pay]);
  fireEvent.click(screen.getByRole('button',{name:'ثبت پرداخت کمیسیون'}));
  input('ردیف دارای مانده','accrual-1');
  input('مبلغ (ریال)','۱۰۰۱');submit();
  await screen.findByRole('alert');
  assert.equal(paymentCalls.length,0);
  input('مبلغ (ریال)','۳۰۰');input('تاریخ عملیات (شمسی)','۱۴۰۵/۱۰/۰۲');
  failPayment=true;submit();
  await screen.findByRole('button',{name:'تلاش مجدد'});
  assert.equal(paymentCalls.length,1);
  assert.equal(paymentCalls[0].period_key,'J1405-07');
  assert.deepEqual(paymentCalls[0].allocation_items,[{accrual_id:'accrual-1',amount_rial:300}]);
  failPayment=false;
  fireEvent.click(screen.getByRole('button',{name:'تلاش مجدد'}));
  await screen.findByText('پرداخت کمیسیون ثبت شد.');
  assert.deepEqual(paymentCalls[0],paymentCalls[1]);
});
test('reversal requires permission and caps the amount at the remaining reversible allocation',async()=>{
  mock.method(window,'confirm',()=>true);
  setup('payments',[reverse]);
  assert.equal(screen.queryByRole('button',{name:'برگشت پرداخت'}),null);
  cleanup();
  setup('payments',[reverse,'finance.expense.reverse']);
  fireEvent.click(screen.getByRole('button',{name:'برگشت پرداخت'}));
  input('ردیف دارای مانده','allocation-1');
  input('علت برگشت','اصلاح ثبت پرداخت');
  input('تاریخ عملیات (شمسی)','۱۴۰۵/۱۰/۰۳');
  input('مبلغ (ریال)','۲۰۱');submit();
  await screen.findByRole('alert');
  assert.equal(reversalCalls.length,0);
  input('مبلغ (ریال)','۲۰۰');submit();
  await screen.findByText('برگشت پرداخت ثبت شد.');
  assert.equal(reversalCalls.length,1);
  assert.deepEqual(reversalCalls[0].allocation_items,[{allocation_id:'allocation-1',amount_rial:200}]);
  assert.ok(reversalCalls[0].request_id);
});


test('combined payment includes only compatible accruals and allocates an exact partial total',async()=>{
  mock.method(window,'confirm',()=>true);
  const compatible:CommissionAccrual={...accrual,id:'accrual-2',period_key:'J1405-08',outstanding_amount_rial:600,source_snapshot:{treatment_name:'خدمت دوم'}};
  const otherBucket:CommissionAccrual={...compatible,id:'other-bucket',bucket:'free',source_snapshot:{treatment_name:'گروه دیگر'}};
  const otherQuarter:CommissionAccrual={...compatible,id:'other-quarter',period_key:'J1405-06',source_snapshot:{treatment_name:'دوره دیگر'}};
  const otherDoctor:CommissionAccrual={...compatible,id:'other-doctor',doctor_id:'doctor-b',source_snapshot:{treatment_name:'پزشک دیگر'}};
  const otherCadence:CommissionAccrual={...compatible,id:'other-cadence',payout_cadence:'monthly',source_snapshot:{treatment_name:'تناوب دیگر'}};
  render(<ApiDoctorCommissionCommands doctorId="doctor-a" grants={[pay]} mode="accruals" accruals={[accrual,compatible,otherBucket,otherQuarter,otherDoctor,otherCadence]} payments={[]} onRecorded={()=>{}}/>);
  fireEvent.click(screen.getByRole('button',{name:'ثبت پرداخت کمیسیون'}));
  input('ردیف دارای مانده','accrual-1');
  for(const name of [/گروه دیگر/,/دوره دیگر/,/پزشک دیگر/,/تناوب دیگر/])assert.equal(screen.queryByRole('checkbox',{name}),null);
  fireEvent.click(screen.getByRole('checkbox',{name:/خدمت دوم/}));
  assert.equal((screen.getByLabelText('مبلغ (ریال)') as HTMLInputElement).value,'1,600');
  input('مبلغ (ریال)','۱۳۰۰');input('تاریخ عملیات (شمسی)','۱۴۰۵/۱۰/۰۲');
  failPayment=true;submit();
  await screen.findByRole('button',{name:'تلاش مجدد'});
  assert.deepEqual(paymentCalls[0].allocation_items,[{accrual_id:'accrual-1',amount_rial:1000},{accrual_id:'accrual-2',amount_rial:300}]);
  assert.equal(paymentCalls[0].amount_rial,1300);
  assert.equal(paymentCalls[0].period_key,'J1405-07');
  failPayment=false;
  fireEvent.click(screen.getByRole('button',{name:'تلاش مجدد'}));
  await screen.findByText('پرداخت کمیسیون ثبت شد.');
  assert.deepEqual(paymentCalls[0],paymentCalls[1]);
});
