import { useEffect, useRef, useState } from 'react';
import { X } from 'lucide-react';
import { patientFinanceApi, type ApiInstallment, type ApiInstallmentPaymentLink } from '../api/finance';
import { formatApiError } from '../api/client';
import { formatRial, toPersianDigits } from '../utils/jalali';
import { jalaliDateLabel } from '../utils/jalaliDateIso';
import { PatientPrint } from './PatientPrint';

export type InstallmentLinkTarget = Pick<ApiInstallmentPaymentLink,'plan_id'|'installment_id'|'sequence'|'revision_id'>;
type Props = {patientId:string; close:()=>void; canPrint?:boolean; onJump?:(link:InstallmentLinkTarget)=>void} &
  ({receiptId:string; installment?:never}|{receiptId?:never; installment:ApiInstallment});
const time = new Intl.DateTimeFormat('fa-IR', { timeZone:'Asia/Tehran', hour:'2-digit', minute:'2-digit', hourCycle:'h23' });
const date = new Intl.DateTimeFormat('fa-IR-u-ca-persian', {timeZone:'Asia/Tehran',dateStyle:'short'});
const rial=(v:number)=>formatRial(v)+' ریال';
const methods=(r:ApiInstallmentPaymentLink)=>[
  r.cash_amount_rial>0&&'نقدی',r.card_amount_rial>0&&'کارت‌خوان',r.transfer_amount_rial>0&&'واریز بانکی',r.salary_amount_rial>0&&'از حقوق',
].filter(Boolean).join(' + ')||'—';

export function InstallmentPaymentLinks({patientId,receiptId,installment,close,canPrint,onJump}:Props) {
  const panel=useRef<HTMLDialogElement>(null);
  const [page,P]=useState(1),[rows,R]=useState<ApiInstallmentPaymentLink[]>([]),[more,M]=useState(false),[waiting,W]=useState(true),[error,E]=useState('');
  const installmentId=installment?.id;
  useEffect(()=>{const el=panel.current;if(el?.showModal)el.showModal();else el?.setAttribute('open','');return()=>{if(el?.open){if(el.close)el.close();else el.removeAttribute('open');}};},[]);
  useEffect(()=>{
    let active=true;
    const query=receiptId?{receipt_id:receiptId}:{installment_id:installmentId!};
    W(true);E('');R([]);M(false);
    patientFinanceApi.listInstallmentPaymentLinks(patientId,query,page).then(result=>{
      if(active){R(result.results);M(Boolean(result.next));}
    }).catch(cause=>{if(active)E(formatApiError(cause,'دریافت پیوند پرداخت و قسط ناموفق بود.'));}).finally(()=>{if(active)W(false);});
    return()=>{active=false;};
  },[patientId,receiptId,installmentId,page]);
  return <dialog ref={panel} className="installment-links-dialog" aria-label={installment?'پرداخت‌های این قسط':'اقساط این رسید'} onCancel={e=>{e.preventDefault();close();}} dir="rtl">
    <header><h3>{installment?'پرداخت‌های این قسط':'اقساط این رسید'}</h3><button type="button" aria-label="بستن" onClick={close}><X size={18}/></button></header>
    {installment&&<><p>قسط {toPersianDigits(installment.sequence)} · سررسید {toPersianDigits(jalaliDateLabel(installment.due_date))}</p>
      <dl>{[['مبلغ قسط',installment.amount_rial],['پرداخت‌شده',installment.paid_amount_rial],['ماندهٔ قسط',installment.remaining_amount_rial]].map(([label,v])=><div key={label}><dt>{label}</dt><dd>{rial(Number(v))}</dd></div>)}</dl></>}
    {waiting&&<p role="status">در حال دریافت رسیدهای مرتبط…</p>}{error&&<p role="alert">{error}</p>}
    {!waiting&&!error&&!rows.length&&<p>پیوند قابل مشاهده‌ای وجود ندارد.</p>}
    {rows.length>0&&<div className="overflow-x-auto"><table className="w-full min-w-[510px] text-right text-sm">
      <thead><tr>{(installment?['شمارهٔ رسید','تاریخ','ساعت','روش پرداخت','سهم این قسط',...(canPrint?['چاپ']:[])]:['قسط','سررسید','سهم از رسید',...(onJump?['مشاهده']:[])]).map(v=><th key={v} scope="col">{v}</th>)}</tr></thead>
      <tbody>{rows.map(r=><tr key={r.id}>{installment?<><td><bdi>{r.tracking_serial?'PAY-'+r.tracking_serial:'—'}</bdi></td><td>{date.format(new Date(r.receipt_created_at))}</td><td><bdi>{time.format(new Date(r.receipt_created_at))}</bdi></td><td>{methods(r)}</td><td><strong>{rial(r.amount_rial)}</strong></td>{canPrint&&<td><PatientPrint patientId={patientId} id={r.receipt_id} kind="payment"/></td>}</>:<><td>{toPersianDigits(r.sequence)}</td><td>{toPersianDigits(jalaliDateLabel(r.due_date))}</td><td><strong>{rial(r.amount_rial)}</strong></td>{onJump&&<td><button type="button" className="patient-installment-row-action" onClick={()=>{close();onJump(r);}}>مشاهدهٔ قسط</button></td>}</>}</tr>)}</tbody>
    </table></div>}
    {(more||page>1)&&<footer><button type="button" disabled={waiting||page===1} onClick={()=>P(v=>v-1)}>قبلی</button><button type="button" disabled={waiting||!more} onClick={()=>P(v=>v+1)}>بعدی</button></footer>}
  </dialog>;
}
