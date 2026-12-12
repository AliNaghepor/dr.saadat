import test, { afterEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import type { AdjustmentInput, PayrollPeriod } from '../api/payroll';

let role='manager';
let grants:string[]=[];
let readOnly=false;
let failAdjustment=false;
const periods: PayrollPeriod[]=[{id:'period-a',period_key:'1405-09',start_date:'2026-11-22',end_date:'2026-12-21',status:'draft'}];
const periodCalls:Array<Omit<PayrollPeriod,'id'|'status'>>=[];
const adjustmentCalls:Array<AdjustmentInput & {request_id:string}>=[];
let listCalls=0;
const empty=()=>({results:[],next:null,count:0,previous:null});
mock.module('../context/ClinicContext',{namedExports:{useClinic:()=>({currentUser:{role,apiPermissionCodes:grants}})}});
mock.module('../components/auth/ApiLicenseActivation',{namedExports:{useApiLicenseStatus:()=>({read_only:readOnly})}});
mock.module('../api/staff',{namedExports:{staffApi:{list:async()=>({results:[{id:'staff-a',full_name:'کارمند آزمایشی',status:'active'}],next:null})}}});
mock.module('../api/doctors',{namedExports:{doctorsApi:{list:async()=>empty()}}});
mock.module('../api/finance',{namedExports:{financeApi:{listPaymentChannels:async()=>empty()}}});
mock.module('../api/payroll',{namedExports:{payrollApi:{
  periods:async()=>{listCalls++;return periods;},
  terms:async()=>{listCalls++;return empty();},
  shifts:async()=>empty(),
  statements:async()=>empty(),
  advances:async()=>[],
  adjustments:async()=>empty(),
  createPeriod:async(input:typeof periodCalls[number])=>{periodCalls.push(input);return {id:'period-new'};},
  createAdjustment:async(input:typeof adjustmentCalls[number])=>{adjustmentCalls.push(input);if(failAdjustment)throw new Error('Connection interrupted');return {id:input.request_id};},
}}});
const {ApiStaffPayrollPage}=await import('./ApiStaffPayrollPage');
afterEach(()=>{cleanup();role='manager';grants=[];readOnly=false;failAdjustment=false;listCalls=0;periodCalls.length=0;adjustmentCalls.length=0;});
test('reception role cannot query payroll despite stale payroll grants',()=>{
  role='receptionist';grants=['payroll.period.manage','payroll.compensation.view','staff.directory.view'];
  render(<ApiStaffPayrollPage/>);
  assert.ok(screen.getByRole('alert'));
  assert.equal(listCalls,0);
});
test('read-only license permits period history but never shows period creation or issue',async()=>{
  grants=['payroll.period.manage'];readOnly=true;
  render(<ApiStaffPayrollPage/>);
  await screen.findByText(/پیش‌نویس/);
  assert.equal(screen.queryByRole('button',{name:'ایجاد دوره شمسی'}),null);
  assert.equal(screen.queryByRole('button',{name:'صدور فیش‌های دوره'}),null);
});
test('new monthly payroll period is converted to exact Gregorian boundaries',async()=>{
  grants=['payroll.period.manage'];
  render(<ApiStaffPayrollPage/>);
  await screen.findByText(/پیش‌نویس/);
  fireEvent.click(screen.getByRole('button',{name:'ایجاد دوره شمسی'}));
  fireEvent.change(screen.getByLabelText('سال-ماه شمسی'),{target:{value:'۱۴۰۵-۱۰'}});
  fireEvent.click(screen.getByRole('button',{name:'ثبت عملیات'}));
  await waitFor(()=>assert.equal(periodCalls.length,1));
  assert.deepEqual(periodCalls[0],{period_key:'1405-10',start_date:'2026-12-22',end_date:'2027-01-20'});
});
test('bonus is scoped to staff and draft period and retry retains operation ID',async()=>{
  grants=['payroll.adjustment.manage','payroll.period.manage','staff.directory.view'];
  render(<ApiStaffPayrollPage/>);
  fireEvent.click(screen.getByRole('button',{name:'پاداش و کسورات'}));
  await screen.findByRole('option',{name:'کارمند آزمایشی'});
  fireEvent.change(screen.getByLabelText('پرسنل'),{target:{value:'staff-a'}});
  fireEvent.click(await screen.findByRole('button',{name:'ثبت پاداش یا کسورات'}));
  fireEvent.change(screen.getByLabelText('دوره پیش‌نویس'),{target:{value:'1405-09'}});
  fireEvent.change(screen.getByLabelText('مبلغ (ریال)'),{target:{value:'۵۰۰'}});
  fireEvent.change(screen.getByLabelText('علت عملیات'),{target:{value:'پاداش عملکرد'}});
  failAdjustment=true;
  fireEvent.click(screen.getByRole('button',{name:'ثبت عملیات'}));
  await screen.findByRole('button',{name:'تلاش مجدد'});
  assert.equal(adjustmentCalls.length,1);
  assert.equal(adjustmentCalls[0].staff_id,'staff-a');
  assert.equal(adjustmentCalls[0].period_key,'1405-09');
  assert.equal(adjustmentCalls[0].amount_rial,500);
  assert.equal(adjustmentCalls[0].category_code,'bonus');
  failAdjustment=false;
  fireEvent.click(screen.getByRole('button',{name:'تلاش مجدد'}));
  await screen.findByText('عملیات در سرور ثبت شد.');
  assert.deepEqual(adjustmentCalls[0],adjustmentCalls[1]);
});
