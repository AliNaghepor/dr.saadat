import test,{afterEach,mock} from 'node:test';
import assert from 'node:assert/strict';
import {cleanup,fireEvent,render,screen,within} from '@testing-library/react';

const allowed=['patients.read','insurance.claims.read','insurance.claims.create'];
let grants=allowed, readOnly=false;
const patches:unknown[]=[];
const notices:unknown[]=[];
const baseline={id:'b1',batch_number:'CLM-1',insurer_name:'بیمه نمونه',status:'submitted',sent_on:'2026-12-10',submitted_at:'2026-12-12T08:30:00Z',documents_delivered_on:null,claimed_total_rial:0,approved_total_rial:0,received_total_rial:0,lines:[]};
afterEach(()=>{cleanup();patches.length=0;notices.length=0;grants=allowed;readOnly=false;});
mock.module('../context/ClinicContext',{namedExports:{useClinic:()=>({currentUser:{apiPermissionCodes:grants}})}});
mock.module('../context/operationNotice',{namedExports:{useOperationNotice:()=> (notice:unknown)=>notices.push(notice)}});
mock.module('../components/auth/ApiLicenseActivation',{namedExports:{useApiLicenseStatus:()=>({read_only:readOnly})}});
mock.module('./PatientRecordWorkspace',{namedExports:{PatientReferralsPanel:()=>null}});
mock.module('../api/client',{namedExports:{
  formatApiError:(_:unknown,message:string)=>message,
  apiRequest:async (path:string,options?:RequestInit)=>{
    if(options?.method==='PATCH'){
      patches.push([path,JSON.parse(String(options.body))]);
      return {...baseline,documents_delivered_on:'2026-12-11',tracking_code:'INS-2'};
    }
    return {results:[baseline],next:null,previous:null,count:1};
  },
}});
const {ApiInsuranceClaimsPage}=await import('./ApiInsuranceClaimsPage');

test('recorded send and delivery dates are separate and save via the backend with the returned code',async()=>{
  render(<ApiInsuranceClaimsPage/>);
  const edit=await screen.findByRole('button',{name:'ویرایش تاریخ‌های ارسال'});
  assert.match(screen.getByText('تاریخ ارسال',{exact:true}).parentElement?.textContent??'',/۱۴۰۵\/۰۹\/۱۹/);
  fireEvent.click(edit);
  const save=screen.getByRole('button',{name:'ذخیرهٔ تاریخ‌ها'});
  assert.ok((save as HTMLButtonElement).disabled);
  fireEvent.click(screen.getByRole('button',{name:/تاریخ تحویل مدارک به بیمه.*انتخاب تاریخ شمسی/}));
  const calendar=screen.getByRole('group',{name:'تقویم تاریخ تحویل مدارک به بیمه'});
  fireEvent.click(within(calendar).getByRole('combobox',{name:'سال'}));
  fireEvent.change(within(calendar).getByRole('combobox',{name:'سال'}),{target:{value:'1405'}});
  fireEvent.change(within(calendar).getByRole('combobox',{name:'ماه'}),{target:{value:'9'}});
  fireEvent.click(within(calendar).getByRole('button',{name:'۱۴۰۵/۰۹/۲۰'}));
  fireEvent.click(save);
  await screen.findByRole('button',{name:'ویرایش تاریخ‌های ارسال'});
  assert.deepEqual(patches,[['api/v1/insurance/claims/batches/b1/',{documents_delivered_on:'2026-12-11'}]]);
  assert.deepEqual(notices,[{title:'تاریخ‌های ارسال بیمه ذخیره شد',referenceLabel:'کد پیگیری',reference:'INS-2'}]);
  assert.match(screen.getByText(/تاریخ تحویل مدارک به بیمه:/).textContent??'',/۱۴۰۵\/۰۹\/۲۰/);
});

test('read-only license can see both dates but does not offer an edit action',async()=>{
  readOnly=true;
  render(<ApiInsuranceClaimsPage/>);
  assert.ok(await screen.findByText(/تاریخ تحویل مدارک به بیمه:/));
  assert.equal(screen.queryByRole('button',{name:'ویرایش تاریخ‌های ارسال'}),null);
  assert.deepEqual(patches,[]);
});
