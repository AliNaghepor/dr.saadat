import { useEffect, useState } from 'react';
import { FileText, Printer, UserRound } from 'lucide-react';
import type { ApiPatient } from '../api/patients';
import { appointmentsApi } from '../api/appointments';
import { financeOperationsApi } from '../api/finance';
import { insuranceApi } from '../api/insurance';
import { treatmentsApi } from '../api/treatments';
import { apiRequest, formatApiError } from '../api/client';
import type { ClinicProfile } from '../api/settings';
import { useClinic } from '../context/ClinicContext';
import { formatRial, toPersianDigits } from '../utils/jalali';
import { PatientDocumentsPanel } from './PatientRecordWorkspace';
import { useApiLicenseStatus } from '../components/auth/ApiLicenseActivation';
import { PatientQuickPicker } from '../components/common/PatientQuickPicker';
import { ReviewWorkspaceHeader, ReviewWorkspaceNav } from './ReportsDocumentsLayout';
import { ApiInsuranceBatchRegister } from './ApiInsuranceBatchRegister';
import { PrintWorkspace, workspaceButton, workspaceCard } from './ReferenceWorkspaceUi';
import { workspaceDate as date } from './workspaceDate';

type PatientKind='patient'|'payment'|'appointment'|'referral'|'treatment';
type Kind=PatientKind|'insurance_list'|'attachments';
type Row={id:string;label:string};
type Sheet={clinic:ClinicProfile;rows:Record<string,string>};
type Treatment={date:string;name:string;doctor:string;price:string};

const templates: {id:Kind;label:string;grants:string[]}[]=[
  {id:'treatment',label:'برگه سوابق درمان',grants:['patients.print','treatments.read']},
  {id:'referral',label:'فرم رسمی بیمه (معرفی‌نامه)',grants:['insurance.referrals.read','insurance.referrals.print']},
  {id:'insurance_list',label:'گزارش ارسال‌های بیمه',grants:['insurance.claims.read']},
  {id:'appointment',label:'کارت یادآوری نوبت بیمار',grants:['appointments.read','appointments.print']},
  {id:'patient',label:'مشخصات پرونده',grants:['patients.print']},
  {id:'payment',label:'رسید پرداخت',grants:['finance.patient_payment.view','finance.patient_payment.print']},
  {id:'attachments',label:'پیوست‌های پرونده',grants:['documents.read']},
];

function DocumentPreview({patient,kind,target,title,page,onPage}:{patient:ApiPatient;kind:PatientKind;target?:string;title:string;page:number;onPage?:(page:number)=>void}){
  const [detail,setDetail]=useState<{sheet:Sheet;treatments:Treatment[];more:boolean}>();
  const [error,setError]=useState('');
  const [revision,setRevision]=useState(0);
  useEffect(()=>{
    let active=true;
    const params=new URLSearchParams({kind:kind==='treatment'?'patient':kind,...(target?{id:target}:{})});
    const sheet=apiRequest<Sheet>('api/v1/patients/'+encodeURIComponent(patient.id)+'/print/?'+params);
    const treatment=kind==='treatment'?treatmentsApi.listSessions({patient_id:patient.id,page,page_size:20}):Promise.resolve(null);
    void Promise.all([sheet,treatment]).then(([sheet,result])=>{
      if(!active)return;
      const treatments=(result?.results??[]).filter(row=>row.patient_id===patient.id).flatMap(row=>row.items.map(item=>({
        date:date(row.session_date),name:item.treatment_name_snapshot||'—',doctor:item.doctor_name||'—',
        price:/^\d+(?:\.0+)?$/.test(item.treatment_price_snapshot)&&Number.isSafeInteger(Number(item.treatment_price_snapshot))?formatRial(Number(item.treatment_price_snapshot)):'—',
      })));
      setDetail({sheet,treatments,more:Boolean(result?.next)});
    }).catch(cause=>{if(active)setError(formatApiError(cause,'آماده‌سازی پیش‌نمایش سند ناموفق بود.'));});
    return()=>{active=false;};
  },[patient.id,kind,target,page,revision]);
  if(error)return <p role="alert">{error} <button type="button" className={workspaceButton} onClick={()=>{setError('');setRevision(n=>n+1);}}>تلاش دوباره</button></p>;
  if(!detail)return <p role="status">در حال آماده‌سازی پیش‌نمایش…</p>;
  const {sheet,treatments,more}=detail;
  return <section className="space-y-3">
    <div className="flex flex-wrap items-center justify-between gap-2">
      {kind==='treatment'&&<p className="text-sm text-[var(--text-muted)]">سوابق درمان، صفحهٔ {toPersianDigits(page)}{more?' (صفحهٔ بعد موجود است)':''}</p>}
      <PrintWorkspace label={kind==='treatment'?'چاپ همین صفحه (A4)':'چاپ سند فعلی (A4)'} selector=".saadat-documents-print"/>
    </div>
    <article dir="rtl" className="print-surface saadat-documents-print mx-auto w-full max-w-[52rem] space-y-3 rounded-xl border border-slate-300 bg-white p-5 text-slate-900 sm:p-8">
      <header className="flex items-center gap-4 border-b border-slate-300 pb-3">
        {sheet.clinic.logo&&<img alt="لوگوی مطب" className="size-14 object-contain" src={sheet.clinic.logo}/>}
        <div><h3 className="font-bold">{sheet.clinic.name}</h3><p className="text-sm">{sheet.clinic.responsible_doctor_name}</p></div>
      </header>
      <h4 className="font-bold">{title}</h4>
      <dl className="grid gap-2 text-sm sm:grid-cols-2">{Object.entries(sheet.rows)
        .filter(([label])=>kind!=='treatment'||['نام بیمار','شماره پرونده'].includes(label))
        .map(([label,value])=><div key={label} className="flex flex-wrap gap-2 border-b border-slate-200 py-2"><dt className="font-semibold">{label}:</dt><dd dir="auto">{toPersianDigits(value||'—')}</dd></div>)}</dl>
      {kind==='treatment'&&(treatments.length===0?<p>درمانی در این صفحه ثبت نشده است.</p>:<table className="w-full text-right text-sm">
        <thead><tr>{['تاریخ درمان','درمان','پزشک معالج','هزینه (ریال)'].map(title=><th key={title} scope="col" className="border-b border-slate-300 p-2">{title}</th>)}</tr></thead>
        <tbody>{treatments.map((row,index)=><tr key={index}><td className="p-2">{row.date}</td><td className="p-2">{row.name}</td><td className="p-2">{row.doctor}</td><td className="p-2 tabular-nums">{row.price}</td></tr>)}</tbody>
      </table>)}
      <footer className="border-t border-slate-300 pt-2 text-sm">{sheet.clinic.address} <bdi>{sheet.clinic.phone_number}</bdi></footer>
    </article>
    {kind==='treatment'&&onPage&&(page>1||more)&&<nav aria-label="صفحه‌های سوابق درمان چاپی" className="flex items-center gap-2">
      <button type="button" className={workspaceButton} disabled={page<=1} onClick={()=>onPage(page-1)}>قبلی</button>
      <span>{toPersianDigits(page)}</span><button type="button" className={workspaceButton} disabled={!more} onClick={()=>onPage(page+1)}>بعدی</button>
    </nav>}
  </section>;
}

function PatientDocument({patient,kind,title}:{patient:ApiPatient;kind:PatientKind;title:string}){
  const [page,setPage]=useState(1);
  const [selected,setSelected]=useState<string>();
  const [revision,setRevision]=useState(0);
  const [state,setState]=useState<{key:string;rows?:Row[];more?:boolean;error?:string}>();
  const direct=kind==='patient'||kind==='treatment';
  const key=page+':'+revision;
  useEffect(()=>{
    if(kind==='patient'||kind==='treatment')return;
    let active=true;
    async function fetchRows():Promise<{rows:Row[];more:boolean}>{
      if(kind==='payment'){
        const data=await financeOperationsApi.listPatientPayments({patient_id:patient.id,limit:20,offset:(page-1)*20});
        return {rows:data.results.filter(row=>row.patient_id===patient.id).map(row=>({id:row.ledger_entry_id,
          label:(typeof row.tracking_serial==='number'?'شماره پیگیری '+toPersianDigits(row.tracking_serial)+' · ':'')+date(row.created_at)+' · '+formatRial(row.amount_rial)+' ریال'})),more:data.next_offset!==null};
      }
      if(kind==='appointment'){
        const data=await appointmentsApi.list({patient_id:patient.id,page,page_size:20});
        return {rows:data.results.filter(row=>row.patient_id===patient.id).map(row=>({id:row.id,
          label:date(row.appointment_date)+' · '+toPersianDigits(row.start_time.slice(0,5))+' · '+(row.doctor?.full_name??'—')})),more:Boolean(data.next)};
      }
      const data=(await insuranceApi.listPatientReferrals(patient.id)).filter(row=>row.patient_id===patient.id);
      return {rows:data.slice((page-1)*20,page*20).map(row=>({id:row.id,label:row.insurer_name+' · '+toPersianDigits(row.referral_number)})),more:data.length>page*20};
    }
    void fetchRows().then(data=>{if(active)setState({key,...data});})
      .catch(cause=>{if(active)setState({key,error:formatApiError(cause,'دریافت اسناد ناموفق بود.')});});
    return()=>{active=false;};
  },[kind,patient.id,page,key]);
  const current=state?.key===key?state:undefined;
  const target=current?.rows?.find(row=>row.id===selected);
  if(direct)return <DocumentPreview key={key} patient={patient} kind={kind} title={title} page={page} onPage={setPage}/>;
  return <section className="space-y-3">
    {!current?<p role="status">در حال دریافت اسناد…</p>:current.error?<p role="alert">{current.error} <button type="button" className={workspaceButton} onClick={()=>setRevision(n=>n+1)}>تلاش دوباره</button></p>:!current.rows?.length?<p>سندی برای نمایش وجود ندارد.</p>:
      <ul className="divide-y divide-[var(--border)]">{current.rows.map(row=><li className="flex flex-wrap items-center justify-between gap-2 py-2" key={row.id}><span>{row.label}</span>
        <button type="button" className={workspaceButton} aria-pressed={selected===row.id} aria-label={'پیش‌نمایش '+row.label} onClick={()=>setSelected(row.id)}>پیش‌نمایش</button>
      </li>)}</ul>}
    {(page>1||current?.more)&&<nav aria-label="صفحه‌های سند" className="flex items-center gap-2">
      <button type="button" className={workspaceButton} disabled={page<=1||!current} onClick={()=>{setSelected(undefined);setPage(n=>n-1);}}>قبلی</button>
      <span>{toPersianDigits(page)}</span><button type="button" className={workspaceButton} disabled={!current?.more} onClick={()=>{setSelected(undefined);setPage(n=>n+1);}}>بعدی</button>
    </nav>}
    {target&&<DocumentPreview key={target.id} patient={patient} kind={kind} title={title} target={target.id} page={page}/>}
  </section>;
}

export function ApiDocumentsPage(){
  const grants=useClinic().currentUser?.apiPermissionCodes??[];
  const readOnly=useApiLicenseStatus()?.read_only===true;
  const [template,setTemplate]=useState<Kind>('treatment');
  const [patient,setPatient]=useState<ApiPatient|null>(null);
  const allowed=templates.filter(item=>grants.includes('patients.read')&&item.grants.every(code=>grants.includes(code)));
  const active=allowed.find(item=>item.id===template)??allowed[0];
  if(!active)return <p role="alert">مجوز مشاهده و چاپ اسناد برای این حساب فعال نیست.</p>;
  return <section className="space-y-4" dir="rtl">
    <ReviewWorkspaceHeader breadcrumb="اسناد و چاپ" title="اسناد و قالب‌های چاپ" icon={Printer} description="قالب را انتخاب کنید و پیش‌نمایش سند را پیش از چاپ بررسی کنید."/>
    <ReviewWorkspaceNav label="قالب سند" tabs={allowed} active={active.id} onChange={setTemplate}/>
    {active.id==='insurance_list'?<ApiInsuranceBatchRegister documents/>:
      <div className="grid items-start gap-4 xl:grid-cols-[minmax(15rem,0.82fr)_minmax(0,2fr)]">
        <aside className={workspaceCard+' min-w-0 space-y-3'} aria-label="پروندهٔ سند">
          <h3 className="flex items-center gap-2 text-sm font-bold"><UserRound size={16} aria-hidden="true"/> پروندهٔ سند</h3>
          {!patient?<PatientQuickPicker compact title="انتخاب پرونده برای قالب چاپ" label="شماره پرونده، کد ملی، نام یا تلفن" submitText="بارگذاری" actionLabel="انتخاب پرونده" onPick={setPatient}/>:
            <div className="space-y-2 border-t border-[var(--border)] pt-3">
              <strong className="block text-sm">{patient.first_name} {patient.last_name}</strong>
              <p className="text-xs text-[var(--text-muted)]">پروندهٔ {toPersianDigits(patient.file_number)}</p>
              <button type="button" className={workspaceButton} onClick={()=>setPatient(null)}>تغییر پرونده</button>
            </div>}
        </aside>
        <section className={workspaceCard+' min-w-0 space-y-3'} aria-label="محیط پیش‌نمایش سند">
          <div className="border-b border-[var(--border)] pb-3">
            <h3 className="flex items-center gap-2 text-sm font-bold"><FileText size={16} aria-hidden="true"/>{active.label}</h3>
          </div>
          {!patient?<div className="grid min-h-44 place-content-center gap-2 text-center text-sm text-[var(--text-muted)]">
            <FileText size={30} className="mx-auto" aria-hidden="true"/><p>برای مشاهدهٔ سند، ابتدا پرونده بیمار را انتخاب کنید.</p>
          </div>:active.id==='attachments'?<PatientDocumentsPanel key={patient.id} id={patient.id} canCreate={!readOnly&&grants.includes('documents.create')}/>:
            <PatientDocument key={patient.id+':'+active.id} patient={patient} kind={active.id} title={active.label}/>}
        </section>
      </div>}
  </section>;
}
