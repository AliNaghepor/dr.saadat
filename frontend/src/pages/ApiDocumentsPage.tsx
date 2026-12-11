import { useEffect, useState } from 'react';
import { patientsApi, type ApiPatient } from '../api/patients';
import { appointmentsApi } from '../api/appointments';
import { financeOperationsApi, patientFinanceApi } from '../api/finance';
import { insuranceApi } from '../api/insurance';
import { formatApiError } from '../api/client';
import { useClinic } from '../context/ClinicContext';
import { formatRial, toPersianDigits } from '../utils/jalali';
import { PatientPrint } from './PatientPrint';

type Kind = 'patient' | 'payment' | 'zero_receipt' | 'appointment' | 'referral';
type DocumentRow = { id: string; label: string };
const kinds: Array<{kind:Kind;label:string;grants:string[]}> = [
  {kind:'patient',label:'مشخصات پرونده',grants:['patients.print']},
  {kind:'payment',label:'رسید پرداخت',grants:['finance.patient_payment.view','finance.patient_payment.print']},
  {kind:'zero_receipt',label:'رسید صفر',grants:['finance.view_zero_receipt','finance.patient_payment.print']},
  {kind:'appointment',label:'برگه نوبت',grants:['appointments.read','appointments.print']},
  {kind:'referral',label:'معرفی‌نامه بیمه',grants:['insurance.referrals.read','insurance.referrals.print']},
];
const field='rounded-lg border border-[#3D4050] bg-[#171821] p-2 text-sm text-[#F4F3F8]';
const button='rounded-lg bg-[#8B5CF6] px-4 py-2 text-sm text-white disabled:opacity-40';
const dateLabel=(value:string)=>new Intl.DateTimeFormat('fa-IR',{calendar:'persian',timeZone:'Asia/Tehran',dateStyle:'short'}).format(new Date(value.length===10?value+'T12:00:00Z':value));

export function ApiDocumentsPage(){
  const {currentUser}=useClinic();
  const grants=currentUser?.apiPermissionCodes??[];
  const available=kinds.filter(entry=>grants.includes('patients.read')&&entry.grants.every(code=>grants.includes(code)));
  const [chosen,setChosen]=useState<Kind>('patient');
  const kind=available.some(entry=>entry.kind===chosen)?chosen:available[0]?.kind;
  const [query,setQuery]=useState('');
  const [search,setSearch]=useState('');
  const [page,setPage]=useState(1);
  const [patients,setPatients]=useState<ApiPatient[]>([]);
  const [patientMore,setPatientMore]=useState(false);
  const [patient,setPatient]=useState<ApiPatient|null>(null);
  const [patientLoading,setPatientLoading]=useState(false);
  const [patientError,setPatientError]=useState('');
  const [requested,setRequested]=useState(false);
  const [docPage,setDocPage]=useState(1);
  const [rows,setRows]=useState<DocumentRow[]>([]);
  const [docMore,setDocMore]=useState(false);
  const [docLoading,setDocLoading]=useState(false);
  const [docError,setDocError]=useState('');
  const [loaded,setLoaded]=useState('');
  const [revision,setRevision]=useState(0);
  const canRead=Boolean(kind);
  const patientId=patient?.id;
  useEffect(()=>{
    if(!canRead||!requested)return;
    let active=true;
    setPatientLoading(true);setPatientError('');setPatients([]);
    patientsApi.list({q:search,page,page_size:20}).then(result=>{
      if(active){setPatients(result.results);setPatientMore(Boolean(result.next));}
    }).catch(cause=>{if(active)setPatientError(formatApiError(cause,'دریافت پرونده‌ها ناموفق بود.'));})
      .finally(()=>{if(active)setPatientLoading(false);});
    return()=>{active=false;};
  },[canRead,requested,search,page]);
  useEffect(()=>{
    if(!kind||!patientId||kind==='patient')return;
    let active=true;
    setRows([]);setLoaded('');setDocMore(false);setDocLoading(true);setDocError('');
    void(async()=>{
      try{
        let result:DocumentRow[]=[];
        let more=false;
        if(kind==='payment'){
          const response=await financeOperationsApi.listPatientPayments({patient_id:patientId,limit:20,offset:(docPage-1)*20});
          result=response.results.filter(row=>row.patient_id===patientId).map(row=>({id:row.ledger_entry_id,label:dateLabel(row.created_at)+' · '+formatRial(row.amount_rial)+' ریال'}));
          more=response.next_offset!==null;
        }else if(kind==='zero_receipt'){
          const response=await patientFinanceApi.listZeroReceipts(patientId,docPage);
          result=response.results.map(row=>({id:row.id,label:dateLabel(row.created_at)+' · '+row.reason}));more=Boolean(response.next);
        }else if(kind==='appointment'){
          const response=await appointmentsApi.list({patient_id:patientId,page:docPage,page_size:20});
          result=response.results.filter(row=>row.patient_id===patientId).map(row=>({id:row.id,label:dateLabel(row.appointment_date)+' · '+toPersianDigits(row.start_time.slice(0,5))+' · '+(row.doctor?.full_name??'')}));
          more=Boolean(response.next);
        }else{
          const response=await insuranceApi.listPatientReferrals(patientId);
          const scoped=response.filter(row=>row.patient_id===patientId);
          result=scoped.slice((docPage-1)*20,docPage*20).map(row=>({id:row.id,label:row.insurer_name+' · '+row.referral_number}));
          more=scoped.length>docPage*20;
        }
        if(active){setRows(result);setDocMore(more);setLoaded(patientId+':'+kind);}
      }catch(cause){if(active)setDocError(formatApiError(cause,'دریافت اسناد ناموفق بود.'));}
      finally{if(active)setDocLoading(false);}
    })();
    return()=>{active=false;};
  },[kind,patientId,docPage,revision]);
  if(!kind)return <p role="alert">مجوز مشاهده و چاپ اسناد برای این حساب فعال نیست.</p>;
  return <section className="space-y-4" dir="rtl">
    <h2 className="text-lg font-bold">اسناد و چاپ</h2>
    <p className="text-sm">فقط اسناد مجاز یک پرونده انتخابی نمایش داده می‌شوند. نسخه چاپی از سرور دریافت می‌شود.</p>
    <form className="flex flex-wrap gap-2" onSubmit={event=>{event.preventDefault();setSearch(query.trim());setPage(1);setRequested(true);setPatient(null);setDocPage(1);}}>
      <label className="flex items-center gap-2">جستجوی بیمار<input className={field} type="search" value={query} onChange={event=>setQuery(event.target.value)} placeholder="نام، شماره پرونده، کد ملی"/></label>
      <button className={button} disabled={patientLoading}>جستجو</button>
    </form>
    {patientError&&<p role="alert">{patientError}</p>}
    {patientLoading&&<p role="status">در حال دریافت پرونده‌ها…</p>}
    {requested&&!patientLoading&&!patientError&&!patients.length&&<p>پرونده‌ای یافت نشد.</p>}
    {patients.length>0&&<div className="space-y-2 rounded-xl border p-3">{patients.map(row=><button type="button" className={'block w-full rounded-lg border p-2 text-right '+(patientId===row.id?'border-[#8B5CF6]':'')} key={row.id} onClick={()=>{setPatient(row);setDocPage(1);}}>{row.first_name} {row.last_name} · پرونده {toPersianDigits(row.file_number)}</button>)}<div className="flex gap-3"><button type="button" disabled={page===1||patientLoading} onClick={()=>setPage(value=>value-1)}>قبلی</button><span>صفحه {toPersianDigits(page)}</span><button type="button" disabled={!patientMore||patientLoading} onClick={()=>setPage(value=>value+1)}>بعدی</button></div></div>}
    {patient&&<div className="space-y-3 rounded-xl border p-4">
      <h3 className="font-bold">{patient.first_name} {patient.last_name}</h3>
      <nav className="flex flex-wrap gap-2" aria-label="نوع سند">{available.map(entry=><button key={entry.kind} type="button" aria-current={kind===entry.kind?'page':undefined} className={kind===entry.kind?button:'rounded-lg border px-3 py-2 text-sm'} onClick={()=>{setChosen(entry.kind);setDocPage(1);}}>{entry.label}</button>)}</nav>
      {kind==='patient'?<PatientPrint patientId={patient.id} kind="patient"/>:<>
        <button type="button" className="underline" disabled={docLoading} onClick={()=>setRevision(value=>value+1)}>تازه‌سازی اسناد</button>
        {docLoading&&<p role="status">در حال دریافت اسناد…</p>}
        {docError&&<p role="alert">{docError}</p>}
        {!docLoading&&!docError&&loaded===patient.id+':'+kind&&!rows.length&&<p>سندی برای نمایش وجود ندارد.</p>}
        {loaded===patient.id+':'+kind&&rows.map(row=><div className="flex items-center justify-between gap-3 border-b py-2" key={row.id}><span>{row.label}</span><PatientPrint patientId={patient.id} kind={kind} id={row.id}/></div>)}
        <footer className="flex gap-3"><button type="button" disabled={docLoading||docPage===1} onClick={()=>setDocPage(value=>value-1)}>قبلی</button><span>صفحه {toPersianDigits(docPage)}</span><button type="button" disabled={docLoading||!docMore} onClick={()=>setDocPage(value=>value+1)}>بعدی</button></footer>
      </>}
    </div>}
  </section>;
}
