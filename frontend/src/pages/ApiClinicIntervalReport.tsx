import { useState } from 'react';
import { Download } from 'lucide-react';
import { financeReportsApi, type ClinicReportSection } from '../api/finance';
import { formatApiError } from '../api/client';
import { JalaliDateControl } from '../components/common/JalaliDateControl';
import { formatRial, getCurrentJalaliDate, toPersianDigits } from '../utils/jalali';
import { jalaliDateIso, jalaliDateLabel } from '../utils/jalaliDateIso';
import { PrintWorkspace, workspaceButton, workspaceCard, workspacePrimary } from './ReferenceWorkspaceUi';

type Metric = {label:string;value:number;money?:true};
const cell = 'border-b border-[var(--border)] px-3 py-2 text-right';

export function ApiClinicIntervalReport({daily,grants}:{daily:boolean;grants:readonly string[]}){
  const [from,setFrom]=useState(()=>jalaliDateIso(getCurrentJalaliDate()));
  const [to,setTo]=useState(from);
  const [result,setResult]=useState<{from:string;to:string;rows:Metric[]}>();
  const [pending,setPending]=useState(false);
  const [error,setError]=useState('');
  async function load(){
    if(!from||(!daily&&(!to||to<from))) return;
    setPending(true);setError('');setResult(undefined);
    try{
      const sections: ClinicReportSection[]=['finance'];
      if(grants.includes('patients.read')) sections.push('patients');
      if(grants.includes('appointments.read')) sections.push('appointments');
      if(grants.includes('patients.read')&&grants.includes('treatments.read')) sections.push('treatments');
      const end=daily?from:to;
      const {sections:{patients,appointments,treatments,finance}}=await financeReportsApi.clinic({sections,date_from:from,date_to:end});
      const breakdown=finance?.payment_breakdown;
      const rows:Metric[]=[];
      if(patients) rows.push({label:'پرونده‌های جدید',value:patients.created_count});
      if(appointments) rows.push({label:'کل نوبت‌ها',value:appointments.total_count});
      if(treatments) rows.push(
        {label:'درمان‌های تکمیل‌شده',value:treatments.completed_item_count},
        {label:'ارزش خدمات تکمیل‌شده',value:treatments.completed_treatment_price_snapshot_rial,money:true},
        {label:'سهم بیمه از خدمات',value:treatments.completed_insurance_share_snapshot_rial,money:true},
        {label:'سهم بیمار از خدمات',value:treatments.completed_patient_share_snapshot_rial,money:true},
      );
      if(breakdown) rows.push(
        {label:'دریافت از بیماران',value:breakdown.patient_receipts.total_amount_rial,money:true},
        {label:'دریافت نقدی بیماران',value:breakdown.patient_receipts.cash_amount_rial,money:true},
        {label:'دریافت کارت‌خوان بیماران',value:breakdown.patient_receipts.card_amount_rial,money:true},
        {label:'دریافت انتقال بانکی بیماران',value:breakdown.patient_receipts.bank_transfer_amount_rial,money:true},
        {label:'دریافت از حقوق بیماران',value:breakdown.patient_receipts.salary_amount_rial ?? 0,money:true},
        {label:'دریافت از بیمه',value:breakdown.insurance_receipts.amount_rial,money:true},
        {label:'تخفیف‌های ثبت‌شده',value:breakdown.discounts.total_amount_rial,money:true},
      );
      setResult({from,to:end,rows});
    }catch(cause){setError(formatApiError(cause,'دریافت گزارش از سرور ناموفق بود.'));}
    finally{setPending(false);}
  }
  const current=result?.from===from&&result?.to===(daily?from:to)?result:undefined;
  const title=daily?'گزارش جامع فعالیت روزانه':'گزارش عملکرد از تاریخ تا تاریخ';
  function download(){
    if(!current)return;
    const escape=(value:string)=>'"'+value.replaceAll('"','""')+'"';
    const csv=[['شاخص','مقدار','واحد'],...current.rows.map(row=>[row.label,String(row.value),row.money?'ریال':'تعداد'])]
      .map(row=>row.map(escape).join(',')).join('\r\n');
    const url=URL.createObjectURL(new Blob(['\ufeff',csv],{type:'text/csv;charset=utf-8'}));
    const a=document.createElement('a');a.href=url;a.download='clinic-report-'+current.from+'-'+current.to+'.csv';a.click();
    window.setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  return <section className="grid min-w-0 items-start gap-4 xl:grid-cols-[minmax(16rem,0.8fr)_minmax(0,2fr)]" aria-label={title}>
    <form className={workspaceCard+' grid min-w-0 gap-3'} onSubmit={event=>{event.preventDefault();void load();}}>
      <h3 className="border-b border-[var(--border)] pb-2 text-sm font-bold">بازهٔ گزارش</h3>
      <JalaliDateControl label={daily?'تاریخ گزارش':'از تاریخ'} value={from} max={daily?undefined:to} onChange={setFrom}/>
      {!daily&&<JalaliDateControl label="تا تاریخ" value={to} min={from} onChange={setTo}/>}
      <button type="submit" className={workspacePrimary} disabled={pending}>{pending?'در حال دریافت…':'نمایش گزارش'}</button>
    </form>
    <div className={workspaceCard+' min-w-0 space-y-3'} aria-label="خروجی گزارش">
    <h3 className="border-b border-[var(--border)] pb-2 text-sm font-bold">خروجی گزارش</h3>
    {error&&<p role="alert">{error}</p>}
    {!pending&&!current&&!error&&<p className="grid min-h-40 place-items-center text-center text-sm text-[var(--text-muted)]">بازهٔ موردنظر را مشخص کنید و گزارش را بارگذاری کنید.</p>}
    {current&&<>
      <div className="flex flex-wrap justify-end gap-2">
        {grants.includes('reports.export')&&<button type="button" className={workspaceButton} onClick={download}><Download size={15} aria-hidden="true"/>خروجی CSV</button>}
        <PrintWorkspace label="چاپ رسمی این گزارش (A4)" selector=".saadat-interval-print"/>
      </div>
      <article dir="rtl" className="print-surface saadat-interval-print space-y-3">
        <h3 className="font-bold">{title} · {toPersianDigits(jalaliDateLabel(current.from))}{daily?'':' تا '+toPersianDigits(jalaliDateLabel(current.to))}</h3>
        <table className="w-full text-sm"><thead><tr><th scope="col" className={cell}>شاخص</th><th scope="col" className={cell}>مقدار</th></tr></thead>
          <tbody>{current.rows.map(row=><tr key={row.label}><th scope="row" className={cell+' font-medium'}>{row.label}</th><td className={cell+' tabular-nums'}>{row.money?formatRial(row.value)+' ریال':toPersianDigits(row.value)}</td></tr>)}</tbody>
        </table>
      </article>
    </>}
    </div>
  </section>;
}
