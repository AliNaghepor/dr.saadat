import test,{afterEach,mock} from 'node:test';
import assert from 'node:assert/strict';
import {cleanup,fireEvent,render,screen} from '@testing-library/react';
import type {StockMovementInput} from '../api/inventory';

const calls:Array<StockMovementInput & {treatment_item_id:string}>=[];
let fail=false;
mock.module('../api/inventory',{namedExports:{inventoryApi:{
  items:async()=>({results:[{id:1,name:'کامپوزیت',unit_name:'گرم',is_active:true}],next:null}),
  warehouses:async()=>[{id:2,name:'انبار اصلی',is_active:true}],
  consumeForTreatment:async(input:typeof calls[number])=>{
    calls.push(input);
    if(fail)throw new Error('Connection interrupted');
    return {id:'movement'};
  },
}}});
const {ApiTreatmentConsumptionForm}=await import('./ApiTreatmentConsumptionForm');
afterEach(()=>{cleanup();calls.length=0;fail=false;});

test('consumption is linked to one treatment and retry keeps exact payload',async()=>{
  render(<ApiTreatmentConsumptionForm treatmentId="treatment-a" treatmentName="ترمیم" onClose={()=>{}}/>);
  await screen.findByRole('option',{name:/کامپوزیت/});
  const input=(name:string,value:string)=>fireEvent.change(screen.getByLabelText(name),{target:{value}});
  input('کالا','1');input('انبار','2');input('تعداد','۱٫۲۵');input('تاریخ شمسی','۱۴۰۵/۰۹/۰۱');input('علت مصرف','مصرف کامپوزیت');
  fail=true;
  fireEvent.click(screen.getByRole('button',{name:'ثبت مصرف مواد'}));
  await screen.findByRole('button',{name:'تلاش مجدد'});
  assert.equal(calls.length,1);
  assert.equal(calls[0].treatment_item_id,'treatment-a');
  assert.equal(calls[0].quantity,'1.25');
  assert.equal(calls[0].movement_date,'2026-11-22');
  fail=false;
  fireEvent.click(screen.getByRole('button',{name:'تلاش مجدد'}));
  await screen.findByText('مصرف مواد و خروج موجودی در سرور ثبت شد.');
  assert.deepEqual(calls[0],calls[1]);
});
