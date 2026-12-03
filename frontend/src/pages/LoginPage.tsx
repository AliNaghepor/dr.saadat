import { useState, type FormEvent } from "react";
import { LockKeyhole, Stethoscope } from "lucide-react";
interface Props{onLogin:(username:string,password:string)=>Promise<void>;error:string;mockMode:boolean;}
export function LoginPage({onLogin,error,mockMode}:Props){
 const [username,setUsername]=useState(mockMode?"manager":"");const [password,setPassword]=useState("");const [busy,setBusy]=useState(false);
 const submit=async(event:FormEvent)=>{event.preventDefault();setBusy(true);try{await onLogin(username,password);}finally{setBusy(false);}};
 return <main className="login-screen" dir="rtl"><section className="login-card">
  <div className="login-brand"><span><Stethoscope size={26}/></span><div><b>دکتر سعادت</b><small>سامانه مدیریت مطب</small></div></div>
  <div className="login-heading"><p>خوش آمدید</p><h1>ورود به فضای کاری</h1><span>برای ادامه، اطلاعات حساب کاربری خود را وارد کنید.</span></div>
  <form onSubmit={submit} className="login-form"><label>نام کاربری<input autoComplete="username" value={username} onChange={e=>setUsername(e.target.value)} required placeholder="نام کاربری خود را وارد کنید"/></label>
   <label>گذرواژه<input autoComplete="current-password" type="password" value={password} onChange={e=>setPassword(e.target.value)} required={!mockMode} placeholder="گذرواژه"/></label>
   {error&&<p className="form-error" role="alert">{error}</p>}<button className="primary-button login-submit" disabled={busy}>{busy?"در حال ورود…":mockMode?"ورود به نسخه نمایشی":"ورود امن"}</button>
  </form><div className="login-security"><LockKeyhole size={15}/> نشست کاربری با کنترل دسترسی سمت سرور</div>
  {mockMode&&<p className="login-demo-note">حالت نمایشی فعال است؛ برای ورود نیازی به گذرواژه نیست.</p>}
 </section><div className="login-aside"><div className="login-aside-content"><div className="login-orbit"><Stethoscope size={70}/></div><h2>مدیریت یکپارچه کلینیک</h2><p>از پذیرش و نوبت‌دهی تا پرونده درمانی و امور مالی، همه‌چیز در یک فضای کاری منسجم.</p><div className="login-aside-foot">طراحی‌شده برای جریان واقعی کار در مطب</div></div></div></main>;
}