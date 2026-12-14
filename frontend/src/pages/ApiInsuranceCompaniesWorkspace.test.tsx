import test,{afterEach,mock} from 'node:test';
import assert from 'node:assert/strict';
import {cleanup,fireEvent,render,screen,waitFor,within} from '@testing-library/react';

const allGrants=['insurance.insurers.read','insurance.insurers.create','insurance.insurers.update','insurance.contracts.read','insurance.tariff_versions.read'];
let grants=allGrants;
let readOnly=false;
const notices:unknown[]=[];
const calls:Array<{path:string;method:string;body?:string}>=[];
const A={id:'a',name:'بیمه نمونه',code:'BIMEH-A',contact_person:'',phone:'',notes:'',is_active:true,clinic_commitment_cap_rial:1234000};
const B={id:'b',name:'بیمه غیرفعال',code:'BIMEH-B',contact_person:'مسئول نمونه',phone:'',notes:'',is_active:false};
const nearDate=()=>new Date(Date.now()+10*86400000).toISOString().slice(0,10);
const C={id:'c',insurer_id:'a',name:'قرارداد تست',contract_number:'TEST-47',valid_from:'2020-01-01',valid_to:nearDate(),status:'active',is_valid_today:true};
const page=(results:unknown[],count=results.length)=>({results,count,previous:null,next:null});
afterEach(()=>{cleanup();calls.length=0;notices.length=0;grants=allGrants;readOnly=false;});
mock.module('../context/ClinicContext',{namedExports:{useClinic:()=>({currentUser:{apiPermissionCodes:grants}})}});
mock.module('../components/auth/ApiLicenseActivation',{namedExports:{useApiLicenseStatus:()=>({read_only:readOnly})}});
mock.module('../context/operationNotice',{namedExports:{useOperationNotice:()=>((notice:unknown)=>notices.push(notice))}});
mock.module('../api/client',{namedExports:{
  formatApiError:(_:unknown,message:string)=>message,
  apiRequest:async (path:string,options:{method?:string;body?:string}={})=>{
    calls.push({path,method:options.method??'GET',body:options.body});
    if(options.method==='POST')return {...A,id:'added',tracking_code:'INS-1'};
    if(options.method==='PATCH')return {...A,tracking_code:'INS-2'};
    if(path.includes('tariff-versions'))return page([],path.includes('/a/')?4:0);
    if(path.includes('contracts/'))return page([C]);
    return page([A,B]);
  },
}});
const {ApiInsuranceCompaniesWorkspace}=await import('./ApiInsuranceCompaniesWorkspace');

test('cards filter by actual insurer, contract expiry and version counts',async()=>{
  render(<ApiInsuranceCompaniesWorkspace/>);
  const table=screen.getByRole('table');
  await within(table).findByText('بیمه نمونه');
  const versions=screen.getByRole('button',{name:/نسخه‌های تعرفه/});
  await waitFor(()=>assert.ok(!versions.hasAttribute('disabled')));
  assert.match(versions.textContent??'',/۴/);
  fireEvent.click(versions);
  assert.equal(versions.getAttribute('aria-pressed'),'true');
  assert.equal(within(table).queryByText('بیمه غیرفعال'),null);
  fireEvent.click(screen.getByRole('button',{name:/نزدیک انقضا/}));
  assert.equal(within(table).getAllByText('TEST-47').length,2);
  assert.equal(within(table).queryByText('بیمه غیرفعال'),null);
  fireEvent.click(screen.getByRole('button',{name:/غیرفعال یا دارای قرارداد معلق/}));
  assert.ok(within(table).getByText('بیمه غیرفعال'));
  assert.equal(within(table).queryByText('بیمه نمونه'),null);
});

test('company popup saves optional blank contact fields through API and uses only returned tracking',async()=>{
  render(<ApiInsuranceCompaniesWorkspace/>);
  await screen.findByText('بیمه نمونه');
  assert.equal(screen.queryByRole('dialog'),null);
  fireEvent.click(screen.getByRole('button',{name:'افزودن شرکت بیمه'}));
  const form=within(screen.getByRole('dialog'));
  fireEvent.change(form.getByLabelText(/نام شرکت/),{target:{value:' بیمه جدید '}});
  fireEvent.change(form.getByLabelText(/کد شرکت/),{target:{value:'NEW-۲'}});
  fireEvent.click(form.getByRole('button',{name:'ذخیرهٔ تغییرات'}));
  await waitFor(()=>assert.equal(notices.length,1));
  assert.deepEqual(JSON.parse(calls.find(c=>c.method==='POST')?.body||''),{
    name:'بیمه جدید',code:'NEW-2',contact_person:'',phone:'',notes:'',is_active:true,clinic_commitment_cap_rial:null,
  });
  assert.equal(screen.queryByRole('dialog'),null);
  await screen.findByText('بیمه نمونه');
  fireEvent.click(screen.getByRole('button',{name:'ویرایش بیمه نمونه'}));
  const edit=within(screen.getByRole('dialog'));
  assert.equal((edit.getByLabelText('سقف کل تعهد کلینیک (ریال)') as HTMLInputElement).value,'1,234,000');
  fireEvent.change(edit.getByLabelText('سقف کل تعهد کلینیک (ریال)'),{target:{value:''}});
  fireEvent.change(edit.getByLabelText('نام مسئول قرارداد'),{target:{value:'علی تست'}});
  fireEvent.change(edit.getByLabelText('تلفن مسئول قرارداد'),{target:{value:'۰۲۱۰۰۰۰۰'}});
  fireEvent.click(edit.getByRole('button',{name:'ذخیرهٔ تغییرات'}));
  await waitFor(()=>assert.equal(notices.length,2));
  assert.deepEqual(notices.map(v=>(v as {reference:string}).reference),['INS-1','INS-2']);
  const patch=calls.find(c=>c.method==='PATCH');
  assert.match(patch?.path??'',/insurers\/a\/$/);
  assert.equal(JSON.parse(patch?.body||'').phone,'02100000');
  assert.equal(JSON.parse(patch?.body||'').clinic_commitment_cap_rial,null);
});

test('restricted or read-only users see no mutation and protected reads are not attempted',async()=>{
  grants=['insurance.insurers.read','insurance.insurers.update','insurance.insurers.create'];
  readOnly=true;
  render(<ApiInsuranceCompaniesWorkspace/>);
  await screen.findByText('بیمه نمونه');
  assert.equal(screen.queryByRole('button',{name:'افزودن شرکت بیمه'}),null);
  assert.equal(screen.queryByRole('button',{name:'ویرایش بیمه نمونه'}),null);
  assert.equal(screen.queryByRole('button',{name:/نزدیک انقضا|نسخه‌های تعرفه/}),null);
  assert.ok(calls.every(c=>c.path.includes('insurers/?')));
});
