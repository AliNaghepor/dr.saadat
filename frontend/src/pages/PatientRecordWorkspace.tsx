import { PhysicalReceiptFields, type PhysicalReceipts } from '../components/common/PhysicalReceiptFields';
import { useOperationNotice } from '../context/operationNotice';
import { CurrencyInput } from '../components/common/CurrencyInput';
import React, { useCallback, useEffect, useState } from 'react';
import { PatientPrint } from './PatientPrint';
import { RecordMedicalEditor } from './RecordMedicalEditor';
import { RecordTreatmentHistory } from './RecordTreatmentHistory';
import { RecordPaymentHistory } from './RecordPaymentHistory';
import { canReadRecordPayments } from '../utils/recordPaymentPermissions';
import { medicalTextGroups } from '../utils/patientMedicalText';
import { ArrowRight, UserRound, Pencil, FileText, Wallet, Coins, CalendarDays, ClipboardList, CreditCard, ShieldCheck, History, Home, Users as UsersIcon, IdCard, Pill, HeartPulse, Phone, BriefcaseMedical, Image, UploadCloud, X } from 'lucide-react';
import { patientsApi, patientOptionsApi, type ApiPatient, type ApiPatientMedical, type PatientChange, type PatientMedicalWriteInput, type PatientOption } from '../api/patients';
import { appointmentsApi, type ApiAppointment, type ApiAppointmentFollowupStatus } from '../api/appointments';
import { insuranceApi, insuranceClaimsApi, type ApiInsurer, type ApiInsuranceReferral } from '../api/insurance';
import { apiRequest, formatApiError } from '../api/client';
import { formatPatientPhones } from '../utils/patientDisplay';
import { formatRial, getCurrentJalaliDate, toEnglishDigits, jalaliToGregorian, gregorianToJalali, toPersianDigits } from '../utils/jalali';

export type PatientRecordTab='summary'|'medical'|'appointments'|'dental'|'treatments'|'payments'|'insurance'|'documents'|'history'|'adjustments'|'installments';
type Props={patient:ApiPatient;grants:string[];tab:PatientRecordTab;onTab:(tab:PatientRecordTab)=>void;onBack:()=>void;onEdit?:()=>void;notice?:string;error?:string};
const card='studio-paper rounded-2xl border border-[#3D4050] bg-[#242631] p-4 space-y-3';
const field='w-full border-b border-[#3D4050] pb-2 text-sm text-[#F4F3F8]';
const button='rounded-xl bg-[#8B5CF6] px-4 py-2 text-sm font-bold text-white disabled:opacity-40';
function dateLabel(value?:string|null) {
  if(!value) return '—';
  const date=value.slice(0,10);
  if(!/^\d{4}-\d{2}-\d{2}$/.test(date)) return '—';
  const [y,m,d]=date.split('-').map(Number);
  const [jy,jm,jd]=gregorianToJalali(y,m,d);
  return toPersianDigits(jy+'/'+String(jm).padStart(2,'0')+'/'+String(jd).padStart(2,'0'));
}
function RecordList<T>({load,renderRow,columns}:{columns?:string[];load:(page:number)=>Promise<{rows:T[];more:boolean}>;renderRow:(row:T,index:number)=>React.ReactNode}) {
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
  },[load,page,revision]);
  return <section className={card}>
    {busy?<p role="status">در حال دریافت اطلاعات…</p>:error?<div role="alert" className="text-rose-500">{error} <button type="button" onClick={()=>setRevision(v=>v+1)} className="underline">تلاش مجدد</button></div>:columns?<div className="overflow-x-auto"><table className="w-full text-sm text-right whitespace-nowrap"><thead><tr>{columns.map(c=><th key={c}>{c}</th>)}</tr></thead>
      <tbody>{rows.length?rows.map(renderRow):<tr><td colSpan={columns.length}>موردی ثبت نشده است.</td></tr>}</tbody></table></div>:rows.length?rows.map(renderRow):<p className="text-sm text-[#B9B8C8]">موردی برای نمایش وجود ندارد.</p>}
    {(more||page>1)&&<div className="flex justify-between gap-2"><button disabled={busy||page===1} onClick={()=>setPage(v=>v-1)} className={button}>قبلی</button><span>صفحه {toPersianDigits(page)}</span><button disabled={busy||!more} onClick={()=>setPage(v=>v+1)} className={button}>بعدی</button></div>}
  </section>;
}
type MedicalDraft={confirmed_absent:string[];has_opg:boolean;physical_pre_treatment_photo_received?:boolean;physical_post_treatment_photo_received?:boolean;physical_cbct_received?:boolean;allergies:NonNullable<PatientMedicalWriteInput['allergies']>;conditions:NonNullable<PatientMedicalWriteInput['conditions']>;medications:NonNullable<PatientMedicalWriteInput['medications']>};
function toMedicalDraft(data:ApiPatientMedical):MedicalDraft {
  return {confirmed_absent:data.confirmed_absent||[],has_opg:data.has_opg,physical_pre_treatment_photo_received:data.physical_pre_treatment_photo_received,physical_post_treatment_photo_received:data.physical_post_treatment_photo_received,physical_cbct_received:data.physical_cbct_received,
    allergies:data.allergies.map(({substance,reaction,severity,notes})=>({substance,reaction,severity,notes})),
    conditions:data.conditions.map(({name,description,diagnosed_on})=>({name,description,diagnosed_on})),
    medications:data.medications.map(({name,dose,frequency,notes})=>({name,dose,frequency,notes}))};
}
function MedicalPanel({id,canEdit,medical,loadError,onRetry,onSaved}:{
  id:string; canEdit:boolean; medical?:ApiPatientMedical; loadError:string;
  onRetry:()=>void; onSaved:(data:ApiPatientMedical)=>void;
}) {
  const notify=useOperationNotice();
  const draft=medical ? toMedicalDraft(medical) : null;
  const [editing,setEditing]=useState(false);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [notice,setNotice]=useState('');
  async function save(input:PatientMedicalWriteInput){
    if(!draft||!canEdit||busy)return;
    setBusy(true);setError('');setNotice('');
    try{const saved=await patientsApi.updateMedical(id,input,medical?.version);onSaved(saved);setEditing(false);setNotice('سوابق پزشکی ذخیره شد.');const code=saved.tracking_code;if(code)notify({title:'سوابق پزشکی ذخیره شد',referenceLabel:'شمارهٔ پیگیری',reference:code});}
    catch(cause){setError(formatApiError(cause,'ذخیره سوابق پزشکی ناموفق بود.'));}
    finally{setBusy(false);}
  }
  if(!draft)return <section className={card}>{loadError?<p role="alert">{loadError} <button onClick={onRetry} className="underline">تلاش مجدد</button></p>:<p role="status">در حال دریافت سوابق پزشکی…</p>}</section>;
  if(!editing) {
    const display = [
      {label:medicalTextGroups[0].label,key:'allergies',icon:Pill,names:draft.allergies.map(v=>v.substance)},
      {label:medicalTextGroups[1].label,key:'conditions',icon:HeartPulse,names:draft.conditions.map(v=>v.name)},
      {label:medicalTextGroups[2].label,key:'medications',icon:Pill,names:draft.medications.map(v=>v.name)},
    ];
    return <section className={card+' record-medical'}>
      <header><h3><ClipboardList size={18}/>سوابق پزشکی بیمار</h3>{canEdit&&<button type="button" className="record-button" onClick={()=>{setEditing(true);setNotice('');}}>ویرایش سوابق پزشکی</button>}</header>
      {notice&&<p role="status">{notice}</p>}
      <dl>{display.map(({label,key,icon:Icon,names})=><div key={key}><dt><Icon size={16}/>{label}</dt><dd className={names.length?'record-medical-present':undefined}>{names.length?names.join('، '):draft.confirmed_absent.includes(key)?'ندارد (طبق اظهار بیمار)':'ثبت نشده'}</dd></div>)}
      <div><dt><Image size={16}/>وضعیت تصویر OPG</dt><dd className={draft.has_opg?'record-positive':undefined}>{draft.has_opg?'تصویر OPG تحویل شده است':'تحویل تصویر ثبت نشده'}</dd></div>
      <div><dt>عکس فیزیکی قبل از کار</dt><dd className={draft.physical_pre_treatment_photo_received?'record-positive':undefined}>{draft.physical_pre_treatment_photo_received?'تحویل شد':'تحویل ثبت نشده'}</dd></div>
      <div><dt>عکس فیزیکی پایان کار</dt><dd className={draft.physical_post_treatment_photo_received?'record-positive':undefined}>{draft.physical_post_treatment_photo_received?'تحویل شد':'تحویل ثبت نشده'}</dd></div>
      <div><dt>CBCT فیزیکی</dt><dd className={draft.physical_cbct_received?'record-positive':undefined}>{draft.physical_cbct_received?'تحویل شد':'تحویل ثبت نشده'}</dd></div>
      </dl>
    </section>;
  }
  return <section className={card+' record-medical'}>
    <header><h3><ClipboardList size={18}/>ویرایش سوابق پزشکی</h3></header>
    <RecordMedicalEditor draft={draft} busy={busy} onSave={save} onCancel={()=>{setEditing(false);setError('');}}/>
    {error&&<p role="alert" className="text-rose-500 whitespace-pre-line">{error}</p>}
  </section>;
}

type HistoryRow={organization_name?:string;doctor_name?:string;assigned_at:string;ended_at:string|null;changed_by_id:number|null};
type DocumentRow={id:string;original_filename:string;category:string;size_bytes:number;uploaded_at:string;scan_status:string};
export function PatientDocumentsPanel({id,canCreate}:{id:string;canCreate:boolean}){
  const notify=useOperationNotice();
  const [revision,setRevision]=useState(0);
  const [file,setFile]=useState<File|null>(null);
  const fileInputRef=React.useRef<HTMLInputElement>(null);
  const [category,setCategory]=useState('other');
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [notice,setNotice]=useState('');
  const loadDocuments=useCallback(async (page:number)=>{const r=await apiRequest<{results:DocumentRow[];next:string|null}>('api/v1/patients/'+encodeURIComponent(id)+'/documents/?page_size=20&page='+page);return {rows:r.results,more:Boolean(r.next)};},[id]);
  async function upload(){if(!canCreate||!file||busy)return;setBusy(true);setError('');setNotice('');
    try{const body=new FormData();body.set('file',file);body.set('category',category);body.set('source_type','patient');const saved=await apiRequest<{tracking_code?:string}>('api/v1/patients/'+encodeURIComponent(id)+'/documents/',{method:'POST',body});if(saved.tracking_code)notify({title:'پیوست ثبت شد',referenceLabel:'شمارهٔ پیگیری',reference:saved.tracking_code});setFile(null);setNotice('سند ثبت شد.');setRevision(v=>v+1);}
    catch(cause){setError(formatApiError(cause,'ثبت سند ناموفق بود.'));}
    finally{setBusy(false);}
  }
  return <div className="space-y-4">{canCreate&&<section className={card}><h3 className="font-bold">افزودن سند به پرونده</h3><select aria-label="نوع سند" value={category} onChange={event=>setCategory(event.target.value)} disabled={busy} className={field}><option value="other">سایر</option><option value="radiograph">رادیوگرافی</option><option value="clinical_photo">تصویر بالینی</option><option value="consent">رضایت‌نامه</option></select><div className="space-y-2">
      <label className="block text-sm font-semibold text-[var(--text-primary)]">فایل پیوست</label>
      <div className="rounded-xl border border-dashed border-[var(--border)] bg-[var(--surface-2)] p-4 sm:p-5">
        <div className="flex flex-wrap items-center gap-3">
          <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-[var(--surface-1)] text-[var(--text-primary)]">{file?<FileText size={21} aria-hidden="true"/>:<UploadCloud size={21} aria-hidden="true"/>}</span>
          <div className="min-w-0 flex-1">
            <p className="break-all text-sm font-semibold text-[var(--text-primary)]" aria-live="polite">{file?<bdi>{file.name}</bdi>:'هنوز فایلی انتخاب نشده است'}</p>
            <p className="mt-1 text-xs text-[var(--text-muted)]">{file?toPersianDigits(new Intl.NumberFormat('fa-IR',{maximumFractionDigits:1}).format(file.size/1024))+' کیلوبایت':'سند یا تصویر موردنظر را از رایانه انتخاب کنید.'}</p>
          </div>
          <label className={`relative inline-flex min-h-10 items-center justify-center gap-2 rounded-lg border border-[var(--border)] bg-[var(--surface-1)] px-3 py-2 text-sm font-semibold text-[var(--text-primary)] focus-within:outline focus-within:outline-2 focus-within:outline-[var(--primary)] ${busy?'cursor-not-allowed opacity-50':'cursor-pointer hover:border-[var(--primary)]'}`}>
            <UploadCloud size={16} aria-hidden="true"/><span>{file?'تغییر فایل':'انتخاب فایل پیوست'}</span>
            <input ref={fileInputRef} key={revision} aria-label="فایل سند" type="file" disabled={busy} className="sr-only" onChange={event=>{setFile(event.target.files?.[0]||null);setError('');setNotice('');}}/>
          </label>
          {file&&<button type="button" disabled={busy} aria-label="پاک کردن فایل انتخاب‌شده" title="پاک کردن انتخاب" className="inline-flex h-10 w-10 items-center justify-center rounded-lg border border-[var(--border)] text-[var(--text-muted)] hover:text-rose-500 disabled:opacity-50" onClick={()=>{if(fileInputRef.current)fileInputRef.current.value='';setFile(null);setError('');setNotice('');}}><X size={17} aria-hidden="true"/></button>}
        </div>
      </div>
    </div><button type="button" disabled={!file||busy} onClick={()=>void upload()} className="record-button record-primary">{busy?'در حال ثبت پیوست…':'افزودن سند به پرونده'}</button>{error&&<p role="alert">{error}</p>}{notice&&<p role="status">{notice}</p>}</section>}
  <RecordList<DocumentRow> key={revision} load={loadDocuments} renderRow={row=><div key={row.id} className="flex flex-wrap items-center justify-between gap-2 border-b border-[#3D4050] pb-3"><span><FileText size={15} className="inline ml-2"/>{row.original_filename}</span><span className="text-xs">{dateLabel(row.uploaded_at)} · {toPersianDigits(row.size_bytes)} بایت · {row.scan_status==='clean'?'اسکن پاک':'اسکن نشده'}</span></div>}/></div>;
}
function PhysicalDocumentsPanel({values,onSave}:{values:PhysicalReceipts;onSave:(values:PhysicalReceipts)=>Promise<void>}) {
  const [draft,setDraft]=useState<PhysicalReceipts>(values);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  async function save(){
    if(busy)return;
    setBusy(true);setError('');
    try{await onSave(draft);}catch(cause){setError(formatApiError(cause,'ثبت تحویل نسخهٔ فیزیکی ناموفق بود.'));}
    finally{setBusy(false);}
  }
  return <section className={card}>
    <PhysicalReceiptFields values={draft} onChange={setDraft} disabled={busy}/>
    {error&&<p role="alert">{error}</p>}
    <button type="button" className="record-button record-primary mt-2" onClick={()=>void save()} disabled={busy}>ذخیره وضعیت تحویل فیزیکی</button>
  </section>;
}
const changeFieldLabels: Record<string,string> = {
  document_uploaded:'ثبت فایل پیوست',
  first_name:'نام',last_name:'نام خانوادگی',father_name:'نام پدر',national_id:'کد ملی',alternate_identifier:'شناسهٔ اتباع',
  birth_date_jalali:'تاریخ تولد',gender:'جنسیت',mobile:'تلفن همراه',landline:'تلفن ثابت',address:'نشانی',
  marital_status:'وضعیت تأهل',education:'تحصیلات',occupation:'شغل',referral_source:'نحوه آشنایی',
  primary_doctor_id:'پزشک معالج',organization_id:'سازمان بالادستی',allergies:'حساسیت‌ها',conditions:'بیماری‌های زمینه‌ای',
  medications:'داروهای مصرفی',confirmed_absent:'موارد تأییدشدهٔ بدون سابقه',has_opg:'تصویر OPG',
  physical_pre_treatment_photo_received:'عکس قبل از کار',physical_post_treatment_photo_received:'عکس پایان کار',physical_cbct_received:'CBCT',
};
function PatientChangePanel({id}:{id:string}) {
  const [draft,setDraft]=useState('');
  const [code,setCode]=useState('');
  const [result,setResult]=useState<{code:string;row?:PatientChange;error?:string}>();
  useEffect(()=>{
    if(!code)return;
    let active=true;
    void patientsApi.getChange(id,code).then(row=>{if(active)setResult({code,row});})
      .catch(()=>{if(active)setResult({code,error:'تغییری با این کد در این پرونده پیدا نشد یا اجازهٔ مشاهدهٔ آن را ندارید.'});});
    return ()=>{active=false;};
  },[id,code]);
  const current=result?.code===code?result:undefined;
  const row=current?.row;
  const time=row?new Intl.DateTimeFormat('fa-IR',{dateStyle:'short',timeStyle:'short',hourCycle:'h23',timeZone:'Asia/Tehran'}).format(new Date(row.occurred_at)):'';
  return <section className={card} aria-label="یافتن تغییر ثبت‌شده">
    <h3 className="font-bold">یافتن تغییر با شمارهٔ پیگیری</h3>
    <form className="flex flex-wrap gap-2" onSubmit={event=>{event.preventDefault();setCode(draft.trim());}}>
      <input className="min-w-[220px] flex-1 rounded-lg border p-2" aria-label="شمارهٔ پیگیری" dir="ltr" required value={draft} maxLength={24} placeholder="PAT-1"
        pattern="([Pp][Aa][Tt]|[Dd][Oo][Cc])-[1-9][0-9]*" onChange={event=>setDraft(event.target.value)}/>
      <button type="submit" className="record-button">جست‌وجو</button>
    </form>
    {code&&!current&&<p role="status">در حال یافتن تغییر…</p>}
    {current?.error&&<p role="alert">{current.error}</p>}
    {row&&<dl className="grid gap-2 text-sm sm:grid-cols-2">
      <div><dt>شمارهٔ پیگیری</dt><dd><bdi dir="ltr">{row.tracking_code||"—"}</bdi></dd></div>
      <div><dt>بخش</dt><dd>{row.section==='profile_and_medical'?'مشخصات پرونده و سوابق پزشکی':row.section==='medical'?'سوابق پزشکی':row.section==='documents'?'پیوست‌ها':'مشخصات پرونده'}</dd></div>
      <div><dt>زمان</dt><dd>{time}</dd></div>
      <div><dt>ثبت‌کننده</dt><dd>{row.actor||'—'}</dd></div>
      <div className="sm:col-span-2"><dt>فیلدهای ثبت‌شده در تغییر</dt><dd>{row.fields.map(field=>changeFieldLabels[field]??field).join('، ')||'—'}</dd></div>
    </dl>}
  </section>;
}
export function PatientRecordWorkspace({patient,grants,tab,onTab,onBack,onEdit,notice,error}:Props) {
  const can=(permission:string)=>grants.includes(permission);
  const id=patient.id;
  const notify=useOperationNotice();
  const [material,setMaterial]=useState<{values:PhysicalReceipts;version?:string}|null>(null);
  const physical={
    physical_pre_treatment_photo_received:material?.values.physical_pre_treatment_photo_received ?? patient.physical_pre_treatment_photo_received,
    physical_post_treatment_photo_received:material?.values.physical_post_treatment_photo_received ?? patient.physical_post_treatment_photo_received,
    physical_cbct_received:material?.values.physical_cbct_received ?? patient.physical_cbct_received,
  };
  const canReadMedical=can('clinical.confidential.read');
  const [medical,setMedical]=useState<ApiPatientMedical>();
  const [medicalError,setMedicalError]=useState('');
  const [medicalRevision,setMedicalRevision]=useState(0);
  useEffect(()=>{
    if(!canReadMedical)return;
    let active=true;
    void patientsApi.getMedical(id).then(data=>{
      if(active){setMedical(data);setMedicalError('');}
    }).catch(cause=>{if(active)setMedicalError(formatApiError(cause,'دریافت سوابق پزشکی ناموفق بود.'));});
    return()=>{active=false;};
  },[id,canReadMedical,medicalRevision]);
  const visibleMedical=canReadMedical?medical:undefined;
  const importantNotes=[
    ...[
      ['عکس فیزیکی قبل از کار تحویل شد',physical.physical_pre_treatment_photo_received],
      ['عکس فیزیکی پایان کار تحویل شد',physical.physical_post_treatment_photo_received],
      ['CBCT فیزیکی تحویل شد',physical.physical_cbct_received],
      ['تصویر OPG تحویل شد',visibleMedical?.has_opg],
    ].filter(([,present])=>present).map(([label])=>({text:String(label),tone:'positive'})),
    ...[
      ['حساسیت',visibleMedical?.allergies.map(row=>row.substance)],
      ['بیماری زمینه‌ای',visibleMedical?.conditions.map(row=>row.name)],
      ['داروی مصرفی',visibleMedical?.medications.map(row=>row.name)],
    ].flatMap(([label,entries])=>Array.isArray(entries)&&entries.length
      ?[{text:label+': '+entries.join('، '),tone:'medical-present'}]:[]),
  ];
  function onMaterialSaved(values:PhysicalReceipts,version?:string){
    setMaterial({values:{physical_pre_treatment_photo_received:values.physical_pre_treatment_photo_received,physical_post_treatment_photo_received:values.physical_post_treatment_photo_received,physical_cbct_received:values.physical_cbct_received},version});
  }
  async function savePhysical(values:PhysicalReceipts){
    const saved=await patientsApi.update(id,values,material?.version??patient.updated_at);
    onMaterialSaved(saved,saved.updated_at);
    setMedical(current=>current ? {...current,...values} : current);
    setMedicalRevision(value=>value+1);
    const change=saved.tracking_code;
    if(change)notify({title:'تحویل نسخهٔ فیزیکی ثبت شد',referenceLabel:'شمارهٔ پیگیری',reference:change});
  }

  const [appointmentAction,setAppointmentAction]=useState<{row:ApiAppointment;kind:'edit'|'cancel'}|null>(null);
  const [appointmentRevision,setAppointmentRevision]=useState(0);
  const [appointmentBusy,setAppointmentBusy]=useState(false);
  const [appointmentError,setAppointmentError]=useState('');
  const followupLabels:Record<ApiAppointmentFollowupStatus,string>={not_contacted:'تماس گرفته نشده',contacted:'تماس گرفته شد',no_answer:'بی‌پاسخ',waiting_patient:'در انتظار بیمار',confirmed:'تأیید شده',needs_follow_up:'نیاز به پیگیری'};
  async function saveAppointmentAction(event:React.FormEvent<HTMLFormElement>){
    event.preventDefault();
    if(!appointmentAction||appointmentBusy||appointmentAction.row.patient_id!==id)return;
    const {row,kind}=appointmentAction;
    if(!can(kind==='edit'?'appointments.update':'appointments.cancel'))return;
    const data=new FormData(event.currentTarget);
    const reason=String(data.get('reason')??'').trim();
    if(kind==='cancel'&&!reason){setAppointmentError('علت لغو نوبت را وارد کنید.');return;}
    setAppointmentBusy(true);setAppointmentError('');
    try{
      if(kind==='cancel')await appointmentsApi.cancel(row.id,reason);
      else await appointmentsApi.update(row.id,{reason,followup_status:String(data.get('followup')) as ApiAppointmentFollowupStatus});
      setAppointmentAction(null);setAppointmentRevision(v=>v+1);
    }catch(cause){setAppointmentError(formatApiError(cause,'ثبت تغییر نوبت ناموفق بود.'));}
    finally{setAppointmentBusy(false);}
  }
  const loadAppointments=useCallback(async (page:number)=>{const r=await appointmentsApi.list({patient_id:id,page,page_size:20});return {rows:r.results,more:!!r.next};},[id]);
  const loadOrganizationHistory=useCallback(async()=>({rows:await apiRequest<HistoryRow[]>('api/v1/patients/'+encodeURIComponent(id)+'/organization-history/'),more:false}),[id]);
  const loadDoctorHistory=useCallback(async()=>({rows:await apiRequest<HistoryRow[]>('api/v1/patients/'+encodeURIComponent(id)+'/primary-doctor-history/'),more:false}),[id]);
  const [options,setOptions]=useState<PatientOption[]>([]);
  useEffect(()=>{let active=true;void patientOptionsApi.list(false).then(data=>{if(active)setOptions(data);}).catch(()=>{});return()=>{active=false;};},[id]);
  const option=(category:string,value:string)=>options.find(x=>x.category===category&&x.value===value)?.label||value||'—';
  const tabs:Array<{key:Exclude<PatientRecordTab,'dental'>;name:string;allowed:boolean}>=[
    {key:'summary',name:'خلاصه و وضعیت سلامت',allowed:true},
    {key:'appointments',name:'نوبت‌ها',allowed:can('appointments.read')},
    {key:'treatments',name:'سوابق درمان',allowed:can('treatments.read')},{key:'payments',name:'سوابق پرداخت',allowed:canReadRecordPayments(grants)||can('finance.patient_payment.record')},
    {key:'insurance',name:'معرفی‌نامه‌ها',allowed:can('insurance.referrals.read')},
    {key:'documents',name:'پیوست‌ها',allowed:can('documents.read')||can('patients.update')},{key:'history',name:'تاریخچهٔ تغییرات',allowed:true}];
  const requested=tab==='installments'||tab==='adjustments'?'payments':tab;
  const active=tabs.some(x=>x.key===requested&&x.allowed)?requested:'summary';
  const recordNavTabs=tabs.filter(x=>x.key!=='insurance'&&x.allowed);
  const canOpenPayments=tabs.some(item=>item.key==='payments'&&item.allowed);
  const FinanceCard=canOpenPayments?'button':'div';
  const [refreshedFinance,setRefreshedFinance]=useState<{data:ApiPatient['financial_summary']}>();
  const finance=(can('finance.patient_summary.read')||can('finance.reports'))?(refreshedFinance?refreshedFinance.data:patient.financial_summary):undefined;
  const paymentShortcut=canOpenPayments?{type:'button' as const,onClick:()=>onTab('payments')}:{};
  const [year,month,day]=toEnglishDigits(getCurrentJalaliDate()).split('/').map(Number);
  const [by,bm,bd]=toEnglishDigits(patient.birth_date_jalali||'').split('/').map(Number);
  const age=year-by-Number(month<bm||(month===bm&&day<bd));
  const fullName=patient.first_name+' '+patient.last_name;
  const identityCodes=[patient.national_id,patient.alternate_identifier].filter(Boolean).join(' / ');
  const gender=patient.gender==='male'?'مرد':patient.gender==='female'?'زن':'ثبت نشده';
  const values:Array<[string,string|undefined|null,boolean?]>=[
    ['نام و نام خانوادگی',fullName],['نام پدر',patient.father_name],['جنسیت',gender],
    ['تاریخ تولد (شمسی)',patient.birth_date_jalali?toPersianDigits(patient.birth_date_jalali):null],
    ['کد ملی / شناسه',identityCodes,true],
    ['تلفن همراه',patient.mobile,true],['تلفن ثابت',patient.landline,true],
    ['وضعیت تأهل',option('marital_status',patient.marital_status)],['شغل',option('occupation',patient.occupation)],
    ['تحصیلات',option('education',patient.education)],['آدرس',patient.address],
    ['منبع معرفی',option('referral_source',patient.referral_source)],['سازمان / بیمهٔ اصلی',patient.organization_name],
    ['پزشک معالج',patient.primary_doctor?.full_name],['تاریخ ایجاد پرونده',dateLabel(patient.created_at)],
  ];
  const fieldIcons=[UserRound,UsersIcon,UserRound,CalendarDays,IdCard,Phone,Phone,UserRound,BriefcaseMedical,ClipboardList,Home,ArrowRight,ShieldCheck,UserRound,CalendarDays];
  const tabIcons={summary:Home,medical:HeartPulse,appointments:CalendarDays,treatments:ClipboardList,payments:CreditCard,insurance:ShieldCheck,documents:FileText,history:History,adjustments:Wallet,installments:Coins};
  const credit=finance?(finance.credit_rial ?? Math.max(0,-finance.balance_rial)):0;
  const hasCredit=credit>0;
  return <section dir="rtl" className="patient-workspace reference-record">
    <div className="record-toolbar">
      <small>پرونده بیماران <span aria-hidden="true"> / </span> مشاهدهٔ پرونده</small>
      <div className="record-actions">
        {onEdit&&<button type="button" className="record-button record-primary" onClick={onEdit}><Pencil size={15}/>ویرایش پرونده</button>}
        <button type="button" onClick={onBack} className="record-button">بازگشت به فهرست بیماران <ArrowRight size={15}/></button>
      </div>
    </div>
    <header className="record-identity">
      <div className="record-portrait" aria-hidden="true"><UserRound size={39} strokeWidth={1.35}/></div>
      <div className="record-person"><h2>{fullName}</h2><p className="record-number"><FileText size={14}/> پرونده: {toPersianDigits(patient.file_number)}</p>
        <p>{gender}{Number.isFinite(age)&&age>=0&&patient.birth_date_jalali?' · '+toPersianDigits(age)+' ساله':''}</p></div>
      <dl className="record-contact">
        <div><dt><IdCard size={14}/> کد ملی / شناسه</dt><dd><bdi dir="ltr">{identityCodes||'—'}</bdi></dd></div>
        <div><dt><Phone size={14}/> شماره‌های تماس</dt><dd><bdi dir="ltr">{formatPatientPhones(patient.mobile,patient.landline)||'—'}</bdi></dd></div>
        <div><dt><UserRound size={14}/> پزشک معالج</dt><dd>{patient.primary_doctor?.full_name||'—'}</dd></div>
      </dl>
      {finance&&<div className="record-finance" aria-label="خلاصه مالی پرونده">
        <FinanceCard {...paymentShortcut} className={hasCredit ? "record-credit" : undefined}><Wallet size={19}/><span>{hasCredit ? "بستانکاری بیمار" : "بدهی بیمار"}</span><strong>{formatRial(hasCredit ? credit : Math.max(0,finance.balance_rial))}</strong><small>ریال</small></FinanceCard>
        <FinanceCard {...paymentShortcut}><Coins size={19}/><span>مانده اقساط</span><strong>{formatRial(finance.installment_remaining_rial)}</strong><small>ریال</small></FinanceCard>
      </div>}
      <span className="record-reference-tooth" aria-hidden="true"/>
    </header>
    {importantNotes.length>0&&<section aria-label="نکات مهم" className="record-important">
      <strong><HeartPulse aria-hidden="true" size={17}/> نکات مهم</strong>
      {importantNotes.map(({text,tone})=><span key={text} className={'record-'+tone}>{text}</span>)}
    </section>}
    <nav data-nav="record" aria-label="بخش‌های پرونده" className="record-tabs">{recordNavTabs.map(item=>{const Icon=tabIcons[item.key];return <button type="button" key={item.key}
      aria-current={active===item.key?'page':undefined} onClick={()=>onTab(item.key)}><Icon aria-hidden="true" size={16}/>{item.name}</button>;})}</nav>
    {notice&&<p role="status" className="text-emerald-500">{notice}</p>}
    {error&&<p role="alert" className="text-rose-500">{error}</p>}
    {active==='summary'&&<>
      <div className="record-columns" data-medical={can('clinical.confidential.read')}>
        <section className={card+' record-general'}><header><h3><IdCard size={18}/>مشخصات عمومی پرونده</h3></header>
          <dl>{values.map(([label,value,ltr],index)=>{const Icon=fieldIcons[index];return <div key={label}><dt><Icon aria-hidden="true" size={14}/>{label}</dt><dd><bdi dir={ltr?'ltr':undefined}>{value||'—'}</bdi></dd></div>;})}</dl>
        </section>
        {canReadMedical&&<MedicalPanel id={id} medical={visibleMedical} loadError={medicalError}
          onRetry={()=>setMedicalRevision(value=>value+1)} onSaved={saved=>{setMedical(saved);onMaterialSaved(saved,saved.version);}} canEdit={can('patients.update')}/>}
      </div>
      {can('insurance.referrals.read')&&<div className="record-referrals"><PatientReferralsPanel id={id} canPrint={can('insurance.referrals.print')} canUpdate={false} canCreate={can('insurance.referrals.create')&&can('insurance.insurers.read')}/></div>}
      {finance&&(finance.installment_reconciliation_gap_rial ?? Math.max(0,finance.installment_remaining_rial-Math.max(0,finance.balance_rial)))>0&&<p role="alert">اختلاف بدهی و مانده اقساط نیازمند بررسی است.</p>}
    </>}
    {active==='insurance'&&<PatientReferralsPanel id={id} canPrint={can('insurance.referrals.print')} canUpdate={false} canCreate={false}/>}
    {active==='treatments'&&<RecordTreatmentHistory key={id} patientId={id} onChanged={()=>{if(finance)void patientsApi.get(id).then(saved=>setRefreshedFinance({data:saved.financial_summary})).catch(()=>{});}}/>}
    {active==='appointments'&&<>
      {appointmentAction&&appointmentAction.row.patient_id===id&&<form key={appointmentAction.row.id+appointmentAction.kind} className={card} onSubmit={saveAppointmentAction}>
        <h3 className="font-bold">{appointmentAction.kind==='edit'?'ویرایش نوبت':'لغو نوبت'} · {dateLabel(appointmentAction.row.appointment_date)} · {toPersianDigits(appointmentAction.row.start_time.slice(0,5))}</h3>
        <label className="flex flex-col gap-2 text-sm">{appointmentAction.kind==='edit'?'علت مراجعه':'علت لغو نوبت'}<input name="reason" required={appointmentAction.kind==='cancel'} disabled={appointmentBusy} defaultValue={appointmentAction.kind==='edit'?appointmentAction.row.reason:''} className="min-h-10 rounded-lg border border-[var(--border)] bg-[var(--surface-2)] px-3 text-[var(--text-primary)]"/></label>
        {appointmentAction.kind==='edit'&&<label className="flex flex-col gap-2 text-sm">وضعیت پیگیری<select name="followup" disabled={appointmentBusy} defaultValue={appointmentAction.row.followup_status} className="min-h-10 rounded-lg border border-[var(--border)] bg-[var(--surface-2)] px-3 text-[var(--text-primary)]">{Object.entries(followupLabels).map(([value,label])=><option key={value} value={value}>{label}</option>)}</select></label>}
        {appointmentAction.kind==='cancel'&&<p className="text-sm">نوبت لغو می‌شود، اما سابقه آن در پرونده باقی می‌ماند.</p>}
        {appointmentError&&<p role="alert">{appointmentError}</p>}
        <div className="flex flex-wrap gap-2"><button type="submit" className="record-button record-primary" disabled={appointmentBusy}>{appointmentBusy?'در حال ذخیره…':appointmentAction.kind==='edit'?'ذخیره تغییرات':'تأیید لغو'}</button><button type="button" className="record-button" disabled={appointmentBusy} onClick={()=>{setAppointmentAction(null);setAppointmentError('');}}>انصراف</button></div>
      </form>}
      <RecordList<ApiAppointment> columns={['تاریخ','ساعت','پزشک','علت مراجعه','پیگیری','وضعیت',...(can('appointments.update')||can('appointments.cancel')?['عملیات']:[]),...(can('appointments.print')?['چاپ']:[])]} key={id+'appointments'+appointmentRevision} load={loadAppointments} renderRow={row=>
      <tr key={row.id}><td>{dateLabel(row.appointment_date)}</td><td>{toPersianDigits(row.start_time.slice(0,5))}</td>
      <td>{row.doctor?.full_name||'—'}</td><td>{row.reason||'—'}</td>
      <td>{{not_contacted:'تماس گرفته نشده',contacted:'تماس گرفته شد',no_answer:'بی‌پاسخ',waiting_patient:'در انتظار بیمار',confirmed:'تأیید شده',needs_follow_up:'نیاز به پیگیری'}[row.followup_status]}</td>
      <td>{{scheduled:'ثبت شده',confirmed:'تأیید شده',attended:'مراجعه کرده',no_show:'عدم مراجعه',cancelled:'لغو شده',rescheduled:'جابجا شده'}[row.status]}</td>{(can('appointments.update')||can('appointments.cancel'))&&<td><div className="flex gap-2">{can('appointments.update')&&!['cancelled','rescheduled','attended','no_show'].includes(row.status)&&<button type="button" className="record-button" disabled={appointmentBusy} onClick={()=>{setAppointmentError('');setAppointmentAction({row,kind:'edit'});}}><Pencil size={14}/>ویرایش</button>}{can('appointments.cancel')&&['scheduled','confirmed'].includes(row.status)&&<button type="button" className="record-button text-rose-500" disabled={appointmentBusy} onClick={()=>{setAppointmentError('');setAppointmentAction({row,kind:'cancel'});}}>لغو نوبت</button>}</div></td>}{can('appointments.print')&&<td><PatientPrint patientId={id} kind="appointment" id={row.id}/></td>}</tr>}/></>}
    {active==='payments'&&<RecordPaymentHistory key={id} patientId={id} patientName={fullName} grants={grants}
      ordinaryDebtRial={finance?.non_installment_debt_rial ?? (finance ? Math.max(0,finance.balance_rial-finance.installment_remaining_rial):undefined)}
      onRecorded={()=>{if(finance)void patientsApi.get(id).then(saved=>setRefreshedFinance({data:saved.financial_summary})).catch(()=>{});}}/>}
    {active==='documents'&&<div className="space-y-3">
      {can('patients.update')&&<PhysicalDocumentsPanel key={material?.version??patient.updated_at} values={physical} onSave={savePhysical}/>}
      {can('documents.read')&&<PatientDocumentsPanel id={id} canCreate={can('documents.create')}/>}
    </div>}
    {active==='history'&&<div className="space-y-4">{can('audit.read')&&<PatientChangePanel id={id}/>}<h3 className="font-bold">تاریخچه سازمان</h3><RecordList<HistoryRow> key={id+'organization'} load={loadOrganizationHistory} renderRow={(row,index)=><p key={index}>{row.organization_name} · {dateLabel(row.assigned_at)} تا {row.ended_at?dateLabel(row.ended_at):'اکنون'}</p>}/>{can('doctors.read')&&<><h3 className="font-bold">تاریخچه پزشک معالج</h3><RecordList<HistoryRow> key={id+'doctor'} load={loadDoctorHistory} renderRow={(row,index)=><p key={index}>{row.doctor_name} · {dateLabel(row.assigned_at)} تا {row.ended_at?dateLabel(row.ended_at):'اکنون'}</p>}/></>}</div>}
  </section>;
}

function isoDate(input:string){
  if(!/^\d{4}\/\d{1,2}\/\d{1,2}$/.test(toEnglishDigits(input.trim())))throw new RangeError();
  const [y,m,d]=toEnglishDigits(input.trim()).split('/').map(Number);
  const [gy,gm,gd]=jalaliToGregorian(y,m,d);
  return [gy,String(gm).padStart(2,'0'),String(gd).padStart(2,'0')].join('-');
}
export function PatientReferralsPanel({
  id, canCreate, canUpdate, canPrint, canSubmit = false, canRevert = false,
}: {
  id: string; canCreate: boolean; canUpdate: boolean; canPrint: boolean; canSubmit?: boolean; canRevert?: boolean;
}){
  const [editing,setEditing]=useState<ApiInsuranceReferral|null>(null);
  const [submission,setSubmission]=useState<ApiInsuranceReferral|null>(null);
  async function changeSubmission(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!submission || busy || (submission.is_sent ? !canRevert : !canSubmit)) return;
    const note = String(new FormData(event.currentTarget).get('note') ?? '').trim();
    setBusy(true);setError('');
    try {
      await insuranceApi.changeReferralSubmission(submission.id, submission.is_sent ? 'revert' : 'submit', note);
      setSubmission(null);setRevision(value => value + 1);
    } catch (reason) {
      setError(formatApiError(reason, 'تغییر وضعیت معرفی‌نامه ناموفق بود.'));
    } finally {setBusy(false);}
  }
  async function updateTerms(e:React.FormEvent<HTMLFormElement>){
    e.preventDefault();
    if(!canUpdate||busy||!editing)return;
    const form=new FormData(e.currentTarget);
    setBusy(true);setError('');
    try{
      await apiRequest('api/v1/insurance/referrals/'+encodeURIComponent(editing.id)+'/',{method:'PATCH',body:JSON.stringify({
        updated_at:editing.updated_at,franchise_percent:toEnglishDigits(String(form.get('percent'))).replace('٫','.')
      })});
      setEditing(null);setRevision(v=>v+1);
    }catch(cause){setError(formatApiError(cause,'ویرایش فرانشیز ناموفق بود.'));}
    finally{setBusy(false);}
  }
  const [revision,setRevision]=useState(0);
  const [insurers,setInsurers]=useState<ApiInsurer[]>([]);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [open,setOpen]=useState(false);
  useEffect(()=>{
    if(!open||!canCreate)return;
    let active=true;
    async function load(){
      const all:ApiInsurer[]=[];
      for(let page=1;active;page++){
        const result=await insuranceClaimsApi.listInsurers(page);
        all.push(...result.results);
        if(!result.next)break;
      }
      if(active)setInsurers(all);
    }
    void load().catch(()=>{if(active)setError('دریافت شرکت‌های بیمه ناموفق بود.');});
    return ()=>{active=false;};
  },[open,canCreate]);
  async function save(e:React.FormEvent<HTMLFormElement>){
    e.preventDefault();
    if(!canCreate||busy)return;
    const form=new FormData(e.currentTarget);
    const value=(key:string)=>toEnglishDigits(String(form.get(key)||'').trim());
    setBusy(true);setError('');
    try{
      const issued_on=isoDate(value('issued_on')),expires_at=isoDate(value('expires_at'));
      if(expires_at<issued_on){setError('پایان اعتبار پیش از تاریخ صدور است.');return;}
      await apiRequest('api/v1/insurance/referrals/',{method:'POST',body:JSON.stringify({
        patient_id:id,insurer_id:value('insurer'),referral_number:value('number'),issued_on,expires_at,
        franchise_percent:value('percent').replace('٫','.'),cap_amount_rial:value('cap')
      })});
      setOpen(false);setRevision(v=>v+1);
    }catch(cause){setError(cause instanceof RangeError?'تاریخ شمسی را بررسی کنید.':formatApiError(cause,'ثبت معرفی‌نامه ناموفق بود. تاریخ‌ها و مبالغ را بررسی کنید.'));}
    finally{setBusy(false);}
  }
  const loadReferrals=useCallback(async()=>({rows:await insuranceApi.listPatientReferrals(id),more:false}),[id]);
  const today=isoDate(getCurrentJalaliDate());
  return <section className="referrals space-y-3">
    <header className="flex items-center justify-between"><h3 className="font-bold">معرفی‌نامه‌های بیمه</h3>
    {canCreate&&<button type="button" className="record-button record-primary" disabled={busy} onClick={()=>{setEditing(null);setSubmission(null);setOpen(!open);setError('');}}>{open?'انصراف':'ایجاد معرفی‌نامه'}</button>}</header>
    {canUpdate&&editing&&<form key={editing.id} className={card} onSubmit={updateTerms}>
      <label>درصد فرانشیز برای خدمات جدید · {editing.referral_number}<input className={field} name="percent" required defaultValue={editing.franchise_percent}/></label>
      <button className={button} disabled={busy}>ذخیره فرانشیز</button>
      <button className="mx-4" type="button" disabled={busy} onClick={()=>setEditing(null)}>انصراف</button>
    </form>}
    {submission&&(submission.is_sent?canRevert:canSubmit)&&<form className={card} onSubmit={changeSubmission}>
      <p className="font-bold">{submission.is_sent?'بازگرداندن به وضعیت قابل ویرایش':'تأیید آماده‌سازی برای ارسال'} · {submission.referral_number}</p>
      <p className="text-sm">{submission.is_sent?'اگر معرفی‌نامه در یک صورت‌حساب ثبت شده باشد، امکان بازگرداندن آن وجود ندارد.':'معرفی‌نامه وارد صف صورت‌حساب می‌شود و افزودن یا ویرایش درمان‌های آن متوقف می‌شود. هیچ فایلی خودکار به بیمه ارسال نمی‌شود.'}</p>
      <label className="block">یادداشت (اختیاری)<input className={field} name="note" maxLength={250} disabled={busy}/></label>
      <button className={button} disabled={busy}>{submission.is_sent?'تأیید بازگرداندن':'تأیید و انتقال به صف'}</button>
      <button className="mx-4" type="button" disabled={busy} onClick={()=>{setSubmission(null);setError('');}}>انصراف</button>
    </form>}
    {canCreate&&open&&<form onSubmit={save} dir="rtl" className="rounded-2xl border border-[var(--border)] bg-[var(--surface-1)] p-4 text-[var(--text-primary)] sm:p-5">
      <div className="mb-4 flex items-start gap-3">
        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[var(--primary-soft)] text-[var(--primary-text)]"><ShieldCheck size={20} aria-hidden="true"/></span>
        <div><h4 className="text-base font-bold">ثبت معرفی‌نامه جدید</h4><p className="mt-1 text-xs text-[var(--text-muted)]">اطلاعات معرفی‌نامه همین بیمار را وارد کنید. تکمیل هر شش فیلد الزامی است.</p></div>
      </div>
      <fieldset disabled={busy} className="min-w-0 space-y-4 border-0 p-0 text-sm">
        <fieldset className="min-w-0 rounded-xl border border-[var(--border)] p-3 sm:p-4">
          <legend className="px-2 font-bold text-[var(--text-primary)]">اطلاعات بیمه</legend>
          <div className="grid gap-4 sm:grid-cols-2">
            <label className="flex min-w-0 flex-col gap-2 font-semibold">شرکت بیمه<select name="insurer" className="min-h-11 w-full rounded-lg border border-[var(--border)] bg-[var(--surface-2)] px-3 text-sm font-normal text-[var(--text-primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--primary)]" required><option value="">شرکت بیمه را انتخاب کنید</option>{insurers.map(i=><option key={i.id} value={i.id}>{i.name}</option>)}</select></label>
            <label className="flex min-w-0 flex-col gap-2 font-semibold">شماره معرفی‌نامه<input name="number" className="min-h-11 w-full rounded-lg border border-[var(--border)] bg-[var(--surface-2)] px-3 text-sm font-normal text-[var(--text-primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--primary)]" placeholder="شماره درج‌شده روی معرفی‌نامه" maxLength={64} required/></label>
          </div>
        </fieldset>
        <fieldset className="min-w-0 rounded-xl border border-[var(--border)] p-3 sm:p-4">
          <legend className="px-2 font-bold text-[var(--text-primary)]">بازه اعتبار معرفی‌نامه</legend>
          <div className="grid gap-4 sm:grid-cols-2">
            <label className="flex min-w-0 flex-col gap-2 font-semibold">تاریخ صدور شمسی<input name="issued_on" className="min-h-11 w-full rounded-lg border border-[var(--border)] bg-[var(--surface-2)] px-3 text-sm font-normal text-[var(--text-primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--primary)]" dir="ltr" placeholder="۱۴۰۵/۰۱/۰۱" required/></label>
            <label className="flex min-w-0 flex-col gap-2 font-semibold">پایان اعتبار شمسی<input name="expires_at" className="min-h-11 w-full rounded-lg border border-[var(--border)] bg-[var(--surface-2)] px-3 text-sm font-normal text-[var(--text-primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--primary)]" dir="ltr" placeholder="۱۴۰۵/۰۱/۳۱" required/></label>
          </div>
          <p className="mt-2 text-xs text-[var(--text-muted)]">تاریخ‌ها را به شکل سال/ماه/روز شمسی وارد کنید. پایان اعتبار نباید قبل از صدور باشد.</p>
        </fieldset>
        <fieldset className="min-w-0 rounded-xl border border-[var(--border)] p-3 sm:p-4">
          <legend className="px-2 font-bold text-[var(--text-primary)]">شرایط مالی بیمه</legend>
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-2"><label className="flex min-w-0 flex-col gap-2 font-semibold">درصد فرانشیز<input name="percent" className="min-h-11 w-full rounded-lg border border-[var(--border)] bg-[var(--surface-2)] px-3 text-sm font-normal text-[var(--text-primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--primary)]" inputMode="decimal" placeholder="مثلاً ۳۰" required/></label><p className="text-xs text-[var(--text-muted)]">درصد سهم بیمار طبق معرفی‌نامه.</p></div>
            <div className="space-y-2"><label className="flex min-w-0 flex-col gap-2 font-semibold">سقف تعهد (ریال)<CurrencyInput name="cap" className="min-h-11 w-full rounded-lg border border-[var(--border)] bg-[var(--surface-2)] px-3 text-sm font-normal text-[var(--text-primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--primary)]" placeholder="مثلاً 10,000,000" required/></label><p className="text-xs text-[var(--text-muted)]">حداکثر مبلغ تعهد بیمه به ریال؛ نه تومان.</p></div>
          </div>
        </fieldset>
      </fieldset>
      {error&&<p role="alert" className="mt-4 rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-sm text-[var(--text-primary)]">{error}</p>}
      <div className="mt-4 flex flex-wrap items-center justify-end gap-2 border-t border-[var(--border)] pt-4">
        <button type="button" className="record-button" disabled={busy} onClick={()=>{setOpen(false);setError('');}}>انصراف</button>
        <button type="submit" className="record-button record-primary" disabled={busy||!insurers.length}>{busy?'در حال ثبت…':'ثبت معرفی‌نامه'}</button>
      </div>
    </form>}
    {error&&!open&&<p role="alert">{error}</p>}
    <RecordList<ApiInsuranceReferral> key={revision} columns={['شرکت','شماره','صدور','انقضا','فرانشیز','سقف (ریال)','مانده (ریال)','وضعیت',...(canPrint||canUpdate||canSubmit||canRevert?['عملیات']:[])]}
      load={loadReferrals}
      renderRow={r=>{
        const days=r.expiry_date?(Date.parse(r.expiry_date)-Date.parse(today))/86400000:Infinity;
        return <tr key={r.id}><td>{r.insurer_name}</td><td>{r.referral_number}</td><td>{dateLabel(r.issued_on)}</td><td>{dateLabel(r.expiry_date)}</td>
          <td>{toPersianDigits(r.franchise_percent)}٪</td><td>{formatRial(r.cap_amount_rial)}</td><td>{formatRial(r.remaining_cap_rial)}</td>
          <td><span className={days<0?'text-rose-500':days<=10?'bg-amber-100 text-amber-950 rounded px-2':'text-[#B9B8C8]'}>{r.is_sent?'آمادهٔ صورت‌حساب':days<0?'منقضی':r.issued_on&&r.issued_on>today?'در انتظار شروع':days<=10?'انقضا تا '+toPersianDigits(days)+' روز دیگر':r.available_for_service?'قابل استفاده':'غیرفعال'}</span>
          {r.alerts.includes('created_20_days')&&<small className="block">۲۰ روز از ثبت گذشته است</small>}</td>
          {(canPrint||canUpdate||canSubmit||canRevert)&&<td>
            {canUpdate&&!r.is_sent&&<button type="button" className="px-2" disabled={busy} onClick={()=>{setOpen(false);setSubmission(null);setError('');setEditing(r);}}>ویرایش فرانشیز</button>}
            {(r.is_sent?canRevert:canSubmit)&&<button type="button" className="px-2" disabled={busy} onClick={()=>{setOpen(false);setEditing(null);setError('');setSubmission(r);}}>{r.is_sent?'بازگرداندن برای ویرایش':'آماده‌سازی برای ارسال'}</button>}
            {canPrint&&<PatientPrint patientId={id} kind="referral" id={r.id}/>}
          </td>}</tr>;
      }}/>
  </section>;
}
