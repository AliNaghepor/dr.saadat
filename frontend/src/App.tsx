import { useEffect, useState, type ReactNode } from "react";
import { AppShell } from "./components/AppShell";
import { LoginPage } from "./pages/LoginPage";
import { DashboardPage } from "./pages/DashboardPage";
import { PatientsPage } from "./pages/PatientsPage";
import { AppointmentsPage } from "./pages/AppointmentsPage";
import { ModulePage } from "./pages/ModulePage";
import { ThemeSettingsPage } from "./pages/ThemeSettingsPage";
import { api } from "./lib/api-client";
import { demoUser } from "./data/mock-data";
import type { AuthenticatedUser } from "./types/api";

export type ModuleKey = "dashboard"|"patients"|"appointments"|"treatments"|"payments"|"insurance"|"accounting"|"staff"|"inventory"|"reports"|"documents"|"settings";
const modules: ModuleKey[] = ["dashboard","patients","appointments","treatments","payments","insurance","accounting","staff","inventory","reports","documents","settings"];
const mockMode = import.meta.env.VITE_DATA_MODE !== "api";
function readModule(): ModuleKey { const key=window.location.hash.replace(/^#\/?/,"") as ModuleKey; return modules.includes(key)?key:"dashboard"; }

export default function App() {
 const [user,setUser]=useState<AuthenticatedUser|null>(mockMode?demoUser:null);
 const [activeModule,setActiveModule]=useState<ModuleKey>(readModule());
 const [booting,setBooting]=useState(!mockMode);
 const [authError,setAuthError]=useState("");
 useEffect(()=>{
  const savedTheme=window.localStorage.getItem("saadat_ui_theme");
  const supportedThemes=["royal-navy","arctic-silver","dark"];
  document.documentElement.dataset.theme=supportedThemes.includes(savedTheme??"")?savedTheme!:"royal-navy";
  const onHashChange=()=>setActiveModule(readModule());
  window.addEventListener("hashchange",onHashChange);
  if(!mockMode)api.me().then(setUser).catch(()=>setUser(null)).finally(()=>setBooting(false));
  return ()=>window.removeEventListener("hashchange",onHashChange);
 },[]);
 const navigate=(module:ModuleKey)=>{if(module===activeModule)return;window.location.hash=`/${module}`;setActiveModule(module);};
 const handleLogin=async(username:string,password:string)=>{
  setAuthError("");
  if(mockMode){setUser({...demoUser,username:username.trim()||demoUser.username});return;}
  try{setUser((await api.login(username,password)).user);}
  catch(error){setAuthError(error instanceof Error?error.message:"ورود انجام نشد.");}
 };
 const handleLogout=async()=>{if(!mockMode){try{await api.logout();}catch{/* session may already have expired */}}setUser(null);};
 if(booting)return <div className="boot-screen" role="status">در حال برقراری ارتباط امن با سامانه…</div>;
 if(!user)return <LoginPage onLogin={handleLogin} error={authError} mockMode={mockMode}/>;
 const has=(permission:string)=>user.is_superuser||user.permissions.includes(permission);
 let page:ReactNode;
 switch(activeModule){
  case "dashboard":page=<DashboardPage onNavigate={navigate}/>;break;
  case "patients":page=has("patients.read")?<PatientsPage canCreate={has("patients.create")}/>:<div className="panel module-content"><div className="empty-state">مجوز مشاهده پرونده بیماران برای حساب شما فعال نیست.</div></div>;break;
  case "appointments":page=has("appointments.read")?<AppointmentsPage canCreate={has("appointments.create")&&has("patients.read")&&has("doctors.read")} canReadPatients={has("patients.read")} canReadDoctors={has("doctors.read")}/>:<div className="panel module-content"><div className="empty-state">مجوز مشاهده نوبت‌ها برای حساب شما فعال نیست.</div></div>;break;
  case "settings":page=<ThemeSettingsPage/>;break;
  default:page=<ModulePage module={activeModule}/>;
 }
 return <AppShell activeModule={activeModule} onNavigate={navigate} user={user} onLogout={handleLogout} mockMode={mockMode}>{page}</AppShell>;
}