import React,{useEffect,useState} from 'react';
import {Settings,Building2,ListChecks,Palette,Stethoscope,Plus,Pencil,RefreshCw,Save} from 'lucide-react';
import {useClinic} from '../context/ClinicContext';
import {useClinicNavigation} from '../context/ClinicNavigationContext';
import {useApiLicenseStatus} from '../components/auth/ApiLicenseActivation';
import {patientOptionsApi,type PatientOption,type PatientOptionCategory} from '../api/patients';
import {clinicProfileApi,organizationsApi,CLINIC_PROFILE_CHANGED,type ClinicProfile,type Organization,type OrganizationInput} from '../api/settings';
import {formatApiError} from '../api/client';
import {UsersPanel, RolesPanel, AuditPanel} from './SettingsIdentityPanels';

const panel='rounded-2xl border border-[#3D4050] bg-[#242631] p-5 space-y-4';
const field='mt-2 w-full min-w-0 rounded-xl border border-[#3D4050] bg-[#171821] p-3 text-sm text-[#F4F3F8] outline-none focus:border-[#8B5CF6] disabled:opacity-60';
const primary='inline-flex items-center justify-center gap-2 rounded-xl bg-[#8B5CF6] px-4 py-2.5 text-sm font-bold text-white disabled:opacity-45';
const secondary='inline-flex items-center gap-2 rounded-xl border border-[#3D4050] bg-[#242631] px-4 py-2.5 text-sm text-[#F4F3F8] disabled:opacity-45';
const categories:Record<PatientOptionCategory,string>={marital_status:'وضعیت تأهل',occupation:'شغل',education:'تحصیلات',referral_source:'نحوه آشنایی'};
function Feedback({error,notice}:{error:string;notice?:string}){
  return <>{error&&<p role="alert" className="settings-error whitespace-pre-line">{error}</p>}{notice&&<p role="status" className="settings-success">{notice}</p>}</>;
}
function ProfilePanel({readOnly}:{readOnly:boolean}){
  const [data,setData]=useState<ClinicProfile|null>(null);
  const [busy,setBusy]=useState(false);const [error,setError]=useState('');const [notice,setNotice]=useState('');
  const [revision,setRevision]=useState(0);
  useEffect(()=>{let active=true;setError('');void clinicProfileApi.get().then(value=>{if(active)setData(value);}).catch(cause=>{if(active)setError(formatApiError(cause,'دریافت مشخصات مطب ناموفق بود.'));});return()=>{active=false;};},[revision]);
  async function save(e:React.FormEvent){e.preventDefault();if(!data||busy||readOnly)return;setError('');setNotice('');
    const {name,responsible_doctor_name,address,phone_number}=data;
    const invalid=[!name.trim()?'نام مطب الزامی است.':'',!responsible_doctor_name.trim()?'نام پزشک مسئول الزامی است.':''].filter(Boolean);
    if(invalid.length){setError(invalid.join('\n'));return;}
    setBusy(true);try{const updated=await clinicProfileApi.update({name:name.trim(),responsible_doctor_name:responsible_doctor_name.trim(),address,phone_number});setData(updated);setNotice('مشخصات مطب ذخیره شد.');window.dispatchEvent(new Event(CLINIC_PROFILE_CHANGED));}catch(cause){setError(formatApiError(cause,'ذخیره مشخصات مطب ناموفق بود.'));}finally{setBusy(false);}
  }
  return <section className={panel}><h3 className="text-lg font-bold">مشخصات مطب</h3><Feedback error={error} notice={notice}/>{!data?<button className={secondary} onClick={()=>setRevision(v=>v+1)}>دریافت مجدد مشخصات</button>:<form className="space-y-4" onSubmit={save} noValidate><fieldset disabled={busy||readOnly} className="grid gap-4 sm:grid-cols-2">{([['name','نام مطب *',200],['responsible_doctor_name','نام پزشک مسئول *',200],['phone_number','شماره تماس',32]] as const).map(([key,label,max])=><label key={key} className="text-sm">{label}<input className={field} maxLength={max} value={data[key]} onChange={event=>setData(old=>old?{...old,[key]:event.target.value}:old)}/></label>)}<label className="text-sm">منطقه زمانی<input readOnly value={data.timezone} className={field}/></label><label className="sm:col-span-2 text-sm">نشانی<textarea className={field} rows={3} maxLength={2000} value={data.address} onChange={event=>setData(old=>old?{...old,address:event.target.value}:old)}/></label></fieldset><button type="submit" className={primary} disabled={busy||readOnly}><Save size={16}/> ذخیره مشخصات</button></form>}</section>;
}
function OptionsPanel({readOnly}:{readOnly:boolean}){
  const [rows,setRows]=useState<PatientOption[]>([]);const [category,setCategory]=useState<PatientOptionCategory>('marital_status');
  const [draft,setDraft]=useState('');const [editing,setEditing]=useState<PatientOption|null>(null);const [busy,setBusy]=useState(false);const [loading,setLoading]=useState(true);const [error,setError]=useState('');const [notice,setNotice]=useState('');
  const load=async()=>{setLoading(true);setError('');try{setRows(await patientOptionsApi.list(true));}catch(cause){setError(formatApiError(cause,'دریافت فهرست گزینه‌ها ناموفق بود.'));}finally{setLoading(false);}};
  useEffect(()=>{void load();},[]);
  const reset=()=>{setEditing(null);setDraft('');};
  async function save(e:React.FormEvent){e.preventDefault();if(busy||readOnly)return;setError('');setNotice('');const label=draft.trim();const max=editing?150:category==='marital_status'?32:100;
    if(!label||label.length>max){setError('عنوان گزینه الزامی است و باید حداکثر '+max+' نویسه داشته باشد.');return;}
    if(rows.some(row=>row.category===category&&row.label.trim()===label&&row.id!==editing?.id)){setError('این عنوان قبلاً در همین فهرست ثبت شده است.');return;}
    setBusy(true);try{if(editing)await patientOptionsApi.update(editing.id,{label});else await patientOptionsApi.create({category,value:label,label});reset();await load();setNotice('گزینه ذخیره شد.');}catch(cause){setError(formatApiError(cause,'ذخیره گزینه ناموفق بود.'));}finally{setBusy(false);}
  }
  async function toggle(row:PatientOption){if(busy||readOnly)return;setBusy(true);setError('');setNotice('');try{await patientOptionsApi.update(row.id,{is_active:!row.is_active});await load();setNotice('وضعیت گزینه تغییر کرد.');}catch(cause){setError(formatApiError(cause,'تغییر وضعیت گزینه ناموفق بود.'));}finally{setBusy(false);}}
  const filtered=rows.filter(row=>row.category===category);
  return <section className={panel}><div className="flex flex-wrap items-center justify-between gap-3"><div><h3 className="text-lg font-bold">فهرست‌های پایه پرونده بیمار</h3><p className="mt-1 text-sm text-[#B9B8C8]">تغییر عنوان و غیرفعال‌کردن گزینه، سوابق قبلی بیمار را حذف نمی‌کند.</p></div><button className={secondary} disabled={busy||loading} onClick={()=>void load()}><RefreshCw size={16}/> تازه‌سازی</button></div><div className="flex flex-wrap gap-2">{Object.entries(categories).map(([id,label])=><button key={id} disabled={busy} className={category===id?primary:secondary} onClick={()=>{setCategory(id as PatientOptionCategory);reset();setError('');setNotice('');}}>{label}</button>)}</div>
    {!readOnly&&<form onSubmit={save} noValidate className="flex flex-wrap items-end gap-3"><label className="min-w-[220px] flex-1 text-sm">{editing?'ویرایش عنوان':'عنوان گزینه جدید'}<input value={draft} className={field} onChange={event=>setDraft(event.target.value)} disabled={busy}/></label><button className={primary} disabled={busy||loading}><Plus size={16}/>{editing?'ذخیره عنوان':'افزودن گزینه'}</button>{editing&&<button type="button" className={secondary} onClick={reset}>انصراف</button>}</form>}
    <Feedback error={error} notice={notice}/>{loading?<p role="status">در حال دریافت فهرست…</p>:!filtered.length?<p className="rounded-xl border border-[#3D4050] p-5 text-[#B9B8C8]">گزینه‌ای تعریف نشده است. برای استفاده در پرونده بیمار، گزینه‌های این فهرست را اضافه کنید.</p>:<div className="divide-y divide-[#3D4050] rounded-xl border border-[#3D4050]">{filtered.map(row=><div key={row.id} className="flex flex-wrap items-center justify-between gap-3 p-3"><div><strong>{row.label}</strong><span className="mr-3 text-xs">{row.is_active?'فعال':'غیرفعال'}</span></div>{!readOnly&&<div className="flex gap-2"><button className={secondary} disabled={busy} onClick={()=>{setEditing(row);setDraft(row.label);}}><Pencil size={14}/> ویرایش</button><button className={secondary} disabled={busy} onClick={()=>void toggle(row)}>{row.is_active?'غیرفعال کردن':'فعال کردن'}</button></div>}</div>)}</div>}
  </section>;
}
const emptyOrganization=():OrganizationInput=>({name:'',code:'',phone:'',address:'',contact_person:'',notes:'',is_active:true});
function OrganizationsPanel({readOnly}:{readOnly:boolean}){
  const [rows,setRows]=useState<Organization[]>([]);const [page,setPage]=useState(1);const [more,setMore]=useState(false);const [q,setQ]=useState('');const [query,setQuery]=useState('');const [revision,setRevision]=useState(0);
  const [editing,setEditing]=useState<number|null>(null);const [draft,setDraft]=useState<OrganizationInput|null>(null);const [busy,setBusy]=useState(false);const [loading,setLoading]=useState(true);const [error,setError]=useState('');const [notice,setNotice]=useState('');
  useEffect(()=>{let active=true;setLoading(true);setError('');void organizationsApi.list(page,query).then(r=>{if(active){setRows(r.results);setMore(Boolean(r.next));}}).catch(cause=>{if(active)setError(formatApiError(cause,'دریافت سازمان‌ها ناموفق بود.'));}).finally(()=>{if(active)setLoading(false);});return()=>{active=false;};},[page,query,revision]);
  async function save(e:React.FormEvent){e.preventDefault();if(!draft||busy||readOnly)return;setError('');setNotice('');if(!draft.name.trim()){setError('نام سازمان الزامی است.');return;}setBusy(true);try{if(editing===null)await organizationsApi.create(draft);else await organizationsApi.update(editing,draft);setDraft(null);setEditing(null);setRevision(v=>v+1);setNotice('سازمان ذخیره شد.');}catch(cause){setError(formatApiError(cause,'ذخیره سازمان ناموفق بود.'));}finally{setBusy(false);}}
  return <section className={panel}><div className="flex justify-between flex-wrap gap-3"><h3 className="text-lg font-bold">سازمان‌های بالادستی</h3>{!readOnly&&<button className={primary} onClick={()=>{setEditing(null);setDraft(emptyOrganization());setNotice('');}}><Plus size={16}/> تعریف سازمان</button>}</div>
    {draft&&!readOnly&&<form onSubmit={save} noValidate className="rounded-xl border border-[#3D4050] p-4 space-y-3"><h4 className="font-bold">{editing===null?'سازمان جدید':'ویرایش سازمان'}</h4><fieldset disabled={busy} className="grid sm:grid-cols-2 gap-3">{([['name','نام سازمان *',200],['code','کد سازمان',32],['phone','تلفن',20],['contact_person','مسئول تماس',150],['address','نشانی',2000],['notes','توضیحات',2000]] as const).map(([key,label,max])=><label key={key}>{label}<input className={field} maxLength={max} value={draft[key]} onChange={event=>setDraft(old=>old?{...old,[key]:event.target.value}:old)}/></label>)}<label className="flex items-center gap-2"><input type="checkbox" checked={draft.is_active} onChange={event=>setDraft(old=>old?{...old,is_active:event.target.checked}:old)}/> سازمان فعال</label></fieldset><div className="flex gap-3"><button className={primary} disabled={busy}>ذخیره</button><button type="button" className={secondary} disabled={busy} onClick={()=>setDraft(null)}>انصراف</button></div></form>}
    <form className="flex gap-2" onSubmit={e=>{e.preventDefault();setPage(1);setQuery(q.trim());}}><input aria-label="جستجوی سازمان" placeholder="نام یا کد سازمان" className={field+' !mt-0'} value={q} onChange={e=>setQ(e.target.value)}/><button className={primary}>جستجو</button></form><Feedback error={error} notice={notice}/>
    {loading?<p role="status">در حال دریافت سازمان‌ها…</p>:rows.length?<div className="divide-y divide-[#3D4050] rounded-xl border border-[#3D4050]">{rows.map(row=><div key={row.id} className="flex flex-wrap justify-between gap-3 p-3"><div><strong>{row.name}</strong><p className="text-xs text-[#B9B8C8]">{row.code||'بدون کد'} · {row.is_active?'فعال':'غیرفعال'} · {row.patient_count} پرونده</p></div>{!readOnly&&<button className={secondary} disabled={busy} onClick={()=>{setEditing(row.id);setDraft({name:row.name,code:row.code,phone:row.phone,address:row.address,contact_person:row.contact_person,notes:row.notes,is_active:row.is_active});}}><Pencil size={14}/> ویرایش</button>}</div>)}</div>:<p>سازمانی ثبت نشده است.</p>}
    <div className="flex items-center justify-between"><button className={secondary} disabled={page===1||loading} onClick={()=>setPage(v=>v-1)}>قبلی</button><span>صفحه {page.toLocaleString('fa-IR')}</span><button className={secondary} disabled={!more||loading} onClick={()=>setPage(v=>v+1)}>بعدی</button></div>
  </section>;
}
const themes=[['royal-navy','سرمه‌ای سلطنتی روشن','#17213F','#F0EFF8','#6546C9'],['arctic-silver','آبی یخی','#2F6894','#EEF3F7','#2F6894'],['dark','ذغالی','#171821','#242631','#7449C8'],['graphite','گرافیتی','#45596E','#ECEFF2','#45596E']];
function AppearancePanel(){const [theme,setTheme]=useState(()=>document.documentElement.dataset.theme||'royal-navy');return <section className={panel}><h3 className="text-lg font-bold">ظاهر برنامه</h3><p className="text-sm text-[#B9B8C8]">این انتخاب فقط برای ظاهر همین دستگاه ذخیره می‌شود و داده‌های مطب را تغییر نمی‌دهد.</p><div className="grid gap-3 sm:grid-cols-2">{themes.map(([id,label,nav,bg,accent])=><button key={id} className={secondary+' flex-col items-stretch text-right '+(theme===id?'ring-2 ring-violet-500':'')} aria-pressed={theme===id} onClick={()=>{localStorage.setItem('saadat_ui_theme',id);document.documentElement.dataset.theme=id;setTheme(id);window.dispatchEvent(new Event('saadat-theme-change'));}}><div className="flex h-20 rounded-lg overflow-hidden" style={{background:bg}}><div className="w-1/4 p-2" style={{background:nav}}><div className="rounded h-3" style={{background:accent}}/></div><div className="flex-1 p-3 grid grid-cols-2 gap-2"><div className="rounded bg-white/80"/><div className="rounded bg-white/80"/></div></div><strong>{label}</strong>{theme===id&&<span className="text-xs">تم فعلی</span>}</button>)}</div></section>;}
type Tab='profile'|'options'|'organizations'|'appearance'|'doctors'|'users'|'roles'|'audit';
export function ApiSettingsPage(){
  const {currentUser}=useClinic();const {setActiveModule}=useClinicNavigation();const license=useApiLicenseStatus();
  const grants=currentUser?.apiPermissionCodes||[];const manage=grants.includes('settings.manage');const org=grants.includes('organizations.manage');const workforce=grants.includes('workforce.manage');
  const readOnly=license?.read_only===true;
  const users=grants.includes('users.manage'),roles=grants.includes('roles.manage'),audit=grants.includes('audit.read');
  const tabs:Array<{id:Tab;label:string;icon:React.ReactNode;allowed:boolean}>=[{id:'profile',label:'مشخصات مطب',icon:<Building2 size={18}/>,allowed:manage},{id:'options',label:'فهرست‌های پایه',icon:<ListChecks size={18}/>,allowed:manage},{id:'organizations',label:'سازمان‌ها',icon:<Building2 size={18}/>,allowed:org},{id:'doctors',label:'پزشکان',icon:<Stethoscope size={18}/>,allowed:workforce},{id:'appearance',label:'ظاهر برنامه',icon:<Palette size={18}/>,allowed:manage},{id:'users',label:'کاربران',icon:<Settings size={18}/>,allowed:users},{id:'roles',label:'نقش‌ها و مجوزها',icon:<ListChecks size={18}/>,allowed:roles},{id:'audit',label:'تاریخچه تغییرات',icon:<ListChecks size={18}/>,allowed:audit}];
  const [tab,setTab]=useState<Tab>('profile');const active=tabs.some(t=>t.id===tab&&t.allowed)?tab:tabs.find(t=>t.allowed)?.id;
  if(!manage&&!org&&!users&&!roles&&!audit)return <p role="alert">مجوز ورود به تنظیمات را ندارید.</p>;
  return <section dir="rtl" className="space-y-5"><header className={panel}><h2 className="flex items-center gap-2 text-xl font-bold"><Settings size={22}/> تنظیمات مطب</h2><p className="text-sm text-[#B9B8C8]">اطلاعات پایه مشترک بین کاربران از Host دریافت و ذخیره می‌شود.</p><nav className="flex flex-wrap gap-2" aria-label="بخش‌های تنظیمات">{tabs.filter(t=>t.allowed).map(t=><button className={active===t.id?primary:secondary} key={t.id} onClick={()=>setTab(t.id)}>{t.icon}{t.label}</button>)}</nav></header>
    {readOnly&&<p role="status" className="settings-error">اعتبار آفلاین پایان یافته است؛ تغییر تنظیمات Host امکان‌پذیر نیست.</p>}
    {active==='profile'&&<ProfilePanel readOnly={readOnly}/>}
    {active==='options'&&<OptionsPanel readOnly={readOnly}/>}
    {active==='organizations'&&<OrganizationsPanel readOnly={readOnly}/>}
    {active==='appearance'&&<AppearancePanel/>}
    {active==='users'&&<UsersPanel readOnly={readOnly} canAssign={roles} username={currentUser?.username||''} grants={grants}/>}
    {active==='roles'&&<RolesPanel readOnly={readOnly} grants={grants}/>}
    {active==='audit'&&<AuditPanel/>}
    {active==='doctors'&&<section className={panel}><h3 className="text-lg font-bold">مدیریت پزشکان</h3><p>پزشکان فعال از بخش مدیریت پرسنل تعریف می‌شوند و در فهرست پزشک معالج بیمار در دسترس خواهند بود.</p><button className={primary} onClick={()=>setActiveModule('staff')}>ورود به مدیریت پرسنل و پزشکان</button></section>}
  </section>;
}
