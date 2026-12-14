import { Fragment, useEffect, useState } from 'react';
import { treatmentsApi, type ApiTreatmentSession, type ApiTreatmentItem } from '../api/treatments';
import { apiRequest, formatApiError } from '../api/client';
import { gregorianToJalali, toPersianDigits } from '../utils/jalali';
import { useClinic } from '../context/ClinicContext';
import { ToothNumberList } from '../components/dental/ToothNumberDisplay';
import { TreatmentAllocationDetails } from './TreatmentAllocationDetails';
import { treatmentFranchiseLabel } from '../utils/treatmentFranchise';

const columns = ['تاریخ درمان', 'درمان', 'دندان', 'پزشک معالج', 'هزینه کل (ریال)', 'سهم بیمه (ریال)', 'سهم بیمار (ریال)'];
const money = new Intl.NumberFormat('fa-IR', { maximumFractionDigits: 2 });

function jalaliDate(value: string) {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value.slice(0,10));
  if (!match) return '—';
  const [year, month, day] = gregorianToJalali(Number(match[1]), Number(match[2]), Number(match[3]));
  return toPersianDigits([year, String(month).padStart(2,'0'), String(day).padStart(2,'0')].join('/'));
}

function displayFee(value: string) {
  if (!value || !/^\d+(?:\.\d+)?$/.test(value)) return '—';
  const amount = Number(value);
  return Number.isFinite(amount) ? money.format(amount) : '—';
}

export function RecordTreatmentHistory({ patientId, onChanged }: { patientId: string; onChanged?: () => void }) {
  const {currentUser}=useClinic();
  const notation=currentUser?.toothNumberDisplay ?? 'fdi';
  const canUpdate=currentUser?.apiPermissionCodes?.includes('treatments.update')===true;
  const canReverse=canUpdate&&currentUser?.apiPermissionCodes?.includes('treatments.approve')===true;
  const displayColumns=canUpdate?[...columns,'عملیات']:columns;
  const [action,setAction]=useState<{item:ApiTreatmentItem;kind:'edit'|'cancel'|'reverse'}|null>(null);
  const [busy,setBusy]=useState(false);
  const [actionError,setActionError]=useState('');
  async function saveAction(event:React.FormEvent<HTMLFormElement>){
    event.preventDefault();
    if(!action||busy||!canUpdate)return;
    const form=new FormData(event.currentTarget);
    setBusy(true);setActionError('');
    try{
      if(action.kind==='reverse'){
        if(!canReverse)return;
        const reason=String(form.get('reason')??'').trim();
        if(!reason){setActionError('علت حذف درمان را وارد کنید.');return;}
        await apiRequest(`api/v1/treatments/items/${encodeURIComponent(action.item.id)}/`,{method:'POST',body:JSON.stringify({reason})});
      }else await treatmentsApi.updateItem(action.item.id,action.kind==='cancel'?{status:'cancelled'}:{note:String(form.get('note')??'').trim()});
      onChanged?.();
      setAction(null);setRetry(value=>value+1);
    }catch(cause){setActionError(formatApiError(cause,'ثبت تغییر درمان ناموفق بود.'));}
    finally{setBusy(false);}
  }
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [page, setPage] = useState(1);
  const [retry, setRetry] = useState(0);
  const [data, setData] = useState<ApiTreatmentSession[] | null>(null);
  const [more, setMore] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => {
    let current=true;
    setData(null);
    setError('');
    void treatmentsApi.listSessions({patient_id: patientId, page, page_size: 20})
      .then(result=>{ if (current) { setData(result.results.filter(session=>session.patient_id===patientId)); setMore(Boolean(result.next)); } })
      .catch(cause=>{ if (current) setError(formatApiError(cause, 'دریافت سوابق درمان ناموفق بود.')); });
    return () => {current=false;};
  }, [patientId, page, retry]);
  const rows = data?.flatMap(session=>session.items.map(item=>({ date: session.session_date, item, sessionStatus:session.status }))) ?? [];
  return <section className="record-treatment-history rounded-xl border p-4" aria-label="سوابق درمان">
    <h3 className="mb-3 font-bold">سوابق درمان</h3>
    {action&&canUpdate&&<form className="mb-4 space-y-3 rounded-xl border border-[var(--border)] bg-[var(--surface-2)] p-4" key={action.item.id+action.kind} onSubmit={saveAction}>
      <h4 className="font-bold">{action.kind==='edit'?'ویرایش یادداشت درمان':action.kind==='reverse'?'حذف درمان و اصلاح حساب':'لغو درمان'} · {action.item.treatment_name_snapshot}</h4>
      {action.kind==='edit'?<label className="flex flex-col gap-2 text-sm">یادداشت درمان<textarea name="note" rows={3} maxLength={4000} disabled={busy} defaultValue={action.item.note} className="w-full rounded-lg border border-[var(--border)] bg-[var(--surface-1)] p-3 text-[var(--text-primary)]"/></label>:action.kind==='reverse'?<><p className="text-sm">سهم بیمار از بدهی کسر می‌شود؛ پرداخت‌های واقعی و مواد مصرف‌شده حذف یا بازگردانده نمی‌شوند. سابقه درمان و علت حذف حفظ می‌شوند.</p><label className="flex flex-col gap-2 text-sm">علت حذف درمان<textarea name="reason" rows={2} required maxLength={500} disabled={busy} className="w-full rounded-lg border border-[var(--border)] bg-[var(--surface-1)] p-3 text-[var(--text-primary)]"/></label></>:<p className="text-sm">درمان لغو می‌شود و سابقه آن باقی می‌ماند.</p>}
      {actionError&&<p role="alert">{actionError}</p>}
      <div className="flex gap-2"><button type="submit" className="record-button record-primary" disabled={busy}>{busy?'در حال ثبت…':action.kind==='edit'?'ذخیره تغییرات':action.kind==='reverse'?'تأیید حذف و اصلاح حساب':'تأیید لغو'}</button><button type="button" className="record-button" disabled={busy} onClick={()=>{setAction(null);setActionError('');}}>انصراف</button></div>
    </form>}
    {error ? <p role="alert">{error} <button type="button" className="underline" onClick={()=>setRetry(v=>v+1)}>تلاش دوباره</button></p>
      : !data ? <p role="status">در حال دریافت سوابق درمان…</p>
      : <div className="overflow-auto"><table className="w-full text-right text-sm"><thead><tr>{displayColumns.map(col=><th key={col} scope="col" className="border-b p-2">{col}</th>)}</tr></thead>
        <tbody>{rows.length ? rows.map(({ date, item, sessionStatus })=><Fragment key={item.id}><tr>
          <td className="border-b p-2 whitespace-nowrap">{jalaliDate(date)}</td>
          <td className="border-b p-2"><button type="button" className="text-right font-medium underline-offset-4 hover:underline" aria-expanded={expandedId === item.id} onClick={()=>setExpandedId(current=>current===item.id?null:item.id)}>{item.treatment_name_snapshot || 'جزئیات خدمت'}</button></td>
          <td className="border-b p-2"><ToothNumberList toothNumbers={item.tooth_links.map(link=>link.fdi_code)} notation={notation}/></td>
          <td className="border-b p-2">{item.doctor_name || '—'}</td>
          <td className="border-b p-2 whitespace-nowrap">{displayFee(item.treatment_price_snapshot)}</td>
          <td className="border-b p-2 whitespace-nowrap">{displayFee(item.insurance_share)}</td>
          <td className="border-b p-2 whitespace-nowrap">{displayFee(item.patient_share)}</td>
          {canUpdate&&<td className="border-b p-2"><div className="flex flex-wrap gap-2">
            {['open','in_progress'].includes(sessionStatus)&&item.status!=='cancelled'&&<button type="button" className="record-button" disabled={busy} onClick={()=>{setActionError('');setAction({item,kind:'edit'});}}>ویرایش</button>}
            {['open','in_progress'].includes(sessionStatus)&&['planned','in_progress','needs_correction','stopped'].includes(item.status)&&<button type="button" className="record-button text-rose-500" disabled={busy} onClick={()=>{setActionError('');setAction({item,kind:'cancel'});}}>لغو درمان</button>}
            {canReverse&&item.status==='completed'&&<button type="button" className="record-button text-rose-500" disabled={busy} onClick={()=>{setActionError('');setAction({item,kind:'reverse'});}}>حذف درمان</button>}
            {item.status==='cancelled'&&<span className="text-sm">لغوشده</span>}
          </div></td>}
        </tr>
          {expandedId === item.id && <tr><td colSpan={displayColumns.length} className="border-b bg-[var(--surface-2)] p-3">
            <dl className="grid gap-3 text-xs sm:grid-cols-3">
              <div><dt>نوع ثبت</dt><dd>{item.insurance_only ? 'صرفاً بیمه‌ای' : item.insurance_alternative_tariff_item_id || item.insurance_alternative_id ? 'خدمت جایگزین بیمه' : item.insurance_referral_id || item.insurance_letter_id ? 'بیمه‌ای' : 'تعرفه آزاد'}</dd></div>
              <div><dt>بیمه</dt><dd>{typeof item.insurance_letter_snapshot?.insurer_name === 'string' ? item.insurance_letter_snapshot.insurer_name : '—'}</dd></div>
              <div><dt>درصد فرانشیز</dt><dd><bdi>{treatmentFranchiseLabel(item)}</bdi></dd></div>
              <div><dt>مخفی از منشی</dt><dd>{item.hidden_from_reception === true ? 'بله' : item.hidden_from_reception === false ? 'خیر' : '—'}</dd></div>
              {item.note && <div className="sm:col-span-2"><dt>یادداشت درمان</dt><dd className="whitespace-pre-wrap">{item.note}</dd></div>}
            </dl>
            <TreatmentAllocationDetails item={item} expanded/>
          </td></tr>}
        </Fragment>) : <tr><td className="p-3" colSpan={displayColumns.length}>درمانی برای نمایش نیست.</td></tr>}</tbody>
      </table></div>}
    {(page>1 || more) && <nav aria-label="صفحه‌های سوابق درمان" className="mt-3 flex justify-between gap-3">
      <button type="button" disabled={page<=1 || !data} onClick={()=>{setExpandedId(null);setPage(v=>v-1)}}>قبلی</button>
      <span>صفحهٔ {toPersianDigits(page)}</span>
      <button type="button" disabled={!more || !data} onClick={()=>{setExpandedId(null);setPage(v=>v+1)}}>بعدی</button>
    </nav>}
  </section>;
}
