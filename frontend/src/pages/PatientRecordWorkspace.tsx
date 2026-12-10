import React, { useEffect, useState } from 'react';
import { ArrowRight, UserRound, Pencil, FileText } from 'lucide-react';
import { patientsApi, patientOptionsApi, type ApiPatient, type ApiPatientMedical, type PatientMedicalWriteInput, type PatientOption } from '../api/patients';
import { appointmentsApi, type ApiAppointment } from '../api/appointments';
import { financeOperationsApi, type ApiPatientPaymentListEntry } from '../api/finance';
import { insuranceApi, type ApiInsuranceReferral } from '../api/insurance';
import { apiRequest, formatApiError } from '../api/client';
import { formatPatientPhones } from '../utils/patientDisplay';
import { formatRial, gregorianToJalali, toPersianDigits } from '../utils/jalali';

export type PatientRecordTab='summary'|'medical'|'appointments'|'dental'|'treatments'|'payments'|'payment'|'insurance'|'documents'|'history';
type Props={patient:ApiPatient;grants:string[];tab:PatientRecordTab;onTab:(tab:PatientRecordTab)=>void;onBack:()=>void;onEdit?:()=>void;notice?:string;error?:string;dental?:React.ReactNode;treatments?:React.ReactNode;payment?:React.ReactNode};
const card='rounded-2xl border border-[#3D4050] bg-[#242631] p-5 space-y-4';
const field='w-full rounded-xl border border-[#3D4050] bg-[#171821] p-3 text-sm text-[#F4F3F8]';
const button='rounded-xl bg-[#8B5CF6] px-4 py-2 text-sm font-bold text-white disabled:opacity-40';
function dateLabel(value?:string|null) {
  if(!value) return '—';
  const date=value.slice(0,10);
  if(!/^\d{4}-\d{2}-\d{2}$/.test(date)) return '—';
  const [y,m,d]=date.split('-').map(Number);
  const [jy,jm,jd]=gregorianToJalali(y,m,d);
  return toPersianDigits(jy+'/'+String(jm).padStart(2,'0')+'/'+String(jd).padStart(2,'0'));
}
function RecordList<T>({load,renderRow}:{load:(page:number)=>Promise<{rows:T[];more:boolean}>;renderRow:(row:T,index:number)=>React.ReactNode}) {
  const [page,setPage]=useState(1);
  const [rows,setRows]=useState<T[]>([]);
  const [more,setMore]=useState(false);
  const [busy,setBusy]=useState(true);
  const [error,setError]=useState('');
  const [revision,setRevision]=useState(0);
  useEffect(()=>{
    let active=true;setBusy(true);setError('');setRows([]);
    void load(page).then(result=>{if(active){setRows(result.rows);setMore(result.more);}}).catch(cause=>{if(active)setError(formatApiError(cause,'دریافت اطلاعات پرونده ناموفق بود.'));}).finally(()=>{if(active)setBusy(false);});
    return ()=>{active=false;};
    // Parent keys this component by patient and tab. Avoid reloading on local render.
  },[page,revision]);
  return <section className={card}>
    {busy?<p role="status">در حال دریافت اطلاعات…</p>:error?<div role="alert" className="text-rose-500">{error} <button type="button" onClick={()=>setRevision(v=>v+1)} className="underline">تلاش مجدد</button></div>:rows.length?rows.map(renderRow):<p className="text-sm text-[#B9B8C8]">موردی برای نمایش وجود ندارد.</p>}
    <div className="flex justify-between gap-2"><button disabled={busy||page===1} onClick={()=>setPage(v=>v-1)} className={button}>قبلی</button><span>صفحه {toPersianDigits(page)}</span><button disabled={busy||!more} onClick={()=>setPage(v=>v+1)} className={button}>بعدی</button></div>
  </section>;
}
type MedicalKey='allergies'|'conditions'|'medications';
type MedicalDraft={has_opg:boolean;allergies:NonNullable<PatientMedicalWriteInput['allergies']>;conditions:NonNullable<PatientMedicalWriteInput['conditions']>;medications:NonNullable<PatientMedicalWriteInput['medications']>};
function toMedicalDraft(data:ApiPatientMedical):MedicalDraft {
  return {has_opg:data.has_opg,
    allergies:data.allergies.map(({substance,reaction,severity,notes})=>({substance,reaction,severity,notes})),
    conditions:data.conditions.map(({name,description,diagnosed_on})=>({name,description,diagnosed_on})),
    medications:data.medications.map(({name,dose,frequency,notes})=>({name,dose,frequency,notes}))};
}
function MedicalPanel({id,canEdit}:{id:string;canEdit:boolean}) {
  const [draft,setDraft]=useState<MedicalDraft|null>(null);
  const [editing,setEditing]=useState(false);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [notice,setNotice]=useState('');
  const [revision,setRevision]=useState(0);
  useEffect(()=>{let active=true;setDraft(null);setError('');
    void patientsApi.getMedical(id).then(data=>{if(active)setDraft(toMedicalDraft(data));}).catch(cause=>{if(active)setError(formatApiError(cause,'دریافت سوابق پزشکی ناموفق بود.'));});
    return ()=>{active=false;};
  },[id,revision]);
  const change=(key:MedicalKey,index:number,property:string,value:string)=>{
    setDraft(old=>old?({...old,[key]:old[key].map((item,i)=>i===index?{...item,[property]:value}:item)}):old);
  };
  const remove=(key:MedicalKey,index:number)=>setDraft(old=>old?({...old,[key]:old[key].filter((_,i)=>i!==index)}):old);
  const add=(key:MedicalKey)=>setDraft(old=>old?({...old,[key]:[...old[key],key==='allergies'?{substance:'',severity:'unknown'}:{name:''}]}):old);
  async function save(){
    if(!draft||!canEdit||busy)return;
    const invalid=[...draft.allergies.map(x=>x.substance),...draft.conditions.map(x=>x.name),...draft.medications.map(x=>x.name)].some(x=>!x.trim());
    if(invalid){setError('نام دارو، بیماری یا ماده حساسیت‌زا در ردیف‌های اضافه‌شده الزامی است.');return;}
    setBusy(true);setError('');setNotice('');
    try{setDraft(toMedicalDraft(await patientsApi.updateMedical(id,draft)));setEditing(false);setNotice('سوابق پزشکی ذخیره شد.');}
    catch(cause){setError(formatApiError(cause,'ذخیره سوابق پزشکی ناموفق بود.'));}
    finally{setBusy(false);}
  }
  if(!draft)return <section className={card}>{error?<p role="alert">{error} <button onClick={()=>setRevision(v=>v+1)} className="underline">تلاش مجدد</button></p>:<p role="status">در حال دریافت سوابق پزشکی…</p>}</section>;
  const groups:{key:MedicalKey;label:string;fields:{key:string;label:string}[]}[]=[
    {key:'allergies',label:'حساسیت‌های دارویی و پزشکی',fields:[{key:'substance',label:'ماده حساسیت‌زا'},{key:'reaction',label:'واکنش'},{key:'notes',label:'توضیحات'}]},
    {key:'conditions',label:'بیماری‌های زمینه‌ای',fields:[{key:'name',label:'نام بیماری'},{key:'description',label:'توضیحات'}]},
    {key:'medications',label:'داروهای مصرفی',fields:[{key:'name',label:'نام دارو'},{key:'dose',label:'مقدار مصرف'},{key:'frequency',label:'دفعات مصرف'},{key:'notes',label:'توضیحات'}]}];
  return <section className={card}>
    <header className="flex items-center justify-between"><h3 className="font-bold">سوابق پزشکی بیمار</h3>{canEdit&&!editing&&<button className={button} onClick={()=>{setEditing(true);setNotice('');}}>ویرایش سوابق</button>}</header>
    {notice&&<p role="status" className="text-emerald-500">{notice}</p>}
    <label className="flex items-center gap-2"><input type="checkbox" checked={draft.has_opg} disabled={!editing||busy} onChange={event=>setDraft(old=>old?{...old,has_opg:event.target.checked}:old)}/> تصویر OPG تحویل شده است</label>
    {groups.map(group=><div key={group.key} className="space-y-3 border-t border-[#3D4050] pt-4"><div className="flex justify-between"><h4 className="font-bold">{group.label}</h4>{editing&&<button disabled={busy} onClick={()=>add(group.key)} className="text-[#8B5CF6]">افزودن ردیف</button>}</div>
      {!draft[group.key].length&&<p className="text-sm text-[#B9B8C8]">موردی ثبت نشده است؛ به معنی نبود قطعی سابقه نیست.</p>}
      {draft[group.key].map((item,index)=><div key={index} className="grid gap-3 sm:grid-cols-2 rounded-xl border border-[#3D4050] p-3">
        {group.fields.map(f=><label key={f.key} className="text-xs">{f.label}<input aria-label={f.label} className={field} readOnly={!editing||busy} value={String((item as Record<string,unknown>)[f.key]??'')} onChange={event=>change(group.key,index,f.key,event.target.value)}/></label>)}
        {group.key==='allergies'&&<label className="text-xs">شدت<select className={field} disabled={!editing||busy} value={(item as MedicalDraft['allergies'][number]).severity||'unknown'} onChange={event=>change(group.key,index,'severity',event.target.value)}><option value="unknown">نامشخص</option><option value="mild">خفیف</option><option value="moderate">متوسط</option><option value="severe">شدید</option></select></label>}
        {group.key==='conditions'&&<p className="text-xs">تاریخ تشخیص: {dateLabel((item as MedicalDraft['conditions'][number]).diagnosed_on)}</p>}
        {editing&&<button disabled={busy} className="text-rose-500 text-right" onClick={()=>remove(group.key,index)}>خارج کردن از سوابق فعال</button>}
      </div>)}
    </div>)}
    {error&&<p role="alert" className="text-rose-500 whitespace-pre-line">{error}</p>}
    {editing&&<div className="flex justify-end gap-3"><button disabled={busy} onClick={()=>{setEditing(false);setRevision(v=>v+1);}}>انصراف</button><button disabled={busy} className={button} onClick={()=>void save()}>{busy?'در حال ذخیره…':'ذخیره سوابق پزشکی'}</button></div>}
  </section>;
}

type HistoryRow={organization_name?:string;doctor_name?:string;assigned_at:string;ended_at:string|null;changed_by_id:number|null};
type DocumentRow={id:string;original_filename:string;category:string;size_bytes:number;uploaded_at:string;scan_status:string};
function DocumentsPanel({id,canCreate}:{id:string;canCreate:boolean}){
  const [revision,setRevision]=useState(0);
  const [file,setFile]=useState<File|null>(null);
  const [category,setCategory]=useState('other');
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [notice,setNotice]=useState('');
  async function upload(){if(!canCreate||!file||busy)return;setBusy(true);setError('');setNotice('');
    try{const body=new FormData();body.set('file',file);body.set('category',category);body.set('source_type','patient');await apiRequest('api/v1/patients/'+encodeURIComponent(id)+'/documents/',{method:'POST',body});setFile(null);setNotice('سند ثبت شد.');setRevision(v=>v+1);}
    catch(cause){setError(formatApiError(cause,'ثبت سند ناموفق بود.'));}
    finally{setBusy(false);}
  }
  return <div className="space-y-4">{canCreate&&<section className={card}><h3 className="font-bold">افزودن سند به پرونده</h3><select aria-label="نوع سند" value={category} onChange={event=>setCategory(event.target.value)} disabled={busy} className={field}><option value="other">سایر</option><option value="radiograph">رادیوگرافی</option><option value="clinical_photo">تصویر بالینی</option><option value="consent">رضایت‌نامه</option></select><input key={revision} aria-label="فایل سند" type="file" disabled={busy} onChange={event=>setFile(event.target.files?.[0]||null)}/><button disabled={!file||busy} onClick={()=>void upload()} className={button}>ثبت سند</button>{error&&<p role="alert">{error}</p>}{notice&&<p role="status">{notice}</p>}</section>}
  <RecordList<DocumentRow> key={revision} load={async page=>{const r=await apiRequest<{results:DocumentRow[];next:string|null}>('api/v1/patients/'+encodeURIComponent(id)+'/documents/?page_size=20&page='+page);return {rows:r.results,more:Boolean(r.next)};}} renderRow={row=><div key={row.id} className="flex flex-wrap items-center justify-between gap-2 border-b border-[#3D4050] pb-3"><span><FileText size={15} className="inline ml-2"/>{row.original_filename}</span><span className="text-xs">{dateLabel(row.uploaded_at)} · {toPersianDigits(row.size_bytes)} بایت · {row.scan_status==='clean'?'اسکن پاک':'اسکن نشده'}</span></div>}/></div>;
}
export function PatientRecordWorkspace({patient,grants,tab,onTab,onBack,onEdit,notice,error,dental,treatments,payment}:Props) {
  const can=(permission:string)=>grants.includes(permission);
  const id=patient.id;
  const [options,setOptions]=useState<PatientOption[]>([]);
  useEffect(()=>{let active=true;void patientOptionsApi.list(false).then(data=>{if(active)setOptions(data);}).catch(()=>{});return()=>{active=false;};},[id]);
  const option=(category:string,value:string)=>options.find(x=>x.category===category&&x.value===value)?.label||value||'—';
  const tabs:Array<{key:PatientRecordTab;name:string;allowed:boolean}>=[
    {key:'summary',name:'خلاصه پرونده',allowed:true},{key:'medical',name:'سوابق پزشکی',allowed:can('clinical.confidential.read')},
    {key:'appointments',name:'نوبت‌ها',allowed:can('appointments.read')},{key:'dental',name:'چارت دندان',allowed:!!dental},
    {key:'treatments',name:'درمان‌ها',allowed:!!treatments},{key:'payments',name:'دریافت‌ها',allowed:can('finance.patient_payment.view')},
    {key:'payment',name:'ثبت دریافت وجه',allowed:!!payment},{key:'insurance',name:'بیمه و معرفی‌نامه',allowed:can('insurance.referrals.read')},
    {key:'documents',name:'اسناد',allowed:can('documents.read')},{key:'history',name:'تاریخچه انتساب',allowed:true}];
  const active=tabs.some(x=>x.key===tab&&x.allowed)?tab:'summary';
  const values:Array<[string,string|undefined|null]>=[['نام پدر',patient.father_name],['جنسیت',patient.gender==='male'?'مرد':patient.gender==='female'?'زن':'ثبت نشده'],['تاریخ تولد',toPersianDigits(patient.birth_date_jalali)],['کد ملی / شناسه اتباع',patient.national_id||patient.alternate_identifier],['موبایل - ثابت',formatPatientPhones(patient.mobile,patient.landline)],['آدرس',patient.address],['وضعیت تأهل',option('marital_status',patient.marital_status)],['شغل',option('occupation',patient.occupation)],['تحصیلات',option('education',patient.education)],['نحوه آشنایی',option('referral_source',patient.referral_source)],['سازمان',patient.organization_name],['پزشک معالج',patient.primary_doctor?.full_name],['تاریخ تشکیل پرونده',dateLabel(patient.created_at)]];
  return <section dir="rtl" className="space-y-5">
    <header className={card}><div className="flex flex-wrap justify-between items-center gap-3"><div className="flex items-center gap-3"><div className="rounded-2xl bg-[#352746] text-[#8B5CF6] p-4"><UserRound size={26}/></div><div><p className="text-xs text-[#B9B8C8]">پرونده بیماران · شماره {toPersianDigits(patient.file_number)}</p><h2 className="text-xl font-bold text-[#F4F3F8]">{patient.first_name} {patient.last_name}</h2></div></div><div className="flex gap-2">{onEdit&&<button className={button} onClick={onEdit}><Pencil size={14} className="inline ml-1"/> ویرایش مشخصات</button>}<button onClick={onBack} className="rounded-xl border border-[#3D4050] px-4 py-2"><ArrowRight size={15} className="inline ml-1"/>بازگشت به فهرست بیماران</button></div></div>
    <nav aria-label="بخش‌های پرونده" className="flex flex-wrap gap-2 border-t border-[#3D4050] pt-3">{tabs.filter(x=>x.allowed).map(item=><button key={item.key} aria-current={active===item.key?'page':undefined} onClick={()=>onTab(item.key)} className={'rounded-xl px-4 py-2 text-sm '+(active===item.key?'bg-[#8B5CF6] text-white font-bold':'text-[#B9B8C8] hover:bg-[#2B2D39]')}>{item.name}</button>)}</nav></header>
    {notice&&<p role="status" className="text-emerald-500">{notice}</p>}
    {error&&<p role="alert" className="text-rose-500">{error}</p>}
    {active==='summary'&&<section className={card}><h3 className="font-bold">مشخصات عمومی پرونده</h3><dl className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">{values.map(([label,value])=><div key={label} className="rounded-xl border border-[#3D4050] bg-[#171821] p-3"><dt className="text-xs text-[#B9B8C8]">{label}</dt><dd dir={label==="موبایل - ثابت"||label==="کد ملی / شناسه اتباع"?"ltr":undefined} className="mt-1 text-sm font-medium text-[#F4F3F8] break-words">{value||'—'}</dd></div>)}</dl></section>}
    {active==='medical'&&<MedicalPanel id={id} canEdit={can('patients.update')}/>}
    {active==='dental'&&dental}
    {active==='treatments'&&treatments}
    {active==='payment'&&payment}
    {active==='appointments'&&<RecordList<ApiAppointment> key={id+'appointments'} load={async page=>{const r=await appointmentsApi.list({patient_id:id,page,page_size:20});return {rows:r.results,more:!!r.next};}} renderRow={row=><div key={row.id} className="grid gap-2 sm:grid-cols-3 border-b border-[#3D4050] pb-3"><strong>{dateLabel(row.appointment_date)} · {toPersianDigits(row.start_time)}</strong><span>{row.doctor?.full_name||'—'}</span><span>{({scheduled:'ثبت شده',confirmed:'تأیید شده',attended:'مراجعه کرده',no_show:'عدم مراجعه',cancelled:'لغو شده',rescheduled:'جابجا شده'}[row.status])}</span><p className="sm:col-span-3 text-xs text-[#B9B8C8]">{row.reason||'—'}</p></div>}/>}
    {active==='payments'&&<RecordList<ApiPatientPaymentListEntry> key={id+'payments'} load={async page=>{const r=await financeOperationsApi.listPatientPayments({patient_id:id,offset:(page-1)*20,limit:20});return {rows:r.results,more:r.next_offset!==null};}} renderRow={row=><div key={row.ledger_entry_id} className="grid gap-2 sm:grid-cols-3 border-b border-[#3D4050] pb-3"><strong>{formatRial(row.amount_rial)} ریال</strong><span>{dateLabel(row.created_at)}</span><span>{row.created_by}</span><span className="text-xs">نقد {formatRial(row.cash_amount_rial)} · کارت {formatRial(row.card_amount_rial)} · انتقال {formatRial(row.transfer_amount_rial)}</span></div>}/>}
    {active==='insurance'&&<RecordList<ApiInsuranceReferral> key={id+'insurance'} load={async()=>({rows:await insuranceApi.listPatientReferrals(id),more:false})} renderRow={row=><div key={row.id} className="space-y-2 border-b border-[#3D4050] pb-3"><strong>{row.insurer_name} · معرفی‌نامه {row.referral_number}</strong><p className="text-xs">انقضا: {dateLabel(row.expiry_date)} · فرانشیز: {toPersianDigits(row.franchise_percent)}٪</p><p className="text-xs">سقف {formatRial(row.cap_amount_rial)} · مصرف {formatRial(row.used_cap_rial)} · مانده سقف {formatRial(row.remaining_cap_rial)} ریال</p>{row.alerts.length>0&&<p role="status" className="text-amber-500">{row.alerts.join('، ')}</p>}</div>}/>}
    {active==='documents'&&<DocumentsPanel id={id} canCreate={can('documents.create')}/>}
    {active==='history'&&<div className="space-y-4"><h3 className="font-bold">تاریخچه سازمان</h3><RecordList<HistoryRow> key={id+'organization'} load={async()=>({rows:await apiRequest<HistoryRow[]>('api/v1/patients/'+encodeURIComponent(id)+'/organization-history/'),more:false})} renderRow={(row,index)=><p key={index}>{row.organization_name} · {dateLabel(row.assigned_at)} تا {row.ended_at?dateLabel(row.ended_at):'اکنون'}</p>}/>{can('doctors.read')&&<><h3 className="font-bold">تاریخچه پزشک معالج</h3><RecordList<HistoryRow> key={id+'doctor'} load={async()=>({rows:await apiRequest<HistoryRow[]>('api/v1/patients/'+encodeURIComponent(id)+'/primary-doctor-history/'),more:false})} renderRow={(row,index)=><p key={index}>{row.doctor_name} · {dateLabel(row.assigned_at)} تا {row.ended_at?dateLabel(row.ended_at):'اکنون'}</p>}/></>}</div>}
  </section>;
}
