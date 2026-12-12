import test, { afterEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';

const paths: string[]=[];
mock.module('../api/client',{namedExports:{
  apiRequest:async (path:string)=>{
    paths.push(path);
    const detail=path.includes('organization_id=');
    return {results:detail?[{
      id:'installment-a',patient_id:'patient-a',first_name:'بیمار',last_name:'آزمایشی',file_number:'00012',sequence:2,remaining_rial:4500,
    }]:[{
      organization_id:17,organization_name:'سازمان آزمایشی',due_date:'2027-01-21',
      patient_count:1,installment_count:1,due_rial:4500,
    }], count:1, next:null, previous:null};
  },
  formatApiError:(cause:unknown)=>String(cause),
}});
const {ApiOrganizationInstallmentDues}=await import('./ApiOrganizationInstallmentDues');
afterEach(()=>{cleanup();paths.length=0;});

test('organization drill-down uses exact organization and date; patient action opens only the scoped workflow',async()=>{
  const opens:string[]=[];
  render(<ApiOrganizationInstallmentDues initiallyOpen onOpenPatient={async id=>{opens.push(id);}}/>);
  const show=await screen.findByRole('button',{name:'مشاهدهٔ بیماران'});
  fireEvent.click(show);
  const rows=await screen.findByRole('table',{name:'جزئیات اقساط بیماران'});
  assert.ok(within(rows).getByRole('rowheader',{name:'بیمار آزمایشی'}));
  assert.ok(within(rows).getByText('۱۲'));
  assert.ok(paths.at(-1)?.includes('organization_id=17&due_date=2027-01-21'));
  fireEvent.click(within(rows).getByRole('button',{name:'مشاهدهٔ اقساط بیمار'}));
  assert.deepEqual(opens,['patient-a']);
  assert.ok(paths.every(path=>path.includes('/organization-dues/?')));
});

test('report-only placement exposes no payment or patient workflow action',async()=>{
  render(<ApiOrganizationInstallmentDues initiallyOpen/>);
  fireEvent.click(await screen.findByRole('button',{name:'مشاهدهٔ بیماران'}));
  const rows=await screen.findByRole('table',{name:'جزئیات اقساط بیماران'});
  assert.equal(within(rows).queryByRole('button'),null);
});
