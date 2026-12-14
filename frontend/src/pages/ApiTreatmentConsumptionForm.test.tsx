import test,{afterEach,mock} from 'node:test';
import assert from 'node:assert/strict';
import {cleanup,fireEvent,render,screen} from '@testing-library/react';
import type {StockMovementInput} from '../api/inventory';

const calls:Array<StockMovementInput & {treatment_item_id:string}>=[];
let fail=false;
let locations=[{id:2,name:'انبار اصلی',is_active:true}];
mock.module('../api/inventory',{namedExports:{inventoryApi:{
  items:async()=>({results:[{id:1,name:'کامپوزیت',unit_name:'گرم',is_active:true}],next:null}),
  warehouses:async()=>locations,
  consumeForTreatment:async(input:typeof calls[number])=>{
    calls.push(input);
    if(fail)throw new Error('Connection interrupted');
    return {id:'movement'};
  },
}}});
const {ApiTreatmentConsumptionForm}=await import('./ApiTreatmentConsumptionForm');
afterEach(()=>{cleanup();calls.length=0;fail=false;locations=[{id:2,name:'انبار اصلی',is_active:true}];});

test('consumption is linked to one treatment and retry keeps exact payload',async()=>{
  render(<ApiTreatmentConsumptionForm treatmentId="treatment-a" treatmentName="ترمیم" onClose={()=>{}}/>);
  await screen.findByRole('option',{name:/کامپوزیت/});
  const input=(name:string,value:string)=>fireEvent.change(screen.getByLabelText(name),{target:{value}});
  assert.equal(screen.queryByLabelText('انبار'),null);
  input('کالا','1');input('تعداد','۱٫۲۵');input('تاریخ شمسی','۱۴۰۵/۰۹/۰۱');input('علت مصرف','مصرف کامپوزیت');
  fail=true;
  fireEvent.click(screen.getByRole('button',{name:'ثبت مصرف مواد'}));
  await screen.findByRole('button',{name:'تلاش مجدد'});
  assert.equal(calls.length,1);
  assert.equal(calls[0].treatment_item_id,'treatment-a');
  assert.equal(calls[0].warehouse_id,2);
  assert.equal(calls[0].quantity,'1.25');
  assert.equal(calls[0].movement_date,'2026-11-22');
  fail=false;
  fireEvent.click(screen.getByRole('button',{name:'تلاش مجدد'}));
  await screen.findByText('مصرف مواد و خروج موجودی در سرور ثبت شد.');
  assert.deepEqual(calls[0],calls[1]);
});

test('missing active warehouse blocks registration and close stays a separate action',async()=>{
  locations=[{id:2,name:'انبار غیرفعال',is_active:false}];
  let closed=false;
  render(<ApiTreatmentConsumptionForm treatmentId="treatment-a" treatmentName="ترمیم" onClose={()=>{closed=true;}}/>);
  await screen.findByText(/انبار فعالی وجود ندارد/);
  assert.equal(screen.getByRole<HTMLButtonElement>('button',{name:'ثبت مصرف مواد'}).disabled,true);
  assert.equal(screen.queryByLabelText('انبار'),null);
  fireEvent.click(screen.getByRole('button',{name:'بستن'}));
  assert.equal(closed,true);
  assert.equal(calls.length,0);
});

test('multiple active warehouses require an explicit selection rather than guessing',async()=>{
  locations.push({id:3,name:'انبار دوم',is_active:true});
  render(<ApiTreatmentConsumptionForm treatmentId="treatment-a" treatmentName="ترمیم" onClose={()=>{}}/>);
  const warehouse=await screen.findByLabelText('انبار');
  assert.equal(screen.getByRole<HTMLButtonElement>('button',{name:'ثبت مصرف مواد'}).disabled,true);
  fireEvent.change(warehouse,{target:{value:'3'}});
  assert.equal(screen.getByRole<HTMLButtonElement>('button',{name:'ثبت مصرف مواد'}).disabled,false);
});
