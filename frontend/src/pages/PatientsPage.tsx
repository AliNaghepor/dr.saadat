import { useEffect,useState,type FormEvent } from "react";
import { Plus,Search,UserRound,X,Eye,RefreshCw } from "lucide-react";
import { api } from "../lib/api-client";
import { demoPatients } from "../data/mock-data";
import { displayName,fa } from "../lib/format";
import type { Patient,PatientCreateInput } from "../types/api";
const mockMode=import.meta.env.VITE_DATA_MODE!=="api";
const emptyForm={first_name:"",last_name:"",national_id:"",alternate_identifier:"",mobile:"",gender:"unspecified"};
export function PatientsPage({canCreate}:{canCreate:boolean}){
 const [patients,setPatients]=useState<Patient[]>(mockMode?demoPatients:[]);
 const [query,setQuery]=useState("");const [loading,setLoading]=useState(!mockMode);const [error,setError]=useState("");
 const [modalOpen,setModalOpen]=useState(false);const [saving,setSaving]=useState(false);const [form,setForm]=useState(emptyForm);
 const [notice,setNotice]=useState("");const [selectedPatient,setSelectedPatient]=useState<Patient|null>(null);
 useEffect(()=>{
  if(mockMode){const term=query.trim().toLocaleLowerCase("fa");setPatients(demoPatients.filter(p=>!term||[p.file_number,p.first_name,p.last_name,p.national_id,p.mobile].join(" ").toLocaleLowerCase("fa").includes(term)));return;}
  let active=true;setLoading(true);
  api.patients({q:query||undefined,page_size:50}).then(result=>{if(active){setPatients(result.results);setError("");}})
   .catch(reason=>{if(active)setError(reason instanceof Error?reason.message:"دریافت فهرست بیماران ناموفق بود.");})
   .finally(()=>{if(active)setLoading(false);});
  return ()=>{active=false;};
 },[query]);
 const create=async(event:FormEvent)=>{
  event.preventDefault();if(!form.national_id.trim()&&!form.alternate_identifier.trim()){setError("کد ملی یا شناسه جایگزین بیمار را وارد کنید.");return;}
  setSaving(true);setError("");setNotice("");
  const payload:PatientCreateInput={first_name:form.first_name.trim(),last_name:form.last_name.trim(),gender:form.gender,national_id:form.national_id.trim(),alternate_identifier:form.national_id.trim()?"":(form.alternate_identifier.trim()||`LOCAL-${Date.now()}`),mobile:form.mobile.trim()};
  try{
   if(mockMode){const created:Patient={...demoPatients[0],...payload,id:`local-${Date.now()}`,file_number:String(1000+patients.length+1),primary_doctor_id:null,primary_doctor:null,birth_date:null,birth_date_jalali:"",father_name:"",address:"",landline:"",occupation:"",education:"",marital_status:"",referral_source:"",organization_id:null,organization_name:null,created_at:new Date().toISOString(),updated_at:new Date().toISOString()};setPatients(current=>[created,...current]);}
   else{const created=await api.createPatient(payload);const fresh=await api.patient(created.id);setPatients(current=>[fresh,...current]);}
   setModalOpen(false);setForm(emptyForm);setNotice("پرونده بیمار با موفقیت ثبت شد.");
  }catch(reason){setError(reason instanceof Error?reason.message:"ثبت پرونده انجام نشد.");}finally{setSaving(false);}
 };
 return <div className="page-stack"><section className="page-heading-row"><div><p className="eyebrow">مدیریت اطلاعات مراجعان</p><h1>پرونده بیماران</h1><p className="page-subtitle">اطلاعات هویتی و راه‌های ارتباطی بیماران را مدیریت کنید.</p></div>{canCreate&&<button className="primary-button" onClick={()=>{setError("");setModalOpen(true);}}><Plus size={17}/> پرونده جدید</button>}</section>
 {notice&&<div className="notice-success" role="status">{notice}</div>}{error&&!modalOpen&&<div className="notice-error" role="alert">{error}<button onClick={()=>setError("")} aria-label="بستن"><X size={15}/></button></div>}
 <section className="panel patients-panel"><div className="list-toolbar"><div className="search-field"><Search size={18}/><input value={query} onChange={e=>setQuery(e.target.value)} placeholder="جستجو بر اساس نام، شماره پرونده، کد ملی یا موبایل…" aria-label="جستجوی بیماران"/><kbd>⌕</kbd></div><button className="icon-button" onClick={()=>setQuery("")} aria-label="پاک کردن جستجو"><RefreshCw size={17}/></button></div>
 <div className="table-meta"><span><b>{fa(patients.length)}</b> پرونده در این صفحه</span><span>مرتب‌سازی: شماره پرونده</span></div>
 {loading?<div className="loading-state">در حال دریافت فهرست بیماران…</div>:<div className="table-wrap"><table className="data-table patient-table"><thead><tr><th>شماره پرونده</th><th>نام و نام خانوادگی</th><th>شناسه هویتی</th><th>شماره تماس</th><th>پزشک اصلی</th><th>عملیات</th></tr></thead><tbody>
 {patients.map(p=><tr key={p.id}><td className="table-id">#{fa(p.file_number)}</td><td><div className="patient-cell"><span className="avatar">{p.first_name.slice(0,1)}</span><b>{displayName(p.first_name,p.last_name)}</b></div></td><td className="latin-number">{p.national_id||p.alternate_identifier||"—"}</td><td dir="ltr" className="latin-number">{p.mobile||"—"}</td><td>{p.primary_doctor?.full_name??"تعیین نشده"}</td><td><button className="row-action" title="مشاهده پرونده" aria-label={`مشاهده پرونده ${displayName(p.first_name,p.last_name)}`} onClick={()=>setSelectedPatient(p)}><Eye size={16}/></button></td></tr>)}
 </tbody></table>{patients.length===0&&<div className="empty-state"><UserRound size={28}/><b>پرونده‌ای پیدا نشد</b><span>عبارت جستجو را تغییر دهید یا پرونده جدید ثبت کنید.</span></div>}</div>}
 <div className="table-pagination"><span>نمایش {fa(patients.length)} پرونده</span><span>{mockMode?"داده نمونه":"حداکثر ۵۰ نتیجه در این نما"}</span></div></section>
 {modalOpen&&<div className="modal-backdrop" role="presentation" onMouseDown={e=>{if(e.target===e.currentTarget)setModalOpen(false);}}><section className="modal-card" role="dialog" aria-modal="true" aria-labelledby="patient-modal-title">
 <div className="modal-heading"><div><span className="modal-kicker">پرونده جدید</span><h2 id="patient-modal-title">ثبت اطلاعات بیمار</h2></div><button className="icon-button" onClick={()=>setModalOpen(false)} aria-label="بستن پنجره"><X size={19}/></button></div>
 <form onSubmit={create} className="form-stack">{error&&<div className="notice-error" role="alert">{error}</div>}
 <div className="form-grid"><label>نام *<input required maxLength={100} value={form.first_name} onChange={e=>setForm({...form,first_name:e.target.value})}/></label><label>نام خانوادگی *<input required maxLength={100} value={form.last_name} onChange={e=>setForm({...form,last_name:e.target.value})}/></label>
 <label>کد ملی<input inputMode="numeric" maxLength={10} value={form.national_id} onChange={e=>setForm({...form,national_id:e.target.value,alternate_identifier:""})} placeholder="۱۰ رقم"/></label><label>شناسه جایگزین<input maxLength={64} value={form.alternate_identifier} onChange={e=>setForm({...form,alternate_identifier:e.target.value,national_id:""})} placeholder="در صورت نداشتن کد ملی"/></label>
 <label>شماره موبایل<input dir="ltr" inputMode="tel" maxLength={20} value={form.mobile} onChange={e=>setForm({...form,mobile:e.target.value})} placeholder="09xxxxxxxxx"/></label><label>جنسیت<select value={form.gender} onChange={e=>setForm({...form,gender:e.target.value})}><option value="unspecified">مشخص نشده</option><option value="female">زن</option><option value="male">مرد</option></select></label></div>
 <div className="form-hint">برای جلوگیری از ثبت پرونده تکراری، کد ملی یا شناسه جایگزین یکتا الزامی است. اعتبارسنجی نهایی در سرور انجام می‌شود.</div>
 <div className="modal-actions"><button type="button" className="secondary-button" onClick={()=>setModalOpen(false)}>انصراف</button><button className="primary-button" disabled={saving}>{saving?"در حال ثبت…":"ثبت پرونده"}</button></div></form></section></div>}
 {selectedPatient&&<div className="modal-backdrop" role="presentation" onMouseDown={e=>{if(e.target===e.currentTarget)setSelectedPatient(null);}}><section className="modal-card" role="dialog" aria-modal="true" aria-labelledby="patient-detail-title">
 <div className="modal-heading"><div><span className="modal-kicker">پرونده بیمار · #{fa(selectedPatient.file_number)}</span><h2 id="patient-detail-title">{displayName(selectedPatient.first_name,selectedPatient.last_name)}</h2></div><button className="icon-button" onClick={()=>setSelectedPatient(null)} aria-label="بستن"><X size={19}/></button></div>
 <div className="detail-grid"><div><small>شناسه ملی / جایگزین</small><b>{selectedPatient.national_id||selectedPatient.alternate_identifier||"—"}</b></div><div><small>شماره موبایل</small><b dir="ltr">{selectedPatient.mobile||"—"}</b></div><div><small>پزشک اصلی</small><b>{selectedPatient.primary_doctor?.full_name??"تعیین نشده"}</b></div><div><small>تاریخ تولد شمسی</small><b>{selectedPatient.birth_date_jalali||"—"}</b></div><div className="detail-wide"><small>نشانی</small><b>{selectedPatient.address||"ثبت نشده"}</b></div></div>
 <div className="form-hint">نمای خلاصه پرونده؛ جزئیات پزشکی، درمان و مالی پس از تکمیل API و رابط پرونده کامل اضافه می‌شود.</div></section></div>}
 </div>;
}