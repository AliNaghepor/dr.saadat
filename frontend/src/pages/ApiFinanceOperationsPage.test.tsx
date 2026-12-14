import test from 'node:test';
import { afterEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';

const p={id:'a',first_name:'علی',last_name:'آزمایشی',file_number:'12',mobile:'09120000000'};
const all=['patients.read','finance.patient_payment.record','finance.view_installment_plan','finance.view_zero_receipt'];
let grants=all;
afterEach(()=>{cleanup();grants=all;});
mock.module('../context/ClinicContext',{namedExports:{useClinic:()=>({currentUser:{apiPermissionCodes:grants}})}});
mock.module('../context/ClinicNavigationContext',{namedExports:{useClinicNavigationOptional:()=>undefined}});
mock.module('../components/auth/ApiLicenseActivation',{namedExports:{useApiLicenseStatus:()=>null}});
mock.module('./TreatmentPatientLookup',{namedExports:{TreatmentPatientLookup:({onSelect}:{onSelect:(patient:typeof p)=>void})=><button onClick={()=>onSelect(p)}>انتخاب نمونه</button>}});
mock.module('./ApiPatientPaymentPanel',{namedExports:{ApiPatientPaymentPanel:()=><div><h3>فرم پرداخت آزمایشی</h3><input aria-label="پیش‌نویس آزمایشی"/></div>}});
mock.module('./ApiPatientInstallmentsPanel',{namedExports:{ApiPatientInstallmentsPanel:()=><h3>اقساط آزمایشی</h3>}});
mock.module('./ApiPatientAdjustmentsPanel',{namedExports:{ApiPatientAdjustmentsPanel:()=><h3>تخفیف و رسید آزمایشی</h3>}});
mock.module('./ApiOrganizationInstallmentDues',{namedExports:{ApiOrganizationInstallmentDues:()=><h3>سررسیدهای آزمایشی</h3>}});
const {ApiFinanceOperationsPage}=await import('./ApiFinanceOperationsPage');

test('payment selection keeps the receipt form and switches the lower panel to installments', async()=>{
  render(<ApiFinanceOperationsPage initialSection="receipts" allowedSections={['receipts']}/>);
  fireEvent.click(screen.getByRole('button',{name:'انتخاب نمونه'}));
  fireEvent.click(screen.getByRole('button',{name:'اقساط بیمار'}));
  for (const title of ['فرم پرداخت آزمایشی','اقساط آزمایشی'])
    assert.ok(await screen.findByRole('heading',{name:title}));
  assert.equal(screen.queryByRole('heading',{name:'تخفیف و رسید آزمایشی'}),null);
  assert.equal(screen.queryByRole('navigation',{name:'انتخاب نوع کار مالی'}),null);
});

test('one-page finance still omits forbidden operations', async()=>{
  grants=['patients.read','finance.view_installment_plan'];
  render(<ApiFinanceOperationsPage initialSection="receipts" allowedSections={['receipts']}/>);
  fireEvent.click(screen.getByRole('button',{name:'انتخاب نمونه'}));
  fireEvent.click(screen.getByRole('button',{name:'اقساط بیمار'}));
  assert.ok(await screen.findByRole('heading',{name:'اقساط آزمایشی'}));
  assert.equal(screen.queryByRole('heading',{name:'فرم پرداخت آزمایشی'}),null);
  assert.equal(screen.queryByRole('heading',{name:'تخفیف و رسید آزمایشی'}),null);
});

test('organization dues has its own view and an open payment draft is preserved', async()=>{
  grants=[...all,'finance.reports'];
  render(<ApiFinanceOperationsPage initialSection="receipts" allowedSections={['receipts']}/>);
  fireEvent.click(screen.getByRole('button',{name:'انتخاب نمونه'}));
  const draft=await screen.findByRole('textbox',{name:'پیش‌نویس آزمایشی'}) as HTMLInputElement;
  fireEvent.change(draft,{target:{value:'125000'}});
  fireEvent.click(screen.getByRole('button',{name:'سررسیدهای سازمانی'}));
  assert.ok(screen.getByRole('heading',{name:'سررسیدهای آزمایشی'}));
  assert.equal(screen.queryByRole('textbox',{name:'پیش‌نویس آزمایشی'}),null);
  fireEvent.click(screen.getByRole('button',{name:'دریافت وجه و سوابق'}));
  assert.equal((screen.getByRole('textbox',{name:'پیش‌نویس آزمایشی'}) as HTMLInputElement).value,'125000');
});
