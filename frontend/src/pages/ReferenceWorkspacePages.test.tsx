import test,{afterEach,mock} from 'node:test';
import assert from 'node:assert/strict';
import {cleanup,fireEvent,render,screen} from '@testing-library/react';
import { ApiError } from '../api/client';

let grants:string[]=[];
let role='manager';
let printCount=0;
const requests:string[]=[];
const patient={id:'patient-a',first_name:'علی',last_name:'آزمایشی',file_number:'12',
  financial_summary:{balance_rial:-12500,non_installment_debt_rial:0,installment_remaining_rial:7000}};
const documentRows={'نام بیمار':'علی آزمایشی','شماره پرونده':'12','پزشک':'پزشک آزمایشی'};
const list=(results:unknown[])=>({count:results.length,next:null,previous:null,results});

mock.module('../context/ClinicContext',{namedExports:{useClinic:()=>({currentUser:{apiPermissionCodes:grants,role}})}});
mock.module('../components/auth/ApiLicenseActivation',{namedExports:{useApiLicenseStatus:()=>null}});
mock.module('./PatientRecordWorkspace',{namedExports:{PatientDocumentsPanel:()=><div>پیوست‌های آزمایشی</div>}});
mock.module('./ApiFinanceOperationsPage',{namedExports:{ApiFinanceOperationsPage:()=>null}});
mock.module('./ApiDoctorReportsPanel',{namedExports:{ApiDoctorReportsPanel:()=>null}});
mock.module('./ApiStaffPayrollPage',{namedExports:{ApiStaffPayrollPage:()=>null}});
mock.module('../api/client',{namedExports:{
  ApiError,
  formatApiError:(_cause:unknown,fallback:string)=>fallback,
  apiRequest:async (path:string)=>{
    requests.push(path);
    if(path.startsWith('api/v1/patients/?'))return list([patient]);
    if(path==='api/v1/patients/patient-a/')return patient;
    if(path.startsWith('api/v1/patients/patient-a/print/'))return {clinic:{name:'مطب آزمایشی'},rows:documentRows};
    if(path.startsWith('api/v1/appointments/?'))return list([{id:'appt-a',patient_id:'patient-a',appointment_date:'2026-12-12',start_time:'15:45:00',doctor:{full_name:'پزشک آزمایشی'}}]);
    if(path.startsWith('api/v1/finance/reports/clinic/'))return {sections:{patients:{created_count:5}}};
    if(path.startsWith('api/v1/finance/reports/debtors/'))return list([{patient_id:'owed-a',file_number:'0013',first_name:'بیمار',last_name:'بدهکار',balance_rial:50000,ordinary_debt_rial:30000,installment_remaining_rial:20000}]);
    throw new Error('unexpected path '+path);
  },
}});
const {ApiAccountingPage}=await import('./ApiAccountingPage');
const {ApiReportsPage}=await import('./ApiReportsPage');
const {ApiDocumentsPage}=await import('./ApiDocumentsPage');
afterEach(()=>{cleanup();requests.length=0;grants=[];role='manager';printCount=0;});

test('accounting only loads financial detail after selecting a patient and shows credit distinctly',async()=>{
  grants=['patients.read','finance.patient_summary.read'];
  render(<ApiAccountingPage/>);
  assert.equal(requests.length,0);
  assert.equal(screen.queryByRole('button',{name:'فهرست بدهکاران'}),null);
  fireEvent.change(screen.getByRole('searchbox'),{target:{value:'۱۲'}});
  fireEvent.click(screen.getByRole('button',{name:'جست‌وجوی بیمار'}));
  fireEvent.click(await screen.findByRole('button',{name:/نمایش حساب برای علی/}));
  assert.ok(await screen.findByText(/بستانکار/));
  assert.match(requests[0],/q=12/);
  assert.equal(requests[1],'api/v1/patients/patient-a/');
});

test('reports issue one selected-date query and use the read-only debtor endpoint',async()=>{
  grants=['patients.read','finance.reports'];
  render(<ApiReportsPage/>);
  assert.equal(requests.length,0);
  fireEvent.click(screen.getByRole('button',{name:'نمایش گزارش'}));
  await screen.findByText('پرونده‌های جدید');
  const params=new URLSearchParams(requests[0].split('?')[1]);
  assert.match(params.get('date_from')??'',/^\d{4}-\d{2}-\d{2}$/);
  assert.equal(params.get('date_to'),params.get('date_from'));
  assert.equal(params.get('sections'),'finance,patients');
  assert.equal(screen.queryByRole('button',{name:'خروجی CSV'}),null);
  fireEvent.click(screen.getByRole('button',{name:'صورت بیماران بدهکار'}));
  await screen.findByRole('rowheader',{name:'بیمار بدهکار'});
  assert.equal(requests[1],'api/v1/finance/reports/debtors/?page=1&page_size=20');
});

test('documents require explicit patient and appointment picks, and print only the actual selected sheet',async()=>{
  grants=['patients.read','appointments.read','appointments.print','finance.view_zero_receipt'];
  render(<ApiDocumentsPage/>);
  assert.equal(screen.queryByText('رسید صفر'),null);
  assert.equal(requests.length,0);
  fireEvent.change(screen.getByRole('searchbox'),{target:{value:'12'}});
  fireEvent.click(screen.getByRole('button',{name:'بارگذاری'}));
  fireEvent.click(await screen.findByRole('button',{name:/انتخاب پرونده برای علی/}));
  assert.equal(screen.queryByRole('button',{name:'چاپ سند فعلی (A4)'}),null);
  fireEvent.click(await screen.findByRole('button',{name:/پیش‌نمایش.*پزشک آزمایشی/}));
  await screen.findByText('مطب آزمایشی');
  assert.equal(requests.at(-1),'api/v1/patients/patient-a/print/?kind=appointment&id=appt-a');
  mock.method(window,'print',()=>{
    printCount++;
    assert.equal(document.querySelector('[data-print-active=true]')?.classList.contains('saadat-documents-print'),true);
    window.dispatchEvent(new window.Event('afterprint'));
  });
  fireEvent.click(screen.getByRole('button',{name:'چاپ سند فعلی (A4)'}));
  assert.equal(printCount,1);
  assert.equal(document.querySelector('[data-print-active=true]'),null);
  mock.restoreAll();
});
