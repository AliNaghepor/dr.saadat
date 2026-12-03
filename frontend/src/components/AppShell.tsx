import { useState } from "react";
import { ChevronDown, Menu, ShieldCheck } from "lucide-react";
import type { ReactNode } from "react";
import type { AuthenticatedUser } from "../types/api";
import type { ModuleKey } from "../App";
import { Sidebar } from "./Sidebar";
import { jalaliToday } from "../lib/format";
interface Props {activeModule:ModuleKey;onNavigate:(module:ModuleKey)=>void;user:AuthenticatedUser;onLogout:()=>void;mockMode:boolean;children:ReactNode;}
const titles:Record<ModuleKey,string>={dashboard:"نمای کلی مطب",patients:"پرونده بیماران",appointments:"نوبت‌دهی",treatments:"درمان و چارت دندان",payments:"دریافت و پرداخت",insurance:"مدیریت بیمه",accounting:"حسابداری",staff:"پرسنل و دسترسی‌ها",inventory:"مدیریت انبار",reports:"گزارش‌ها",documents:"اسناد و چاپ",settings:"تنظیمات"};
export function AppShell({activeModule,onNavigate,user,onLogout,mockMode,children}:Props){
 const [mobileOpen,setMobileOpen]=useState(false);const [profileOpen,setProfileOpen]=useState(false);
 return <div className="app-frame" dir="rtl">
  {mobileOpen&&<button className="mobile-scrim" aria-label="بستن منو" onClick={()=>setMobileOpen(false)}/>}
  <Sidebar activeModule={activeModule} onNavigate={module=>{onNavigate(module);setMobileOpen(false);}} mobileOpen={mobileOpen} permissions={user.permissions} isSuperuser={user.is_superuser}/>
  <div className="workspace"><header className="topbar"><div className="topbar-start">
   <button className="icon-button mobile-menu" onClick={()=>setMobileOpen(true)} aria-label="باز کردن منو"><Menu size={20}/></button>
   <div className="breadcrumb"><span>مطب دکتر سعادت</span><span className="breadcrumb-sep">/</span><strong>{titles[activeModule]}</strong></div>
  </div><div className="topbar-actions"><div className="date-chip"><span className="date-dot"/>{jalaliToday()}</div>
   <div className="profile-wrap"><button className="profile-trigger" onClick={()=>setProfileOpen(!profileOpen)} aria-expanded={profileOpen}><span className="avatar avatar-small">{user.username.slice(0,1).toUpperCase()}</span><span className="profile-copy"><b>{user.username}</b><small>{user.roles[0]??"کاربر مطب"}</small></span><ChevronDown size={15}/></button>
   {profileOpen&&<div className="profile-menu"><div className="profile-menu-meta"><ShieldCheck size={16}/><span>نشست امن فعال</span></div><button onClick={onLogout}>خروج از حساب</button></div>}</div>
  </div></header>
  {mockMode&&<div className="demo-banner"><span>حالت نمایشی</span> اطلاعات این محیط نمونه است و در پایگاه داده ثبت نمی‌شود.</div>}
  <main className="main-content" id="main-content">{children}</main><footer className="app-footer"><span>سامانه مدیریت مطب دکتر سعادت</span><span>نسخه توسعه · رابط فارسی</span></footer></div>
 </div>;
}