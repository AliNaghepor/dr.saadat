import { useEffect, useState } from 'react';
import { insuranceClaimsApi, type ApiInsuranceClaimBatch } from '../api/insurance';
import { formatApiError } from '../api/client';
import type { ApiPage } from '../api/patients';
import { formatRial, toPersianDigits } from '../utils/jalali';
import { PrintWorkspace, workspaceButton, workspaceCard } from './ReferenceWorkspaceUi';
import { workspaceDate as localDate } from './workspaceDate';

const statuses:Record<string,string>={submitted:'ارسال‌شده',partially_reviewed:'بررسی بخشی',reviewed:'بررسی‌شده',partially_paid:'وصول بخشی',paid:'وصول‌شده'};
const cell='border-b border-[var(--border)] p-2 text-right';
const totals=['مبلغ مطالبه (ریال)','مبلغ تأییدشده (ریال)','مبلغ وصول‌شده (ریال)'];

export function ApiInsuranceBatchRegister({documents=false}:{documents?:boolean}){
  const [page,setPage]=useState(1);
  const [status,setStatus]=useState('');
  const [selected,setSelected]=useState<string>();
  const [rev,setRev]=useState(0);
  const key=page+':'+status+':'+rev;
  const [state,setState]=useState<{key:string;data?:ApiPage<ApiInsuranceClaimBatch>;error?:string}>();
  useEffect(()=>{
    let active=true;
    insuranceClaimsApi.listClaimBatches({page,page_size:20,status:status||undefined})
      .then(data=>{if(active)setState({key,data});})
      .catch(cause=>{if(active)setState({key,error:formatApiError(cause,'دریافت دسته‌های ارسال به بیمه ناموفق بود.')});});
    return()=>{active=false;};
  },[key,page,status]);
  const current=state?.key===key?state:undefined;
  const batch=current?.data?.results.find(row=>row.id===selected);
  return <section className={workspaceCard+' space-y-3'}>
    <header className="flex flex-wrap items-end justify-between gap-2">
      <div><h3 className="font-bold">{documents?'گزارش ارسال‌های بیمه':'مطالبات شرکت‌های بیمه'}</h3>
        <p className="text-sm text-[var(--text-muted)]">هر ردیف یک دستهٔ ارسالی ثبت‌شده است؛ مبالغ بر اساس اطلاعات سرور نمایش داده می‌شوند.</p></div>
      <label className="text-sm">وضعیت <select value={status} className={workspaceButton} onChange={event=>{setStatus(event.target.value);setPage(1);setSelected(undefined);}}>
        <option value="">همه</option>{Object.entries(statuses).map(([id,label])=><option value={id} key={id}>{label}</option>)}
      </select></label>
    </header>
    {!current?<p role="status">در حال دریافت دسته‌ها…</p>:current.error?<p role="alert">{current.error} <button type="button" className={workspaceButton} onClick={()=>setRev(n=>n+1)}>تلاش دوباره</button></p>:!current.data?.results.length?<p>دسته‌ای برای نمایش نیست.</p>:
      <div className="overflow-auto"><table className="w-full min-w-[690px] text-sm"><thead><tr>{['شماره دسته','بیمه','تاریخ ارسال','وضعیت',...totals,'عملیات'].map(title=><th scope="col" className={cell} key={title}>{title}</th>)}</tr></thead>
        <tbody>{current.data.results.map(row=><tr key={row.id}><td className={cell}>{toPersianDigits(row.batch_number)}</td><td className={cell}>{row.insurer_name}</td><td className={cell}>{localDate(row.submitted_at)}</td>
          <td className={cell}>{statuses[row.status]||'—'}</td>{[row.claimed_total_rial,row.approved_total_rial,row.received_total_rial].map((value,index)=><td key={index} className={cell+' tabular-nums'}>{formatRial(value)}</td>)}
          <td className={cell}><button type="button" aria-label={'نمایش دسته '+toPersianDigits(row.batch_number)} className={workspaceButton} onClick={()=>setSelected(row.id)}>نمایش</button></td></tr>)}</tbody>
      </table></div>}
    {(page>1||current?.data?.next)&&<nav aria-label="صفحه‌های ارسال بیمه" className="flex items-center gap-2">
      <button type="button" className={workspaceButton} disabled={page<=1||!current} onClick={()=>{setSelected(undefined);setPage(n=>n-1);}}>قبلی</button>
      <span>{toPersianDigits(page)}</span><button type="button" className={workspaceButton} disabled={!current?.data?.next} onClick={()=>{setSelected(undefined);setPage(n=>n+1);}}>بعدی</button>
    </nav>}
    {batch&&<div className="space-y-2">
      {documents&&<PrintWorkspace selector=".saadat-claims-print" label="چاپ گزارش دسته"/>}
      <article dir="rtl" className="print-surface saadat-claims-print rounded-xl border border-[var(--border)] p-3">
        <h4 className="mb-2 font-bold">{batch.insurer_name} · دستهٔ {toPersianDigits(batch.batch_number)} · {localDate(batch.submitted_at)}</h4>
        {!batch.lines.length?<p>ردیفی در این دسته نیست.</p>:<div className="overflow-auto"><table className="w-full min-w-[670px] text-sm"><thead><tr>{['تاریخ درمان','شماره معرفی‌نامه','خدمت ارسالی',...totals].map(title=><th key={title} scope="col" className={cell}>{title}</th>)}</tr></thead>
          <tbody>{batch.lines.map(line=><tr key={line.id}><td className={cell}>{localDate(line.treatment_date)}</td><td className={cell}>{toPersianDigits(line.referral_number)}</td>
            <td className={cell}>{line.service_snapshot.claim_service_name||line.service_snapshot.treatment_name||'—'}</td>{[line.claimed_amount_rial,line.approved_amount_rial,line.received_amount_rial].map((value,index)=><td key={index} className={cell+' tabular-nums'}>{formatRial(value)}</td>)}</tr>)}</tbody>
        </table></div>}
      </article>
    </div>}
  </section>;
}
