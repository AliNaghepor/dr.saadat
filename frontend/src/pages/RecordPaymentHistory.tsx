import { useEffect, useState } from 'react';
import { ApiPatientPaymentPanel, type InstallmentPaymentTarget } from './ApiPatientPaymentPanel';
import { PatientPrint } from './PatientPrint';
import { apiRequest, formatApiError } from '../api/client';
import { CurrencyInput } from '../components/common/CurrencyInput';
import { financeOperationsApi, patientFinanceApi } from '../api/finance';
import { formatRial, gregorianToJalali, toPersianDigits } from '../utils/jalali';

type InstallmentRow = { sequence: number; paid: number; remaining: number; status: string; target: InstallmentPaymentTarget };
type Row = { key: string; date: string; number?: number; bankTracking?: string[]; amount: number; details: string; canCorrect?: boolean; installment?: InstallmentRow };
type Result = { rows: Row[]; more: boolean };
type Loader = (patientId: string, page: number) => Promise<Result>;
const statusTitles = { paid: 'پرداخت‌شده', partial: 'پرداخت ناقص', overdue: 'سررسید گذشته', unpaid: 'پرداخت‌نشده', cancelled: 'لغوشده' };
const loads: Record<'payments'|'discounts'|'installments', Loader> = {
  async payments(patientId, page) {
    const data = await financeOperationsApi.listPatientPayments({patient_id: patientId, limit: 20, offset: (page-1)*20});
    return { more: data.next_offset !== null, rows: data.results.map(p=>({
      key: p.ledger_entry_id, date: p.created_at, number: p.tracking_serial, bankTracking:[...new Set([p.tracking_number,p.payment_reference].filter(Boolean))], amount: p.amount_rial, canCorrect: p.can_correct === true,
      details: [p.cash_amount_rial>0&&'نقدی', p.card_amount_rial>0&&'کارت', p.transfer_amount_rial>0&&'واریز', (p.salary_amount_rial??0)>0&&'از حقوق'].filter(Boolean).join('، '),
    })) };
  },
  async discounts(patientId, page) {
    const result = await patientFinanceApi.listDiscounts(patientId,page);
    return {more: !!result.next, rows:result.results.map(x=>({key:x.id,date:x.created_at,amount:x.amount_rial,details:x.reason}))};
  },
  async installments(patientId, page) {
    const result = await patientFinanceApi.listInstallments(patientId,page);
    return {more: !!result.next, rows:result.results.flatMap(plan=>plan.installments.map(x=>({
      key:x.id,date:x.due_date,amount:x.amount_rial,
      details:'', installment:{sequence:x.sequence, paid:x.paid_amount_rial, remaining:x.remaining_amount_rial, status:statusTitles[x.status], target:{planId:plan.plan_id,revisionId:plan.id,installmentId:x.id,amountRial:x.remaining_amount_rial}},
    })))};
  },

};

function dateLabel(date: string): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(date);
  if (!match) return '—';
  const [,y,m,d] = match;
  const [jy,jm,jd] = gregorianToJalali(Number(y), Number(m), Number(d));
  return toPersianDigits([jy,String(jm).padStart(2,'0'),String(jd).padStart(2,'0')].join('/'));
}

function Section({ patientId, title, load, tracking = false, installments = false, dateTitle = 'تاریخ', printKind, onPay, onCorrect }: {
  patientId: string; title: string; load: Loader; tracking?: boolean; installments?: boolean; dateTitle?: string; printKind?: 'payment'; onPay?: (target: InstallmentPaymentTarget) => void;
  onCorrect?: (row: Row, kind: 'edit'|'delete') => void;
}) {
  const [page,setPage] = useState(1);
  const [retry,setRetry] = useState(0);
  const [received,setReceived] = useState<{ patientId:string; page:number; retry:number; result?:Result }>();
  useEffect(()=>{
    let live=true;
    load(patientId,page).then(
      result=>{if(live)setReceived({patientId,page,retry,result});},
      ()=>{if(live)setReceived({patientId,page,retry});},
    );
    return ()=>{live=false;};
  },[patientId,page,retry,load]);
  const current = received?.patientId===patientId && received.page===page && received.retry===retry ? received : undefined;
  const rows = current?.result?.rows;
  return <section aria-label={title} className="min-w-0 overflow-hidden rounded-xl border border-[var(--border)] bg-[var(--surface-1)]">
    <h3 className="px-4 py-3 text-sm font-bold text-[var(--text-primary)]">{title}</h3>
    {!current ? <p role="status" className="px-4 pb-4 text-sm">در حال دریافت…</p> :
      !rows ? <p role="alert" className="px-4 pb-4 text-sm">دریافت اطلاعات ناموفق بود. <button className="underline" onClick={()=>setRetry(x=>x+1)}>تلاش دوباره</button></p> :
      !rows.length ? <p className="px-4 pb-4 text-sm text-[var(--text-muted)]">موردی ثبت نشده است.</p> :
      <div className="overflow-auto"><table className="w-full border-collapse text-right text-sm">
        <thead className="bg-[var(--surface-2)] text-[var(--text-muted)]"><tr>
          {installments && <th scope="col" className="px-4 py-2">قسط</th>}
          {tracking && <th scope="col" className="px-4 py-2">شمارهٔ رسید</th>}
          <th scope="col" className="px-4 py-2">{dateTitle}</th>
          <th scope="col" className="px-4 py-2">مبلغ (ریال)</th>{installments ? <>{['پرداخت‌شده (ریال)','مانده (ریال)','وضعیت'].map(label=><th key={label} scope="col" className="whitespace-nowrap px-4 py-2">{label}</th>)}</> : <th scope="col" className="px-4 py-2">جزئیات</th>}{onPay&&<th scope="col" className="px-4 py-2">عملیات</th>}{tracking&&<th scope="col" className="whitespace-nowrap px-4 py-2">پیگیری بانکی</th>}{printKind&&<th scope="col" className="px-4 py-2">چاپ</th>}{onCorrect&&<th scope="col" className="px-4 py-2">عملیات</th>}
        </tr></thead>
        <tbody className="text-[var(--text-primary)]">{rows.map(row=><tr key={row.key} className="border-t border-[var(--border)]">
          {installments && <td className="whitespace-nowrap px-4 py-2">{row.installment ? toPersianDigits(row.installment.sequence) : '—'}</td>}
          {tracking && <td className="px-4 py-2 tabular-nums">{row.number == null ? '—' : toPersianDigits(row.number)}</td>}
          <td className="whitespace-nowrap px-4 py-2"><bdi>{dateLabel(row.date)}</bdi></td>
          <td className="whitespace-nowrap px-4 py-2 tabular-nums">{formatRial(row.amount)}</td>
          {installments && row.installment ? <>
            <td className="whitespace-nowrap px-4 py-2 tabular-nums">{formatRial(row.installment.paid)}</td>
            <td className="whitespace-nowrap px-4 py-2 tabular-nums">{formatRial(row.installment.remaining)}</td>
            <td className="whitespace-nowrap px-4 py-2">{row.installment.status}</td>
          </> : <td className="break-words px-4 py-2">{row.details||'—'}</td>}{onPay&&<td className="whitespace-nowrap px-4 py-2">{row.installment && row.installment.remaining>0 ?
            <button type="button" className="record-button" onClick={()=>onPay(row.installment!.target)} aria-label={'پرداخت قسط '+toPersianDigits(row.installment.sequence)}>پرداخت</button> : '—'}</td>}{tracking&&<td className="whitespace-nowrap px-4 py-2">{row.bankTracking?.length?row.bankTracking.map(ref=><bdi key={ref} dir="ltr" className="block">{ref}</bdi>):'—'}</td>}{printKind&&<td className="px-4 py-2"><PatientPrint patientId={patientId} id={row.key} kind={printKind}/></td>}{onCorrect&&<td className="px-4 py-2">{row.canCorrect?<div className="flex gap-2"><button type="button" className="record-button" onClick={()=>onCorrect(row,'edit')}>ویرایش</button><button type="button" className="record-button text-rose-500" onClick={()=>onCorrect(row,'delete')}>حذف</button></div>:<span className="text-xs text-[var(--text-muted)]">اصلاح مستقیم ندارد</span>}</td>}
        </tr>)}</tbody>
      </table></div>}
    {(page>1 || current?.result?.more) && <nav aria-label={'صفحه‌بندی '+title} className="flex items-center gap-4 border-t border-[var(--border)] px-4 py-2 text-sm">
      <button onClick={()=>setPage(x=>x-1)} disabled={page<=1} className="disabled:opacity-40">قبلی</button>
      <span>{toPersianDigits(page)}</span>
      <button onClick={()=>setPage(x=>x+1)} disabled={!current?.result?.more} className="disabled:opacity-40">بعدی</button>
    </nav>}
  </section>;
}

export function RecordPaymentHistory({patientId,patientName='',grants,ordinaryDebtRial,onRecorded}:{
  patientId:string;patientName?:string;grants:readonly string[];ordinaryDebtRial?:number;onRecorded?:()=>void;
}) {
  const [payment,setPayment]=useState<InstallmentPaymentTarget | null>(null);
  const [creating,setCreating]=useState(false);
  const [revision,setRevision]=useState(0);
  const [correction,setCorrection]=useState<{row:Row;kind:'edit'|'delete'}|null>(null);
  const [correctionBusy,setCorrectionBusy]=useState(false);
  const [correctionError,setCorrectionError]=useState('');
  const canCorrect=['patients.read','finance.patient_payment.view','finance.patient_payment.history','finance.patient_payment.record','finance.cashbox.adjust'].every(code=>grants.includes(code));
  async function saveCorrection(event:React.FormEvent<HTMLFormElement>){
    event.preventDefault();
    if(!correction||correctionBusy||!canCorrect||!correction.row.canCorrect)return;
    const form=new FormData(event.currentTarget);
    const reason=String(form.get('reason')??'').trim();
    const amount=correction.kind==='delete'?0:Number(form.get('amount'));
    if(reason.length<3||!Number.isSafeInteger(amount)||amount<0||(correction.kind==='edit'&&amount===0)){
      setCorrectionError('مبلغ معتبر و علت اصلاح (حداقل سه نویسه) لازم است.');return;
    }
    setCorrectionBusy(true);setCorrectionError('');
    try{
      await apiRequest('api/v1/finance/patient-payments/'+encodeURIComponent(correction.row.key)+'/correction/',{method:'POST',body:JSON.stringify({reason,replacement_amount_rial:amount})});
      setCorrection(null);recorded();
    }catch(cause){setCorrectionError(formatApiError(cause,'اصلاح دریافتی ناموفق بود.'));}
    finally{setCorrectionBusy(false);}
  }
  const canCreate=['patients.read','finance.patient_payment.record'].every(grant=>grants.includes(grant));
  const canPay=canCreate&&['finance.view_installment_plan','finance.allocate_installment_payment'].every(grant=>grants.includes(grant));
  const recorded=()=>{setRevision(value=>value+1);onRecorded?.();};
  const canPrint=grants.includes('finance.patient_payment.view')&&grants.includes('finance.patient_payment.print');
  return <div dir="rtl" className="grid gap-3" aria-label="سوابق پرداخت بیمار" key={patientId}>
    {canCreate&&!creating&&!payment&&<div className="flex justify-start"><button type="button" className="record-button record-primary" onClick={()=>setCreating(true)}>ثبت پرداخت جدید</button></div>}
    {creating&&canCreate&&<ApiPatientPaymentPanel patientId={patientId} patientName={patientName} grants={grants}
      ordinaryDebtRial={ordinaryDebtRial} canReadChannels={grants.includes('finance.payment_channel.view')}
      canPrint={canPrint} onClose={()=>setCreating(false)} onRecorded={recorded}/>}
    {payment && canPay ? <section aria-label="پرداخت قسط" className="rounded-xl border border-[var(--border)] bg-[var(--surface-1)] p-4">
      <h3 className="mb-3 font-bold">پرداخت قسط</h3>
      <ApiPatientPaymentPanel patientId={patientId} patientName={patientName} installment={payment} embedded
        canReadChannels={grants.includes('finance.payment_channel.view')}
        canPrint={canPrint}
        onClose={()=>setPayment(null)} onRecorded={recorded}/>
    </section> : grants.includes('finance.view_installment_plan') &&
      <Section key={'installments:'+revision} patientId={patientId} title="جدول اقساط" load={loads.installments} installments dateTitle="سررسید" onPay={canPay?setPayment:undefined}/>}
    {correction&&canCorrect&&<form key={correction.row.key+correction.kind} onSubmit={saveCorrection} className="space-y-3 rounded-xl border border-[var(--border)] bg-[var(--surface-1)] p-4">
      <h3 className="font-bold">{correction.kind==='edit'?'ویرایش دریافتی نقدی':'حذف دریافتی نقدی'} · {formatRial(correction.row.amount)} ریال</h3>
      <p className="text-sm text-[var(--text-muted)]">فقط برای اصلاح ثبت اشتباه؛ این عملیات انتقال یا بازپرداخت واقعی پول انجام نمی‌دهد. سند قبلی در سابقه حسابداری حفظ می‌شود.</p>
      {correction.kind==='edit'&&<label className="flex flex-col gap-2 text-sm">مبلغ صحیح (ریال)<CurrencyInput name="amount" defaultValue={String(correction.row.amount)} min={1} required disabled={correctionBusy} className="min-h-10 rounded-lg border border-[var(--border)] bg-[var(--surface-2)] px-3"/></label>}
      <label className="flex flex-col gap-2 text-sm">علت {correction.kind==='edit'?'ویرایش':'حذف'}<textarea name="reason" minLength={3} maxLength={500} rows={2} required disabled={correctionBusy} className="rounded-lg border border-[var(--border)] bg-[var(--surface-2)] p-2"/></label>
      {correctionError&&<p role="alert">{correctionError}</p>}
      <div className="flex gap-2"><button type="submit" disabled={correctionBusy} className="record-button record-primary">{correctionBusy?'در حال ثبت…':'تأیید اصلاح مالی'}</button><button type="button" disabled={correctionBusy} className="record-button" onClick={()=>{setCorrection(null);setCorrectionError('');}}>انصراف</button></div>
    </form>}
    {grants.includes('finance.patient_payment.view') && <Section key={'payments:'+revision} patientId={patientId} title="دریافتی‌های بیمار" load={loads.payments} tracking printKind={canPrint?'payment':undefined} onCorrect={canCorrect?(row,kind)=>{if(!correctionBusy){setCorrectionError('');setCorrection({row,kind});}}:undefined}/>}
    {grants.includes('finance.apply_patient_discount') && <Section key={'discounts:'+revision} patientId={patientId} title="تخفیف‌ها" load={loads.discounts}/>}
  </div>;
}
