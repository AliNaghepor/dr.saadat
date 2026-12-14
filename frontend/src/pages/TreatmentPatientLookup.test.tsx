import test, { afterEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';

const demo={id:'a',first_name:'علی',last_name:'آزمایشی',file_number:'00012',mobile:'09120000000',landline:'02100000000',national_id:'0123456789'};
let count=1;
let rows=[demo];
let lastQuery:Record<string,unknown>|null=null;
mock.module('../api/patients',{namedExports:{patientsApi:{list:async(query:Record<string,unknown>)=>{lastQuery=query;return {count,next:count>1?"/more/":null,previous:null,results:rows};}}}});
const {TreatmentPatientLookup}=await import('./TreatmentPatientLookup');
afterEach(()=>{cleanup();count=1;rows=[demo];lastQuery=null;});

test('explicit submit picks one exact file match even when digits differ in shape',async()=>{
  let selected='';
  render(<TreatmentPatientLookup onSelect={patient=>{selected=patient.id;}}/>);
  fireEvent.change(screen.getByRole('searchbox'),{target:{value:'۱۲'}});
  fireEvent.click(screen.getByRole('button',{name:'جست‌وجو'}));
  await waitFor(()=>assert.equal(selected,'a'));
});

test('multiple overall matches require an explicit row choice, showing file and both phones',async()=>{
  count=12;
  let selected='';
  render(<TreatmentPatientLookup onSelect={patient=>{selected=patient.id;}}/>);
  fireEvent.change(screen.getByRole('searchbox'),{target:{value:'۱۲'}});
  fireEvent.click(screen.getByRole('button',{name:'جست‌وجو'}));
  const row=await screen.findByRole('button',{name:/علی آزمایشی/});
  assert.equal(selected,'');
  assert.match(row.textContent??'',/پروندهٔ ۱۲/);
  assert.match(row.textContent??'',/09120000000 - 02100000000/);
  fireEvent.click(row);
  assert.equal(selected,'a');
});

test('financial lookup still requires choosing the exact phone match',async()=>{
  let selected='';
  render(<TreatmentPatientLookup inline autoSelectExact={false} submitText="بارگذاری مالی" onSelect={patient=>{selected=patient.id;}}/>);
  fireEvent.change(screen.getByRole('searchbox'),{target:{value:'۰۲۱۰۰۰۰۰۰۰۰'}});
  fireEvent.click(screen.getByRole('button',{name:'بارگذاری مالی'}));
  const row=await screen.findByRole('button',{name:/علی آزمایشی/});
  assert.equal(selected,'');
  assert.match(row.textContent??'',/نام و نام خانوادگی/);
  assert.match(row.textContent??'',/شماره پرونده.*۱۲/);
  assert.match(row.textContent??'',/کد ملی.*۰۱۲۳۴۵۶۷۸۹/);
  assert.match(row.textContent??'',/شماره تماس/);
  assert.match(row.textContent??'',/09120000000 - 02100000000/);
  fireEvent.click(row);
  assert.equal(selected,'a');
});

test('treatment asks the database for the first similar patient and never shows more',async()=>{
  count=12;
  rows=[demo,{...demo,id:'b',first_name:'بهار'}];
  let selected='';
  render(<TreatmentPatientLookup firstMatchOnly onSelect={patient=>{selected=patient.id;}}/>);
  const input=screen.getByRole('searchbox');
  fireEvent.change(input,{target:{value:'آزمایشی'}});
  const result=await screen.findByRole('button',{name:/علی آزمایشی/});
  assert.equal(selected,'');
  assert.equal(lastQuery?.page_size,1);
  assert.equal(lastQuery?.match,'first');
  assert.equal(lastQuery?.ordering,'file_number');
  assert.match(result.textContent??'',/کد ملی.*۰۱۲۳۴۵۶۷۸۹/);
  assert.equal(screen.queryByRole('button',{name:/بهار|بعدی/}),null);
  fireEvent.click(result);
  assert.equal(selected,'a');
});

test('explicit search can select the first partial match without needing an exact match',async()=>{
  count=12;
  let selected='';
  render(<TreatmentPatientLookup firstMatchOnly onSelect={patient=>{selected=patient.id;}}/>);
  fireEvent.change(screen.getByRole('searchbox'),{target:{value:'آزمایش'}});
  fireEvent.click(screen.getByRole('button',{name:'جست‌وجو'}));
  await waitFor(()=>assert.equal(selected,'a'));
});


test('finance first-match shows only one patient and national ID before confirmation',async()=>{
  count=12;
  rows=[demo,{...demo,id:'b',first_name:'بهار'}];
  let selected='';
  render(<TreatmentPatientLookup inline firstMatchOnly submitText="بارگذاری مالی" onSelect={patient=>{selected=patient.id;}}/>);
  fireEvent.change(screen.getByRole('searchbox'),{target:{value:'۰۱۲۳۴۵۶۷۸۹'}});
  const row=await screen.findByRole('button',{name:/علی آزمایشی/});
  assert.match(row.textContent??'',/کد ملی.*۰۱۲۳۴۵۶۷۸۹/);
  assert.equal(screen.queryByRole('button',{name:/بهار|بعدی/}),null);
  assert.equal(lastQuery?.match,'first');
  assert.equal(selected,'');
  fireEvent.click(row);
  assert.equal(selected,'a');
});
