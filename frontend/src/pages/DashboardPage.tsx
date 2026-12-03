import { Activity,CalendarDays,Clock3,CreditCard,Package,ShieldCheck,Stethoscope,TrendingUp,Users,Wallet,ArrowLeft,ArrowUpLeft } from "lucide-react";
import { demoAppointments,demoDoctors,demoPatients } from "../data/mock-data";
import { displayName,fa,faDigits,shortDate,todayIso } from "../lib/format";
import type { ModuleKey } from "../App";
interface Props{onNavigate:(module:ModuleKey)=>void;}
const mockMode=import.meta.env.VITE_DATA_MODE!=="api";
const today=todayIso();
export function DashboardPage({onNavigate}:Props){
 const todayAppointments=mockMode?demoAppointments.filter(item=>item.appointment_date===today):[];
 const stats=[
  {label:"نوبت‌های امروز",value:mockMode?fa(todayAppointments.length):"—",hint:mockMode?"بر اساس برنامه نمونه امروز":"نیازمند API داشبورد",icon:CalendarDays,tone:"blue"},
  {label:"پرونده بیماران",value:mockMode?fa(demoPatients.length):"—",hint:mockMode?"پرونده‌های موجود در داده نمونه":"نیازمند API داشبورد",icon:Users,tone:"teal"},
  {label:"پزشکان فعال",value:mockMode?fa(demoDoctors.filter(d=>d.is_active).length):"—",hint:mockMode?"پزشکان نمونه":"نیازمند API داشبورد",icon:Stethoscope,tone:"violet"},
  {label:"وضعیت سامانه",value:mockMode?"نمایشی":"متصل به API",hint:mockMode?"اطلاعات ذخیره نمی‌شود":"داده‌های تجمیعی هنوز ارائه نشده",icon:Activity,tone:"amber"}
 ];
 const quick=[
  {label:"ثبت بیمار جدید",hint:"ایجاد پرونده بیمار",icon:Users,tone:"teal",module:"patients" as const},
  {label:"ثبت نوبت",hint:"زمان‌بندی مراجعه",icon:CalendarDays,tone:"blue",module:"appointments" as const},
  {label:"ثبت درمان",hint:"چارت و خدمات دندان‌پزشکی",icon:Stethoscope,tone:"violet",module:"treatments" as const},
  {label:"ثبت دریافت",hint:"پرداخت و صندوق",icon:CreditCard,tone:"amber",module:"payments" as const},
  {label:"گزارش‌ها",hint:"مرور گزارش‌های مطب",icon:TrendingUp,tone:"blue",module:"reports" as const}
 ];
 return <div className="page-stack source-dashboard">
  <section className="dashboard-kpis" aria-label="شاخص‌های مطب">
   {stats.map(({label,value,hint,icon:Icon,tone})=><article className="dashboard-kpi" key={label}>
    <div className={`dashboard-kpi-icon stat-${tone}`}><Icon size={22}/></div>
    <div className="dashboard-kpi-copy"><span>{label}</span><strong>{value}</strong><small>{hint}</small></div>
   </article>)}
  </section>
  <div className="source-dashboard-grid">
   <section className="panel source-schedule-panel">
    <div className="panel-heading"><div><h2>برنامه امروز</h2><p>{shortDate(today)} · نوبت‌های زمان‌بندی‌شده</p></div><button className="text-button" onClick={()=>onNavigate("appointments")}>مشاهده تقویم <ArrowLeft size={15}/></button></div>
    {mockMode?<div className="source-schedule-list">{todayAppointments.slice().sort((a,b)=>a.start_time.localeCompare(b.start_time)).map((item,index)=>{
     const patient=demoPatients.find(p=>p.id===item.patient_id);
     return <article className="source-schedule-item" key={item.id}>
      <div className="source-schedule-time"><b>{faDigits(item.start_time.slice(0,5))}</b><small>{fa(item.duration_minutes)} دقیقه</small></div>
      <span className={`source-schedule-line line-${index%3}`}/>
      <div className="source-schedule-person"><span className="avatar">{patient?.first_name.slice(0,1)??"ب"}</span><span><b>{patient?displayName(patient.first_name,patient.last_name):"بیمار"}</b><small>{item.reason||"علت مراجعه ثبت نشده"} · {item.doctor?.full_name??"—"}</small></span></div>
      <span className={`status-pill ${item.status==="confirmed"?"status-success":"status-info"}`}>{item.status==="confirmed"?"تأیید شده":"ثبت شده"}</span>
     </article>;
    })}{todayAppointments.length===0&&<div className="empty-state"><CalendarDays size={28}/><b>برای امروز نوبتی ثبت نشده است</b><span>برای زمان‌بندی مراجعه جدید از دکمه زیر استفاده کنید.</span></div>}</div>
    :<div className="empty-state"><CalendarDays size={28}/><b>اطلاعات برنامه امروز در دسترس نیست</b><span>برای نمایش برنامه، endpoint تقویم باید به داشبورد متصل شود.</span></div>}
    <div className="source-panel-foot"><span><Clock3 size={14}/> ساعت‌ها بر اساس زمان محلی مطب</span><button className="secondary-button" onClick={()=>onNavigate("appointments")}>مدیریت نوبت‌ها</button></div>
   </section>
   <section className="panel source-quick-panel">
    <div className="panel-heading"><div><h2>دسترسی سریع</h2><p>عملیات پرتکرار پذیرش</p></div><span className="panel-icon"><TrendingUp size={18}/></span></div>
    <div className="source-quick-actions">{quick.map(({label,hint,icon:Icon,tone,module})=><button key={module} onClick={()=>onNavigate(module)}>
     <span className={`quick-icon quick-${tone}`}><Icon size={19}/></span><span><b>{label}</b><small>{hint}</small></span><ArrowUpLeft size={16}/>
    </button>)}</div>
   </section>
  </div>
  <div className="source-dashboard-bottom">
   <section className="panel source-finance-panel">
    <div className="panel-heading"><div><h2>خلاصه مالی مطب</h2><p>درآمد، هزینه و مانده حساب‌ها</p></div><span className="panel-icon"><Wallet size={18}/></span></div>
    <div className="source-unavailable"><CreditCard size={22}/><b>اتصال به گزارش مالی داشبورد در مرحله بعد</b><span>برای جلوگیری از نمایش ارقام ساختگی، تا زمان آماده‌شدن endpoint مالی عددی نمایش داده نمی‌شود.</span><button className="text-button" onClick={()=>onNavigate("accounting")}>رفتن به حسابداری <ArrowLeft size={15}/></button></div>
   </section>
   <section className="panel source-system-panel">
    <div className="panel-heading"><div><h2>وضعیت سیستم</h2><p>وضعیت اتصال و محیط اجرا</p></div><span className="panel-icon"><ShieldCheck size={18}/></span></div>
    <div className="source-system-row"><span>محیط اجرا</span><b>{mockMode?"داده نمایشی":"اتصال API"}</b></div>
    <div className="source-system-row"><span>ذخیره‌سازی مرورگر</span><b>غیرفعال</b></div>
    <div className="source-system-row"><span>اطلاعات زنده داشبورد</span><b className="system-pending">در انتظار API</b></div>
    <div className="source-system-note"><Package size={16}/> هیچ داده مالی یا عملیاتی ساختگی در این نما نمایش داده نمی‌شود.</div>
   </section>
  </div>
 </div>;
}
