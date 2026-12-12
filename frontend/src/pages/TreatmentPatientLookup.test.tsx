import test, { afterEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';

const demo={id:'a',first_name:'علی',last_name:'آزمایشی',file_number:'00012',mobile:'09120000000',landline:'02100000000',national_id:'0123456789'};
let count=1;
mock.module('../api/patients',{namedExports:{patientsApi:{list:async()=>({count,next:null,previous:null,results:[demo]})}}});
const {TreatmentPatientLookup}=await import('./TreatmentPatientLookup');
afterEach(()=>{cleanup();count=1;});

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
  assert.match(row.textContent??'',/09120000000 - 02100000000/);
  fireEvent.click(row);
  assert.equal(selected,'a');
});
