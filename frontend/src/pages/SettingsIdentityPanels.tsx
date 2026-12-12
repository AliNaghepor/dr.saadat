import React,{useEffect,useState} from 'react';
import {identityAdminApi,allAdminRoles,type AdminUser,type AdminRole,type PermissionItem,type AuditRow} from '../api/identityAdmin';
import {formatApiError} from '../api/client';

const card='rounded-2xl border border-[#3D4050] bg-[#242631] p-5 space-y-4';
const field='mt-2 w-full rounded-xl border border-[#3D4050] bg-[#171821] p-3 text-sm text-[#F4F3F8]';
const primary='rounded-xl bg-[#8B5CF6] px-4 py-2.5 text-sm font-bold text-white disabled:opacity-40';
const secondary='rounded-xl border border-[#3D4050] px-4 py-2.5 text-sm text-[#F4F3F8] disabled:opacity-40';
const passwordHelp='حداقل ۸ و حداکثر ۱۲۸ نویسه؛ رمز کاملاً عددی، رایج یا شبیه مشخصات حساب نباشد.';
const statusLabels={active:'فعال',inactive:'غیرفعال',locked:'قفل شده'};
const moduleLabels:Record<string,string>={identity:'کاربران و نقش‌ها',clinic:'مطب',patients:'بیماران',appointments:'نوبت‌ها',finance:'مالی',insurance:'بیمه',workforce:'پرسنل',inventory:'انبار',settings:'تنظیمات'};
function Feedback({error,notice}:{error:string;notice?:string}){return <>{error&&<p role="alert" className="settings-error whitespace-pre-line">{error}</p>}{notice&&<p role="status" className="settings-success">{notice}</p>}</>;}
function Confirm({checked,onChange,label}:{checked:boolean;onChange:(value:boolean)=>void;label:string}){return <label className="flex items-start gap-2 rounded-xl border border-[#3D4050] p-3 text-sm"><input type="checkbox" checked={checked} onChange={event=>onChange(event.target.checked)}/>{label}</label>;}
const policyPermissionLabels:Record<string,string>={
  'appointments.schedule.read':'مشاهدهٔ سیاست عمومی نوبت‌دهی',
  'appointments.schedule.manage':'تغییر مدت پیش‌فرض نوبت و سیاست تعطیلات رسمی',
};
const permissionDescription=(item:{code:string;description:string})=>policyPermissionLabels[item.code]??item.description;
function Pager({page,more,busy,onChange}:{page:number;more:boolean;busy:boolean;onChange:(page:number)=>void}){return <div className="flex items-center justify-between"><button type="button" className={secondary} disabled={busy||page===1} onClick={()=>onChange(page-1)}>قبلی</button><span>صفحه {page.toLocaleString('fa-IR')}</span><button type="button" className={secondary} disabled={busy||!more} onClick={()=>onChange(page+1)}>بعدی</button></div>;}
type UserEditor='create'|'edit'|'roles'|'password'|'status';
export function UsersPanel({readOnly,canAssign,username,grants}:{readOnly:boolean;canAssign:boolean;username:string;grants:string[]}){
  const [rows,setRows]=useState<AdminUser[]>([]),[roles,setRoles]=useState<AdminRole[]>([]);
  const [page,setPage]=useState(1),[more,setMore]=useState(false),[revision,setRevision]=useState(0);
  const [loading,setLoading]=useState(true),[busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('');
  const [editor,setEditor]=useState<UserEditor|null>(null),[target,setTarget]=useState<AdminUser|null>(null);
  const [draft,setDraft]=useState({username:'',first_name:'',last_name:'',password:''});
  const [confirmation,setConfirmation]=useState(''),[confirmed,setConfirmed]=useState(false),[roleIds,setRoleIds]=useState<number[]>([]);
  const [action,setAction]=useState<'lock'|'unlock'|'activate'|'deactivate'>('lock');
  useEffect(()=>{let active=true;setLoading(true);setError('');void identityAdminApi.users(page).then(response=>{if(active){setRows(response.results);setMore(Boolean(response.next));}}).catch(cause=>{if(active)setError(formatApiError(cause,'دریافت کاربران ناموفق بود.'));}).finally(()=>{if(active)setLoading(false);});return()=>{active=false;};},[page,revision]);
  useEffect(()=>{if(!canAssign)return;let active=true;void allAdminRoles().then(result=>{if(active)setRoles(result);}).catch(cause=>{if(active)setError(formatApiError(cause,'دریافت نقش‌ها ناموفق بود.'));});return()=>{active=false;};},[canAssign,revision]);
  function open(kind:UserEditor,user:AdminUser|null=null){
    if(readOnly||busy)return;
    setEditor(kind);setTarget(user);setDraft({username:user?.username||'',first_name:user?.first_name||'',last_name:user?.last_name||'',password:''});setConfirmation('');setConfirmed(false);setError('');setNotice('');
    setRoleIds(roles.filter(role=>user?.roles.includes(role.code)).map(role=>role.id));
    if(user)setAction(user.account_status==='active'?'lock':user.account_status==='locked'?'unlock':'activate');
  }
  function close(){setEditor(null);setTarget(null);setDraft({username:'',first_name:'',last_name:'',password:''});setConfirmation('');setConfirmed(false);}
  const chosen=roles.filter(role=>roleIds.includes(role.id));
  const effective=[...new Set(chosen.flatMap(role=>role.permissions))].sort();
  const previous=new Set(roles.filter(role=>target?.roles.includes(role.code)).flatMap(role=>role.permissions));
  const added=effective.filter(code=>!previous.has(code)),removed=[...previous].filter(code=>!effective.includes(code));
  async function save(event:React.FormEvent){
    event.preventDefault();if(!editor||busy||readOnly)return;setError('');setNotice('');
    if(editor!=='create'&&!target)return;
    if(['roles','status','password'].includes(editor)&&!confirmed){setError('ابتدا اثر این تغییر را بررسی و تأیید کنید.');return;}
    if(editor==='create'||editor==='edit'){
      const missing=[!draft.first_name.trim()?'نام الزامی است.':'',!draft.last_name.trim()?'نام خانوادگی الزامی است.':'',editor==='create'&&!draft.username.trim()?'نام کاربری الزامی است.':''].filter(Boolean);
      if(missing.length){setError(missing.join('\n'));return;}
    }
    if(editor==='create'||editor==='password'){
      if(draft.password.length<8||draft.password.length>128){setError(passwordHelp);return;}
      if(draft.password!==confirmation){setError('تکرار رمز عبور با رمز عبور یکسان نیست.');return;}
    }
    if(editor==='roles'&&(!canAssign||chosen.some(role=>!role.is_active||role.permissions.some(code=>!grants.includes(code))))){setError('تمام نقش‌ها باید فعال و در محدوده مجوزهای شما باشند.');return;}
    setBusy(true);
    try{
      if(editor==='create'){
        await identityAdminApi.createUser({...draft,username:draft.username.trim(),first_name:draft.first_name.trim(),last_name:draft.last_name.trim()});
        setNotice('حساب ایجاد شد؛ هنوز نقشی ندارد. برای دسترسی به بخش‌های مطب، نقش مجاز را جداگانه تعیین کنید.');
      }else if(target){
        if(editor==='edit')await identityAdminApi.updateUser(target.id,{first_name:draft.first_name.trim(),last_name:draft.last_name.trim()});
        if(editor==='roles')await identityAdminApi.assignRoles(target.id,roleIds);
        if(editor==='password')await identityAdminApi.resetPassword(target.id,draft.password);
        if(editor==='status')await identityAdminApi.status(target.id,action);
        setNotice('تغییر حساب ذخیره شد.');
      }
      close();setRevision(v=>v+1);
    }catch(cause){setError(formatApiError(cause,'ذخیره حساب ناموفق بود.'));}
    finally{setBusy(false);}
  }
  return <section className={card}>
    <header className="flex items-center justify-between gap-3"><div><h3 className="font-bold text-lg">حساب‌های کاربری</h3><p className="text-sm text-[#B9B8C8]">حساب، وضعیت ورود و نقش‌های دسترسی مستقل از پرونده پرسنل هستند.</p></div>{!readOnly&&<button className={primary} onClick={()=>open('create')} disabled={busy}>ایجاد کاربر</button>}</header>
    <Feedback error={error} notice={notice}/>
    {editor&&!readOnly&&<form noValidate onSubmit={save} className="rounded-xl border border-[#3D4050] p-4 space-y-4">
      <h4 className="font-bold">{editor==='create'?'کاربر جدید':({edit:'ویرایش اطلاعات',roles:'تعیین نقش‌ها',password:'بازنشانی رمز',status:'تغییر وضعیت حساب'}[editor])+' — '+target?.username}</h4>
      <fieldset disabled={busy} className="space-y-3">
        {(editor==='create'||editor==='edit')&&<div className="grid gap-3 sm:grid-cols-3"><label>نام کاربری<input className={field} value={draft.username} readOnly={editor!=='create'} autoComplete="off" maxLength={150} onChange={e=>setDraft(old=>({...old,username:e.target.value}))}/></label><label>نام<input className={field} value={draft.first_name} maxLength={150} onChange={e=>setDraft(old=>({...old,first_name:e.target.value}))}/></label><label>نام خانوادگی<input className={field} value={draft.last_name} maxLength={150} onChange={e=>setDraft(old=>({...old,last_name:e.target.value}))}/></label></div>}
        {(editor==='create'||editor==='password')&&<><p className="text-sm text-[#B9B8C8]">{passwordHelp} کاربر در ورود بعدی باید رمز را تغییر دهد.</p><div className="grid gap-3 sm:grid-cols-2"><label>رمز اولیه<input type="password" autoComplete="new-password" className={field} maxLength={128} value={draft.password} onChange={e=>{setDraft(old=>({...old,password:e.target.value}));setConfirmed(false);}}/></label><label>تکرار رمز<input type="password" autoComplete="new-password" maxLength={128} className={field} value={confirmation} onChange={e=>{setConfirmation(e.target.value);setConfirmed(false);}}/></label></div></>}
        {editor==='roles'&&<><p className="text-sm">نقش‌های فعلی: {target?.roles.map(code=>code==='manager'?'مدیر مطب':code).join('، ')||'بدون نقش'}</p><div className="grid gap-2 sm:grid-cols-2">{roles.map(role=><label key={role.id} className="flex items-center gap-2 rounded-lg border border-[#3D4050] p-3"><input type="checkbox" checked={roleIds.includes(role.id)} disabled={!role.is_active||role.permissions.some(code=>!grants.includes(code))} onChange={e=>{setRoleIds(old=>e.target.checked?[...old,role.id]:old.filter(id=>id!==role.id));setConfirmed(false);}}/>{role.name} ({role.code})</label>)}</div><details className="rounded-xl border border-[#3D4050] p-3"><summary>پیش‌نمایش مجوزها: {added.length} افزوده، {removed.length} حذف</summary><p dir="ltr" className="break-all text-sm">+ {added.join(', ')||'—'}</p><p dir="ltr" className="break-all text-sm">− {removed.join(', ')||'—'}</p></details></>}
        {editor==='status'&&<label>عملیات<select className={field} value={action} onChange={e=>{setAction(e.target.value as typeof action);setConfirmed(false);}}>{target?.account_status==='active'?<><option value="lock">قفل حساب</option><option value="deactivate">غیرفعال کردن</option></>:target?.account_status==='locked'?<><option value="unlock">رفع قفل</option><option value="deactivate">غیرفعال کردن</option></>:<option value="activate">فعال کردن</option>}</select></label>}
        {['roles','status','password'].includes(editor)&&<Confirm checked={confirmed} onChange={setConfirmed} label="اثر تغییر بر دسترسی یا ورود این حساب را بررسی کردم و تأیید می‌کنم."/>}
      </fieldset>
      <div className="flex gap-2"><button type="submit" className={primary} disabled={busy}>ذخیره</button><button type="button" className={secondary} disabled={busy} onClick={close}>انصراف</button></div>
    </form>}
    {loading?<p role="status">در حال دریافت کاربران…</p>:rows.length?<div className="divide-y divide-[#3D4050] rounded-xl border border-[#3D4050]">{rows.map(user=><div key={user.id} className="flex flex-wrap justify-between items-center gap-3 p-3"><div><strong>{user.first_name} {user.last_name}</strong><p className="text-sm" dir="ltr">{user.username}</p><p className="text-xs text-[#B9B8C8]">{statusLabels[user.account_status]} · {user.roles.map(code=>code==='manager'?'مدیر مطب':code).join('، ')||'بدون نقش'}{user.must_change_password?' · نیازمند تغییر رمز':''}</p></div>{!readOnly&&<div className="flex flex-wrap gap-2"><button className={secondary} disabled={busy} onClick={()=>open('edit',user)}>ویرایش</button>{user.username!==username&&<>{canAssign&&<button className={secondary} disabled={busy||roles.length===0} onClick={()=>open('roles',user)}>نقش‌ها</button>}<button className={secondary} disabled={busy} onClick={()=>open('password',user)}>بازنشانی رمز</button><button className={secondary} disabled={busy} onClick={()=>open('status',user)}>وضعیت</button></>}</div>}</div>)}</div>:<p>کاربری ثبت نشده است.</p>}
    <Pager page={page} more={more} busy={loading||busy} onChange={value=>{close();setPage(value);}}/>
  </section>;
}
export function RolesPanel({readOnly,grants}:{readOnly:boolean;grants:string[]}){
  const [rows,setRows]=useState<AdminRole[]>([]),[permissions,setPermissions]=useState<PermissionItem[]>([]);
  const [loading,setLoading]=useState(true),[busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState(''),[revision,setRevision]=useState(0);
  const [draft,setDraft]=useState<{id:number|null;code:string;name:string;is_active:boolean;ids:number[]}|null>(null),[confirmed,setConfirmed]=useState(false),[query,setQuery]=useState('');
  useEffect(()=>{let active=true;setLoading(true);setError('');void Promise.all([allAdminRoles(),identityAdminApi.permissions()]).then(([roles,catalog])=>{if(active){setRows(roles);setPermissions(catalog);}}).catch(cause=>{if(active)setError(formatApiError(cause,'دریافت نقش‌ها و مجوزها ناموفق بود.'));}).finally(()=>{if(active)setLoading(false);});return()=>{active=false;};},[revision]);
  const chosen=permissions.filter(item=>draft?.ids.includes(item.id));
  const old=rows.find(row=>row.id===draft?.id);
  const added=chosen.filter(item=>!old?.permissions.includes(item.code)),removed=(old?.permissions||[]).filter(code=>!chosen.some(item=>item.code===code));
  async function save(event:React.FormEvent){event.preventDefault();if(!draft||busy||readOnly)return;setError('');setNotice('');
    if(!draft.name.trim()){setError('نام نقش الزامی است.');return;}
    if(!/^[a-z][a-z0-9_]{0,63}$/.test(draft.code)){setError('شناسه نقش باید با حرف انگلیسی کوچک آغاز شود و فقط حروف کوچک، اعداد و زیرخط داشته باشد.');return;}
    if(chosen.some(item=>!grants.includes(item.code))){setError('نمی‌توانید مجوز خارج از دسترسی خود واگذار کنید.');return;}
    if(!confirmed){setError('پیش‌نمایش اثر تغییر نقش را تأیید کنید.');return;}
    setBusy(true);try{
      if(draft.id===null)await identityAdminApi.createRole({code:draft.code,name:draft.name.trim(),permission_ids:draft.ids});
      else await identityAdminApi.updateRole(draft.id,{name:draft.name.trim(),...(draft.is_active!==old?.is_active?{is_active:draft.is_active}:{}),...(added.length||removed.length?{permission_ids:draft.ids}:{})});
      setDraft(null);setConfirmed(false);setNotice('نقش ذخیره شد. کاربران باید برای بازنمایی مجوزهای جدید دوباره وارد شوند.');setRevision(v=>v+1);
    }catch(cause){setError(formatApiError(cause,'ذخیره نقش ناموفق بود.'));}finally{setBusy(false);}
  }
  return <section className={card}><header className="flex flex-wrap justify-between gap-3"><div><h3 className="text-lg font-bold">نقش‌ها و مجوزها</h3><p className="text-sm text-[#B9B8C8]">تغییر مجوزهای هر نقش بر همهٔ کاربران دارای آن نقش اثر می‌گذارد.</p></div>{!readOnly&&<button disabled={busy||loading} className={primary} onClick={()=>{setDraft({id:null,code:'',name:'',is_active:true,ids:[]});setConfirmed(false);setError('');}}>نقش جدید</button>}</header>
    <Feedback error={error} notice={notice}/>
    {draft&&!readOnly&&<form noValidate onSubmit={save} className="rounded-xl border border-[#3D4050] p-4 space-y-4"><fieldset disabled={busy} className="space-y-4"><div className="grid gap-3 sm:grid-cols-2"><label>نام نقش<input className={field} maxLength={100} value={draft.name} onChange={e=>{setDraft({...draft,name:e.target.value});setConfirmed(false);}}/></label><label>شناسه نقش<input dir="ltr" className={field} readOnly={draft.id!==null} maxLength={64} value={draft.code} onChange={e=>{setDraft({...draft,code:e.target.value});setConfirmed(false);}}/></label></div>{draft.id!==null&&<label className="flex gap-2"><input type="checkbox" checked={draft.is_active} onChange={e=>{setDraft({...draft,is_active:e.target.checked});setConfirmed(false);}}/>نقش فعال باشد</label>}
      <label>جستجوی مجوز<input className={field} value={query} onChange={e=>setQuery(e.target.value)} placeholder="کد یا توضیح مجوز"/></label>
      <div className="max-h-80 overflow-y-auto grid gap-2 sm:grid-cols-2">{permissions.filter(item=>(item.code+' '+permissionDescription(item)).toLowerCase().includes(query.toLowerCase())).map(item=><label key={item.id} className="flex items-start gap-2 border border-[#3D4050] rounded-lg p-2 text-sm"><input type="checkbox" disabled={!grants.includes(item.code)} checked={draft.ids.includes(item.id)} onChange={e=>{setDraft({...draft,ids:e.target.checked?[...draft.ids,item.id]:draft.ids.filter(id=>id!==item.id)});setConfirmed(false);}}/><span><span className="block font-medium" dir="ltr">{item.code}</span><span className="text-xs text-[#B9B8C8]">{permissionDescription(item)}</span></span></label>)}</div>
      <details className="border border-[#3D4050] rounded-lg p-3"><summary>اثر تغییر: {added.length} مجوز افزوده، {removed.length} حذف</summary><p dir="ltr" className="break-all text-sm">+ {added.map(item=>item.code).join(', ')||'—'}</p><p dir="ltr" className="break-all text-sm">− {removed.join(', ')||'—'}</p></details>
      <Confirm checked={confirmed} onChange={setConfirmed} label="تأیید می‌کنم تغییر نقش بر تمام کاربران دارای این نقش اعمال شود."/>
      </fieldset><div className="flex gap-2"><button type="submit" className={primary} disabled={busy}>ذخیره نقش</button><button type="button" className={secondary} disabled={busy} onClick={()=>setDraft(null)}>انصراف</button></div></form>}
    {loading?<p role="status">در حال دریافت نقش‌ها…</p>:rows.length?<div className="divide-y divide-[#3D4050] rounded-xl border border-[#3D4050]">{rows.map(role=><div key={role.id} className="p-3 space-y-2"><div className="flex flex-wrap justify-between gap-3"><div><strong>{role.name}</strong><p className="text-xs text-[#B9B8C8]">{role.code} · {role.is_active?'فعال':'غیرفعال'} · {role.permissions.length} مجوز</p></div>{!readOnly&&role.code!=='manager'&&<button className={secondary} disabled={busy||role.permissions.some(code=>!grants.includes(code))} onClick={()=>{setDraft({id:role.id,code:role.code,name:role.name,is_active:role.is_active,ids:permissions.filter(item=>role.permissions.includes(item.code)).map(item=>item.id)});setConfirmed(false);setQuery('');setError('');}}>ویرایش نقش</button>}</div><details><summary className="text-sm">مجوزهای فعلی</summary><p dir="ltr" className="break-all text-xs leading-6">{role.permissions.join('، ')||'—'}</p></details></div>)}</div>:<p>نقشی ثبت نشده است.</p>}
  </section>;
}
export function AuditPanel(){
  const [rows,setRows]=useState<AuditRow[]>([]),[page,setPage]=useState(1),[more,setMore]=useState(false),[loading,setLoading]=useState(true),[error,setError]=useState('');
  const [module,setModule]=useState(''),[action,setAction]=useState(''),[filters,setFilters]=useState({module:'',action:''});
  useEffect(()=>{let active=true;setLoading(true);setRows([]);setError('');void identityAdminApi.audit(page,filters.module,filters.action).then(response=>{if(active){setRows(response.results);setMore(Boolean(response.next));}}).catch(cause=>{if(active)setError(formatApiError(cause,'دریافت گزارش تغییرات ناموفق بود.'));}).finally(()=>{if(active)setLoading(false);});return()=>{active=false;};},[page,filters]);
  return <section className={card}><h3 className="text-lg font-bold">تاریخچه تغییرات و عملیات</h3><p className="text-sm text-[#B9B8C8]">عملیات ثبت‌شده روی سرور مطب فقط قابل مشاهده‌اند.</p>
    <form className="grid gap-3 sm:grid-cols-3 items-end" onSubmit={event=>{event.preventDefault();setPage(1);setFilters({module,action:action.trim()});}}><label>بخش<select className={field} value={module} onChange={e=>setModule(e.target.value)}><option value="">همه بخش‌ها</option>{Object.entries(moduleLabels).map(([code,label])=><option key={code} value={code}>{label}</option>)}</select></label><label>کد عملیات<input className={field} value={action} onChange={e=>setAction(e.target.value)} placeholder="identity.user.created"/></label><button className={primary}>اعمال فیلتر</button></form>
    <Feedback error={error}/>{loading?<p role="status">در حال دریافت گزارش…</p>:rows.length?<div className="divide-y divide-[#3D4050] border border-[#3D4050] rounded-xl">{rows.map(row=><article key={row.event_id} className="p-3 space-y-2"><div className="flex flex-wrap justify-between gap-2"><strong>{row.actor_username||'سیستم'} · {moduleLabels[row.module]||row.module}</strong><span className="text-xs">{new Date(row.occurred_at).toLocaleString('fa-IR',{calendar:'persian',timeZone:'Asia/Tehran',hourCycle:'h23'})}</span></div><p dir="ltr" className="text-sm break-all">{row.action} — {row.outcome}</p>{row.description&&<p className="text-sm">{row.description}</p>}<details><summary className="text-xs">جزئیات رکورد</summary><p className="text-xs break-all" dir="ltr">{row.object_type} / {row.object_id}</p><pre dir="ltr" className="max-h-60 overflow-auto whitespace-pre-wrap break-all text-xs">{JSON.stringify({before:row.before_data,after:row.after_data},null,2)}</pre></details></article>)}</div>:<p>عملیاتی با این فیلترها یافت نشد.</p>}
    <Pager page={page} more={more} busy={loading} onChange={setPage}/>
  </section>;
}
