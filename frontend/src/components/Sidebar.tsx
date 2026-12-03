import { BarChart3,CalendarDays,Calculator,CreditCard,FileText,LayoutDashboard,LogOut,Package,Settings,ShieldCheck,Stethoscope,UserRound,Users } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import type { ModuleKey } from "../App";
interface Props{activeModule:ModuleKey;onNavigate:(module:ModuleKey)=>void;mobileOpen:boolean;permissions:string[];isSuperuser:boolean;onLogout:()=>void;}
const items:{id:ModuleKey;label:string;icon:LucideIcon;permission?:string}[]=[
 {id:"dashboard",label:"داشبورد",icon:LayoutDashboard},
 {id:"patients",label:"پرونده بیماران",icon:Users,permission:"patients.read"},
 {id:"appointments",label:"نوبت‌دهی",icon:CalendarDays,permission:"appointments.read"},
 {id:"treatments",label:"ثبت درمان",icon:Stethoscope},
 {id:"payments",label:"پرداخت و اقساط",icon:CreditCard},
 {id:"insurance",label:"بیمه و تعرفه",icon:ShieldCheck},
 {id:"accounting",label:"حسابداری",icon:Calculator},
 {id:"staff",label:"مدیریت پرسنل",icon:UserRound},
 {id:"inventory",label:"انبار",icon:Package},
 {id:"reports",label:"گزارش‌گیری",icon:BarChart3},
 {id:"documents",label:"اسناد و چاپ",icon:FileText},
 {id:"settings",label:"تنظیمات",icon:Settings}
];
export function Sidebar({activeModule,onNavigate,mobileOpen,permissions,isSuperuser,onLogout}:Props){
 const visible=items.filter(item=>!item.permission||isSuperuser||permissions.includes(item.permission));
 return <aside className={`sidebar ${mobileOpen?"sidebar-open":""}`}>
  <nav className="side-nav" aria-label="منوی اصلی">
   {visible.map(({id,label,icon:Icon})=><button key={id} className={`nav-item ${activeModule===id?"nav-item-active":""}`} onClick={()=>onNavigate(id)} aria-current={activeModule===id?"page":undefined}>
    <Icon size={19} strokeWidth={1.9}/><span>{label}</span>
   </button>)}
  </nav>
  <div className="sidebar-bottom">
   <div className="sidebar-footer-caption">مدیریت مطب دکتر سعادت</div>
   <button className="sidebar-logout" onClick={onLogout}><LogOut size={17}/><span>خروج از سیستم</span></button>
  </div>
 </aside>;
}
