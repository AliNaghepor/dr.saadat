import test,{afterEach,mock} from 'node:test';
import assert from 'node:assert/strict';
import {cleanup,fireEvent,render,screen} from '@testing-library/react';

let grants=['insurance.insurers.read','insurance.tariffs.read','insurance.contracts.read','insurance.tariff_versions.read'];
let readOnly=false;
const calls:string[]=[];
afterEach(()=>{cleanup();calls.length=0;});
mock.module('../context/ClinicContext',{namedExports:{useClinic:()=>({currentUser:{apiPermissionCodes:grants}})}});
mock.module('../components/auth/ApiLicenseActivation',{namedExports:{useApiLicenseStatus:()=>({read_only:readOnly})}});
mock.module('./PatientRecordWorkspace',{namedExports:{PatientReferralsPanel:()=>null}});
mock.module('../api/client',{namedExports:{
  formatApiError:(_:unknown,message:string)=>message,
  apiRequest:async (path:string)=>{
    calls.push(path);
    const results=path.includes('/contracts/')?[{id:'c',name:'قرارداد نمونه',contract_number:'1',status:'active',valid_from:'2026-01-01',franchise_percent:'10'}]:
      path.includes('/tariffs/')?[{id:'t',code:'T1',name:'خدمت نمونه',category_name:'عمومی',is_active:true}]:
      path.includes('tariff-versions')?[]:[{id:'i',code:'I1',name:'بیمه نمونه',is_active:true}];
    return {results,next:null,previous:null,count:results.length};
  },
}});
const {ApiInsuranceClaimsPage}=await import('./ApiInsuranceClaimsPage');

test('connected insurance entry exposes company contracts and tariffs as separate workspaces',async()=>{
  render(<ApiInsuranceClaimsPage/>);
  assert.ok(await screen.findByText('بیمه نمونه'));
  fireEvent.click(screen.getByRole('button',{name:'قراردادها و تعرفه‌ها'}));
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
