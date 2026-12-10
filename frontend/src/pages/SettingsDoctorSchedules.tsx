import React,{useEffect,useState} from 'react';
import {apiRequest,formatApiError} from '../api/client';
import {doctorsApi,type ApiDoctor} from '../api/doctors';
import {gregorianToJalali,jalaliToGregorian,toEnglishDigits,toPersianDigits} from '../utils/jalali';

const panel='rounded-2xl border border-[#3D4050] bg-[#242631] p-5 space-y-4';
const field='w-full rounded-xl border border-[#3D4050] bg-[#171821] p-2 text-sm text-[#F4F3F8] disabled:opacity-60';
const primary='rounded-xl bg-[#8B5CF6] px-4 py-2 text-sm font-bold text-white disabled:opacity-45';
const secondary='rounded-xl border border-[#3D4050] px-4 py-2 text-sm disabled:opacity-45';
type Interval={is_working:boolean;start_time:string|null;end_time:string|null;break_start:string|null;break_end:string|null};
type Day=Interval&{weekday:number};
type Exception=Interval&{id:number;exception_date:string;reason:string};
const weekdays=[{day:5,label:'شنبه'},{day:6,label:'یکشنبه'},{day:0,label:'دوشنبه'},{day:1,label:'سه‌شنبه'},{day:2,label:'چهارشنبه'},{day:3,label:'پنجشنبه'},{day:4,label:'جمعه'}];
const intervalFields=[['start_time','شروع کار'],['end_time','پایان کار'],['break_start','شروع استراحت'],['break_end','پایان استراحت']] as const;
const closed=():Interval=>({is_working:false,start_time:null,end_time:null,break_start:null,break_end:null});
const minute=(value:string|null)=>value?value.slice(0,5):null;
function intervalBody(value:Interval):Interval{
  return value.is_working?{is_working:true,start_time:minute(value.start_time),end_time:minute(value.end_time),break_start:minute(value.break_start),break_end:minute(value.break_end)}:closed();
}
function validateInterval(value:Interval):string{
  if(!value.is_working)return '';
  const {start_time:start,end_time:end,break_start:bs,break_end:be}=intervalBody(value);
  if(!start||!end||start>=end)return 'شروع و پایان کار را وارد کنید؛ شروع باید قبل از پایان باشد.';
  if(Boolean(bs)!==Boolean(be))return 'شروع و پایان استراحت باید با هم مشخص شوند.';
  if(bs&&be&&!(start<=bs&&bs<be&&be<=end))return 'استراحت باید کاملاً در ساعات کاری باشد.';
  return '';
}
function toIsoDate(value:string):string{
  const match=/^(\d{4})[/-](\d{2})[/-](\d{2})$/.exec(toEnglishDigits(value.trim()));
  if(!match)throw new RangeError();
  const [year,month,day]=jalaliToGregorian(Number(match[1]),Number(match[2]),Number(match[3]));
  return [String(year).padStart(4,'0'),String(month).padStart(2,'0'),String(day).padStart(2,'0')].join('-');
}
function dateLabel(value:string):string{
  const [year,month,day]=value.split('-').map(Number);
  const [jy,jm,jd]=gregorianToJalali(year,month,day);
  return toPersianDigits([jy,String(jm).padStart(2,'0'),String(jd).padStart(2,'0')].join('/'));
}
function IntervalFields({value,onChange,label,disabled}:{value:Interval;onChange:(value:Interval)=>void;label:string;disabled:boolean}){
  return <>
    <label className="flex items-center gap-2 text-sm"><input type="checkbox" aria-label={label+' روز کاری'} disabled={disabled} checked={value.is_working} onChange={event=>onChange(event.target.checked?{...value,is_working:true}:closed())}/> روز کاری</label>
    <div className="grid grid-cols-2 md:grid-cols-4 gap-2">
      {intervalFields.map(([key,title])=><label key={key} className="text-xs text-[#B9B8C8]">{title}<input type="time" step={60} dir="ltr" aria-label={label+' '+title} disabled={disabled||!value.is_working} value={minute(value[key])||''} className={field+' mt-1'} onChange={event=>onChange({...value,[key]:event.target.value||null})}/></label>)}
    </div>
  </>;
}
function ScheduleEditor({doctorId,canEdit}:{doctorId:string;canEdit:boolean}){
  const [days,setDays]=useState<Day[]|null>(null);
  const [exceptions,setExceptions]=useState<Exception[]|null>(null);
  const [configured,setConfigured]=useState(false);
  const [revision,setRevision]=useState(0);
  const [weeklyConfirm,setWeeklyConfirm]=useState(false);
  const [exceptionConfirm,setExceptionConfirm]=useState(false);
  const [deleteId,setDeleteId]=useState<number|null>(null);
  const [exception,setException]=useState<Interval>(closed);
  const [exceptionDate,setExceptionDate]=useState('');
  const [reason,setReason]=useState('');
  const [busy,setBusy]=useState(false);
  const [loadError,setLoadError]=useState('');
  const [weeklyError,setWeeklyError]=useState('');
  const [exceptionError,setExceptionError]=useState('');
  const [notice,setNotice]=useState('');
  const root='api/v1/appointments/schedules/'+encodeURIComponent(doctorId)+'/';
  useEffect(()=>{
    let live=true;setLoadError('');setDays(null);setExceptions(null);
    void Promise.all([apiRequest<Day[]>(root),apiRequest<Exception[]>(root+'exceptions/')]).then(([week,overrides])=>{
      if(!live)return;
      setConfigured(week.length===7&&new Set(week.map(day=>day.weekday)).size===7);
      setDays(weekdays.map(({day})=>({weekday:day,...intervalBody(week.find(item=>item.weekday===day)||closed())})));
      setExceptions(overrides);
    }).catch(cause=>{if(live)setLoadError(formatApiError(cause,'دریافت ساعات کاری پزشک ناموفق بود.'));});
    return ()=>{live=false;};
  },[root,revision]);
  function changeDay(weekday:number,value:Interval){
    setDays(old=>old?.map(item=>item.weekday===weekday?{weekday,...value}:item)||null);
    setWeeklyConfirm(false);setWeeklyError('');setNotice('');
  }
  async function saveWeek(event:React.FormEvent){
    event.preventDefault();if(!canEdit||busy||!days||!weeklyConfirm)return;
    const problems=days.flatMap(day=>{const message=validateInterval(day);return message?[weekdays.find(x=>x.day===day.weekday)?.label+': '+message]:[];});
    if(problems.length){setWeeklyError(problems.join('\n'));return;}
    setBusy(true);setWeeklyError('');setNotice('');
    try{
      const data=await apiRequest<Day[]>(root,{method:'PUT',body:JSON.stringify({days:days.map(day=>({weekday:day.weekday,...intervalBody(day)}))})});
      setDays(weekdays.map(({day})=>({weekday:day,...intervalBody(data.find(item=>item.weekday===day)||closed())})));
      setConfigured(true);setWeeklyConfirm(false);setNotice('برنامه هفتگی پزشک ذخیره شد.');
    }catch(cause){setWeeklyError(formatApiError(cause,'ذخیره برنامه هفتگی ناموفق بود.'));}
    finally{setBusy(false);}
  }
  async function saveException(event:React.FormEvent){
    event.preventDefault();if(!canEdit||busy||!exceptions||!exceptionConfirm)return;
    setExceptionError('');setNotice('');
    let date:string;try{date=toIsoDate(exceptionDate);}catch{setExceptionError('تاریخ شمسی معتبر را با قالب سال/ماه/روز وارد کنید.');return;}
    const issue=validateInterval(exception);if(issue){setExceptionError(issue);return;}
    if(reason.trim().length>250){setExceptionError('دلیل استثنا حداکثر ۲۵۰ نویسه است.');return;}
    setBusy(true);
    try{
      const saved=await apiRequest<Exception>(root+'exceptions/',{method:'POST',body:JSON.stringify({exception_date:date,reason:reason.trim(),...intervalBody(exception)})});
      setExceptions(old=>[...(old||[]).filter(item=>item.exception_date!==saved.exception_date),saved].sort((a,b)=>a.exception_date.localeCompare(b.exception_date)));
      setExceptionConfirm(false);setExceptionDate('');setReason('');setException(closed());setNotice('استثنای تاریخ‌دار ذخیره شد.');
    }catch(cause){setExceptionError(formatApiError(cause,'ذخیره استثنا ناموفق بود.'));}
    finally{setBusy(false);}
  }
  async function deleteException(){
    if(!canEdit||busy||deleteId===null)return;
    setBusy(true);setExceptionError('');setNotice('');
    try{await apiRequest<void>(root+'exceptions/'+deleteId+'/',{method:'DELETE'});setExceptions(old=>(old||[]).filter(item=>item.id!==deleteId));setDeleteId(null);setNotice('استثنا حذف شد؛ برنامه هفتگی دوباره مبناست.');}
    catch(cause){setExceptionError(formatApiError(cause,'حذف استثنا ناموفق بود.'));}
    finally{setBusy(false);}
  }
  if(loadError)return <div role="alert" className="settings-error">{loadError} <button type="button" className="underline" onClick={()=>setRevision(v=>v+1)}>تلاش مجدد</button></div>;
  if(!days||!exceptions)return <p role="status">در حال دریافت برنامه پزشک…</p>;
  return <div className="space-y-5">
    {notice&&<p role="status" className="settings-success">{notice}</p>}
    <form noValidate onSubmit={saveWeek} className="space-y-3">
      <h4 className="font-bold">برنامه هفتگی</h4>
      {!configured&&<p className="text-sm text-[#B9B8C8]">برنامه کامل هفت‌روزه هنوز تعریف نشده است. ساعت‌ها را بررسی کنید؛ روزهای بدون ساعت پس از ذخیره تعطیل محسوب می‌شوند.</p>}
      <fieldset disabled={busy||!canEdit} className="space-y-2">
        {days.map(day=>{const label=weekdays.find(item=>item.day===day.weekday)!.label;return <div key={day.weekday} className="grid gap-3 md:grid-cols-[100px_110px_1fr] items-center rounded-xl border border-[#3D4050] p-3"><strong>{label}</strong><IntervalFields value={day} label={label} disabled={busy||!canEdit} onChange={value=>changeDay(day.weekday,value)}/></div>;})}
        {canEdit&&<label className="flex gap-2"><input type="checkbox" checked={weeklyConfirm} onChange={event=>setWeeklyConfirm(event.target.checked)}/> ثبت برنامه کامل هفت روز هفته را تأیید می‌کنم.</label>}
        {canEdit&&<button type="submit" className={primary} disabled={!weeklyConfirm||busy}>ذخیره برنامه هفتگی</button>}
      </fieldset>
      {weeklyError&&<p role="alert" className="settings-error whitespace-pre-line">{weeklyError}</p>}
    </form>
    <section className="border-t border-[#3D4050] pt-4 space-y-3">
      <h4 className="font-bold">استثناهای تاریخ‌دار</h4><p className="text-sm text-[#B9B8C8]">استثنای یک تاریخ جایگزین برنامه هفتگی همان روز می‌شود. ثبت مجدد همان تاریخ، استثنای قبلی را جایگزین می‌کند.</p>
      {canEdit&&<form noValidate onSubmit={saveException} className="rounded-xl border border-[#3D4050] p-3 space-y-3"><fieldset disabled={busy} className="space-y-3">
        <div className="grid sm:grid-cols-2 gap-3"><label className="text-sm">تاریخ شمسی استثنا<input className={field} placeholder="۱۴۰۵/۱۰/۰۱" value={exceptionDate} maxLength={10} onChange={event=>{setExceptionDate(event.target.value);setExceptionConfirm(false);}}/></label><label className="text-sm">دلیل تغییر<input className={field} value={reason} maxLength={250} onChange={event=>{setReason(event.target.value);setExceptionConfirm(false);}}/></label></div>
        <IntervalFields value={exception} label="استثنا" disabled={busy} onChange={value=>{setException(value);setExceptionConfirm(false);}}/>
        <label className="flex gap-2"><input type="checkbox" checked={exceptionConfirm} onChange={event=>setExceptionConfirm(event.target.checked)}/> اعمال استثنا در این تاریخ را تأیید می‌کنم.</label>
        <button type="submit" disabled={!exceptionConfirm||busy} className={primary}>ذخیره استثنا</button>
      </fieldset></form>}
      {exceptionError&&<p role="alert" className="settings-error">{exceptionError}</p>}
      {!exceptions.length?<p className="text-sm text-[#B9B8C8]">استثنایی تعریف نشده است.</p>:exceptions.map(item=><article key={item.id} className="rounded-xl border border-[#3D4050] p-3 space-y-2"><div className="flex flex-wrap justify-between items-center gap-2"><strong>{dateLabel(item.exception_date)} — {item.is_working?'روز کاری':'تعطیل'}</strong>{canEdit&&<div className="flex gap-2"><button type="button" className={secondary} disabled={busy} onClick={()=>{setExceptionDate(toEnglishDigits(dateLabel(item.exception_date)));setReason(item.reason);setException(intervalBody(item));setExceptionConfirm(false);}}>ویرایش استثنا</button><button type="button" className={secondary} disabled={busy} onClick={()=>setDeleteId(item.id)}>حذف استثنا</button></div>}</div>{item.reason&&<p>{item.reason}</p>}{item.is_working&&<p dir="ltr" className="text-right">{minute(item.start_time)} – {minute(item.end_time)}{item.break_start?' | '+minute(item.break_start)+' – '+minute(item.break_end):''}</p>}{deleteId===item.id&&canEdit&&<div className="settings-error"><p>با حذف این استثنا، برنامه هفتگی جایگزین می‌شود. تأیید می‌کنید؟</p><div className="mt-2 flex gap-2"><button className={primary} disabled={busy} onClick={()=>void deleteException()}>تأیید حذف استثنا</button><button className={secondary} disabled={busy} onClick={()=>setDeleteId(null)}>انصراف</button></div></div>}</article>)}
    </section>
  </div>;
}
export function DoctorSchedulesPanel({canReadDoctors,canEdit}:{canReadDoctors:boolean;canEdit:boolean}){
  const [doctors,setDoctors]=useState<ApiDoctor[]>([]);
  const [query,setQuery]=useState('');
  const [search,setSearch]=useState('');
  const [page,setPage]=useState(1);
  const [more,setMore]=useState(false);
  const [loading,setLoading]=useState(false);
  const [error,setError]=useState('');
  const [selected,setSelected]=useState<ApiDoctor|null>(null);
  const [revision,setRevision]=useState(0);
  useEffect(()=>{
    if(!canReadDoctors)return;
    let live=true;setLoading(true);setError('');setDoctors([]);
    void doctorsApi.list({page,page_size:20,q:search}).then(data=>{if(live){setDoctors(data.results);setMore(Boolean(data.next));}}).catch(cause=>{if(live)setError(formatApiError(cause,'دریافت پزشکان ناموفق بود.'));}).finally(()=>{if(live)setLoading(false);});
    return ()=>{live=false;};
  },[canReadDoctors,page,search,revision]);
  return <section className={panel}>
    <h3 className="font-bold">برنامه کاری پزشکان</h3>
    {!canReadDoctors?<p className="text-sm text-[#B9B8C8]">برای انتخاب پزشک، مجوز مشاهده فهرست پزشکان لازم است.</p>:<>
      <form className="flex gap-2" onSubmit={event=>{event.preventDefault();setPage(1);setSearch(query.trim());setSelected(null);}}><input aria-label="جستجوی پزشک برای برنامه کاری" className={field} value={query} onChange={event=>setQuery(event.target.value)} placeholder="نام پزشک"/><button className={primary}>جستجو</button></form>
      {error?<p role="alert" className="settings-error">{error} <button className="underline" onClick={()=>setRevision(v=>v+1)}>تلاش مجدد</button></p>:loading?<p role="status">در حال دریافت پزشکان…</p>:doctors.length?<div className="flex flex-wrap gap-2">{doctors.map(doctor=><button type="button" key={doctor.id} aria-pressed={selected?.id===doctor.id} className={selected?.id===doctor.id?primary:secondary} onClick={()=>setSelected(doctor)}>{doctor.first_name} {doctor.last_name}</button>)}</div>:<p className="text-sm">پزشک فعالی یافت نشد.</p>}
      <div className="flex justify-between"><button className={secondary} disabled={page===1||loading} onClick={()=>{setSelected(null);setPage(v=>v-1);}}>صفحه قبلی پزشکان</button><button className={secondary} disabled={!more||loading} onClick={()=>{setSelected(null);setPage(v=>v+1);}}>صفحه بعدی پزشکان</button></div>
      {selected&&<><h4 className="font-bold">برنامه {selected.first_name} {selected.last_name}</h4><ScheduleEditor key={selected.id} doctorId={selected.id} canEdit={canEdit}/></>}
    </>}
  </section>;
}
