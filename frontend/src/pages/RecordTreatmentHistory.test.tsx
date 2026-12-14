import test, { afterEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import {cleanup, fireEvent, render, screen, within} from '@testing-library/react';

const item = {
  id:'r1', treatment_name_snapshot:'ترمیم نمونه', treatment_price_snapshot:'10000.00',
  doctor_name:'دکتر تست', insurance_share:'7200.00', patient_share:'2800.00', discount_amount:'0',
  tooth_links:[{fdi_code:'11'},{fdi_code:'11'}], insurance_alternative_tariff_item_id:'alt-01',
  insurance_alternative_tariff_snapshot:{description:'تعرفه آزمایشی',code:'ALT1',price_rial:'8000'},
  insurance_letter_snapshot:{insurance_base_amount_rial:'8000',franchise_amount_rial:'800',franchise_percent:'10.50'},
};
mock.module('../api/treatments',{namedExports:{treatmentsApi:{listSessions:async()=>({results:[
  {patient_id:'p1',session_date:'2026-12-11',items:[item]},
  {patient_id:'p2',session_date:'2026-12-11',items:[{...item,id:'r2',treatment_name_snapshot:'پرونده دیگر'}]},
],next:null})}}});
mock.module('../context/ClinicContext',{namedExports:{useClinic:()=>({currentUser:{toothNumberDisplay:'palmer'}})}});
const {RecordTreatmentHistory}=await import('./RecordTreatmentHistory');
afterEach(cleanup);

test('patient history shows allocated totals, doctor, preferred tooth notation, and tariff details without controls',async()=>{
  render(<RecordTreatmentHistory patientId="p1"/>);
  const table=await screen.findByRole('table');
  assert.deepEqual(within(table).getAllByRole('columnheader').map(el=>el.textContent),[
    'تاریخ درمان','درمان','دندان','پزشک معالج','هزینه کل (ریال)','سهم بیمه (ریال)','سهم بیمار (ریال)',
  ]);
  assert.equal(within(table).getByText('دکتر تست').textContent,'دکتر تست');
  assert.equal(table.querySelectorAll('[title^="Palmer"]').length,1);
  const mark = table.querySelector('[title^="Palmer"]');
  assert.equal(mark?.getAttribute('dir'), 'ltr');
  assert.equal(mark?.querySelector('path')?.getAttribute('d'), 'M1 15H15V1');
  assert.equal(mark?.textContent, '۱');
  assert.match(table.textContent??'',/۱۰٬۰۰۰.*۷٬۲۰۰.*۲٬۸۰۰/);
  const expand = within(table).getByRole('button',{name:'ترمیم نمونه'});
  assert.equal(expand.getAttribute('aria-expanded'),'false');
  fireEvent.click(expand);
  assert.match(table.textContent??'',/تعرفه آزمایشی/);
  assert.equal(within(table).getByText('درصد فرانشیز').nextElementSibling?.textContent,'۱۰٫۵٪');
  assert.equal(within(table).queryByText('سطح'),null);
  fireEvent.click(expand);
  assert.equal(within(table).queryByText('درصد فرانشیز'),null);
  assert.equal(screen.queryByText('پرونده دیگر'),null);
  assert.equal(within(table).queryByRole('button',{name:/ویرایش|حذف/}),null);
});

const { treatmentFranchiseLabel } = await import('../utils/treatmentFranchise');
test('refund, cap, and price do not reconstruct an unknown franchise; zero is a valid saved rate',()=>{
  const sample = (franchise_percent?: unknown) => ({insurance_letter_snapshot:{franchise_percent,franchise_amount_rial:'0'}});
  assert.equal(treatmentFranchiseLabel(sample()),'—');
  assert.equal(treatmentFranchiseLabel(sample('0.00')),'۰٪');
  assert.equal(treatmentFranchiseLabel(sample('101')),'—');
});
