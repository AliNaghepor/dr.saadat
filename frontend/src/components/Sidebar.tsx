import { Activity,Archive,CalendarDays,ChartNoAxesCombined,ClipboardList,CreditCard,FileText,LayoutDashboard,Settings,Shield,Stethoscope,Users,Wallet } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import type { ModuleKey } from "../App";
interface Props{activeModule:ModuleKey;onNavigate:(module:ModuleKey)=>void;mobileOpen:boolean;permissions:string[];isSuperuser:boolean;}
const groups:{label:string;items:{id:ModuleKey;label:string;icon:LucideIcon}[]}[]=[
 {label:"فضای کاری",items:[{id:"dashboard",label:"داشبورد",icon:LayoutDashboard},{id:"appointments",label:"نوبت‌ها و تقویم",icon:CalendarDays},{id:"patients",label:"پرونده بیماران",icon:Users},{id:"treatments",label:"درمان و چارت دندان",icon:Stethoscope}]},
 {label:"عملیات مطب",items:[{id:"payments",label:"دریافت و پرداخت",icon:CreditCard},{id:"insurance",label:"بیمه و تعرفه‌ها",icon:Shield},{id:"accounting",label:"حسابداری",icon:Wallet},{id:"inventory",label:"انبار و ملزومات",icon:Archive}]},
 {label:"مدیریت",items:[{id:"staff",label:"پرسنل و دسترسی‌ها",icon:Activity},{id:"reports",label:"گزارش‌ها",icon:ChartNoAxesCombined},{id:"documents",label:"اسناد و چاپ",icon:FileText},{id:"settings",label:"تنظیمات",icon:Settings}]}
];
const requiredPermission:Partial<Record<ModuleKey,string>>={patients:"patients.read",appointments:"appointments.read"};
export function Sidebar({activeModule,onNavigate,mobileOpen,permissions,isSuperuser}:Props){
 const visibleGroups=groups.map(group=>({...group,items:group.items.filter(item=>isSuperuser||!requiredPermission[item.id]||permissions.includes(requiredPermission[item.id]!))})).filter(group=>group.items.length>0);
 return <aside className={`sidebar ${mobileOpen?"sidebar-open":""}`}>
  <div className="brand"><div className="brand-mark"><Stethoscope size={22} strokeWidth={2.2}/></div><div><strong>دکتر سعادت</strong><small>مدیریت هوشمند مطب</small></div></div>
  <div className="clinic-switcher"><div className="clinic-avatar">DS</div><div><b>کلینیک دندان‌پزشکی</b><small>شعبه اصلی · تهران</small></div><span className="switch-chevron">⌄</span></div>
  <nav className="side-nav" aria-label="منوی اصلی">{visibleGroups.map(group=><section className="nav-group" key={group.label}><h2>{group.label}</h2>
   {group.items.map(({id,label,icon:Icon})=><button key={id} className={`nav-item ${activeModule===id?"nav-item-active":""}`} onClick={()=>onNavigate(id)} aria-current={activeModule===id?"page":undefined}><Icon size={18} strokeWidth={1.9}/><span>{label}</span></button>)}
  </section>)}</nav>
  <div className="sidebar-bottom"><div className="support-card"><div className="support-icon"><ClipboardList size={17}/></div><div><b>راهنمای استفاده</b><small>پاسخ پرسش‌های پرتکرار</small></div><span>←</span></div><div className="sidebar-version">DR SAADAT <span>•</span> FRONTEND</div></div>
 </aside>;
}