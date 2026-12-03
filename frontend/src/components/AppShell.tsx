import { useEffect, useState } from "react";
import { Bell, ChevronDown, Menu, ShieldCheck, Stethoscope } from "lucide-react";
import type { ReactNode } from "react";
import type { AuthenticatedUser } from "../types/api";
import type { ModuleKey } from "../App";
import { Sidebar } from "./Sidebar";
import { faDigits, jalaliToday } from "../lib/format";

interface Props {
 activeModule:ModuleKey; onNavigate:(module:ModuleKey)=>void; user:AuthenticatedUser;
 onLogout:()=>void; mockMode:boolean; children:ReactNode;
}
const titles:Record<ModuleKey,string>={
 dashboard:"داشبورد",patients:"پرونده بیماران",appointments:"نوبت‌دهی",
 treatments:"ثبت درمان",payments:"پرداخت و اقساط",insurance:"بیمه و تعرفه",
 accounting:"حسابداری",staff:"مدیریت پرسنل",inventory:"انبار",
 reports:"گزارش‌گیری",documents:"اسناد و چاپ",settings:"تنظیمات"
};
export function AppShell({activeModule,onNavigate,user,onLogout,mockMode,children}:Props){
 const [mobileOpen,setMobileOpen]=useState(false);
 const [profileOpen,setProfileOpen]=useState(false);
 const [clock,setClock]=useState("");
 useEffect(()=>{
  const update=()=>setClock(faDigits(new Intl.DateTimeFormat("fa-IR",{timeZone:"Asia/Tehran",hour:"2-digit",minute:"2-digit",hour12:false}).format(new Date())));
  update();const id=window.setInterval(update,10000);return()=>window.clearInterval(id);
 },[]);
 return <div className="app-frame" dir="rtl">
  {mobileOpen&&<button className="mobile-scrim" aria-label="بستن منو" onClick={()=>setMobileOpen(false)}/>}
  <Sidebar activeModule={activeModule} onNavigate={module=>{onNavigate(module);setMobileOpen(false);}} mobileOpen={mobileOpen} permissions={user.permissions} isSuperuser={user.is_superuser} onLogout={onLogout}/>
  <div className="workspace">
   <header className="topbar">
    <div className="topbar-start">
     <button className="icon-button mobile-menu" onClick={()=>setMobileOpen(true)} aria-label="باز کردن منو"><Menu size={20}/></button>
     <div className="clinic-brand-mark"><Stethoscope size={23}/></div>
     <div className="clinic-brand-copy"><b>مدیریت مطب دکتر سعادت</b><small>سامانه مدیریت مطب دندان‌پزشکی</small></div>
    </div>
    <div className="topbar-center">
     <div className="date-chip"><span className="date-dot"/>{jalaliToday()}</div>
     <div className="clock-chip"><span className="clock-dot"/>ساعت: {clock}</div>
    </div>
    <div className="topbar-actions">
     <button className="icon-button notification-button" type="button" title="اعلان‌ها در اتصال API فعال می‌شوند" aria-label="اعلان‌ها"><Bell size={18}/></button>
     <div className="profile-wrap">
      <button className="profile-trigger" onClick={()=>setProfileOpen(!profileOpen)} aria-expanded={profileOpen}>
       <span className="avatar avatar-small">{user.username.slice(0,1).toUpperCase()}</span>
       <span className="profile-copy"><b>کاربر: {user.username}</b><small>{user.roles[0]??"کاربر مطب"}</small></span><ChevronDown size={15}/>
      </button>
      {profileOpen&&<div className="profile-menu">
       <div className="profile-menu-meta"><ShieldCheck size={16}/><span>نشست امن فعال</span></div>
       <button onClick={()=>{setProfileOpen(false);onLogout();}}>خروج از حساب کاربری</button>
      </div>}
     </div>
    </div>
   </header>
   {mockMode&&<div className="demo-banner"><span>حالت نمایشی</span> اطلاعات این محیط نمونه است و در پایگاه داده ثبت نمی‌شود.</div>}
   <main className="main-content" id="main-content" key={activeModule}>{children}</main>
   <footer className="app-footer"><span>سامانه مدیریت مطب دکتر سعادت</span><span>{titles[activeModule]} · نسخه وب</span></footer>
  </div>
 </div>;
}
