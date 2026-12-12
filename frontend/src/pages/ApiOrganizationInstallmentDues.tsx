import { useEffect, useId, useState } from 'react';
import { Building2, ChevronDown, ChevronUp, ListChecks } from 'lucide-react';
import { apiRequest, formatApiError } from '../api/client';
import type { ApiPage } from '../api/patients';
import { JalaliDateControl } from '../components/common/JalaliDateControl';
import { jalaliDateIso, jalaliDateLabel } from '../utils/jalaliDateIso';
import { getCurrentJalaliDate, toPersianDigits } from '../utils/jalali';

type Group = {organization_id:number; organization_name:string; due_date:string; patient_count:number; installment_count:number; due_rial:number};
type Item = {id:string; patient_id:string; first_name:string; last_name:string; file_number:string; sequence:number; remaining_rial:number};
const numbers = new Intl.NumberFormat('fa-IR');
const btn = 'rounded-lg border border-[var(--border)] px-3 py-1.5 text-sm disabled:opacity-40';
const path = 'api/v1/finance/installments/organization-dues/?';

function daysAfter(iso: string, days: number) {
  const d=new Date(iso+'T00:00:00Z');
  d.setUTCDate(d.getUTCDate()+days);
  return d.toISOString().slice(0,10);
}

function useReport<T>(params: string | null, revision: number) {
  const key=params === null ? null : params+':'+revision;
  const [response,setResponse] = useState<{key:string; page?:ApiPage<T>; error?:string}>();
  useEffect(()=>{
    if (key===null || params===null) return;
    let active=true;
    apiRequest<ApiPage<T>>(path+params)
      .then(page=>{if(active)setResponse({key,page});})
      .catch(error=>{if(active)setResponse({key,error:formatApiError(error,'دریافت سررسید اقساط ناموفق بود.')});});
    return ()=>{active=false;};
  },[key,params]);
  return response?.key===key ? response : undefined;
}

function Pagination({page, more, onPage}:{page:number;more:boolean;onPage:(next:number)=>void}) {
  if (page===1&&!more) return null;
  return <nav aria-label="صفحه‌های سررسید" className="flex items-center gap-2">
    <button type="button" className={btn} disabled={page===1} onClick={()=>onPage(page-1)}>قبلی</button>
    <span className="text-sm">{toPersianDigits(page)}</span>
    <button type="button" className={btn} disabled={!more} onClick={()=>onPage(page+1)}>بعدی</button>
  </nav>;
}

export function ApiOrganizationInstallmentDues({
  initiallyOpen=false, onOpenPatient, refreshKey=0,
}:{
  initiallyOpen?: boolean;
  onOpenPatient?: (patientId: string) => Promise<void>;
  refreshKey?: number;
}={}) {
  const detailsId=useId();
  const [patientOpening,setPatientOpening]=useState<string|null>(null);
  const [patientError,setPatientError]=useState('');
  const [open,setOpen]=useState(initiallyOpen);
  const [range,setRange]=useState(()=>{const start=jalaliDateIso(getCurrentJalaliDate());return {start,end:daysAfter(start,30)};});
  const [draft,setDraft]=useState(range);
  const [page,setPage]=useState(1);
  const [detailPage,setDetailPage]=useState(1);
  const [revision,setRevision]=useState(0);
  const [selected,setSelected]=useState<Group|null>(null);
  const base={date_from:range.start,date_to:range.end};
  const groups=useReport<Group>(open ? new URLSearchParams({...base,page:String(page)}).toString():null,revision+refreshKey);
  const items=useReport<Item>(open&&selected ? new URLSearchParams({...base,organization_id:String(selected.organization_id),due_date:selected.due_date,page:String(detailPage)}).toString():null,revision+refreshKey);
  const selectedKey=selected ? selected.organization_id+'-'+selected.due_date : '';
  async function openPatient(patientId: string) {
    if (!onOpenPatient || patientOpening) return;
    setPatientOpening(patientId);
    setPatientError('');
    try { await onOpenPatient(patientId); }
    catch (cause) { setPatientError(formatApiError(cause, 'باز کردن اقساط این بیمار انجام نشد.')); }
    finally { setPatientOpening(null); }
  }
  return <details dir="rtl" open={open} onToggle={event=>setOpen(event.currentTarget.open)} className="org-installment-workspace rounded-xl border border-[var(--border)] bg-[var(--surface-1)] p-4">
    <summary className="org-installment-heading cursor-pointer"><Building2 size={19} aria-hidden="true"/><div><h3 className="font-bold">سررسید اقساط سازمانی</h3><span>مانده‌های ثبت‌شده به تفکیک سازمان، تاریخ و بیمار</span></div></summary>
    {open && <div className="mt-4 space-y-3">
      <form className="org-installment-filters grid items-end gap-3 sm:grid-cols-[1fr_1fr_auto]" onSubmit={event=>{event.preventDefault();setRange(draft);setPage(1);setSelected(null);setPatientError('');setRevision(n=>n+1);}}>
        <JalaliDateControl label="سررسید از تاریخ" value={draft.start} max={draft.end} onChange={start=>setDraft(current=>({...current,start}))}/>
        <JalaliDateControl label="سررسید تا تاریخ" value={draft.end} min={draft.start} max={daysAfter(draft.start,93)} onChange={end=>setDraft(current=>({...current,end}))}/>
        <button className={btn+' org-installment-primary'} type="submit">نمایش سررسیدها</button>
      </form>
      {groups?.error ? <p role="alert">{groups.error}</p> : !groups ? <p role="status">در حال دریافت سررسیدها…</p> :
      groups.page?.results.length ? <div className="org-installment-table overflow-auto"><table aria-label="سررسیدها به تفکیک سازمان" className="w-full min-w-[590px] text-sm">
        <thead className="bg-[var(--surface-2)]"><tr>{['سازمان','سررسید','تعداد بیماران','تعداد اقساط','مانده (ریال)','جزئیات'].map(title=><th className="p-2 text-right" scope="col" key={title}>{title}</th>)}</tr></thead>
        <tbody>{groups.page.results.map(group=>{
          const key=group.organization_id+'-'+group.due_date;
          const expanded=key===selectedKey;
          return <tr key={key} className={'border-t border-[var(--border)] '+(expanded?'org-installment-selected':'')}>
          <th scope="row" className="p-2 text-right">{group.organization_name}</th><td className="p-2 whitespace-nowrap">{toPersianDigits(jalaliDateLabel(group.due_date))}</td>
          <td className="p-2">{numbers.format(group.patient_count)}</td><td className="p-2">{numbers.format(group.installment_count)}</td><td className="p-2 font-semibold">{numbers.format(group.due_rial)}</td>
          <td className="p-2"><button type="button" className={btn+' inline-flex items-center gap-1'} aria-expanded={expanded} aria-controls={expanded?detailsId:undefined}
           onClick={()=>{setDetailPage(1);setPatientError('');setSelected(expanded?null:group);}}>{expanded?<ChevronUp size={15}/>:<ChevronDown size={15}/>} {expanded?'بستن جزئیات':'مشاهدهٔ بیماران'}</button></td>
        </tr>;})}</tbody>
      </table></div> : <p className="text-sm text-[var(--text-muted)]">در این بازه سررسید پرداخت‌نشده‌ای یافت نشد.</p>}
      <Pagination page={page} more={Boolean(groups?.page?.next)} onPage={next=>{setPage(next);setSelected(null);setPatientError('');}}/>
      {selected && <section id={detailsId} aria-label="اقساط بیماران سازمان" className="org-installment-detail space-y-3 rounded-xl border border-[var(--border)] p-3">
        <header className="flex flex-wrap items-center justify-between gap-2"><div className="flex items-center gap-2"><ListChecks size={17} aria-hidden="true"/><strong>{selected.organization_name} · {toPersianDigits(jalaliDateLabel(selected.due_date))}</strong></div>
          {onOpenPatient && <span className="text-xs text-[var(--text-muted)]">پرداخت از پروندهٔ هر بیمار جدا ثبت می‌شود.</span>}</header>
        {patientError && <p role="alert">{patientError}</p>}
        {items?.error ? <p role="alert">{items.error}</p> : !items ? <p role="status">در حال دریافت اقساط بیماران…</p> :
          items.page?.results.length ? <div className="org-installment-table overflow-auto"><table aria-label="جزئیات اقساط بیماران" className="w-full min-w-[500px] text-sm">
            <thead className="bg-[var(--surface-2)]"><tr>{['بیمار','شماره پرونده','شماره قسط','مانده (ریال)',...(onOpenPatient?['عملیات']:[])].map(label=><th key={label} scope="col" className="p-2 text-right">{label}</th>)}</tr></thead>
            <tbody>{items.page.results.map(item=><tr key={item.id} className="border-t border-[var(--border)]">
              <th scope="row" className="p-2 text-right">{item.first_name} {item.last_name}</th>
              <td className="p-2">{toPersianDigits(String(item.file_number).replace(/^0+(?=\d)/,''))}</td>
              <td className="p-2">{toPersianDigits(item.sequence)}</td>
              <td className="p-2 font-semibold">{numbers.format(item.remaining_rial)}</td>
              {onOpenPatient && <td className="p-2"><button className={btn} type="button" disabled={Boolean(patientOpening)} onClick={()=>void openPatient(item.patient_id)}>{patientOpening===item.patient_id?'در حال باز کردن…':'مشاهدهٔ اقساط بیمار'}</button></td>}
            </tr>)}</tbody>
          </table></div> : <p className="text-sm text-[var(--text-muted)]">ماندهٔ پرداخت‌نشده‌ای برای این سررسید وجود ندارد.</p>}
        <Pagination page={detailPage} more={Boolean(items?.page?.next)} onPage={setDetailPage}/>
      </section>}
    </div>}
  </details>;
}
