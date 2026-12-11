import React,{useEffect,useState} from 'react';
import {apiRequest,formatApiError} from '../api/client';
import {gregorianToJalali} from '../utils/jalali';
import {DoctorSchedulesPanel} from './SettingsDoctorSchedules';

const panel='rounded-2xl border border-[#3D4050] bg-[#242631] p-5 space-y-4';
const field='block mt-2 rounded-xl border border-[#3D4050] bg-[#171821] p-3 text-sm';
const button='rounded-xl bg-[#8B5CF6] px-4 py-2.5 text-sm font-bold text-white disabled:opacity-45';
const root='api/v1/appointments/';
type Policy={allow_outside_working_hours:boolean;allow_on_non_working_days:boolean;default_duration_minutes:number};
type Month={package:null|{package_version:string};days:{jalali_date:string;is_official_holiday:boolean;events:{title:string}[]}[]};
type Backup={available:boolean;count:number|null;latest_modified:string|null;freshness?:'unknown'|'missing'|'recent'|'stale'|'clock_mismatch';age_seconds?:number|null};

export function BackupPanel(){
  const [result,setResult]=useState<Backup>();
  const [revision,reload]=useState(0);
  const [error,setError]=useState('');
  useEffect(()=>{
    let live=true;
    setResult(undefined);setError('');
    void apiRequest<Backup>('api/v1/clinic/backup-status/').then(r=>{if(live)setResult(r);})
      .catch(cause=>{if(live){setError(formatApiError(cause,'دریافت وضعیت پشتیبان ناموفق بود.'));setResult({available:false,count:null,latest_modified:null});}});
    return ()=>{live=false;};
  },[revision]);
  return <section className={panel}>
    <h3 className="font-bold">پشتیبان‌های سرور مطب</h3>
    {!result?<p role="status">در حال بررسی…</p>:!result.available?<p role="alert" className="settings-error">{error||"اطلاعات پوشه پشتیبان در دسترس نیست."}</p>:<>
      {(result.freshness==='missing'||result.count===0)&&<p role="alert" className="settings-error">هنوز فایل پشتیبان در سرور موجود نیست.</p>}
      {result.freshness==='stale'&&<p role="alert" className="settings-error">بیش از ۲۴ ساعت از آخرین تغییر فایل پشتیبان گذشته است.</p>}
      {result.freshness==='clock_mismatch'&&<p role="alert" className="settings-error">زمان فایل پشتیبان با ساعت سرور سازگار نیست.</p>}
      <p>تعداد فایل‌های پشتیبان موجود — {result.count?.toLocaleString('fa-IR')}</p>
      {result.latest_modified&&<p>آخرین تغییر فایل — {new Date(result.latest_modified).toLocaleString('fa-IR',{timeZone:'Asia/Tehran'})}</p>}
    </>}
    <p>این شمارش سلامت فایل یا موفقیت بازیابی را تأیید نمی‌کند. ایجاد و بررسی پشتیبان رمزگذاری‌شده روی سرور انجام می‌شود.</p>
    <p className="text-sm">مسئول Host باید نسخه رمزگذاری‌شده را در حافظه‌ای جدا از دیسک سرور نگهداری کند و کپسول بازیابی کلید را جداگانه حفظ کند. بازگردانی عملیاتی فقط پس از آزمون بازیابی ایزوله و تأیید مسئول انجام می‌شود.</p>
    <button className={button} disabled={!result} onClick={()=>reload(v=>v+1)}>بررسی مجدد</button>
  </section>;
}

function PolicyPanel({canEdit}:{canEdit:boolean}){
  const [policy,setPolicy]=useState<Policy>();
  const [busy,setBusy]=useState(false);
  const [confirmed,confirm]=useState(false);
  const [error,setError]=useState('');
  const [notice,setNotice]=useState('');
  const path=root+'scheduling-policy/';
  useEffect(()=>{
    let live=true;
    void apiRequest<Policy>(path).then(value=>{if(live)setPolicy(value);})
      .catch(cause=>{if(live)setError(formatApiError(cause,'دریافت سیاست ساعات کاری ناموفق بود.'));});
    return ()=>{live=false;};
  },[path]);
  async function save(e:React.FormEvent){
    e.preventDefault();
    if(!policy||busy||!canEdit||!confirmed)return;
    const {default_duration_minutes,allow_on_non_working_days,allow_outside_working_hours}=policy;
    if(!Number.isInteger(default_duration_minutes)||default_duration_minutes<1||default_duration_minutes>480){
      setError('مدت نوبت باید عددی صحیح بین ۱ و ۴۸۰ دقیقه باشد.');return;
    }
    setBusy(true);setError('');setNotice('');
    try{
      setPolicy(await apiRequest<Policy>(path,{method:'PATCH',body:JSON.stringify({default_duration_minutes,allow_on_non_working_days,allow_outside_working_hours})}));
      confirm(false);setNotice('سیاست ساعات کاری ذخیره شد.');
    }catch(cause){setError(formatApiError(cause,'ذخیره سیاست ساعات کاری ناموفق بود.'));}
    finally{setBusy(false);}
  }
  return <form className={panel} onSubmit={save} noValidate>
    <h3 className="font-bold">سیاست ساعات کاری و نوبت‌دهی</h3>
    {policy&&<fieldset disabled={busy||!canEdit} className="space-y-3" onChange={e=>{if((e.target as HTMLElement).getAttribute('name')!=='confirm'){confirm(false);setNotice('');}}}>
      <label className="block">مدت پیش‌فرض نوبت به دقیقه<input className={field} type="number" min="1" max="480" value={policy.default_duration_minutes||''} onChange={e=>setPolicy({...policy,default_duration_minutes:Number(e.target.value)})}/></label>
      {error&&<p className="settings-error" role="alert">{error}</p>}
      <label className="block"><input type="checkbox" checked={policy.allow_outside_working_hours} onChange={e=>setPolicy({...policy,allow_outside_working_hours:e.target.checked})}/> اجازه ثبت خارج از ساعات کاری</label>
      <label className="block"><input type="checkbox" checked={policy.allow_on_non_working_days} onChange={e=>setPolicy({...policy,allow_on_non_working_days:e.target.checked})}/> اجازه ثبت در روزهای غیرکاری</label>
      {canEdit&&<><label className="block"><input type="checkbox" name="confirm" checked={confirmed} onChange={e=>confirm(e.target.checked)}/> اعمال این سیاست برای مطب را تأیید می‌کنم</label>
        <button className={button} disabled={!confirmed}>ذخیره سیاست</button></>}
    </fieldset>}
    {!policy&&error&&<p className="settings-error" role="alert">{error}</p>}
    {notice&&<p className="settings-success" role="status">{notice}</p>}
  </form>;
}

export function CalendarPanel({readOnly,grants}:{readOnly:boolean;grants:string[]}){
  const now=new Date();
  const [y,m]=gregorianToJalali(now.getFullYear(),now.getMonth()+1,now.getDate());
  const [year,setYear]=useState(y);
  const [month,setMonth]=useState(m);
  const [revision,reload]=useState(0);
  const [calendar,setCalendar]=useState<Month>();
  const [failed,setFailed]=useState('');
  const [file,setFile]=useState<File>();
  const [busy,setBusy]=useState(false);
  const [notice,setNotice]=useState('');
  const [uploadError,setUploadError]=useState('');
  const canRead=grants.includes('appointments.calendar.read');
  const canImport=!readOnly&&grants.includes('appointments.calendar.manage');
  useEffect(()=>{
    if(!canRead)return;
    let live=true;
    setCalendar(undefined);setFailed('');
    void apiRequest<Month>(root+'calendar/month/?year='+year+'&month='+month)
      .then(value=>{if(live)setCalendar(value);}).catch(cause=>{if(live)setFailed(formatApiError(cause,'تقویم دریافت نشد.'));});
    return ()=>{live=false;};
  },[year,month,revision,canRead]);
  async function upload(){
    if(!canImport||!file||busy)return;
    const data=new FormData();data.append('package_file',file);
    setBusy(true);setNotice('');setUploadError('');
    try{
      const value=await apiRequest<{calendar_year:number}>(root+'calendar/packages/',{method:'POST',body:data});
      setYear(value.calendar_year);reload(v=>v+1);setFile(undefined);setNotice('بسته تقویم پس از بررسی امضا نصب شد.');
    }catch(cause){setUploadError(formatApiError(cause,'نصب بسته تقویم ناموفق بود.'));}
    finally{setBusy(false);}
  }
  const holidays=calendar?.days.filter(d=>d.is_official_holiday)||[];
  return <>
    {(canRead||canImport)&&<section className={panel}>
      <h3 className="font-bold">تقویم شمسی و تعطیلات رسمی</h3>
      {canRead&&<>
        <div className="flex gap-3">
          <label>سال<select className={field} value={year} onChange={e=>setYear(Number(e.target.value))}>{Array.from({length:201},(_,i)=>1300+i).map(n=><option key={n} value={n}>{n.toLocaleString('fa-IR',{useGrouping:false})}</option>)}</select></label>
          <label>ماه<select className={field} value={month} onChange={e=>setMonth(Number(e.target.value))}>{'فروردین اردیبهشت خرداد تیر مرداد شهریور مهر آبان آذر دی بهمن اسفند'.split(' ').map((name,i)=><option key={name} value={i+1}>{name}</option>)}</select></label>
        </div>
        {failed?<p role="alert" className="settings-error">{failed}</p>:!calendar?<p role="status">در حال دریافت…</p>:!calendar.package?<p>بسته معتبر این سال نصب نشده است. تعطیلات نامشخص است.</p>:<>
          <p>نسخه بسته فعال — {calendar.package.package_version}</p>
          {holidays.length?<ul>{holidays.map(d=><li key={d.jalali_date}><bdi>{d.jalali_date}</bdi> — {d.events.map(event=>event.title).join('، ')||'تعطیل رسمی'}</li>)}</ul>:<p>در این ماه تعطیل رسمی ثبت نشده است.</p>}
        </>}
      </>}
      {canImport&&<div className="space-y-3">
        <label className="inline-flex flex-wrap items-center gap-2 cursor-pointer rounded-xl border border-[#85869A] p-3 focus-within:ring-2">
          انتخاب بسته امضاشده تقویم
          <span className="break-all text-sm">{file?.name||'فایلی انتخاب نشده است'}</span>
          <input key={revision} type="file" accept=".zip,application/zip" className="sr-only" disabled={busy} onChange={e=>{setFile(e.target.files?.[0]);setNotice('');setUploadError('');}}/></label>
        <button className={button} disabled={!file||busy} onClick={()=>void upload()}>تأیید و نصب بسته</button>
        {uploadError&&<p role="alert" className="settings-error">{uploadError}</p>}
        {notice&&<p role="status" className="settings-success">{notice}</p>}
      </div>}
    </section>}
    {grants.includes('appointments.schedule.read')&&<>
      <PolicyPanel canEdit={!readOnly&&grants.includes('appointments.schedule.manage')}/>
      <DoctorSchedulesPanel canReadDoctors={grants.includes('doctors.read')||grants.includes('workforce.manage')} canEdit={!readOnly&&grants.includes('appointments.schedule.manage')}/>
    </>}
  </>;
}
