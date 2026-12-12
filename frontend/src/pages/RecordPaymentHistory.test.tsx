import test, { afterEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import {cleanup, render, screen, within} from '@testing-library/react';

const calls: Array<[string, number]> = [];
mock.module('../api/finance', {namedExports: {
  financeOperationsApi:{},
  patientFinanceApi:{listInstallments: async (id: string, page: number) => {
    calls.push([id,page]);
    return {results:[{id:'revision', installments:[{id:'due',sequence:2,due_date:'2026-12-11',
      amount_rial:2_000_000, paid_amount_rial:500_000, remaining_amount_rial:1_500_000,status:'partial'}]}], next:null};
  }},
}});
mock.module('./PatientPrint', {namedExports:{PatientPrint:()=>null}});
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
});

test('users without the installment grant do not request the schedule',()=>{
  render(<RecordPaymentHistory patientId="patient-a" grants={[]}/>);
  assert.equal(screen.queryByRole('heading',{name:'جدول اقساط'}),null);
  assert.deepEqual(calls,[]);
});
