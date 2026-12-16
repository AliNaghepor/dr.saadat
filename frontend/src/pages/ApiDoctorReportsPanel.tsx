import { WorkforcePrint } from './WorkforcePrint';
import { useEffect, useRef, useState, type FormEvent } from 'react';
import { doctorsApi, type ApiDoctor } from '../api/doctors';
import { doctorReportsApi, type DoctorPerformance, type CommissionRate, type CommissionAccrual, type CommissionPayment } from '../api/doctorReports';
import { formatApiError } from '../api/client';
import { useClinic } from '../context/ClinicContext';
import { useApiLicenseStatus } from '../components/auth/ApiLicenseActivation';
import { ApiDoctorCommissionCommands } from './ApiDoctorCommissionCommands';
import { getCurrentJalaliDate, getDaysInJalaliMonth, jalaliToGregorian, toEnglishDigits, toPersianDigits, formatRial } from '../utils/jalali';

type Tab = 'performance' | 'rates' | 'accruals' | 'payments';
type History = CommissionRate | CommissionAccrual | CommissionPayment;
const button = 'rounded-lg bg-[#8B5CF6] px-4 py-2 text-sm text-white disabled:opacity-40';
const field = 'mt-1 w-full rounded-lg border border-[#3D4050] bg-[#171821] p-2 text-sm text-[#F4F3F8]';
const card = 'rounded-xl border border-[#3D4050] bg-[#242631] p-4';
const bucket = { free: 'آزاد', franchise: 'فرانشیز', insurance: 'سهم بیمه' };
const paymentMethods: Record<string, string> = { cash:'نقدی', card:'کارت‌خوان', transfer:'واریز بانکی', other:'سایر' };
const cadence = { monthly: 'ماهانه', quarterly: 'سه‌ماهه', manual: 'دستی' };
const periodLabel = (key: string) => toPersianDigits(key.startsWith('J') ? key.slice(1) : key) + (key.startsWith('J') ? ' شمسی' : ' میلادی (قدیمی)');
const dateLabel = (iso: string | null) => iso ? new Intl.DateTimeFormat('fa-IR', { calendar: 'persian', timeZone: 'UTC', dateStyle: 'short' }).format(new Date(iso + 'T12:00:00Z')) : 'بدون پایان';
function isoDate(input: string): string {
  const match = /^(\d{4})\/(\d{1,2})\/(\d{1,2})$/.exec(toEnglishDigits(input.trim()));
  if (!match) throw new RangeError('تاریخ شمسی را به صورت سال/ماه/روز وارد کنید.');
  const [y, m, d] = match.slice(1).map(Number);
  if (y < 1300 || y > 1600 || m < 1 || m > 12 || d < 1 || d > getDaysInJalaliMonth(y,m)) throw new RangeError('تاریخ معتبر نیست.');
  const [gy, gm, gd] = jalaliToGregorian(y,m,d);
  return [gy, String(gm).padStart(2,'0'), String(gd).padStart(2,'0')].join('-');
}
export function ApiDoctorReportsPanel() {
  const { currentUser } = useClinic();
  const readOnly = useApiLicenseStatus()?.read_only === true;
  const grants = currentUser?.apiPermissionCodes ?? [];
  const canDoctors = grants.includes('doctors.read') || grants.includes('workforce.manage');
  const canPerformance = canDoctors && grants.includes('finance.reports') && grants.includes('patients.read') && grants.includes('treatments.read');
  const canCommission = canDoctors && grants.includes('payroll.doctor.commission.view');
  const canView = currentUser?.role !== 'receptionist' && (canPerformance || canCommission);
  const tabs: Array<{ key: Tab; label: string }> = [
    ...(canPerformance ? [{ key:'performance' as const,label:'عملکرد پزشک' }] : []),
    ...(canCommission ? [{ key:'rates' as const,label:'نرخ‌های کمیسیون' }, { key:'accruals' as const,label:'سوابق محاسبه' }, { key:'payments' as const,label:'سوابق تسویه' }] : []),
  ];
  const [chosen,setChosen] = useState<Tab>('performance');
  const tab = tabs.some(row=>row.key===chosen) ? chosen : tabs[0]?.key;
  const [doctors,setDoctors] = useState<ApiDoctor[]>([]);
  const [search,setSearch] = useState('');
  const [doctorPage,setDoctorPage] = useState(1);
  const [doctorMore,setDoctorMore] = useState(false);
  const [doctorId,setDoctorId] = useState('');
  const [from,setFrom] = useState(()=>getCurrentJalaliDate().slice(0,8)+'۰۱');
  const [to,setTo] = useState(getCurrentJalaliDate);
  const [period,setPeriod] = useState('');
  const [page,setPage] = useState(1);
  const [more,setMore] = useState(false);
  const [history,setHistory] = useState<History[]>([]);
  const [performance,setPerformance] = useState<DoctorPerformance|null>(null);
  const [loading,setLoading] = useState(false);
  const [doctorLoading,setDoctorLoading] = useState(false);
  const [error,setError] = useState('');
  const [doctorError,setDoctorError] = useState('');
  const [revision,setRevision] = useState(0);
  const request = useRef({ version: 0 });
  const includeInactive = grants.includes('workforce.manage');

  useEffect(()=>{
    if(!canView)return;
    let active=true;
    setDoctorLoading(true);setDoctorError('');setDoctors([]);
    doctorsApi.list({q:search.trim(),page:doctorPage,page_size:20, ...(includeInactive ? {include_inactive:true} : {})}).then(result=>{
      if(active){setDoctors(result.results);setDoctorMore(Boolean(result.next));}
    }).catch(cause=>{if(active)setDoctorError(formatApiError(cause,'دریافت پزشکان ناموفق بود.'));})
      .finally(()=>{if(active)setDoctorLoading(false);});
    return()=>{active=false;};
  },[canView,search,doctorPage,includeInactive]);
  useEffect(()=>{
    const tracker=request.current;
    const id=++tracker.version;
    setHistory([]);setMore(false);setPerformance(null);setError('');setLoading(false);
    const invalidate=()=>{++tracker.version;};
    if(!canView||!doctorId||!tab||tab==='performance')return invalidate;
    if(period && tab!=='rates' && !/^J?\d{4}-(0[1-9]|1[0-2])$/.test(toEnglishDigits(period))) {
      setError('دوره شمسی را به صورت JYYYY-MM و دوره قدیمی را به صورت YYYY-MM وارد کنید.');return invalidate;
    }
    setLoading(true);
    const input={doctor_id:doctorId,page,page_size:20};
    const filter={...input,period_key:toEnglishDigits(period)};
    const load=tab==='rates'?doctorReportsApi.rates(input):tab==='accruals'?doctorReportsApi.accruals(filter):doctorReportsApi.payments(filter);
    load.then(result=>{if(id===tracker.version){setHistory(result.results);setMore(Boolean(result.next));}})
      .catch(cause=>{if(id===tracker.version)setError(formatApiError(cause,'دریافت سوابق ناموفق بود.'));})
      .finally(()=>{if(id===tracker.version)setLoading(false);});
    return invalidate;
  },[canView,doctorId,tab,page,period,revision]);
  async function loadPerformance(event:FormEvent){
    event.preventDefault();
    if(!canView||!canPerformance||!doctorId||loading)return;
    const tracker=request.current;
    const id=++tracker.version;
    setPerformance(null);setError('');setLoading(true);
    try{
      const start=isoDate(from),end=isoDate(to);
      if(start>end||Date.parse(end)-Date.parse(start)>366*86400000)throw new RangeError('بازه گزارش حداکثر ۳۶۷ روز باشد.');
      const result=await doctorReportsApi.performance({doctor_id:doctorId,date_from:start,date_to:end});
      if(id===tracker.version)setPerformance(result);
    }catch(cause){if(id===tracker.version)setError(cause instanceof RangeError?cause.message:formatApiError(cause,'دریافت عملکرد پزشک ناموفق بود.'));}
    finally{if(id===tracker.version)setLoading(false);}
  }
  if(!canView||!tab)return <p role="alert">مجوز مشاهده گزارش پزشکان فعال نیست.</p>;
  const metrics = performance ? [
    ['تعداد کل خدمات',toPersianDigits(performance.item_count)],
    ['خدمات تکمیل‌شده',toPersianDigits(performance.completed_item_count)],
    ['بیماران دارای خدمت تکمیل‌شده',toPersianDigits(performance.completed_patient_count)],
    ...([
      ['ارزش واقعی خدمات',performance.gross_rial],['تخفیف',performance.discount_rial],
      ['سهم بیمار در خدمات آزاد',performance.free_patient_share_rial],['سهم بیمار در خدمات بیمه‌ای',performance.insured_patient_share_rial],
      ['کل سهم بیمار',performance.patient_share_rial],['سهم بیمه',performance.insurance_share_rial],
      ...(performance.insurance_only_included?[['معافیت صرفاً بیمه‌ای',performance.insurance_only_waiver_rial]]:[]),
    ] as Array<[string,number]>).map(([label,value])=>[label,formatRial(value)+' ریال']),
  ] : [];
  return <section className="space-y-4" dir="rtl">
    <h3 className="font-bold">گزارش پزشکان</h3>
    <div className="flex flex-wrap gap-2">{tabs.map(row=><button type="button" className={tab===row.key?button:'rounded-lg border px-4 py-2 text-sm'} key={row.key} onClick={()=>{setChosen(row.key);setPage(1);}}>{row.label}</button>)}</div>
    <div className={card+' grid gap-3 md:grid-cols-2'}>
      <label>جستجوی پزشک<input type="search" className={field} value={search} onChange={event=>{setSearch(event.target.value);setDoctorPage(1);setDoctorId('');}}/></label>
      <label>پزشک<select className={field} value={doctorId} disabled={doctorLoading} onChange={event=>{setDoctorId(event.target.value);setPage(1);}}><option value="">انتخاب پزشک</option>{doctors.map(row=><option key={row.id} value={row.id}>{row.first_name} {row.last_name}{!row.is_active?' (غیرفعال)':''}</option>)}</select></label>
      <div className="flex gap-2 text-sm"><button type="button" disabled={doctorPage===1||doctorLoading} onClick={()=>{setDoctorPage(value=>value-1);setDoctorId('');}}>قبلی</button><span>صفحه {toPersianDigits(doctorPage)}</span><button type="button" disabled={!doctorMore||doctorLoading} onClick={()=>{setDoctorPage(value=>value+1);setDoctorId('');}}>بعدی</button></div>
      {doctorError&&<p role="alert" className="text-rose-500">{doctorError}</p>}
    </div>
    {tab==='performance' ? <form onSubmit={loadPerformance} className={card+' grid gap-3 md:grid-cols-3 md:items-end'}>
      <label>از تاریخ شمسی<input required dir="ltr" className={field} value={from} onChange={event=>setFrom(event.target.value)}/></label>
      <label>تا تاریخ شمسی<input required dir="ltr" className={field} value={to} onChange={event=>setTo(event.target.value)}/></label>
      <button className={button} disabled={!doctorId||loading}>دریافت عملکرد</button>
    </form>:<div className={card+' space-y-3'}>
      <p className="text-amber-400 text-sm">دوره‌های جدید شمسی و دوره‌های قدیمی میلادی هستند. سوابق قدیمی بدون بررسی مالی قابل تسویه با روش جدید نیستند.</p>
      {tab!=='rates'&&<label>فیلتر دوره (اختیاری؛ J برای شمسی)<input className={field} dir="ltr" placeholder="J1405-09" value={period} onChange={event=>{setPeriod(event.target.value);setPage(1);}}/></label>}
      <button type="button" className={button} disabled={!doctorId||loading} onClick={()=>setRevision(value=>value+1)}>تازه‌سازی</button>
    </div>}
    {!readOnly && canCommission && doctorId && tab !== 'performance' && <ApiDoctorCommissionCommands key={doctorId+':'+tab} doctorId={doctorId} grants={grants} mode={tab}
      accruals={history.filter((row):row is CommissionAccrual=>'calculated_amount_rial' in row)}
      payments={history.filter((row):row is CommissionPayment=>'payment_date' in row)}
      onRecorded={key=>{if(key)setPeriod(key);setPage(1);setRevision(value=>value+1);}}/>}
    {error&&<p role="alert" className="text-rose-500">{error}</p>}
    {loading&&<p role="status">در حال دریافت اطلاعات…</p>}
    {tab==='performance'&&performance&&<><p>{performance.doctor_name} · {dateLabel(performance.date_from)} تا {dateLabel(performance.date_to)}</p><div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">{metrics.map(([label,value])=><div key={label} className={card}><p className="text-xs">{label}</p><strong className="mt-2 block">{value}</strong></div>)}</div><p className="text-xs">ارزش و سهم خدمات تکمیل‌شده، نه مبلغ وصول‌شده یا کمیسیون قابل پرداخت.</p></>}
    {tab!=='performance'&&doctorId&&!loading&&!error&&<div className="space-y-3">
      {!history.length&&<p>سابقه‌ای برای نمایش وجود ندارد.</p>}
      {history.map(row=><article className={card+' space-y-2'} key={row.id}>
        {'effective_from' in row ? <><strong>{dateLabel(row.effective_from)} تا {dateLabel(row.effective_to)}</strong><p>آزاد: {toPersianDigits(row.free_rate)}٪ ({cadence[row.free_payout_cadence]}) · فرانشیز: {toPersianDigits(row.franchise_rate)}٪ ({cadence[row.franchise_payout_cadence]}) · بیمه: {toPersianDigits(row.insurance_rate)}٪ ({cadence[row.insurance_payout_cadence]})</p><p>مبنا: {row.insurance_basis==='insurer_received'?'وصول‌شده از بیمه':'ارزش سهم بیمه خدمات'}</p></>
        :'calculated_amount_rial' in row?<><strong>{periodLabel(row.period_key)} · {bucket[row.bucket]} · {cadence[row.payout_cadence]}</strong><p>{row.source_snapshot.treatment_name??'—'}</p><p>مبنا: {formatRial(row.basis_amount_rial)} ریال · نرخ: {toPersianDigits(row.applied_rate)}٪</p><p>محاسبه‌شده: {formatRial(row.calculated_amount_rial)} · پرداخت‌شده: {formatRial(row.paid_amount_rial)} · مانده: {formatRial(row.outstanding_amount_rial)} ریال</p></>
        :<><strong>{dateLabel(row.payment_date)} · {row.reverses_payment_id?'برگشت تسویه':'پرداخت'} · {formatRial(row.amount_rial)} ریال</strong><dl className="grid gap-2 text-sm sm:grid-cols-3">
          <div><dt className="text-[#A6A7B8]">دوره تسویه</dt><dd>{periodLabel(row.period_key)}</dd></div>
          <div><dt className="text-[#A6A7B8]">روش پرداخت</dt><dd>{paymentMethods[row.payment_method]??'—'}</dd></div>
          <div><dt className="text-[#A6A7B8]">شماره پیگیری</dt><dd><bdi>{row.tracking_reference||'—'}</bdi></dd></div>
        </dl>{row.allocations.length>0&&<details><summary className="cursor-pointer">تفکیک مبلغ به سهم‌ها</summary>
          <ul className="mt-2 space-y-1 text-sm">{row.allocations.map(item=><li key={item.id} className="flex flex-wrap justify-between gap-2 rounded-md bg-[#1D1F29] px-3 py-2"><span>{bucket[item.bucket]}</span><bdi>{formatRial(item.amount_rial)} ریال</bdi></li>)}</ul>
        </details>}{row.reversal_reason&&<p>{row.reversal_reason}</p>}{canCommission&&<WorkforcePrint doctorId={doctorId} period={row.period_key}/>}</>}
      </article>)}
      <footer className="flex gap-3 text-sm"><button type="button" disabled={page===1} onClick={()=>setPage(value=>value-1)}>قبلی</button><span>صفحه {toPersianDigits(page)}</span><button type="button" disabled={!more} onClick={()=>setPage(value=>value+1)}>بعدی</button></footer>
    </div>}
  </section>;
}
