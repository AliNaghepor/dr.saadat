import test,{afterEach} from 'node:test';
import assert from 'node:assert/strict';
import {cleanup,fireEvent,render,screen,within} from '@testing-library/react';
import type {ApiInsuranceClaimBatch, ApiInsuranceClaimLine} from '../api/insurance';
import {ApiInsurancePrintPanel} from './ApiInsurancePrintPanel';

function line(i:number, ref='ref-'+i):ApiInsuranceClaimLine {
  return {
    id:'line-'+i,patient_id:'patient-'+i,referral_id:ref,referral_number:String(8000+i),treatment_item_id:'treatment-'+i,
    treatment_date:'2026-12-10',claimed_amount_rial:600,approved_amount_rial:0,rejected_amount_rial:0,received_amount_rial:0,
    service_snapshot:{treatment_name:'خدمت '+i,treatment_price_rial:'1000',claim_service_price_rial:'800'},
    status:'submitted',reviews:[],created_at:'2026-12-11T00:00:00Z',
  };
}
function batch(lines:ApiInsuranceClaimLine[],insurer_name='بیمه نمونه'):ApiInsuranceClaimBatch {
  return {id:'batch',batch_number:'CLM-0001',insurer_id:'payer',insurer_name,status:'submitted',
    submitted_at:'2026-12-11T00:00:00Z',sent_on:'2026-12-11',documents_delivered_on:null,
    submitted_by_id:1,created_by_id:1, note:'', claimed_total_rial:lines.reduce((n,r)=>n+r.claimed_amount_rial,0),
    approved_total_rial:0,received_total_rial:0,lines,created_at:'2026-12-11T00:00:00Z'};
}
const portal=()=>document.body.querySelector('.aip-print-portal');
function showEditor(){const details=document.querySelector<HTMLDetailsElement>('.aip-manual');if(details)details.open=true;}
afterEach(cleanup);

test('batch printing fits exactly ten rows per physical page and carries full dates',()=>{
  const rows=Array.from({length:11},(_,i)=>({...line(i),referral_issued_on:'2026-12-10'}));
  render(<ApiInsurancePrintPanel batches={[batch(rows)]} mode="batch" onClose={()=>{}}/>);
  const pages=portal()?.querySelectorAll('section');
  assert.equal(pages?.length,2);
  assert.deepEqual(Array.from(pages??[],p=>p.querySelectorAll('tbody tr').length),[10,10]);
  assert.match(pages?.[0]?.textContent??'',/۱۴۰۵\/۰۹\/۱۹/);
  showEditor();
  const dialog=within(screen.getByRole('dialog'));
  const admit=dialog.getAllByRole('textbox',{name:'تاریخ ترخیص'})[0];
  fireEvent.change(admit,{target:{value:'۱۴۰۵/۰۹/۲۰'}});
  assert.match(portal()?.textContent??'',/۱۴۰۵\/۰۹\/۲۰/);
  fireEvent.change(admit,{target:{value:'۱۴۰۵/۱۳/۲۰'}});
  assert.ok((dialog.getByRole('button',{name:'چاپ برگه'}) as HTMLButtonElement).disabled);
  assert.equal(portal(),null);
});

test('one referral prints only its services; patient mini projection maps to existing boxes and only unknown fields are editable',()=>{
  render(<ApiInsurancePrintPanel batches={[batch([line(1),line(2)])]} referralId="ref-1" batchId="batch" patientsById={{
    'patient-1':{id:'patient-1',first_name:'نگار',last_name:'آزمایشی',file_number:20,national_id:'0000000000',mobile:'09000000000',landline:''},
  }} onClose={()=>{}}/>);
  const output=portal();
  assert.match(output?.textContent??'',/نگار آزمایشی/);
  assert.match(output?.textContent??'',/۰۹۰۰۰۰۰۰۰۰۰/);
  assert.doesNotMatch(output?.textContent??'',/۸۰۰۲/);
  showEditor();
  const dialog=within(screen.getByRole('dialog'));
  assert.equal(dialog.queryByRole('textbox',{name:'کد ملی بیمار'}),null);
  for(const [label,value] of [['نام بیمه‌شدهٔ اصلی','بیمه‌شده آزمایشی'],['نام بیمه‌گذار','بیمه‌گذار آزمایشی']]){
    const input=dialog.getByRole('textbox',{name:label}) as HTMLInputElement;
    assert.equal(input.value,'');
    fireEvent.change(input,{target:{value}});
    assert.ok(output?.textContent?.includes(value));
  }
  fireEvent.change(dialog.getByRole('textbox',{name:'توضیحات'}),{target:{value:'صرفاً چاپ آزمایشی'}});
  assert.match(output?.textContent??'',/صرفاً چاپ آزمایشی/);
  assert.equal(output?.querySelectorAll('tbody tr').length,8);
  assert.doesNotMatch(output?.textContent??'',/مهر و امضای پزشک/);
  // Patient liability and payment are never inferred from gross minus insurance share.
  assert.equal(output?.querySelector('tbody tr')?.children[5].textContent,'');
});

test('Tejarat opens and prints without an uploaded file and manually accepts the blank paid total',()=>{
  render(<ApiInsurancePrintPanel batches={[batch([line(1),line(2)],'بیمه تجارت نو')]} referralId="ref-1" batchId="batch" onClose={()=>{}}/>);
  showEditor();
  const dialog=within(screen.getByRole('dialog'));
  assert.equal((dialog.getByRole('button',{name:'چاپ برگه'}) as HTMLButtonElement).disabled,false);
  assert.equal(document.querySelector('input[type=file]'),null);
  const output=portal();
  assert.match(output?.textContent??'',/تجارت نو/);
  assert.match(output?.textContent??'',/۱۴۰۵\/۰۹\/۱۹/);
  assert.match(output?.textContent??'',/خدمت ۱/);
  assert.doesNotMatch(output?.textContent??'',/خدمت ۲/);
  assert.match(output?.querySelector('style')?.textContent??'',/A4 landscape/);
  const total=dialog.getByRole('textbox',{name:/^مجموع پرداختی$/}) as HTMLInputElement;
  assert.equal(total.value,'');
  fireEvent.change(total,{target:{value:'765432'}});
  assert.match(portal()?.textContent??'',/۷۶۵٬۴۳۲/);
  fireEvent.change(dialog.getByRole('combobox',{name:'قالب'}),{target:{value:'generic'}});
  assert.match(portal()?.textContent??'',/فرم گزارش خدمات دندان‌پزشکی/);
});

test('history groups by exact referral identity and shows missing amounts as unknown, not zero',()=>{
  const base=line(1);
  const missing={...line(3),referral_number:base.referral_number,service_snapshot:{treatment_name:'خدمت بدون مبلغ'}};
  const rows=[base,{...line(2), referral_id:base.referral_id,referral_number:base.referral_number,patient_id:base.patient_id},missing];
  render(<ApiInsurancePrintPanel batches={[batch(rows)]} mode="history" onClose={()=>{}}/>);
  const output=portal();
  assert.match(output?.textContent??'',/۲ معرفی‌نامه · ۳ خدمت/);
  assert.equal(output?.querySelectorAll('tbody tr').length,2);
  assert.match(output?.textContent??'',/جمع کل خدمات: — ریال/);
  assert.equal(output?.querySelector('tbody tr:nth-child(2) td:nth-child(6)')?.textContent,'');
});

test('Keshavarzi print is built in, portrait, and totals the actual services',()=>{
  const rows=Array.from({length:9},(_,i)=>({...line(i,'ref-1'),patient_id:'patient-1'}));
  render(<ApiInsurancePrintPanel batches={[batch(rows,'بانک کشاورزی')]} referralId="ref-1" batchId="batch" onClose={()=>{}}/>);
  const output=portal();
  assert.match(output?.textContent??'',/بانک کشاورزی|ریز خدمات/);
  assert.match(output?.querySelector('style')?.textContent??'',/A4 portrait/);
  const pages=output?.querySelectorAll('section.aip-physical-page');
  assert.equal(pages?.length,2);
  assert.match(pages?.[0]?.textContent??'',/۸٬۰۰۰/);
  assert.match(pages?.[1]?.textContent??'',/۱٬۰۰۰/);
  assert.equal(document.querySelector('input[type=file]'),null);
});
