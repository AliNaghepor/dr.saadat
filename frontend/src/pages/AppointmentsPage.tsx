import { useEffect,useMemo,useState,type FormEvent } from "react";
import { CalendarDays,ChevronLeft,Clock3,Plus,Search,X } from "lucide-react";
import { api } from "../lib/api-client";
import { demoAppointments,demoDoctors,demoPatients } from "../data/mock-data";
import { displayName,fa,faDigits,shortDate,todayIso } from "../lib/format";
import type { Appointment,AppointmentCreateInput,Doctor,Patient } from "../types/api";
const mockMode=import.meta.env.VITE_DATA_MODE!=="api";
const statusLabel:Record<string,string>={scheduled:"ثبت‌شده",confirmed:"تأییدشده",completed:"انجام‌شده",cancelled:"لغوشده",rescheduled:"جابجا‌شده"};
export function AppointmentsPage({canCreate,canReadPatients,canReadDoctors}:{canCreate:boolean;canReadPatients:boolean;canReadDoctors:boolean}){
 const [items,setItems]=useState<Appointment[]>(mockMode?demoAppointments:[]);const [patients,setPatients]=useState<Patient[]>(mockMode?demoPatients:[]);
 const [doctors,setDoctors]=useState<Doctor[]>(mockMode?demoDoctors:[]);const [date,setDate]=useState(todayIso());const [query,setQuery]=useState("");
 const [loading,setLoading]=useState(!mockMode);const [error,setError]=useState("");const [modal,setModal]=useState(false);const [saving,setSaving]=useState(false);
 const [selectedAppointment,setSelectedAppointment]=useState<Appointment|null>(null);
 const [form,setForm]=useState({patient_id:"",doctor_id:"",appointment_date:todayIso(),start_time:"09:00",duration_minutes:"30",reason:""});
 useEffect(()=>{
  if(mockMode)return;let active=true;setLoading(true);
  Promise.all([api.appointments({date,page_size:50}),canReadPatients?api.patients({page_size:50}):Promise.resolve(null),canReadDoctors?api.doctors({page_size:50}):Promise.resolve(null)])
   .then(([a,p,d])=>{if(active){setItems(a.results);setPatients(p?.results??[]);setDoctors(d?.results??[]);setError("");}})
   .catch(reason=>{if(active)setError(reason instanceof Error?reason.message:"دریافت برنامه نوبت‌ها ناموفق بود.");})
   .finally(()=>{if(active)setLoading(false);});
  return ()=>{active=false;};
 },[date,canReadPatients,canReadDoctors]);
 const visible=useMemo(()=>items.filter(item=>{
  if(item.appointment_date!==date)return false;
  const patient=patients.find(p=>p.id===item.patient_id);
  const label=patient?displayName(patient.first_name,patient.last_name):item.temporary_patient_info?displayName(item.temporary_patient_info.first_name,item.temporary_patient_info.last_name):"";
  return !query||label.includes(query)||item.reason.includes(query)||item.appointment_number.includes(query);
 }),[items,date,patients,query]);
 const create=async(event:FormEvent)=>{
  event.preventDefault();setSaving(true);setError("");
  const payload:AppointmentCreateInput={patient_id:form.patient_id,doctor_id:form.doctor_id,appointment_date:form.appointment_date,start_time:form.start_time,duration_minutes:Number(form.duration_minutes),reason:form.reason.trim()};
  try{
   if(mockMode){const d=doctors.find(x=>x.id===payload.doctor_id);const created:Appointment={id:`local-${Date.now()}`,appointment_number:`APT-${fa(items.length+1)}`,patient_id:payload.patient_id??null,temporary_patient_info:null,doctor_id:payload.doctor_id,doctor:d?{full_name:displayName(d.first_name,d.last_name)}:null,appointment_date:payload.appointment_date,start_time:payload.start_time,duration_minutes:payload.duration_minutes??30,reason:payload.reason??"",status:"scheduled",followup_status:"pending",rescheduled_to_id:null,created_by_id:1,updated_by_id:1,created_at:new Date().toISOString(),updated_at:new Date().toISOString()};setItems(current=>[...current,created]);}
   else{const created=await api.createAppointment(payload);if(created.appointment_date===date)setItems(current=>[...current,created]);}
   setModal(false);setForm(current=>({...current,patient_id:"",reason:""}));
  }catch(reason){setError(reason instanceof Error?reason.message:"ثبت نوبت انجام نشد.");}finally{setSaving(false);}
 };
 const patientName=(item:Appointment)=>{const p=patients.find(x=>x.id===item.patient_id);return p?displayName(p.first_name,p.last_name):item.temporary_patient_info?displayName(item.temporary_patient_info.first_name,item.temporary_patient_info.last_name):"بیمار ثبت‌نشده";};
 const doctorName=(item:Appointment)=>{const d=doctors.find(x=>x.id===item.doctor_id);return d?displayName(d.first_name,d.last_name):item.doctor?.full_name??"—";};
 return <div className="page-stack"><section className="page-heading-row"><div><p className="eyebrow">برنامه‌ریزی مراجعه</p><h1>نوبت‌دهی و تقویم</h1><p className="page-subtitle">زمان‌بندی پزشکان و نوبت‌های بیماران را مدیریت کنید.</p></div>{canCreate&&<button className="primary-button" onClick={()=>{setError("");setForm(current=>({...current,appointment_date:date}));setModal(true);}}><Plus size={17}/> نوبت جدید</button>}</section>
 {error&&!modal&&<div className="notice-error" role="alert">{error}</div>}
 <section className="panel calendar-panel"><div className="calendar-toolbar"><div className="date-picker-inline"><CalendarDays size={18}/><label htmlFor="appointment-date">تاریخ برنامه</label><input id="appointment-date" type="date" value={date} onChange={e=>setDate(e.target.value)}/></div><div className="calendar-tools"><div className="search-field compact-search"><Search size={16}/><input value={query} onChange={e=>setQuery(e.target.value)} placeholder="جستجوی بیمار یا خدمت…" aria-label="جستجوی نوبت‌ها"/></div><button className="secondary-button" onClick={()=>setDate(todayIso())}>امروز</button></div></div>
 <div className="appointment-summary"><div><b>{fa(visible.length)}</b><span>نوبت این روز</span></div><div><b>{fa(visible.filter(a=>a.status==="confirmed").length)}</b><span>تأییدشده</span></div><div><b>{fa(visible.reduce((sum,a)=>sum+a.duration_minutes,0))}</b><span>دقیقه برنامه‌ریزی</span></div></div>
 {loading?<div className="loading-state">در حال دریافت برنامه…</div>:<div className="appointment-list">{[...visible].sort((a,b)=>a.start_time.localeCompare(b.start_time)).map(item=><article className="appointment-row" key={item.id}>
 <div className="appointment-time"><b>{faDigits(item.start_time.slice(0,5))}</b><small><Clock3 size={12}/>{fa(item.duration_minutes)} دقیقه</small></div><div className="appointment-main"><div className="avatar">{patientName(item).slice(0,1)}</div><div><b>{patientName(item)}</b><p>{item.reason||"علت مراجعه ثبت نشده"} · {doctorName(item)}</p></div></div>
 <span className={`status-pill ${item.status==="confirmed"?"status-success":"status-info"}`}>{statusLabel[item.status]??item.status}</span><button className="row-action" aria-label={`جزئیات نوبت ${patientName(item)}`} onClick={()=>setSelectedAppointment(item)}><ChevronLeft size={17}/></button>
 </article>)}{visible.length===0&&<div className="empty-state"><CalendarDays size={28}/><b>برای این تاریخ نوبتی وجود ندارد</b><span>تاریخ دیگری انتخاب کنید یا نوبت جدیدی ثبت کنید.</span></div>}</div>}
 <div className="calendar-foot"><span>تاریخ انتخاب‌شده: {shortDate(date)}</span><span>ساعت‌ها بر اساس زمان محلی مطب</span></div></section>
 {modal&&<div className="modal-backdrop" role="presentation" onMouseDown={e=>{if(e.target===e.currentTarget)setModal(false);}}><section className="modal-card" role="dialog" aria-modal="true" aria-labelledby="appointment-modal-title">
 <div className="modal-heading"><div><span className="modal-kicker">برنامه‌ریزی مراجعه</span><h2 id="appointment-modal-title">ثبت نوبت جدید</h2></div><button className="icon-button" onClick={()=>setModal(false)} aria-label="بستن"><X size={19}/></button></div>
 <form onSubmit={create} className="form-stack">{error&&<div className="notice-error" role="alert">{error}</div>}<div className="form-grid">
 <label className="field-wide">بیمار *<select required value={form.patient_id} onChange={e=>setForm({...form,patient_id:e.target.value})}><option value="">انتخاب بیمار</option>{patients.map(p=><option key={p.id} value={p.id}>{displayName(p.first_name,p.last_name)} · #{fa(p.file_number)}</option>)}</select></label>
 <label className="field-wide">پزشک *<select required value={form.doctor_id} onChange={e=>setForm({...form,doctor_id:e.target.value})}><option value="">انتخاب پزشک</option>{doctors.filter(d=>d.is_active).map(d=><option key={d.id} value={d.id}>{displayName(d.first_name,d.last_name)}</option>)}</select></label>
 <label>تاریخ مراجعه *<input required type="date" value={form.appointment_date} onChange={e=>setForm({...form,appointment_date:e.target.value})}/></label><label>ساعت شروع *<input required type="time" value={form.start_time} onChange={e=>setForm({...form,start_time:e.target.value})}/></label>
 <label>مدت (دقیقه) *<input required type="number" min="1" max="480" value={form.duration_minutes} onChange={e=>setForm({...form,duration_minutes:e.target.value})}/></label><label className="field-wide">علت مراجعه<input maxLength={2000} value={form.reason} onChange={e=>setForm({...form,reason:e.target.value})} placeholder="شرح کوتاه مراجعه"/></label></div>
 <div className="form-hint">ثبت نوبت با کنترل تداخل زمانی و مجوزهای کاربر در Backend نهایی می‌شود.</div><div className="modal-actions"><button type="button" className="secondary-button" onClick={()=>setModal(false)}>انصراف</button><button className="primary-button" disabled={saving}>{saving?"در حال ثبت…":"ثبت نوبت"}</button></div></form></section></div>}
 {selectedAppointment&&<div className="modal-backdrop" role="presentation" onMouseDown={e=>{if(e.target===e.currentTarget)setSelectedAppointment(null);}}><section className="modal-card" role="dialog" aria-modal="true" aria-labelledby="appointment-detail-title">
 <div className="modal-heading"><div><span className="modal-kicker">جزئیات نوبت · {selectedAppointment.appointment_number}</span><h2 id="appointment-detail-title">{patientName(selectedAppointment)}</h2></div><button className="icon-button" onClick={()=>setSelectedAppointment(null)} aria-label="بستن"><X size={19}/></button></div>
 <div className="detail-grid"><div><small>تاریخ مراجعه</small><b>{shortDate(selectedAppointment.appointment_date)}</b></div><div><small>ساعت</small><b dir="ltr">{faDigits(selectedAppointment.start_time.slice(0,5))}</b></div><div><small>پزشک</small><b>{doctorName(selectedAppointment)}</b></div><div><small>مدت</small><b>{fa(selectedAppointment.duration_minutes)} دقیقه</b></div><div><small>وضعیت</small><b>{statusLabel[selectedAppointment.status]??selectedAppointment.status}</b></div><div className="detail-wide"><small>علت مراجعه</small><b>{selectedAppointment.reason||"ثبت نشده"}</b></div></div>
 <div className="form-hint">ویرایش، لغو و جابه‌جایی نوبت پس از تکمیل گردش کار و مجوزهای مربوط اضافه می‌شود.</div></section></div>}
 </div>;
}
