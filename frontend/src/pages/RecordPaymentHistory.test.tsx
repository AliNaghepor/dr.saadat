import test, { afterEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import {cleanup, fireEvent, render, screen, waitFor, within} from '@testing-library/react';

const calls: Array<[string, number]> = [];
mock.module('../api/finance', {namedExports: {
  financeOperationsApi:{},
  patientFinanceApi:{listInstallments: async (id: string, page: number) => {
    calls.push([id,page]);
    return {results:[{id:'revision', plan_id:'plan-a', installments:[{id:'due',sequence:2,due_date:'2026-12-11',
      amount_rial:2_000_000, paid_amount_rial:500_000, remaining_amount_rial:1_500_000,status:'partial'}]}], next:null};
  }},
}});
mock.module('./PatientPrint', {namedExports:{PatientPrint:()=>null}});
const targets: unknown[]=[];
mock.module('./ApiPatientPaymentPanel', {namedExports:{ApiPatientPaymentPanel:({installment,onClose,onRecorded}:{
  installment:unknown;onClose:()=>void;onRecorded:()=>void;
})=><button type="button" onClick={()=>{targets.push(installment);onRecorded();onClose();}}>ثبت فرم آزمایشی</button>}});
const {RecordPaymentHistory}=await import('./RecordPaymentHistory');
afterEach(()=>{cleanup();calls.length=0;});

test('installment schedule uses the selected patient data and shows payment and remaining amounts separately',async()=>{
  render(<RecordPaymentHistory patientId="patient-a" grants={['finance.view_installment_plan']}/>);
  const table=await screen.findByRole('table');
  assert.deepEqual(calls,[['patient-a',1]]);
  assert.deepEqual(within(table).getAllByRole('columnheader').map(el=>el.textContent),
    ['قسط','سررسید','مبلغ (ریال)','پرداخت‌شده (ریال)','مانده (ریال)','وضعیت']);
  assert.deepEqual(within(table).getAllByRole('cell').map(el=>el.textContent),
    ['۲','۱۴۰۵/۰۹/۲۰','۲,۰۰۰,۰۰۰','۵۰۰,۰۰۰','۱,۵۰۰,۰۰۰','پرداخت ناقص']);
  assert.equal(screen.queryByRole('heading',{name:'دریافتی‌های بیمار'}),null);
  assert.equal(screen.queryByRole('button',{name:'پرداخت قسط ۲'}),null);
});

test('users without the installment grant do not request the schedule',()=>{
  render(<RecordPaymentHistory patientId="patient-a" grants={[]}/>);
  assert.equal(screen.queryByRole('heading',{name:'جدول اقساط'}),null);
  assert.deepEqual(calls,[]);
});

test('payment opens the correct installment form and reloads the schedule after recording',async()=>{
  render(<RecordPaymentHistory patientId="patient-a" grants={['patients.read','finance.view_installment_plan','finance.allocate_installment_payment','finance.patient_payment.record']}/>);
  fireEvent.click(await screen.findByRole('button',{name:'پرداخت قسط ۲'}));
  fireEvent.click(screen.getByRole('button',{name:'ثبت فرم آزمایشی'}));
  await waitFor(()=>assert.equal(calls.length,2));
  assert.deepEqual(targets,[{planId:'plan-a',revisionId:'revision',installmentId:'due',amountRial:1_500_000}]);
});
