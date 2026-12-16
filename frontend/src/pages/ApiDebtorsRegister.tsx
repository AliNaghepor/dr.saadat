import { useEffect, useState } from 'react';
import { apiRequest, formatApiError } from '../api/client';
import type { ApiPage } from '../api/patients';
import { formatRial, toPersianDigits } from '../utils/jalali';
import { workspaceButton, workspaceCard } from './ReferenceWorkspaceUi';

type DebtRow = {patient_id:string;file_number:string;first_name:string;last_name:string;balance_rial:number;installment_remaining_rial:number;ordinary_debt_rial:number};
const cols=['پرونده','نام بیمار','بدهی جاری (ریال)','مانده اقساط (ریال)','مانده حساب (ریال)'];

export function ApiDebtorsRegister(){
  const [page,setPage]=useState(1);
  const [revision,setRevision]=useState(0);
  const [result,setResult]=useState<{key:string;data?:ApiPage<DebtRow>;error?:string}>();
  const key=page+':'+revision;
  useEffect(()=>{
    let active=true;
    apiRequest<ApiPage<DebtRow>>('api/v1/finance/reports/debtors/?page='+page+'&page_size=20')
      .then(data=>{if(active)setResult({key,data});})
      .catch(cause=>{if(active)setResult({key,error:formatApiError(cause,'دریافت فهرست بدهکاران ناموفق بود.')});});
    return()=>{active=false;};
  },[key,page]);
  const current=result?.key===key?result:undefined;
  const data=current?.data;
  return <section className={workspaceCard+' space-y-3'} aria-label="فهرست بدهکاران">
    <header className="flex flex-wrap items-center justify-between gap-2"><h3 className="font-bold">بیماران دارای ماندهٔ بدهی {data&&'('+toPersianDigits(data.count)+')'}</h3>
      <button type="button" className={workspaceButton} onClick={()=>setRevision(n=>n+1)} disabled={!current}>به‌روزرسانی</button></header>
    {!current?<p role="status">در حال دریافت فهرست…</p>:current.error?<p role="alert">{current.error}</p>:!data?.results.length?<p>بدهکاری ثبت نشده است.</p>:
      <div className="overflow-auto"><table className="w-full min-w-[590px] text-sm">
        <thead className="bg-[var(--surface-2)]"><tr>{cols.map(label=><th key={label} scope="col" className="p-2 text-right">{label}</th>)}</tr></thead>
        <tbody>{data.results.map(row=><tr key={row.patient_id} className="border-t border-[var(--border)]"><td className="p-2">{toPersianDigits(row.file_number.replace(/^0+(?=\d)/,''))}</td>
          <th scope="row" className="p-2 text-right">{row.first_name} {row.last_name}</th>
          <td className="p-2 tabular-nums">{formatRial(row.ordinary_debt_rial)}</td><td className="p-2 tabular-nums">{formatRial(row.installment_remaining_rial)}</td><td className="p-2 font-semibold tabular-nums">{formatRial(row.balance_rial)}</td></tr>)}</tbody>
      </table></div>}
    {(page>1||data?.next)&&<nav aria-label="صفحه‌های بدهکاران" className="flex items-center gap-3">
      <button type="button" className={workspaceButton} disabled={page<=1||!current} onClick={()=>setPage(v=>v-1)}>قبلی</button>
      <span>صفحهٔ {toPersianDigits(page)}</span><button type="button" className={workspaceButton} disabled={!data?.next} onClick={()=>setPage(v=>v+1)}>بعدی</button>
    </nav>}
  </section>;
}
