import test,{afterEach} from 'node:test';
import assert from 'node:assert/strict';
import {cleanup,fireEvent,render,screen,within} from '@testing-library/react';
import type {ApiInsuranceClaimBatch,ApiInsuranceClaimLine} from '../api/insurance';
import {ApiInsuranceDeductionsPanel} from './ApiInsuranceDeductionsPanel';

afterEach(cleanup);

function line(id:string, status:string, claimService:string, rejected=0, reason=''):ApiInsuranceClaimLine {
  const submitted=status==='submitted';
  return {id,status,referral_id:'ref-'+id,referral_number:id+'123', treatment_item_id:'treatment-'+id,
    patient_id:'do-not-show-private-'+id,treatment_date:'2026-12-10',service_snapshot:{claim_service_name:claimService},
    claimed_amount_rial:1_000_000,approved_amount_rial:submitted?0:1_000_000-rejected,rejected_amount_rial:rejected,
    received_amount_rial:0,reviews:submitted?[]:[{id:'review-'+id,approved_amount_rial:1_000_000-rejected,
      rejected_amount_rial:rejected,rejection_reason:reason,reviewed_by_id:1,reviewed_at:'2026-12-11T00:00:00Z',note:''}],
    created_at:'2026-12-11T00:00:00Z'};
}
function batch(id:string, insurer_name:string, lines:ApiInsuranceClaimLine[], status='partially_reviewed'):ApiInsuranceClaimBatch {
  return {id,insurer_id:id,insurer_name,lines,batch_number:'IC-'+id,status,
    submitted_at:'2026-12-11T00:00:00Z',sent_on:'2026-12-11',documents_delivered_on:null,
    submitted_by_id:1,created_by_id:1,note:'',claimed_total_rial:0,approved_total_rial:0,received_total_rial:0,
    created_at:'2026-12-11T00:00:00Z'};
}
const waiting = line('1','submitted','خدمت در انتظار');
const covered = line('2','approved','خدمت تأییدشده');
const rejected = line('3','partially_approved','خدمت با کسر',250_000,'تعرفه');
const locked = line('4','submitted','خدمت در ارسال مالی');
const batches = [batch('1','بیمه اول',[waiting,covered,rejected]),batch('2','بیمه دوم',[locked],'partially_paid')];
const countRows=()=>within(screen.getByRole('table')).getAllByRole('row').length-1;

test('deductions metrics select loaded claim lines and show persisted rejected amount',()=>{
  render(<ApiInsuranceDeductionsPanel batches={batches} onReview={()=>{}}/>);
  assert.match(screen.getByText('آمار و فیلترها فقط برای ارسال‌های بارگذاری‌شده در همین صفحه هستند.').textContent??'',/صفحه/);
  assert.equal(countRows(),4);
  const pending=screen.getByRole('button',{name:/در انتظار بررسی/});
  fireEvent.click(pending);
  assert.equal(pending.getAttribute('aria-pressed'),'true');
  assert.equal(countRows(),2);
  assert.equal(screen.queryByText('خدمت تأییدشده'),null);
  fireEvent.click(pending);
  assert.equal(countRows(),4);
  fireEvent.click(screen.getByRole('button',{name:/بررسی‌شده/}));
  assert.equal(countRows(),2);
  const total=screen.getByRole('button',{name:/جمع کسورات ثبت‌شده/});
  assert.match(total.textContent??'',/۲۵۰,۰۰۰ ریال/);
  fireEvent.click(total);
  assert.equal(countRows(),1);
  assert.ok(screen.getByText('خدمت با کسر'));
  fireEvent.click(screen.getByRole('button',{name:/همهٔ ردیف‌های مطالبه/}));
  assert.equal(countRows(),4);
});

test('one true review action forwards original row; other statuses and locks cannot review',()=>{
  const opens:Array<[string,ApiInsuranceClaimLine]>=[];
  const {rerender}=render(<ApiInsuranceDeductionsPanel batches={batches} canReview onReview={(id,row)=>opens.push([id,row])}/>);
  const actions=screen.getAllByRole('button',{name:'بررسی مبلغ'});
  assert.equal(actions.length,1);
  fireEvent.click(actions[0]);
  assert.deepEqual(opens,[['1',waiting]]);
  rerender(<ApiInsuranceDeductionsPanel batches={batches} canReview readOnly onReview={()=>{}}/>);
  assert.equal(screen.queryByRole('button',{name:'بررسی مبلغ'}),null);
  assert.equal(screen.queryByRole('columnheader',{name:'عملیات'}),null);
});

test('search normalizes Persian reference digits; insurer and reason filters combine and reset',()=>{
  render(<ApiInsuranceDeductionsPanel batches={batches} onReview={()=>{}}/>);
  fireEvent.change(screen.getByRole('searchbox',{name:'جست‌وجو در کسورات'}),{target:{value:'۳۱۲۳'}});
  assert.equal(countRows(),1);
  assert.ok(screen.getByText('خدمت با کسر'));
  assert.equal(screen.queryByText(/do-not-show-private/),null);
  fireEvent.change(screen.getByRole('combobox',{name:'بیمه‌گر در کسورات'}),{target:{value:'2'}});
  assert.ok(screen.getByText(/ردیفی با این فیلترها/));
  fireEvent.click(screen.getByRole('button',{name:'پاک‌کردن فیلترها'}));
  assert.equal(countRows(),4);
  fireEvent.change(screen.getByRole('combobox',{name:'دلیل کسورات'}),{target:{value:'تعرفه'}});
  assert.equal(countRows(),1);
  assert.ok(screen.getByText('خدمت با کسر'));
});
