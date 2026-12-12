import { CurrencyInput } from '../components/common/CurrencyInput';
import React, { useCallback, useEffect, useState } from 'react';
import { PatientPrint } from './PatientPrint';
import { RecordMedicalEditor } from './RecordMedicalEditor';
import { RecordTreatmentHistory } from './RecordTreatmentHistory';
import { RecordPaymentHistory } from './RecordPaymentHistory';
import { canReadRecordPayments } from '../utils/recordPaymentPermissions';
import { medicalTextGroups } from '../utils/patientMedicalText';
import { ArrowRight, UserRound, Pencil, FileText, Wallet, Coins, CalendarDays, ClipboardList, CreditCard, ShieldCheck, History, Home, Users as UsersIcon, IdCard, Pill, HeartPulse, Image, Phone, BriefcaseMedical } from 'lucide-react';
import { patientsApi, patientOptionsApi, type ApiPatient, type ApiPatientMedical, type PatientMedicalWriteInput, type PatientOption } from '../api/patients';
import { appointmentsApi, type ApiAppointment } from '../api/appointments';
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
type MedicalDraft={confirmed_absent:string[];has_opg:boolean;allergies:NonNullable<PatientMedicalWriteInput['allergies']>;conditions:NonNullable<PatientMedicalWriteInput['conditions']>;medications:NonNullable<PatientMedicalWriteInput['medications']>};
function toMedicalDraft(data:ApiPatientMedical):MedicalDraft {
  return {confirmed_absent:data.confirmed_absent||[],has_opg:data.has_opg,
    allergies:data.allergies.map(({substance,reaction,severity,notes})=>({substance,reaction,severity,notes})),
    conditions:data.conditions.map(({name,description,diagnosed_on})=>({name,description,diagnosed_on})),
    medications:data.medications.map(({name,dose,frequency,notes})=>({name,dose,frequency,notes}))};
}
function MedicalPanel({id,canEdit}:{id:string;canEdit:boolean}) {
  const [version,setVersion]=useState<string>();
  const [draft,setDraft]=useState<MedicalDraft|null>(null);
  const [editing,setEditing]=useState(false);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [notice,setNotice]=useState('');
  const [revision,setRevision]=useState(0);
  useEffect(()=>{let active=true;setDraft(null);setError('');
    void patientsApi.getMedical(id).then(data=>{if(active){setVersion(data.version);setDraft(toMedicalDraft(data));}}).catch(cause=>{if(active)setError(formatApiError(cause,'دریافت سوابق پزشکی ناموفق بود.'));});
    return ()=>{active=false;};
  },[id,revision]);
  async function save(input:PatientMedicalWriteInput){
    if(!draft||!canEdit||busy)return;
    setBusy(true);setError('');setNotice('');
    try{const saved=await patientsApi.updateMedical(id,input,version);setVersion(saved.version);setDraft(toMedicalDraft(saved));setEditing(false);setNotice('سوابق پزشکی ذخیره شد.');}
    catch(cause){setError(formatApiError(cause,'ذخیره سوابق پزشکی ناموفق بود.'));}
    finally{setBusy(false);}
  }
  if(!draft)return <section className={card}>{error?<p role="alert">{error} <button onClick={()=>setRevision(v=>v+1)} className="underline">تلاش مجدد</button></p>:<p role="status">در حال دریافت سوابق پزشکی…</p>}</section>;
  if(!editing) {
    const display = [
      {label:medicalTextGroups[0].label,key:'allergies',icon:Pill,names:draft.allergies.map(v=>v.substance)},
      {label:medicalTextGroups[1].label,key:'conditions',icon:HeartPulse,names:draft.conditions.map(v=>v.name)},
      {label:medicalTextGroups[2].label,key:'medications',icon:Pill,names:draft.medications.map(v=>v.name)},
    ];
    return <section className={card+' record-medical'}>
      <header><h3><ClipboardList size={18}/>سوابق پزشکی بیمار</h3>{canEdit&&<button type="button" className="record-button" onClick={()=>{setEditing(true);setNotice('');}}>ویرایش سوابق</button>}</header>
      {notice&&<p role="status">{notice}</p>}
      <dl>{display.map(({label,key,icon:Icon,names})=><div key={key}><dt><Icon size={16}/>{label}</dt><dd className={names.length?'record-medical-present':undefined}>{names.length?names.join('، '):draft.confirmed_absent.includes(key)?'ندارد (طبق اظهار بیمار)':'ثبت نشده'}</dd></div>)}
      <div><dt><Image size={16}/>وضعیت تصویر OPG</dt><dd className={draft.has_opg?'record-positive':undefined}>{draft.has_opg?'تصویر OPG تحویل شده است':'تحویل تصویر ثبت نشده'}</dd></div></dl>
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
  const [revision,setRevision]=useState(0);
  const [file,setFile]=useState<File|null>(null);
  const [category,setCategory]=useState('other');
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [notice,setNotice]=useState('');
  const loadDocuments=useCallback(async (page:number)=>{const r=await apiRequest<{results:DocumentRow[];next:string|null}>('api/v1/patients/'+encodeURIComponent(id)+'/documents/?page_size=20&page='+page);return {rows:r.results,more:Boolean(r.next)};},[id]);
  async function upload(){if(!canCreate||!file||busy)return;setBusy(true);setError('');setNotice('');
    try{const body=new FormData();body.set('file',file);body.set('category',category);body.set('source_type','patient');await apiRequest('api/v1/patients/'+encodeURIComponent(id)+'/documents/',{method:'POST',body});setFile(null);setNotice('سند ثبت شد.');setRevision(v=>v+1);}
    catch(cause){setError(formatApiError(cause,'ثبت سند ناموفق بود.'));}
    finally{setBusy(false);}
  }
  return <div className="space-y-4">{canCreate&&<section className={card}><h3 className="font-bold">افزودن سند به پرونده</h3><select aria-label="نوع سند" value={category} onChange={event=>setCategory(event.target.value)} disabled={busy} className={field}><option value="other">سایر</option><option value="radiograph">رادیوگرافی</option><option value="clinical_photo">تصویر بالینی</option><option value="consent">رضایت‌نامه</option></select><input key={revision} aria-label="فایل سند" type="file" disabled={busy} onChange={event=>setFile(event.target.files?.[0]||null)}/><button disabled={!file||busy} onClick={()=>void upload()} className={button}>ثبت سند</button>{error&&<p role="alert">{error}</p>}{notice&&<p role="status">{notice}</p>}</section>}
  <RecordList<DocumentRow> key={revision} load={loadDocuments} renderRow={row=><div key={row.id} className="flex flex-wrap items-center justify-between gap-2 border-b border-[#3D4050] pb-3"><span><FileText size={15} className="inline ml-2"/>{row.original_filename}</span><span className="text-xs">{dateLabel(row.uploaded_at)} · {toPersianDigits(row.size_bytes)} بایت · {row.scan_status==='clean'?'اسکن پاک':'اسکن نشده'}</span></div>}/></div>;
}
export function PatientRecordWorkspace({patient,grants,tab,onTab,onBack,onEdit,notice,error}:Props) {
  const can=(permission:string)=>grants.includes(permission);
  const id=patient.id;
  const loadAppointments=useCallback(async (page:number)=>{const r=await appointmentsApi.list({patient_id:id,page,page_size:20});return {rows:r.results,more:!!r.next};},[id]);
  const loadOrganizationHistory=useCallback(async()=>({rows:await apiRequest<HistoryRow[]>('api/v1/patients/'+encodeURIComponent(id)+'/organization-history/'),more:false}),[id]);
  const loadDoctorHistory=useCallback(async()=>({rows:await apiRequest<HistoryRow[]>('api/v1/patients/'+encodeURIComponent(id)+'/primary-doctor-history/'),more:false}),[id]);
  const [options,setOptions]=useState<PatientOption[]>([]);
  useEffect(()=>{let active=true;void patientOptionsApi.list(false).then(data=>{if(active)setOptions(data);}).catch(()=>{});return()=>{active=false;};},[id]);
  const option=(category:string,value:string)=>options.find(x=>x.category===category&&x.value===value)?.label||value||'—';
  const tabs:Array<{key:Exclude<PatientRecordTab,'dental'>;name:string;allowed:boolean}>=[
    {key:'summary',name:'خلاصه و وضعیت سلامت',allowed:true},
    {key:'appointments',name:'نوبت‌ها',allowed:can('appointments.read')},
    {key:'treatments',name:'سوابق درمان',allowed:can('treatments.read')},{key:'payments',name:'سوابق پرداخت',allowed:canReadRecordPayments(grants)},
    {key:'insurance',name:'معرفی‌نامه‌ها',allowed:can('insurance.referrals.read')},
    {key:'documents',name:'اسناد',allowed:can('documents.read')},{key:'history',name:'تاریخچه انتساب',allowed:true}];
  const requested=tab==='installments'||tab==='adjustments'?'payments':tab;
  const active=tabs.some(x=>x.key===requested&&x.allowed)?requested:'summary';
  const recordNavTabs=tabs.filter(x=>x.key!=='insurance'&&x.allowed);
  const finance=(can('finance.patient_summary.read')||can('finance.reports'))?patient.financial_summary:undefined;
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
        <div className={hasCredit ? "record-credit" : undefined}><Wallet size={19}/><span>{hasCredit ? "بستانکاری بیمار" : "بدهی بیمار"}</span><strong>{formatRial(hasCredit ? credit : Math.max(0,finance.balance_rial))}</strong><small>ریال</small></div>
        <div><Coins size={19}/><span>مانده اقساط</span><strong>{formatRial(finance.installment_remaining_rial)}</strong><small>ریال</small></div>
      </div>}
      <span className="record-reference-tooth" aria-hidden="true"/>
    </header>
    <nav data-nav="record" aria-label="بخش‌های پرونده" className="record-tabs">{recordNavTabs.map(item=>{const Icon=tabIcons[item.key];return <button type="button" key={item.key}
      aria-current={active===item.key?'page':undefined} onClick={()=>onTab(item.key)}><Icon aria-hidden="true" size={16}/>{item.name}</button>;})}</nav>
    {notice&&<p role="status" className="text-emerald-500">{notice}</p>}
    {error&&<p role="alert" className="text-rose-500">{error}</p>}
    {active==='summary'&&<>
      <div className="record-columns" data-medical={can('clinical.confidential.read')}>
        <section className={card+' record-general'}><header><h3><IdCard size={18}/>مشخصات عمومی پرونده</h3></header>
          <dl>{values.map(([label,value,ltr],index)=>{const Icon=fieldIcons[index];return <div key={label}><dt><Icon aria-hidden="true" size={14}/>{label}</dt><dd><bdi dir={ltr?'ltr':undefined}>{value||'—'}</bdi></dd></div>;})}</dl>
        </section>
        {can('clinical.confidential.read')&&<MedicalPanel id={id} canEdit={can('patients.update')}/>}
      </div>
      {can('insurance.referrals.read')&&<div className="record-referrals"><PatientReferralsPanel id={id} canPrint={can('insurance.referrals.print')} canUpdate={false} canCreate={can('insurance.referrals.create')&&can('insurance.insurers.read')}/></div>}
      {finance&&(finance.installment_reconciliation_gap_rial ?? Math.max(0,finance.installment_remaining_rial-Math.max(0,finance.balance_rial)))>0&&<p role="alert">اختلاف بدهی و مانده اقساط نیازمند بررسی است.</p>}
    </>}
    {active==='insurance'&&<PatientReferralsPanel id={id} canPrint={can('insurance.referrals.print')} canUpdate={false} canCreate={false}/>}
    {active==='treatments'&&<RecordTreatmentHistory key={id} patientId={id}/>}
    {active==='appointments'&&<RecordList<ApiAppointment> columns={['تاریخ','ساعت','پزشک','علت مراجعه','پیگیری','وضعیت',...(can('appointments.print')?['چاپ']:[])]} key={id+'appointments'} load={loadAppointments} renderRow={row=>
      <tr key={row.id}><td>{dateLabel(row.appointment_date)}</td><td>{toPersianDigits(row.start_time.slice(0,5))}</td>
      <td>{row.doctor?.full_name||'—'}</td><td>{row.reason||'—'}</td>
      <td>{{not_contacted:'تماس گرفته نشده',contacted:'تماس گرفته شد',no_answer:'بی‌پاسخ',waiting_patient:'در انتظار بیمار',confirmed:'تأیید شده',needs_follow_up:'نیاز به پیگیری'}[row.followup_status]}</td>
      <td>{{scheduled:'ثبت شده',confirmed:'تأیید شده',attended:'مراجعه کرده',no_show:'عدم مراجعه',cancelled:'لغو شده',rescheduled:'جابجا شده'}[row.status]}</td>{can('appointments.print')&&<td><PatientPrint patientId={id} kind="appointment" id={row.id}/></td>}</tr>}/>}
    {active==='payments'&&<RecordPaymentHistory key={id} patientId={id} grants={grants}/>}
    {active==='documents'&&<PatientDocumentsPanel id={id} canCreate={false}/>}
    {active==='history'&&<div className="space-y-4"><h3 className="font-bold">تاریخچه سازمان</h3><RecordList<HistoryRow> key={id+'organization'} load={loadOrganizationHistory} renderRow={(row,index)=><p key={index}>{row.organization_name} · {dateLabel(row.assigned_at)} تا {row.ended_at?dateLabel(row.ended_at):'اکنون'}</p>}/>{can('doctors.read')&&<><h3 className="font-bold">تاریخچه پزشک معالج</h3><RecordList<HistoryRow> key={id+'doctor'} load={loadDoctorHistory} renderRow={(row,index)=><p key={index}>{row.doctor_name} · {dateLabel(row.assigned_at)} تا {row.ended_at?dateLabel(row.ended_at):'اکنون'}</p>}/></>}</div>}
  </section>;
}

function isoDate(input:string){
  if(!/^\d{4}\/\d{1,2}\/\d{1,2}$/.test(toEnglishDigits(input.trim())))throw new RangeError();
  const [y,m,d]=toEnglishDigits(input.trim()).split('/').map(Number);
  const [gy,gm,gd]=jalaliToGregorian(y,m,d);
  return [gy,String(gm).padStart(2,'0'),String(gd).padStart(2,'0')].join('-');
}
export function PatientReferralsPanel({id,canCreate,canUpdate,canPrint}:{id:string;canCreate:boolean;canUpdate:boolean;canPrint:boolean}){
  const [editing,setEditing]=useState<ApiInsuranceReferral|null>(null);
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
    {canCreate&&<button type="button" className="record-button record-primary" disabled={busy} onClick={()=>{setEditing(null);setOpen(!open);setError('');}}>{open?'انصراف':'ایجاد معرفی‌نامه'}</button>}</header>
    {canUpdate&&editing&&<form key={editing.id} className={card} onSubmit={updateTerms}>
      <label>درصد فرانشیز برای خدمات جدید · {editing.referral_number}<input className={field} name="percent" required defaultValue={editing.franchise_percent}/></label>
      <button className={button} disabled={busy}>ذخیره فرانشیز</button>
      <button className="mx-4" type="button" disabled={busy} onClick={()=>setEditing(null)}>انصراف</button>
    </form>}
    {canCreate&&open&&<form onSubmit={save} className={card}><fieldset disabled={busy} className="grid sm:grid-cols-2 lg:grid-cols-3 gap-3 text-sm">
      <label>شرکت بیمه<select name="insurer" className={field} required><option value="">انتخاب کنید</option>{insurers.map(i=><option key={i.id} value={i.id}>{i.name}</option>)}</select></label>
      <label>شماره معرفی‌نامه<input name="number" className={field} maxLength={64} required/></label>
      <label>تاریخ صدور شمسی<input name="issued_on" className={field} dir="ltr" placeholder="۱۴۰۵/۰۱/۰۱" required/></label>
      <label>پایان اعتبار شمسی<input name="expires_at" className={field} dir="ltr" placeholder="۱۴۰۵/۰۱/۳۱" required/></label>
      <label>درصد فرانشیز<input name="percent" className={field} inputMode="decimal" required/></label>
      <label>سقف تعهد (ریال)<CurrencyInput name="cap" className={field} required/></label>
    </fieldset><button className={button} disabled={busy||!insurers.length}>{busy?'در حال ثبت…':'ثبت معرفی‌نامه'}</button></form>}
    {error&&<p role="alert">{error}</p>}
    <RecordList<ApiInsuranceReferral> key={revision} columns={['شرکت','شماره','صدور','انقضا','فرانشیز','سقف (ریال)','مانده (ریال)','وضعیت',...(canPrint||canUpdate?['عملیات']:[])]}
      load={loadReferrals}
      renderRow={r=>{
        const days=r.expiry_date?(Date.parse(r.expiry_date)-Date.parse(today))/86400000:Infinity;
        return <tr key={r.id}><td>{r.insurer_name}</td><td>{r.referral_number}</td><td>{dateLabel(r.issued_on)}</td><td>{dateLabel(r.expiry_date)}</td>
          <td>{toPersianDigits(r.franchise_percent)}٪</td><td>{formatRial(r.cap_amount_rial)}</td><td>{formatRial(r.remaining_cap_rial)}</td>
          <td><span className={days<0?'text-rose-500':days<=10?'bg-amber-100 text-amber-950 rounded px-2':'text-[#B9B8C8]'}>{days<0?'منقضی':r.is_sent?'ارسال شده':r.issued_on&&r.issued_on>today?'در انتظار شروع':days<=10?'انقضا تا '+toPersianDigits(days)+' روز دیگر':r.available_for_service?'قابل استفاده':'غیرفعال'}</span>
          {r.alerts.includes('created_20_days')&&<small className="block">۲۰ روز از ثبت گذشته است</small>}</td>
          {(canPrint||canUpdate)&&<td>{canUpdate&&!r.is_sent&&<button className="px-2" disabled={busy} onClick={()=>{setOpen(false);setError('');setEditing(r);}}>ویرایش فرانشیز</button>}{canPrint&&<PatientPrint patientId={id} kind="referral" id={r.id}/>}</td>}</tr>;
      }}/>
  </section>;
}
