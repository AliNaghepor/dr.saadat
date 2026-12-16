import { CalendarDays, Clock } from 'lucide-react';
import { TimeInput24 } from '../components/common/TimeInput24';
import { parseClockTime24 } from '../utils/clockTime';
import { CurrencyInput } from '../components/common/CurrencyInput';
import { WorkforcePrint } from './WorkforcePrint';
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { payrollApi, type PayrollPeriod, type PayrollStatement, type CompensationTerm, type StaffShift, type Adjustment, type StaffAdvance, type AttendanceState, type CompensationModel } from '../api/payroll';
import { staffApi, type ApiStaffMember } from '../api/staff';
import { doctorsApi, type ApiDoctor } from '../api/doctors';
import { financeApi, type ApiPaymentChannel } from '../api/finance';
import { ApiError, formatApiError } from '../api/client';
import { useClinic } from '../context/ClinicContext';
import { useApiLicenseStatus } from '../components/auth/ApiLicenseActivation';
import { formatRial, getCurrentJalaliDate, getDaysInJalaliMonth, jalaliToGregorian, toEnglishDigits, toPersianDigits } from '../utils/jalali';

type Tab = 'terms' | 'shifts' | 'periods' | 'adjustments' | 'statements' | 'advances';
type Command = 'term' | 'shift' | 'void' | 'period' | 'issue' | 'adjust' | 'correct' | 'pay' | 'advance' | 'deduct';
type Row = CompensationTerm | StaffShift | PayrollPeriod | Adjustment | PayrollStatement | StaffAdvance;
type Method = 'cash' | 'card' | 'transfer' | 'other';
const payrollPaymentMethods: Record<string, string> = {
  cash: 'نقدی', card: 'کارت‌خوان', transfer: 'واریز بانکی', other: 'سایر',
};
const panel = 'space-y-3 rounded-xl border border-[#3D4050] p-4';
const field = 'mt-1 w-full rounded-lg border border-[#3D4050] bg-[#171821] p-2 text-sm text-[#F4F3F8]';
const button = 'rounded-lg bg-[#8B5CF6] px-4 py-2 text-sm text-white disabled:opacity-40';
const tabs: Array<{ key: Tab; label: string; permission: string }> = [
  { key: 'terms', label: 'قرارداد حقوق', permission: 'payroll.compensation.view' },
  { key: 'shifts', label: 'حضور و غیاب', permission: 'staff.shift.view' },
  { key: 'periods', label: 'دوره حقوق', permission: 'payroll.period.manage' },
  { key: 'adjustments', label: 'پاداش و کسورات', permission: 'payroll.adjustment.manage' },
  { key: 'statements', label: 'فیش و پرداخت حقوق', permission: 'payroll.statement.view' },
  { key: 'advances', label: 'سوابق مساعده', permission: 'payroll.advance.manage' },
];
const models: Record<CompensationModel, string> = { fixed: 'حقوق ثابت', fixed_overtime: 'ثابت و اضافه‌کاری', hourly: 'ساعتی', shift: 'شیفتی' };
const attendance: Record<AttendanceState, string> = { present: 'حاضر', absent: 'غایب', late: 'تأخیر', leave: 'مرخصی', holiday: 'تعطیل' };
const statusLabels: Record<string,string> = { draft: 'پیش‌نویس', issued: 'صادرشده', closed: 'بسته', approved: 'تأییدشده', pending: 'در انتظار', rejected: 'ردشده' };
const lineLabels: Record<string,string> = { base_pay:'حقوق پایه', overtime_pay:'اضافه‌کاری', bonus:'پاداش', penalty:'جریمه', deduction:'کسورات', advance_repayment:'کسر مساعده' };

function isoDate(input: string): string {
  const match = /^(\d{4})\/(\d{1,2})\/(\d{1,2})$/.exec(toEnglishDigits(input.trim()));
  if (!match) throw new RangeError('تاریخ شمسی را به صورت سال/ماه/روز وارد کنید.');
  const [y,m,d] = match.slice(1).map(Number);
  if (y<1300||y>=1600||m<1||m>12||d<1||d>getDaysInJalaliMonth(y,m)) throw new RangeError('تاریخ معتبر نیست.');
  const [gy,gm,gd] = jalaliToGregorian(y,m,d);
  return [gy,String(gm).padStart(2,'0'),String(gd).padStart(2,'0')].join('-');
}
function dateLabel(value: string | null) {
  return value ? new Intl.DateTimeFormat('fa-IR', { calendar: 'persian', dateStyle: 'short', timeZone: 'UTC' }).format(new Date(value+'T12:00:00Z')) : '—';
}
function integer(input: string, minimum: number, maximum = Number.MAX_SAFE_INTEGER): number {
  const raw=toEnglishDigits(input.trim());
  const value=Number(raw);
  if(!/^\d+$/.test(raw)||!Number.isSafeInteger(value)||value<minimum||value>maximum)throw new RangeError('مبلغ یا تعداد واردشده معتبر نیست.');
  return value;
}
function monthPeriod(value: string): Omit<PayrollPeriod,'id'|'status'> {
  const key=toEnglishDigits(value.trim());
  const match=/^(\d{4})-(0[1-9]|1[0-2])$/.exec(key);
  if(!match)throw new RangeError('سال و ماه شمسی را به صورت سال-ماه وارد کنید.');
  const y=Number(match[1]),m=Number(match[2]);
  const start=isoDate(key.replace('-','/')+'/01');
  const end=isoDate(key.replace('-','/')+'/'+getDaysInJalaliMonth(y,m));
  return {period_key:key,start_date:start,end_date:end};
}
function Money({value}:{value:number}) {return <span>{formatRial(value)} ریال</span>;}

export function ApiStaffPayrollPage({ section = 'all' }: { section?: 'all' | 'shifts' | 'payroll' } = {}) {
  const { currentUser }=useClinic();
  const grants=currentUser?.apiPermissionCodes??[];
  const readOnly=useApiLicenseStatus()?.read_only===true;
  const can=(code:string)=>grants.includes(code);
  const canDirectory=can('staff.directory.view')||can('staff.directory.manage');
  const canPeriod=can('payroll.period.manage');
  const canDoctors=can('doctors.read')||can('workforce.manage');
  const canChannels=can('finance.payment_channel.view');
  const allowed=tabs.filter(tab=>can(tab.permission) && (section==='all' || (tab.key==='shifts')===(section==='shifts')));
  const [chosen,setChosen]=useState<Tab>(() => section==='shifts'?'shifts':section==='payroll'&&can('payroll.statement.view')?'statements':'terms');
  const tab=allowed.some(item=>item.key===chosen)?chosen:allowed[0]?.key;
  const [staff,setStaff]=useState<ApiStaffMember[]>([]);
  const [staffId,setStaffId]=useState('');
  const [search,setSearch]=useState('');
  const [staffPage,setStaffPage]=useState(1);
  const [staffMore,setStaffMore]=useState(false);
  const [staffError,setStaffError]=useState('');
  const [staffLoading,setStaffLoading]=useState(false);
  const [periods,setPeriods]=useState<PayrollPeriod[]>([]);
  const [periodError,setPeriodError]=useState('');
  const [periodFilter,setPeriodFilter]=useState('');
  const [rows,setRows]=useState<Row[]>([]);
  const [loadedTab,setLoadedTab]=useState<Tab>();
  const [page,setPage]=useState(1);
  const [more,setMore]=useState(false);
  const [loading,setLoading]=useState(false);
  const [revision,setRevision]=useState(0);
  const [listError,setListError]=useState('');
  const [command,setCommand]=useState<Command|null>(null);
  const [target,setTarget]=useState('');
  const [deductionPeriod,setDeductionPeriod]=useState('');
  const [day,setDay]=useState(getCurrentJalaliDate);
  const [end,setEnd]=useState('');
  const [month,setMonth]=useState(()=>toEnglishDigits(getCurrentJalaliDate()).slice(0,7).replace('/','-'));
  const [model,setModel]=useState<CompensationModel>('fixed');
  const [amount,setAmount]=useState('');
  const [overtime,setOvertime]=useState('0');
  const [reason,setReason]=useState('');
  const [direction,setDirection]=useState<'addition'|'deduction'>('addition');
  const [attendanceState,setAttendanceState]=useState<AttendanceState>('present');
  const [startTime,setStartTime]=useState('08:00');
  const [endTime,setEndTime]=useState('16:00');
  const [doctorIds,setDoctorIds]=useState<string[]>([]);
  const [doctors,setDoctors]=useState<ApiDoctor[]>([]);
  const [doctorQuery,setDoctorQuery]=useState('');
  const [doctorPage,setDoctorPage]=useState(1);
  const [doctorMore,setDoctorMore]=useState(false);
  const [doctorError,setDoctorError]=useState('');
  const [method,setMethod]=useState<Method>('cash');
  const [channel,setChannel]=useState('');
  const [reference,setReference]=useState('');
  const [channels,setChannels]=useState<ApiPaymentChannel[]>([]);
  const [channelError,setChannelError]=useState('');
  const [busy,setBusy]=useState(false);
  const [requestId,setRequestId]=useState('');
  const [error,setError]=useState('');
  const [notice,setNotice]=useState('');
  const pending=useRef(false);
  const allowedView=Boolean(tab)&&currentUser?.role!=='receptionist';

  useEffect(()=>{
    if(!allowedView||!canDirectory)return;
    let active=true;
    setStaffLoading(true);setStaffError('');setStaff([]);
    staffApi.list({q:search.trim(),page:staffPage,page_size:20}).then(result=>{
      if(active){setStaff(result.results);setStaffMore(Boolean(result.next));}
    }).catch(cause=>{if(active)setStaffError(formatApiError(cause,'دریافت پرسنل ناموفق بود.'));})
      .finally(()=>{if(active)setStaffLoading(false);});
    return()=>{active=false;};
  },[allowedView,canDirectory,search,staffPage]);
  useEffect(()=>{
    if(!allowedView||!canPeriod)return;
    let active=true;
    setPeriodError('');
    payrollApi.periods().then(result=>{if(active)setPeriods(result);})
      .catch(cause=>{if(active)setPeriodError(formatApiError(cause,'دریافت دوره‌های حقوق ناموفق بود.'));});
    return()=>{active=false;};
  },[allowedView,canPeriod,revision]);
  useEffect(()=>{
    if(!allowedView||!tab)return;
    let active=true;
    setRows([]);setLoadedTab(undefined);setMore(false);setListError('');setLoading(true);
    const input={staff_id:staffId||undefined,page,page_size:20};
    void(async()=>{
      try{
        if(tab==='periods'||tab==='advances'){
          const result=await(tab==='periods'?payrollApi.periods():payrollApi.advances());
          if(active){setRows(result);setLoadedTab(tab);}
        }else{
          const result=await(tab==='terms'?payrollApi.terms(input):tab==='shifts'?payrollApi.shifts(input):
            tab==='adjustments'?payrollApi.adjustments({...input,period_key:periodFilter||undefined}):
            payrollApi.statements({...input,period_key:periodFilter||undefined}));
          if(active){setRows(result.results);setLoadedTab(tab);setMore(Boolean(result.next));}
        }
      }catch(cause){if(active)setListError(formatApiError(cause,'دریافت اطلاعات حقوق ناموفق بود.'));}
      finally{if(active)setLoading(false);}
    })();
    return()=>{active=false;};
  },[allowedView,tab,staffId,page,periodFilter,revision]);
  useEffect(()=>{
    if(command!=='shift'||!canDoctors)return;
    let active=true;
    setDoctorError('');
    doctorsApi.list({q:doctorQuery.trim(),page:doctorPage,page_size:20}).then(result=>{
      if(active){setDoctors(result.results);setDoctorMore(Boolean(result.next));}
    }).catch(cause=>{if(active)setDoctorError(formatApiError(cause,'دریافت پزشکان ناموفق بود.'));});
    return()=>{active=false;};
  },[command,canDoctors,doctorQuery,doctorPage]);
  useEffect(()=>{
    if((command!=='pay'&&command!=='advance')||!canChannels)return;
    let active=true;
    setChannelError('');
    financeApi.listPaymentChannels().then(result=>{if(active)setChannels(result.results.filter(row=>row.is_active));})
      .catch(cause=>{if(active)setChannelError(formatApiError(cause,'دریافت کانال‌ها ناموفق بود.'));});
    return()=>{active=false;};
  },[command,canChannels]);

  function begin(next:Command,id='') {
    if(readOnly||busy||requestId)return;
    setCommand(next);setTarget(id);setDeductionPeriod('');setDay(getCurrentJalaliDate());setEnd('');setAmount('');setReason('');setOvertime('0');
    setDirection('addition');setModel('fixed');setAttendanceState('present');setDoctorIds([]);setMethod('cash');
    setChannel('');setReference('');setError('');setNotice('');
    if(next==='adjust')setTarget(periodFilter||'');
  }
  async function submit(event:FormEvent) {
    event.preventDefault();
    if(readOnly||!command||pending.current)return;
    const permission:Record<Command,string>={term:'payroll.compensation.manage',shift:'staff.shift.manage',void:'staff.shift.manage',period:'payroll.period.manage',issue:'payroll.period.manage',adjust:'payroll.adjustment.manage',correct:'payroll.statement.correct',pay:'payroll.payment.record',advance:'payroll.advance.manage',deduct:'payroll.advance.manage'};
    if(!can(permission[command]))return;
    pending.current=true;setBusy(true);setError('');setNotice('');
    try{
      if(['term','shift','adjust','advance'].includes(command)&&!staffId)throw new RangeError('پرسنل را انتخاب کنید.');
      if(['term','void','adjust','correct','advance'].includes(command)&&reason.trim().length<3)throw new RangeError('علت عملیات حداقل سه نویسه باشد.');
      if(command==='term'){
        const start=isoDate(day),finish=end.trim()?isoDate(end):null;
        if(finish&&finish<start)throw new RangeError('تاریخ پایان قبل از شروع است.');
        await payrollApi.createTerm({staff_id:staffId,effective_from:start,effective_to:finish,compensation_model:model,base_amount_rial:integer(amount,0),overtime_rate_rial:model==='fixed_overtime'?integer(overtime,1):0,reason:reason.trim()});
      }else if(command==='shift'){
        const startClock=parseClockTime24(startTime), endClock=parseClockTime24(endTime);
        if(!startClock||!endClock||startClock===endClock)throw new RangeError('ساعت ورود و خروج را به‌شکل ۲۴ساعته و متفاوت وارد کنید؛ مثلاً ۱۴:۳۰.');
        await payrollApi.createShift({staff_id:staffId,work_date:isoDate(day),start_time:startClock,end_time:endClock,attendance_state:attendanceState,overtime_minutes:integer(overtime,0,1440),notes:reason.trim(),doctor_ids:doctorIds});
      }else if(command==='void'){
        await payrollApi.voidShift(target,reason.trim());
      }else if(command==='period'){
        await payrollApi.createPeriod(monthPeriod(month));
      }else if(command==='issue'){
        if(!window.confirm('فیش حقوق تمام کارکنان فعال در این دوره صادر می‌شود. از کامل بودن شیفت‌ها، نرخ‌ها و کسورات مطمئن هستید؟'))return;
        const result=await payrollApi.issuePeriod(target);
        setNotice(toPersianDigits(result.statement_count)+' فیش در سرور صادر شد.');
      }else if(command==='adjust'){
        if(!periods.some(row=>row.period_key===target&&row.status==='draft'))throw new RangeError('یک دوره پیش‌نویس معتبر انتخاب کنید.');
        const value=integer(amount,1),id=requestId||globalThis.crypto.randomUUID();
        setRequestId(id);
        await payrollApi.createAdjustment({request_id:id,staff_id:staffId,period_key:target,direction,category_code:direction==='addition'?'bonus':'penalty',amount_rial:value,reason:reason.trim()});
      }else if(command==='correct'){
        if(!window.confirm('فیش بدون پرداخت با یک نسخه جدید جایگزین می‌شود. ادامه می‌دهید؟'))return;
        await payrollApi.correctStatement(target,{direction,amount_rial:integer(amount,1),reason:reason.trim()});
      }else if(command==='advance'||command==='deduct'){
        const dayIso=isoDate(day);
        const row=rows.find((item):item is StaffAdvance=>'issued_date' in item&&item.id===target);
        if(command==='deduct'&&(!row?.expense_id||!periods.some(item=>item.period_key===deductionPeriod&&item.status==='draft')))throw new RangeError('مساعده دارای سند مالی و دوره پیش‌نویس معتبر لازم است.');
        const value=integer(amount,1,command==='deduct'?row!.outstanding_amount_rial:Number.MAX_SAFE_INTEGER);
        if(command==='advance'&&(method==='card'||method==='transfer')&&(!channels.some(item=>item.id===channel&&item.channel_type===(method==='card'?'card_terminal':'bank_account'))||!reference.trim()))throw new RangeError('کانال پرداخت و شماره پیگیری لازم است.');
        if(!requestId&&!window.confirm(command==='advance'?'خروج وجه مساعده ثبت شود؟':'کسر مساعده از فیش دوره انتخابی برنامه‌ریزی شود؟'))return;
        const id=requestId||globalThis.crypto.randomUUID();
        setRequestId(id);
        if(command==='advance')await payrollApi.createAdvance({request_id:id,staff_id:staffId,issued_date:dayIso,amount_rial:value,reason:reason.trim(),payment_method:method,tracking_reference:reference.trim(),payment_channel_id:method==='card'||method==='transfer'?channel:null});
        else await payrollApi.deductAdvance(target,{request_id:id,amount_rial:value,period_key:deductionPeriod,repayment_date:dayIso});
      }else if(command==='pay'){
        const statement=rows.find((row):row is PayrollStatement=>'net_amount_rial' in row&&row.id===target);
        if(!statement||statement.is_superseded)throw new RangeError('فیش معتبر انتخاب کنید.');
        const value=integer(amount,1,statement.outstanding_amount_rial),paymentDate=isoDate(day);
        if((method==='card'||method==='transfer')&&(!channels.some(row=>row.id===channel&&row.channel_type===(method==='card'?'card_terminal':'bank_account'))||!reference.trim()))throw new RangeError('کانال پرداخت و شماره پیگیری لازم است.');
        if(!requestId&&!window.confirm('پرداخت '+formatRial(value)+' ریال ثبت شود؟'))return;
        const id=requestId||globalThis.crypto.randomUUID();
        setRequestId(id);
        await payrollApi.payStatement(target,{request_id:id,amount_rial:value,payment_method:method,payment_date:paymentDate,tracking_reference:reference.trim(),payment_channel_id:method==='card'||method==='transfer'?channel:null});
      }
      if(command!=='issue')setNotice('عملیات در سرور ثبت شد.');
      setRequestId('');setCommand(null);setPage(1);setRevision(value=>value+1);
    }catch(cause){
      if(!requestId&&cause instanceof ApiError&&cause.status===400)setRequestId('');
      setError(cause instanceof RangeError?cause.message:formatApiError(cause,'ثبت عملیات ناموفق بود؛ قبل از تلاش دوباره سوابق را بررسی کنید.'));
    }finally{pending.current=false;setBusy(false);}
  }
  if(!allowedView||!tab)return <p role="alert">مجوز مشاهده حقوق کارکنان فعال نیست.</p>;
  const draftPeriods=periods.filter(row=>row.status==='draft');
  const frozen=busy||Boolean(requestId);
  const currentRows=loadedTab===tab?rows:[];
  function rowContent(row:Row):ReactNode {
    if('effective_from' in row)return <><strong>{row.staff_name} · {models[row.compensation_model]}</strong><p>{dateLabel(row.effective_from)} تا {dateLabel(row.effective_to)} · مبنا: <Money value={row.base_amount_rial}/> · اضافه‌کاری ساعتی: <Money value={row.overtime_rate_rial}/></p><p>{row.reason}</p></>;
    if('work_date' in row)return <><strong>{row.staff_name} · {dateLabel(row.work_date)} · {attendance[row.attendance_state]}</strong><p>{toPersianDigits(row.start_time.slice(0,5))} تا {toPersianDigits(row.end_time.slice(0,5))} · {toPersianDigits(row.overtime_minutes)} دقیقه اضافه‌کاری · {statusLabels[row.status]??row.status}</p><p>{row.doctors.map(doctor=>doctor.name).join('، ')} {row.notes}</p>{!readOnly&&can('staff.shift.manage')&&<button type="button" className={button} disabled={frozen} onClick={()=>begin('void',row.id)}>ابطال شیفت</button>}</>;
    if('start_date' in row)return <><strong>دوره {toPersianDigits(row.period_key)} · {statusLabels[row.status]??row.status}</strong><p>{dateLabel(row.start_date)} تا {dateLabel(row.end_date)}</p>{!readOnly&&canPeriod&&row.status==='draft'&&<button type="button" disabled={frozen} className={button} onClick={()=>begin('issue',row.id)}>صدور فیش‌های دوره</button>}</>;
    if('category_code' in row)return <><strong>{row.staff_name} · {row.direction==='addition'?'افزایش':'کسر'} · {lineLabels[row.category_code]??row.category_code}</strong><p>دوره {toPersianDigits(row.period_key)} · <Money value={row.amount_rial}/></p><p>{row.reason}</p></>;
    if('net_amount_rial' in row)return <><strong>{row.staff_name} · دوره {toPersianDigits(row.period_key)} · نسخه {toPersianDigits(row.revision)} {row.is_superseded?'(جایگزین شده)':''}</strong><div className="grid gap-2 sm:grid-cols-2"><p>ناخالص: <Money value={row.gross_amount_rial}/></p><p>کسورات: <Money value={row.deduction_amount_rial}/></p><p>خالص: <Money value={row.net_amount_rial}/></p><p>پرداخت‌شده: <Money value={row.paid_amount_rial}/></p><p>مانده: <Money value={row.outstanding_amount_rial}/></p><p>کارکرد: {toPersianDigits(row.attendance.worked_minutes)} دقیقه</p></div><details><summary className="cursor-pointer">جزئیات محاسبه</summary>{row.lines.map((line,index)=><p key={index}>{lineLabels[line.code]??line.code}: {formatRial(Number(line.amount_rial))} ریال {line.reason??''}</p>)}</details><details><summary className="cursor-pointer">سوابق پرداخت ({toPersianDigits(row.payments.length)} مورد)</summary>
      {row.payments.length === 0 ? <p className="mt-2 text-[#A6A7B8]">هنوز پرداختی برای این فیش ثبت نشده است.</p> :
        <div className="mt-2 overflow-x-auto"><table className="w-full text-right text-sm" aria-label="پرداخت‌های این فیش"><thead className="text-[#A6A7B8]"><tr>{['تاریخ پرداخت','مبلغ','روش پرداخت','شماره پیگیری'].map(label=><th key={label} scope="col" className="px-2 py-2">{label}</th>)}</tr></thead><tbody className="divide-y divide-[#3D4050]">{row.payments.map(payment=><tr key={payment.id}><td className="px-2 py-2 tabular-nums">{dateLabel(payment.payment_date)}</td><td className="px-2 py-2 tabular-nums"><Money value={payment.amount_rial}/></td><td className="px-2 py-2">{payrollPaymentMethods[payment.payment_method]??'—'}</td><td className="px-2 py-2"><bdi>{payment.tracking_reference||'—'}</bdi></td></tr>)}{!currentRows.length&&<tr><td colSpan={!readOnly&&can('staff.shift.manage')?8:7}>{loading?'در حال دریافت شیفت‌ها…':listError?'شیفت‌ها بارگیری نشدند.':'شیفتی برای نمایش وجود ندارد.'}</td></tr>}</tbody></table></div>}
      </details>{can('payroll.statement.view')&&<WorkforcePrint statementId={row.id}/>}{!readOnly&&!row.is_superseded&&<div className="flex flex-wrap gap-2">{can('payroll.payment.record')&&row.outstanding_amount_rial>0&&<button type="button" className={button} disabled={frozen} onClick={()=>{begin('pay',row.id);setAmount(String(row.outstanding_amount_rial));}}>پرداخت حقوق</button>}{can('payroll.statement.correct')&&!row.payments.length&&<button type="button" className={button} disabled={frozen} onClick={()=>begin('correct',row.id)}>اصلاح فیش</button>}</div>}</>;
    return <><strong>{row.staff_name} · {dateLabel(row.issued_date)}</strong><p>مبلغ مساعده: <Money value={row.amount_rial}/> · کسر برنامه‌ریزی‌شده: <Money value={row.repaid_amount_rial}/> · مانده تخصیص‌نیافته: <Money value={row.outstanding_amount_rial}/></p><p>{row.reason}</p>{!row.expense_id&&<p className="text-amber-400">سابقه قدیمی؛ نیازمند تطبیق مالی</p>}{!readOnly&&can('payroll.advance.manage')&&row.expense_id&&row.outstanding_amount_rial>0&&draftPeriods.length>0&&<button type="button" className={button} disabled={frozen} onClick={()=>{begin('deduct',row.id);setAmount(String(row.outstanding_amount_rial));}}>کسر از فیش حقوق</button>}</>;
  }
  return <section className="space-y-4" dir="rtl">
    {section !== 'shifts' && <h2 className="font-bold text-lg">حقوق و دستمزد کارکنان</h2>}
    {allowed.length>1 && <nav className="flex flex-wrap gap-2" aria-label="بخش‌های حقوق">{allowed.map(item=><button type="button" disabled={frozen} key={item.key} aria-current={tab===item.key?'page':undefined} className={tab===item.key?button:'rounded-lg border px-4 py-2 text-sm'} onClick={()=>{setChosen(item.key);setCommand(null);setError('');setNotice('');setPage(1);}}>{item.label}</button>)}</nav>}
    {canDirectory&&tab!=='periods'&&<div className={panel+' grid md:grid-cols-2 gap-3 '+(section==='shifts'?'personnel-shift-filters':'')}>
      <label>جستجوی پرسنل<input type="search" className={field} disabled={frozen} value={search} onChange={event=>{setSearch(event.target.value);setStaffId('');setStaffPage(1);setPage(1);setCommand(null);}}/></label>
      <label>پرسنل<select className={field} disabled={frozen||staffLoading} value={staffId} onChange={event=>{setStaffId(event.target.value);setPage(1);setCommand(null);}}><option value="">همه موارد مجاز</option>{staff.map(row=><option key={row.id} value={row.id}>{row.full_name}</option>)}</select></label>
      <div className="flex gap-2"><button type="button" disabled={frozen||staffPage===1||staffLoading} onClick={()=>{setStaffPage(value=>value-1);setStaffId('');setCommand(null);setPage(1);}}>قبلی</button><span>صفحه {toPersianDigits(staffPage)}</span><button type="button" disabled={frozen||!staffMore||staffLoading} onClick={()=>{setStaffPage(value=>value+1);setStaffId('');setCommand(null);setPage(1);}}>بعدی</button></div>
      {staffError&&<p role="alert">{staffError}</p>}
    </div>}
    {(tab==='statements'||tab==='adjustments')&&canPeriod&&<label>دوره<select className={field} disabled={frozen} value={periodFilter} onChange={event=>{setPeriodFilter(event.target.value);setPage(1);setCommand(null);}}><option value="">همه دوره‌ها</option>{periods.map(row=><option key={row.id} value={row.period_key}>{toPersianDigits(row.period_key)} · {dateLabel(row.start_date)} تا {dateLabel(row.end_date)}</option>)}</select></label>}
    {periodError&&canPeriod&&<p role="alert">{periodError}</p>}
    <div className="flex flex-wrap gap-2">
      <button type="button" disabled={frozen||loading} className={button} onClick={()=>setRevision(value=>value+1)}>تازه‌سازی</button>
      {!readOnly&&tab==='advances'&&can('payroll.advance.manage')&&staffId&&<button type="button" className={button} disabled={frozen} onClick={()=>begin('advance')}>پرداخت مساعده</button>}
      {!readOnly&&tab==='terms'&&can('payroll.compensation.manage')&&staffId&&<button type="button" className={button} disabled={frozen} onClick={()=>begin('term')}>تعریف نرخ حقوق</button>}
      {!readOnly&&tab==='shifts'&&can('staff.shift.manage')&&<button type="button" className={button} disabled={frozen||!staffId} title={!staffId?'برای ثبت، ابتدا پرسنل را انتخاب کنید.':undefined} onClick={()=>begin('shift')}>ثبت شیفت</button>}
      {!readOnly&&tab==='periods'&&canPeriod&&<button type="button" className={button} disabled={frozen} onClick={()=>begin('period')}>ایجاد دوره شمسی</button>}
      {!readOnly&&tab==='adjustments'&&can('payroll.adjustment.manage')&&staffId&&draftPeriods.length>0&&<button type="button" className={button} disabled={frozen} onClick={()=>begin('adjust')}>ثبت پاداش یا کسورات</button>}
    </div>
    {tab==='advances'&&<p className="text-sm text-amber-400">سوابق حداکثر ۱۰۰ مساعده اخیر نمایش داده می‌شود. کسر ثبت‌شده از دوره پیش‌نویس، تا صدور فیش به معنای وصول قطعی نیست.</p>}
    {notice&&<p role="status" className="text-emerald-500">{notice}</p>}
    {command&&!readOnly&&<form className={panel} onSubmit={submit}>
      <fieldset disabled={frozen} className="grid gap-3 md:grid-cols-2">
        {command==='term'&&<>
          <label>نوع حقوق<select className={field} value={model} onChange={event=>setModel(event.target.value as CompensationModel)}>{Object.entries(models).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label>
          <label>شروع اثر (شمسی)<input required dir="ltr" className={field} value={day} onChange={event=>setDay(event.target.value)}/></label>
          <label>پایان اثر (اختیاری)<input dir="ltr" className={field} value={end} onChange={event=>setEnd(event.target.value)}/></label>
        </>}
        {command==='shift'&&<>
          <label>تاریخ شیفت (شمسی)<input required dir="ltr" className={field} value={day} onChange={event=>setDay(event.target.value)}/></label>
          <label>وضعیت حضور<select className={field} value={attendanceState} onChange={event=>setAttendanceState(event.target.value as AttendanceState)}>{Object.entries(attendance).map(([key,label])=><option value={key} key={key}>{label}</option>)}</select></label>
          <label>ساعت ورود<TimeInput24 className={field} value={startTime} onValueChange={setStartTime}/></label>
          <label>ساعت خروج<TimeInput24 className={field} value={endTime} onValueChange={setEndTime}/></label>
          {canDoctors&&<div className="space-y-2"><label>جستجوی پزشک همراه (اختیاری)<input className={field} value={doctorQuery} onChange={event=>{setDoctorQuery(event.target.value);setDoctorPage(1);}}/></label>
            <div className="flex gap-2"><button type="button" disabled={doctorPage===1} onClick={()=>setDoctorPage(value=>value-1)}>قبلی</button><span>صفحه {toPersianDigits(doctorPage)}</span><button type="button" disabled={!doctorMore} onClick={()=>setDoctorPage(value=>value+1)}>بعدی</button></div>
            {doctors.map(doctor=><label key={doctor.id} className="flex gap-2"><input type="checkbox" checked={doctorIds.includes(doctor.id)} disabled={!doctorIds.includes(doctor.id)&&doctorIds.length>=2} onChange={event=>setDoctorIds(value=>event.target.checked?[...value,doctor.id]:value.filter(id=>id!==doctor.id))}/>{doctor.first_name} {doctor.last_name}</label>)}
            <p>پزشکان انتخاب‌شده: {toPersianDigits(doctorIds.length)} از ۲</p>{doctorError&&<p role="alert">{doctorError}</p>}</div>}
        </>}
        {(command==='shift'||command==='term'&&model==='fixed_overtime')&&<label>{command==='shift'?'دقیقه اضافه‌کاری':'نرخ هر ساعت اضافه‌کاری (ریال)'}{command === 'shift' ? <input required inputMode="numeric" className={field} value={overtime} onChange={event=>setOvertime(event.target.value)}/> : <CurrencyInput required className={field} value={overtime} onValueChange={digits =>setOvertime(digits)}/>}</label>}
        {command==='period'&&<label>سال-ماه شمسی<input required dir="ltr" className={field} value={month} onChange={event=>setMonth(event.target.value)}/></label>}
        {command==='issue'&&<p>تمام فیش‌های این دوره به‌صورت یک عملیات در سرور صادر می‌شوند.</p>}
        {command==='adjust'&&<label>دوره پیش‌نویس<select required className={field} value={target} onChange={event=>setTarget(event.target.value)}><option value="">انتخاب دوره</option>{draftPeriods.map(row=><option key={row.id} value={row.period_key}>{toPersianDigits(row.period_key)}</option>)}</select></label>}
        {(command==='adjust'||command==='correct')&&<label>نوع تغییر<select className={field} value={direction} onChange={event=>setDirection(event.target.value==='addition'?'addition':'deduction')}><option value="addition">افزایش / پاداش</option><option value="deduction">کاهش / جریمه</option></select></label>}
        {command==='deduct'&&<><label>دوره کسر<select required className={field} value={deductionPeriod} onChange={event=>setDeductionPeriod(event.target.value)}><option value="">انتخاب دوره</option>{draftPeriods.map(row=><option key={row.id} value={row.period_key}>{toPersianDigits(row.period_key)}</option>)}</select></label><label>تاریخ کسر (شمسی)<input required dir="ltr" className={field} value={day} onChange={event=>setDay(event.target.value)}/></label></>}
        {['term','adjust','correct','pay','advance','deduct'].includes(command)&&<label>مبلغ (ریال)<CurrencyInput required className={field} value={amount} onValueChange={digits =>setAmount(digits)}/></label>}
        {['term','shift','void','adjust','correct','advance'].includes(command)&&<label>{command==='shift'?'یادداشت':'علت عملیات'}<textarea required={command!=='shift'} maxLength={command==='term'?500:1000} className={field} value={reason} onChange={event=>setReason(event.target.value)}/></label>}
        {(command==='pay'||command==='advance')&&<>
          <label>تاریخ پرداخت (شمسی)<input required dir="ltr" className={field} value={day} onChange={event=>setDay(event.target.value)}/></label>
          <label>روش پرداخت<select className={field} value={method} onChange={event=>{setMethod(event.target.value as Method);setChannel('');}}><option value="cash">نقدی</option><option value="other">سایر</option>{canChannels&&<><option value="card">کارت‌خوان</option><option value="transfer">واریز بانکی</option></>}</select></label>
          {(method==='card'||method==='transfer')&&<label>کانال پرداخت<select required className={field} value={channel} onChange={event=>setChannel(event.target.value)}><option value="">انتخاب کانال</option>{channels.filter(row=>row.channel_type===(method==='card'?'card_terminal':'bank_account')).map(row=><option key={row.id} value={row.id}>{row.name}</option>)}</select></label>}
          <label>شماره پیگیری<input className={field} required={method==='card'||method==='transfer'} maxLength={120} value={reference} onChange={event=>setReference(event.target.value)}/></label>
          {channelError&&<p role="alert">{channelError}</p>}
        </>}
      </fieldset>
      {error&&<p role="alert" className="text-rose-500">{error}</p>}
      {requestId&&!busy&&<p className="text-amber-400">عملیات با شناسه {requestId} ارسال شد. تلاش مجدد با همین شناسه است؛ پیش از لغو، سوابق را بررسی کنید.</p>}
      <button className={button} disabled={busy}>{busy?'در حال ثبت…':requestId?'تلاش مجدد':'ثبت عملیات'}</button>
      <button type="button" disabled={busy} className="mx-3 underline" onClick={()=>{if(!requestId||window.confirm('نتیجه درخواست قبلی را در سوابق بررسی کرده‌اید؟')){setCommand(null);setRequestId('');setError('');setRevision(value=>value+1);}}}>انصراف</button>
    </form>}
    {listError&&<p role="alert" className="text-rose-500">{listError}</p>}
    {section!=='shifts'&&loading&&<p role="status">در حال دریافت اطلاعات…</p>}
    {section!=='shifts'&&!loading&&!listError&&!currentRows.length&&<p>اطلاعاتی برای نمایش وجود ندارد.</p>}
    {section==='shifts' && <div className="personnel-shift-card">
      <h3><CalendarDays size={20} aria-hidden="true"/>جدول شیفت‌های کاری ثبت‌شده</h3>
      <div className="personnel-table-scroll"><table><thead><tr>{['تاریخ','نام دستیار / پرسنل','ساعت کار','پزشکان تحت پوشش','اضافه‌کاری','وضعیت حضور','توضیحات',...(!readOnly&&can('staff.shift.manage')?['عملیات']:[])].map(label=><th key={label} scope="col">{label}</th>)}</tr></thead>
      <tbody>{currentRows.filter((row):row is StaffShift=>'work_date' in row).map(row=><tr key={row.id}>
        <td>{dateLabel(row.work_date)}</td><th scope="row">{row.staff_name}</th>
        <td><span className="personnel-clock"><Clock size={14} aria-hidden="true"/>{toPersianDigits(row.start_time.slice(0,5))} تا {toPersianDigits(row.end_time.slice(0,5))}</span></td>
        <td>{row.doctors.map(doctor=>doctor.name).join('، ')||'—'}</td><td>{row.overtime_minutes ? toPersianDigits(row.overtime_minutes)+' دقیقه' : '—'}</td>
        <td><span className="personnel-attendance" data-attendance={row.attendance_state}>{attendance[row.attendance_state]}</span>{row.status!=='approved'&&<small> {statusLabels[row.status]??row.status}</small>}</td>
        <td>{row.notes||'—'}</td>
        {!readOnly&&can('staff.shift.manage')&&<td><button type="button" className={button} disabled={frozen} onClick={()=>begin('void',row.id)}>ابطال شیفت</button></td>}
      </tr>)}{!currentRows.length&&<tr><td colSpan={!readOnly&&can('staff.shift.manage')?8:7}>{loading?'در حال دریافت شیفت‌ها…':listError?'شیفت‌ها بارگیری نشدند.':'شیفتی برای نمایش وجود ندارد.'}</td></tr>}</tbody></table></div>
    </div>}
    {section!=='shifts' && currentRows.filter(row=>tab!=='advances'||!staffId||('staff_id' in row&&row.staff_id===staffId)).map(row=><article className={panel} key={row.id}>{rowContent(row)}</article>)}
    {tab!=='periods'&&tab!=='advances'&&<footer className="flex gap-2"><button type="button" disabled={frozen||loading||page===1} onClick={()=>{setPage(value=>value-1);setCommand(null);}}>قبلی</button><span>صفحه {toPersianDigits(page)}</span><button type="button" disabled={frozen||loading||!more} onClick={()=>{setPage(value=>value+1);setCommand(null);}}>بعدی</button></footer>}
  </section>;
}
