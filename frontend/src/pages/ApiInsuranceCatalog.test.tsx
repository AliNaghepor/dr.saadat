import test,{afterEach,mock} from 'node:test';
import assert from 'node:assert/strict';
import {cleanup,fireEvent,render,screen} from '@testing-library/react';

let grants=['insurance.insurers.read','insurance.tariffs.read','insurance.contracts.read','insurance.tariff_versions.read'];
let readOnly=false;
const calls:string[]=[];
const writes:Array<{path:string;payload:unknown}>=[];
let versionActive=true;
const setupGrants=['insurance.insurers.read','insurance.tariffs.read','insurance.tariff_versions.read','insurance.tariff_versions.change_status','insurance.tariff_versions.create'];
const testedVersion=()=>({id:'selected-v2',insurer_id:'i',version_number:2,is_active:versionActive,items:[{id:'one',code:'A1',description:'خدمت یک',price_rial:500},{id:'two',code:'A2',description:'خدمت دو',price_rial:900}]});
if(typeof window.HTMLDialogElement.prototype.showModal!=='function'){
  window.HTMLDialogElement.prototype.showModal=function(this:HTMLDialogElement){this.open=true;};
}

afterEach(()=>{cleanup();calls.length=0;});
mock.module('../context/ClinicContext',{namedExports:{useClinic:()=>({currentUser:{apiPermissionCodes:grants}})}});
mock.module('../components/auth/ApiLicenseActivation',{namedExports:{useApiLicenseStatus:()=>({read_only:readOnly})}});
mock.module('./PatientRecordWorkspace',{namedExports:{PatientReferralsPanel:()=>null}});
mock.module('../api/client',{namedExports:{
  formatApiError:(_:unknown,message:string)=>message,
  apiRequest:async (path:string,options?:RequestInit)=>{
    calls.push(path);
    if(options?.method==='POST'&&path.endsWith('/status/')){
      const payload=JSON.parse(String(options.body));
      writes.push({path,payload});
      versionActive=payload.is_active;
      return {version:testedVersion(),affected_count:2,tracking_code:'INS-24'};
    }
    const results=path.includes('/contracts/')?[{id:'c',name:'قرارداد نمونه',contract_number:'1',status:'active',valid_from:'2026-01-01',franchise_percent:'10'}]:
      path.includes('/tariffs/')?[{id:'t',code:'T1',name:'خدمت نمونه',category_name:'عمومی',is_active:true}]:
      path.includes('tariff-versions')?[testedVersion()]:[{id:'i',code:'I1',name:'بیمه نمونه',is_active:true}];
    return {results,next:null,previous:null,count:results.length};
  },
}});
const {ApiInsuranceClaimsPage}=await import('./ApiInsuranceClaimsPage');
const {ApiInsuranceCatalog}=await import('./ApiInsuranceCatalog');
const {OperationNoticeContext}=await import('../context/operationNotice');

test('connected insurance entry exposes company contracts and tariffs as separate workspaces',async()=>{
  render(<ApiInsuranceClaimsPage/>);
  assert.ok(await screen.findByText('بیمه نمونه'));
  fireEvent.click(screen.getByRole('button',{name:'مدیریت قراردادها'}));
  fireEvent.click(await screen.findByRole('button',{name:'قراردادها و تعرفه‌ها'}));
  assert.ok(await screen.findByText('قرارداد نمونه'));
  assert.ok(calls.some(path=>path.includes('insurer_id=i')));
  fireEvent.click(screen.getByRole('button',{name:'تعرفه خدمات'}));
  assert.ok(await screen.findByText('خدمت نمونه'));
  assert.equal(screen.queryByText('بیمه نمونه'),null);
  assert.equal(screen.queryByRole('button',{name:'افزودن تعرفه'}),null);
});

test('read-only license does not expose catalogue write actions',async()=>{
  grants=['insurance.tariffs.read','insurance.tariffs.create','insurance.tariff_categories.read'];
  readOnly=true;
  render(<ApiInsuranceClaimsPage/>);
  assert.ok(await screen.findByText('خدمت نمونه'));
  assert.equal(screen.queryByRole('button',{name:'افزودن تعرفه'}),null);
  assert.equal(screen.queryByRole('button',{name:'شرکت‌های بیمه'}),null);
});

test('targeted tariff version status confirms exact company and all-service count with server tracking',async()=>{
  versionActive=true;writes.length=0;
  const notices:string[]=[];
  render(<OperationNoticeContext.Provider value={notice=>{notices.push(String(notice.reference));}}><ApiInsuranceCatalog view="tariffs" grants={setupGrants} readOnly={false}/></OperationNoticeContext.Provider>);
  fireEvent.click(screen.getByRole('button',{name:'مدیریت نسخه‌های تعرفه بیمه'}));
  await screen.findByRole('option',{name:'بیمه نمونه'});
  fireEvent.change(screen.getByLabelText('شرکت بیمه'),{target:{value:'i'}});
  fireEvent.click(await screen.findByRole('button',{name:'غیرفعال‌سازی نسخه'}));
  const confirmation=screen.getByRole('dialog',{name:'غیرفعال‌سازی نسخهٔ تعرفهٔ بیمه'});
  assert.match(confirmation.textContent??'',/بیمه نمونه · نسخهٔ ۲ · ۲ خدمت/);
  assert.equal(writes.length,0);
  fireEvent.click(screen.getByRole('button',{name:'تأیید تغییر وضعیت'}));
  await screen.findByRole('button',{name:'فعال‌سازی نسخه'});
  assert.deepEqual(writes,[{path:'api/v1/insurance/insurers/i/tariff-versions/selected-v2/status/',payload:{is_active:false,expected_affected_count:2}}]);
  assert.deepEqual(notices,['INS-24']);
});

test('tariff version mutations are hidden in a read-only license session',async()=>{
  render(<ApiInsuranceCatalog view="tariffs" grants={setupGrants} readOnly/>);
  fireEvent.click(screen.getByRole('button',{name:'مدیریت نسخه‌های تعرفه بیمه'}));
  await screen.findByRole('option',{name:'بیمه نمونه'});
  fireEvent.change(screen.getByLabelText('شرکت بیمه'),{target:{value:'i'}});
  await screen.findByText('۲ خدمت');
  assert.equal(screen.queryByRole('button',{name:/سازی نسخه$/}),null);
  assert.equal(screen.queryByRole('button',{name:'افزودن نسخه تعرفه بیمه'}),null);
});
