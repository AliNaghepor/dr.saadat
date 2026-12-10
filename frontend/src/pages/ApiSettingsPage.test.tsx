import test,{afterEach,mock} from 'node:test';
import assert from 'node:assert/strict';
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';

let grants:string[]=[];
let readOnly=false;
let optionRows:Array<{id:number;category:string;value:string;label:string;is_active:boolean;sort_order:number}>=[];
let listCalls=0;
let writes=0;
const profile={name:'مطب تست',responsible_doctor_name:'پزشک تست',address:'',phone_number:'',timezone:'Asia/Tehran'};
mock.module('../context/ClinicContext',{namedExports:{useClinic:()=>({currentUser:{apiPermissionCodes:grants}})}});
mock.module('../context/ClinicNavigationContext',{namedExports:{useClinicNavigation:()=>({setActiveModule:()=>{}})}});
mock.module('../components/auth/ApiLicenseActivation',{namedExports:{useApiLicenseStatus:()=>({read_only:readOnly})}});
mock.module('../api/settings',{namedExports:{
  CLINIC_PROFILE_CHANGED:'clinic:profile-changed',
  clinicProfileApi:{get:async()=>profile,update:async(input:typeof profile)=>({...profile,...input})},
  organizationsApi:{list:async()=>({count:0,next:null,previous:null,results:[]})},
}});
mock.module('../api/patients',{namedExports:{patientOptionsApi:{
  list:async()=>{listCalls++;return optionRows;},
  create:async(input:{category:string;value:string;label:string})=>{writes++;const row={...input,id:writes,is_active:true,sort_order:0};optionRows=[...optionRows,row];return row;},
  update:async(id:number,input:Partial<{label:string;is_active:boolean}>)=>{writes++;optionRows=optionRows.map(row=>row.id===id?{...row,...input}:row);return optionRows.find(row=>row.id===id);},
}}});
const {ApiSettingsPage}=await import('./ApiSettingsPage');
afterEach(()=>{cleanup();grants=[];readOnly=false;optionRows=[];listCalls=0;writes=0;});
test('settings does not access catalogs without permission',()=>{
  render(<ApiSettingsPage/>);
  assert.match(screen.getByRole('alert').textContent||'',/مجوز ورود/);
  assert.equal(listCalls,0);
});
test('manager can add and deactivate a persistent patient catalog option',async()=>{
  grants=['settings.manage'];
  render(<ApiSettingsPage/>);
  fireEvent.click(screen.getByRole('button',{name:'فهرست‌های پایه'}));
  await screen.findByText(/گزینه‌ای تعریف نشده است/);
  fireEvent.change(screen.getByLabelText('عنوان گزینه جدید'),{target:{value:'مجرد'}});
  fireEvent.click(screen.getByRole('button',{name:'افزودن گزینه'}));
  await screen.findByText('مجرد');
  assert.equal(optionRows[0].category,'marital_status');
  assert.equal(writes,1);
  fireEvent.click(screen.getByRole('button',{name:'غیرفعال کردن'}));
  await waitFor(()=>assert.equal(optionRows[0].is_active,false));
  assert.ok(await screen.findByRole('button',{name:'فعال کردن'}));
  assert.equal(writes,2);
});
test('read-only license permits reading options without exposing writes',async()=>{
  grants=['settings.manage'];readOnly=true;
  render(<ApiSettingsPage/>);
  fireEvent.click(screen.getByRole('button',{name:'فهرست‌های پایه'}));
  await screen.findByText(/گزینه‌ای تعریف نشده است/);
  assert.equal(screen.queryByRole('button',{name:'افزودن گزینه'}),null);
  assert.equal(writes,0);
});
