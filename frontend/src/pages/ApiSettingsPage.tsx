import React,{useEffect,useState} from 'react';
import {readClinicAppearance,saveClinicAppearance,type ClinicAppearance} from '../utils/clinicAppearance';
import {Settings,Building2,ListChecks,Palette,Stethoscope,Plus,Pencil,RefreshCw,Save} from 'lucide-react';
import {useClinic} from '../context/ClinicContext';
import {preferencesApi,type Notation} from '../api/preferences';
import {ApiStaffDirectoryPage} from './ApiStaffDirectoryPage';
import {CalendarPanel,BackupPanel} from './SettingsOperations';
import { useClinicNavigationOptional } from '../context/ClinicNavigationContext';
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
  const [saved,setSaved]=useState<ClinicProfile|null>(null);
  const [logo,setLogo]=useState<{name:string;data:string}|null>();
  const preview=logo===undefined?data?.logo:logo?.data;
  const hasChanges = Boolean(data && saved && (logo !== undefined ||
    data.name.trim() !== saved.name || data.responsible_doctor_name.trim() !== saved.responsible_doctor_name ||
    data.address !== saved.address || data.phone_number !== saved.phone_number));
  function chooseLogo(file?:File){
    if(!file)return;
    setNotice('');setError('');
    if(file.size>1048576||!/^image\/(png|jpeg|webp)$/.test(file.type)){
      setError('تصویر PNG، JPEG یا WebP تا یک مگابایت انتخاب کنید.');return;
    }
    setBusy(true);
    const reader=new FileReader();
    reader.onload=()=>setLogo({name:file.name,data:String(reader.result)});
    reader.onerror=()=>setError('خواندن تصویر ممکن نشد.');
    reader.onloadend=()=>setBusy(false);
    reader.readAsDataURL(file);
  }
  const [submitted,setSubmitted]=useState(false);
  const [busy,setBusy]=useState(false);const [error,setError]=useState('');const [notice,setNotice]=useState('');
  const [revision,setRevision]=useState(0);
  useEffect(()=>{let active=true;setError('');void clinicProfileApi.get().then(value=>{if(active){setData(value);setSaved(value);}}).catch(cause=>{if(active)setError(formatApiError(cause,'دریافت مشخصات مطب ناموفق بود.'));});return()=>{active=false;};},[revision]);
  async function save(e:React.FormEvent){e.preventDefault();if(!data||!hasChanges||busy||readOnly)return;setError('');setNotice('');
    const {name,responsible_doctor_name,address,phone_number}=data;
    setSubmitted(true);
    const invalid=[!name.trim()?'نام مطب الزامی است.':'',!responsible_doctor_name.trim()?'نام پزشک مسئول الزامی است.':''].filter(Boolean);
    if(invalid.length)return;
    setBusy(true);try{const updated=await clinicProfileApi.update({name:name.trim(),responsible_doctor_name:responsible_doctor_name.trim(),address,phone_number,...(logo===undefined?{}:{logo:logo??{remove:true}})});setData(updated);setSaved(updated);setLogo(undefined);setNotice('مشخصات مطب ذخیره شد.');window.dispatchEvent(new Event(CLINIC_PROFILE_CHANGED));}catch(cause){setError(formatApiError(cause,'ذخیره مشخصات مطب ناموفق بود.'));}finally{setBusy(false);}
  }
  return <section className={panel}><h3 className="text-lg font-bold">مشخصات مطب</h3><Feedback error={error} notice={notice}/>{!data?<button className={secondary} onClick={()=>setRevision(v=>v+1)}>دریافت مجدد مشخصات</button>:<form className="space-y-4" onSubmit={save} noValidate><fieldset disabled={busy||readOnly} className="grid gap-4 sm:grid-cols-2">
    <div className="sm:col-span-2 flex flex-wrap items-center gap-4">
      {preview?<img src={preview} alt="پیش‌نمایش لوگوی مطب" className="size-20 rounded-lg bg-white object-contain"/>:<Building2 size={48}/>}
      <label className="text-sm">لوگوی مطب · PNG، JPEG یا WebP تا ۱ مگابایت
        <span className="mt-2 block rounded-lg border p-2 cursor-pointer focus-within:ring-2">{logo?.name||'انتخاب تصویر'}
        <input className="sr-only" type="file" accept="image/png,image/jpeg,image/webp" onChange={e=>{chooseLogo(e.target.files?.[0]);e.target.value='';}}/></span>
      </label>
      {preview&&<button type="button" className={secondary} onClick={()=>setLogo(null)}>حذف لوگو</button>}
      {logo!==undefined&&<button type="button" className={secondary} onClick={()=>setLogo(undefined)}>بازگردانی پیش‌نمایش</button>}
    </div>
    {([['name','نام مطب *',200],['responsible_doctor_name','نام پزشک مسئول *',200],['phone_number','شماره تماس',32]] as const).map(([key,label,max])=><label key={key} className="text-sm">{label}<input className={field} maxLength={max} aria-invalid={submitted&&key!=="phone_number"&&!data[key].trim()} value={data[key]} onChange={event=>setData(old=>old?{...old,[key]:event.target.value}:old)}/>{submitted&&key!=="phone_number"&&!data[key].trim()&&<span role="alert" className="settings-error block">{key==="name"?"نام مطب را وارد کنید.":"نام پزشک مسئول را وارد کنید."}</span>}</label>)}<label className="text-sm">منطقه زمانی<input readOnly value={data.timezone} className={field}/></label><label className="sm:col-span-2 text-sm">نشانی<textarea className={field} rows={3} maxLength={2000} value={data.address} onChange={event=>setData(old=>old?{...old,address:event.target.value}:old)}/></label></fieldset>
      <figure className="space-y-2" aria-label="پیش‌نمایش مشخصات روی برگه">
        <figcaption className="text-sm font-bold">پیش‌نمایش مشخصات روی برگه</figcaption>
        <div className="rounded-xl border border-slate-200 bg-white p-4 text-slate-900">
          <div className="flex items-center gap-3">
            {preview ? <img src={preview} alt="" className="size-12 shrink-0 object-contain"/> : <Building2 size={28} aria-hidden="true"/>}
            <div className="min-w-0 break-words"><p className="font-bold">{data.name.trim() || 'نام مطب'}</p><p className="text-sm">{data.responsible_doctor_name.trim() || 'نام پزشک مسئول'}</p></div>
          </div>
          {(data.address || data.phone_number) && <p className="mt-3 break-words border-t border-slate-200 pt-2 text-sm">{data.address}{data.address && data.phone_number && ' · '}<bdi>{data.phone_number}</bdi></p>}
        </div>
      </figure>
      <div className="flex flex-wrap items-center gap-3">
        <button type="submit" className={primary} disabled={busy||readOnly||!hasChanges}><Save size={16}/> ذخیره مشخصات</button>
        {hasChanges && !readOnly && <><button type="button" className={secondary} disabled={busy}
          onClick={()=>{setData(saved);setLogo(undefined);setSubmitted(false);setError('');setNotice('');}}>لغو تغییرات</button>
          <p className="text-xs text-[#B9B8C8]">تغییرات هنوز ذخیره نشده‌اند.</p></>}
      </div>
    </form>}</section>;
}
function OptionsPanel({readOnly}:{readOnly:boolean}){
  const [rows,setRows]=useState<PatientOption[]>([]);const [category,setCategory]=useState<PatientOptionCategory>('marital_status');
  const [draft,setDraft]=useState('');const [editing,setEditing]=useState<PatientOption|null>(null);const [busy,setBusy]=useState(false);const [loading,setLoading]=useState(true);const [error,setError]=useState('');const [notice,setNotice]=useState('');
  const load=async()=>{setLoading(true);setError('');try{setRows(await patientOptionsApi.list(true));}catch(cause){setError(formatApiError(cause,'دریافت فهرست گزینه‌ها ناموفق بود.'));}finally{setLoading(false);}};
  useEffect(()=>{void load();},[]);
  const [search,setSearch]=useState('');
  const [order,setOrder]=useState('0');
  const reset=()=>{setEditing(null);setDraft('');setOrder('0');};
  async function save(e:React.FormEvent){e.preventDefault();if(busy||readOnly)return;setError('');setNotice('');const label=draft.trim();const max=editing?150:category==='marital_status'?32:100;
    const sort_order=Number(order);
    if(!order.trim()||!Number.isInteger(sort_order)||sort_order<0||sort_order>32767){setError('ترتیب نمایش باید عدد صحیح بین ۰ و ۳۲۷۶۷ باشد.');return;}
    if(!label||label.length>max){setError('عنوان گزینه الزامی است و باید حداکثر '+max+' نویسه داشته باشد.');return;}
    if(rows.some(row=>row.category===category&&row.label.trim()===label&&row.id!==editing?.id)){setError('این عنوان قبلاً در همین فهرست ثبت شده است.');return;}
    setBusy(true);try{if(editing)await patientOptionsApi.update(editing.id,{label,sort_order});else await patientOptionsApi.create({category,value:label,label,sort_order});reset();setSearch("");await load();setNotice('گزینه ذخیره شد.');}catch(cause){setError(formatApiError(cause,'ذخیره گزینه ناموفق بود.'));}finally{setBusy(false);}
  }
  async function toggle(row:PatientOption){if(busy||readOnly)return;setBusy(true);setError('');setNotice('');try{await patientOptionsApi.update(row.id,{is_active:!row.is_active});await load();setNotice('وضعیت گزینه تغییر کرد.');}catch(cause){setError(formatApiError(cause,'تغییر وضعیت گزینه ناموفق بود.'));}finally{setBusy(false);}}
  const filtered=rows.filter(row=>row.category===category&&row.label.includes(search.trim()));
  return <section className={panel}><div className="flex flex-wrap items-center justify-between gap-3"><div><h3 className="text-lg font-bold">فهرست‌های پایه پرونده بیمار</h3><p className="mt-1 text-sm text-[#B9B8C8]">تغییر عنوان و غیرفعال‌کردن گزینه، سوابق قبلی بیمار را حذف نمی‌کند.</p></div><button className={secondary} disabled={busy||loading} onClick={()=>void load()}><RefreshCw size={16}/> تازه‌سازی</button></div><div className="flex flex-wrap gap-2">{Object.entries(categories).map(([id,label])=><button key={id} disabled={busy} className={category===id?primary:secondary} onClick={()=>{setCategory(id as PatientOptionCategory);reset();setSearch("");setError('');setNotice('');}}>{label}</button>)}</div>
    <label className="block">جستجو در فهرست<input className={field} type="search" value={search} onChange={e=>setSearch(e.target.value)}/></label>
    {!readOnly&&<form onSubmit={save} noValidate className="flex flex-wrap items-end gap-3"><label className="min-w-[220px] flex-1 text-sm">{editing?'ویرایش عنوان':'عنوان گزینه جدید'}<input value={draft} className={field} onChange={event=>setDraft(event.target.value)} disabled={busy}/></label><label>ترتیب نمایش<input className={field} type="number" min="0" max="32767" value={order} onChange={e=>setOrder(e.target.value)} disabled={busy}/></label><button className={primary} disabled={busy||loading}><Plus size={16}/>{editing?'ذخیره عنوان':'افزودن گزینه'}</button>{editing&&<button type="button" className={secondary} onClick={reset}>انصراف</button>}</form>}
    <Feedback error={error} notice={notice}/>{loading?<p role="status">در حال دریافت فهرست…</p>:!filtered.length?<p className="rounded-xl border border-[#3D4050] p-5 text-[#B9B8C8]">{search.trim()?'گزینه‌ای با این عنوان پیدا نشد.':'گزینه‌ای تعریف نشده است.'}</p>:<div className="divide-y divide-[#3D4050] rounded-xl border border-[#3D4050]">{filtered.map(row=><div key={row.id} className="flex flex-wrap items-center justify-between gap-3 p-3"><div><strong>{row.label}</strong> · ترتیب {row.sort_order.toLocaleString("fa-IR")}<span className="mr-3 text-xs">{row.is_active?'فعال':'غیرفعال'}</span></div>{!readOnly&&<div className="flex gap-2"><button className={secondary} disabled={busy} onClick={()=>{setEditing(row);setDraft(row.label);setOrder(String(row.sort_order));}}><Pencil size={14}/> ویرایش</button><button className={secondary} disabled={busy} onClick={()=>void toggle(row)}>{row.is_active?'غیرفعال کردن':'فعال کردن'}</button></div>}</div>)}</div>}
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
function AppearancePanel({readOnly}:{readOnly:boolean}){
  const [appearance,setAppearance]=useState<ClinicAppearance>(readClinicAppearance);
  const { currentUser, updateOwnToothNumberDisplay }=useClinic();
  const [notation,setNotation]=useState<Notation>();
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [notice,setNotice]=useState('');
  useEffect(()=>{
    let active=true;
    void preferencesApi.dental().then(value=>{if(active)setNotation(value.notation);})
      .catch(cause=>{if(active)setError(formatApiError(cause,'دریافت روش شماره‌گذاری ناموفق بود.'));});
    return ()=>{active=false;};
  },[]);
  async function save(id:Notation){
    if(readOnly||busy||!notation)return;
    setBusy(true);setError('');setNotice('');
    try{
      if(!await updateOwnToothNumberDisplay(id)) throw new Error('ذخیرهٔ روش شماره‌گذاری ناموفق بود.');
      setNotation(id);setNotice('روش شماره‌گذاری ذخیره شد.');
    }catch(cause){setError(formatApiError(cause,'ذخیره تنظیمات شخصی ناموفق بود.'));}
    finally{setBusy(false);}
  }
  return <section className={panel} aria-label="ظاهر و تنظیمات شخصی">
    <div className="space-y-3">
      <h3 className="font-bold">پوستهٔ نرم‌افزار</h3>
      <p className="text-sm text-[var(--text-secondary)]">پوسته روی صفحه ورود، منوها، ماژول‌ها و پنجره‌ها اعمال و روی همین دستگاه ذخیره می‌شود.</p>
      <div className="clinic-theme-options">
        {([{id:'royal',label:'بنفش سلطنتی روشن',description:'زمینه روشن، بنفش ملایم و متن خوانا',colors:['#eee9f8','#693bb0','#f5f3fa','#ffffff']},{id:'midnight',label:'سرمه‌ای تیره',description:'زمینه سرمه‌ای، متن روشن و کنتراست بالا',colors:['#172337','#5149ae','#101827','#eef3fc']}] as const).map(item=><button key={item.id} type="button" aria-pressed={appearance===item.id} onClick={()=>{saveClinicAppearance(item.id);setAppearance(item.id);}}>
          <strong>{item.label}</strong><small>{item.description}</small><span className="clinic-palette" aria-hidden="true">{item.colors.map(color=><i key={color} className="clinic-swatch" style={{background:color}}/>)}</span>
        </button>)}
      </div>
    </div>
    <Feedback error={error} notice={notice}/>
    <fieldset disabled={readOnly||busy||!notation} className="flex flex-wrap gap-2">
      <legend className="mb-2 font-bold">شماره‌گذاری دندان در چارت بیمار</legend>
      {(['fdi','palmer'] as const).map(id=><button key={id} type="button" aria-pressed={(currentUser?.toothNumberDisplay??notation)===id}
        className={(currentUser?.toothNumberDisplay??notation)===id?primary:secondary} onClick={()=>void save(id)}>{id==='fdi'?'FDI':'Palmer'}</button>)}
    </fieldset>
  </section>;
}
type Tab='profile'|'options'|'organizations'|'appearance'|'doctors'|'users'|'roles'|'audit'|'calendar'|'backup';
export function ApiSettingsPage(){
  const {currentUser}=useClinic();const license=useApiLicenseStatus();
  const grants=currentUser?.apiPermissionCodes||[];const manage=grants.includes('settings.manage');const org=grants.includes('organizations.manage');const workforce=grants.includes('workforce.manage');
  const readOnly=license?.read_only===true;
  const users=grants.includes('users.manage'),roles=grants.includes('roles.manage'),audit=grants.includes('audit.read');
  const tabs:Array<{id:Tab;label:string;icon:React.ReactNode;allowed:boolean}>=[
    {id:'appearance',label:'ظاهر و پوسته',icon:<Palette size={18}/>,allowed:currentUser?.authorizationSource==='api'||manage},
    {id:'options',label:'فهرست‌های پایه',icon:<ListChecks size={18}/>,allowed:manage},
    {id:'profile',label:'هویت و اطلاعات مطب',icon:<Building2 size={18}/>,allowed:manage},
    {id:'calendar',label:'متادیتای تقویم رسمی کشور',icon:<ListChecks size={18}/>,allowed:grants.some(g=>['appointments.calendar.read','appointments.calendar.manage','appointments.schedule.read'].includes(g))},
    {id:'users',label:'کاربران و سطوح دسترسی',icon:<Settings size={18}/>,allowed:users},
    {id:'roles',label:'نقش‌ها و مجوزها',icon:<ListChecks size={18}/>,allowed:roles},
    {id:'backup',label:'پشتیبان‌گیری',icon:<Save size={18}/>,allowed:manage},
    {id:'audit',label:'لاگ و ممیزی رویدادها',icon:<ListChecks size={18}/>,allowed:audit},
    {id:'organizations',label:'سازمان‌ها',icon:<Building2 size={18}/>,allowed:org},
    {id:'doctors',label:'پزشکان',icon:<Stethoscope size={18}/>,allowed:workforce},
  ];
  const preferredPanel = useClinicNavigationOptional()?.activePanel;
  const defaultTab = () => tabs.find(item => item.allowed && item.id === 'profile')?.id ??
    tabs.find(item => item.allowed && item.id !== 'appearance')?.id ?? 'appearance';
  const [tab,setTab]=useState<Tab>(() => tabs.find(item => item.allowed && item.id === preferredPanel)?.id ?? defaultTab());
  const active=tabs.some(t=>t.id===tab&&t.allowed)?tab:defaultTab();
  if(!tabs.some(item=>item.allowed))return <p role="alert">مجوز ورود به تنظیمات را ندارید.</p>;
  return <section dir="rtl" className="clinic-settings-workspace">
    <header className="clinic-settings-header"><div><small>خانه / تنظیمات</small><h2><Settings size={22} aria-hidden="true"/>تنظیمات مطب</h2></div></header>
    <nav className="clinic-settings-tabs" aria-label="بخش‌های تنظیمات">
      {tabs.filter(t=>t.allowed).map(t=><button type="button" key={t.id} aria-pressed={active===t.id} onClick={()=>setTab(t.id)}>{t.icon}{t.label}</button>)}
    </nav>

    {active==='profile'&&<ProfilePanel readOnly={readOnly}/>}
    {active==='options'&&<OptionsPanel readOnly={readOnly}/>}
    {active==='organizations'&&<OrganizationsPanel readOnly={readOnly}/>}
    {active==='appearance'&&<AppearancePanel readOnly={readOnly}/>}
    {active==='users'&&<UsersPanel readOnly={readOnly} canAssign={roles} username={currentUser?.username||''} grants={grants}/>}
    {active==='roles'&&<RolesPanel readOnly={readOnly} grants={grants}/>}
    {active==='audit'&&<AuditPanel/>}
    {active==='doctors'&&<ApiStaffDirectoryPage doctorsOnly readOnly={readOnly}/>}
    {active==='calendar'&&<CalendarPanel readOnly={readOnly} grants={grants}/>}
    {active==='backup'&&<BackupPanel/>}
  </section>;
}
