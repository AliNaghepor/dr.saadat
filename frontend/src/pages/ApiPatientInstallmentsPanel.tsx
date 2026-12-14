import React, { useEffect, useRef, useState } from 'react';
import { patientFinanceApi, type ApiEligibleObligation, type ApiInstallment, type ApiInstallmentSchedule } from '../api/finance';
import { formatApiError } from '../api/client';
import { patientsApi, type ApiPatient } from '../api/patients';
import { CalendarDays, ClipboardList, UserRound } from 'lucide-react';
import { formatRial, getDaysInJalaliMonth, jalaliToGregorian, toEnglishDigits, toPersianDigits } from '../utils/jalali';
import { CurrencyInput } from '../components/common/CurrencyInput';
import { JalaliDateControl } from '../components/common/JalaliDateControl';
import { jalaliDateLabel } from '../utils/jalaliDateIso';
import { InstallmentPaymentLinks, type InstallmentLinkTarget } from './InstallmentPaymentLinks';
import { ApiPatientPaymentPanel, type InstallmentPaymentTarget } from './ApiPatientPaymentPanel';

type Props = {
  patientId: string;
  patientName: string;
  grants: string[];
  onRecorded?: () => void;
  jump?: InstallmentLinkTarget;
  createSignal?: number;
};

const button = 'rounded-lg bg-[#8B5CF6] px-4 py-2 text-sm font-bold text-white disabled:opacity-40';
const field = 'mt-1 min-h-10 w-full rounded-lg border border-[var(--border)] bg-[var(--surface-1)] px-3 py-2 text-sm text-[var(--text-primary)] focus-visible:outline-2 focus-visible:outline-[var(--primary-action)]';

function installmentDueDates(value: string, count: number): string[] {
  const match = /^(\d{4})\/(\d{1,2})\/(\d{1,2})$/.exec(toEnglishDigits((/^[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(value) ? jalaliDateLabel(value) : value.trim())));
  if (!match) throw new RangeError('تاریخ سررسید را به صورت سال/ماه/روز وارد کنید.');
  const [, y, m, d] = match;
  const [year, month, day] = [Number(y), Number(m), Number(d)];
  if (year < 1300 || year > 1600 || month < 1 || month > 12 || day < 1 || day > getDaysInJalaliMonth(year, month)) {
    throw new RangeError('تاریخ سررسید شمسی معتبر نیست.');
  }
  return Array.from({ length: count }, (_, index) => {
    const monthIndex = month - 1 + index;
    const dueYear = year + Math.floor(monthIndex / 12);
    const dueMonth = (monthIndex % 12) + 1;
    const dueDay = Math.min(day, getDaysInJalaliMonth(dueYear, dueMonth));
    const [gy, gm, gd] = jalaliToGregorian(dueYear, dueMonth, dueDay);
    return [gy, String(gm).padStart(2, '0'), String(gd).padStart(2, '0')].join('-');
  });
}

const dateLabel = (iso: string) => new Intl.DateTimeFormat('fa-IR', { timeZone: 'UTC', dateStyle: 'medium' }).format(new Date(iso + 'T12:00:00Z'));

export function ApiPatientInstallmentsPanel({ patientId, patientName, grants, onRecorded, jump, createSignal }: Props) {
  const canRead = grants.includes('finance.view_installment_plan');
  const canReadPatient = grants.includes('patients.read');
  const canReadLinks = canRead && canReadPatient && grants.includes('finance.patient_payment.view');
  const canPrint = canReadLinks && grants.includes('finance.patient_payment.print');
  const canCancel=canRead&&canReadPatient&&grants.includes('finance.revise_installment_plan');
  const [cancelTarget,setCancelTarget]=useState<{schedule:ApiInstallmentSchedule;row:ApiInstallment}|null>(null);
  const [cancelReason,setCancelReason]=useState(''),[cancelError,setCancelError]=useState(''),[cancelBusy,setCancelBusy]=useState(false);
  const cancelPending=useRef(false);
  const [linked,setLinked]=useState<ApiInstallment|null>(null);
  const [onlyPlan,setOnlyPlan]=useState<string|undefined>(jump?.plan_id);
  const [onlyRevision,setOnlyRevision]=useState<string|undefined>(jump?.revision_id);
  const [highlight,setHighlight]=useState<string|undefined>(jump?.installment_id);
  const jumpConsumed=useRef(false);
  const installmentRows=useRef<HTMLElement>(null);
  const canCreate = grants.includes('finance.create_installment_plan');
  const canPay = canRead && grants.includes('finance.allocate_installment_payment') && grants.includes('finance.patient_payment.record');
  const [schedules, setSchedules] = useState<ApiInstallmentSchedule[]>([]);
  const [eligible, setEligible] = useState<ApiEligibleObligation[]>([]);
  const [page, setPage] = useState(1);
  const [eligiblePage, setEligiblePage] = useState(1);
  const [more, setMore] = useState(false);
  const [moreEligible, setMoreEligible] = useState(false);
  const [loading, setLoading] = useState(false);
  const [eligibleLoading, setEligibleLoading] = useState(false);
  const [error, setError] = useState('');
  const [eligibleError, setEligibleError] = useState('');
  const [notice, setNotice] = useState('');
  const [revision, setRevision] = useState(0);
  const [creating, setCreating] = useState(false);
  const [busy, setBusy] = useState(false);
  const pending = useRef(false);
  const [obligationId, setObligationId] = useState('');
  const [principal,setPrincipal]=useState('');
  const [count, setCount] = useState('2');
  const [firstDueDate, setFirstDueDate] = useState('');
  const [notes, setNotes] = useState('');
  const [patientDetail, setPatientDetail] = useState<ApiPatient | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [payment, setPayment] = useState<InstallmentPaymentTarget | null>(null);
  const selected = eligible.find(row => row.id === obligationId);

  const scopedPatient = patientDetail?.id === patientId ? patientDetail : null;
  const summary = scopedPatient?.financial_summary;
  const countNumber = Number(count);
  const ceiling=selected?.max_principal_rial??selected?.amount_rial??0;
  const amount=principal===''?ceiling:Number(principal);
  const validPrincipal=Number.isSafeInteger(amount)&&amount>0&&amount<=ceiling;
  useEffect(()=>{
    if(!createSignal||!canCreate)return;
    const frame=requestAnimationFrame(()=>{setEligiblePage(1);setCreating(true);});
    return()=>cancelAnimationFrame(frame);
  },[createSignal,canCreate]);
  useEffect(()=>{
    if(!jump?.installment_id||jumpConsumed.current||!schedules.some(x=>x.installments.some(row=>row.id===jump.installment_id)))return;
    jumpConsumed.current=true;
    const node=installmentRows.current?.querySelector<HTMLElement>('[data-installment-focused="true"]');
    node?.focus();
  },[jump,schedules]);
  useEffect(()=>{
    if(!highlight)return;
    const clear=()=>setHighlight(undefined);
    document.addEventListener('pointerdown',clear,true);
    return()=>document.removeEventListener('pointerdown',clear,true);
  },[highlight]);
  let preview: { date: string; amount: number }[] = [];
  if (selected && validPrincipal && countNumber >= 2 && countNumber <= 20 && countNumber <= amount && firstDueDate.trim()) {
    try {
      const base = Math.floor(amount / countNumber);
      const remainder = amount % countNumber;
      preview = installmentDueDates(firstDueDate, countNumber).map((date, index) => ({
        date, amount: base + (index < remainder ? 1 : 0),
      }));
    } catch { /* Invalid dates don't produce a preview; submit retains its validation. */ }
  }
  const money = (amount: number | undefined) => amount === undefined ? '—' : formatRial(amount) + ' ریال';

  useEffect(() => {
    if (!creating || !canReadPatient) return;
    let active = true;
    setPatientDetail(null);
    setDetailLoading(true);
    patientsApi.get(patientId).then(result => { if (active) setPatientDetail(result); })
      .catch(() => { if (active) setPatientDetail(null); })
      .finally(() => { if (active) setDetailLoading(false); });
    return () => { active = false; };
  }, [creating, canReadPatient, patientId]);

  useEffect(() => {
    if (!canRead) return;
    let active = true;
    setLoading(true);
    setError('');
    setSchedules([]);
    setMore(false);
    patientFinanceApi.listInstallments(patientId, page, onlyPlan, onlyRevision).then(result => {
      if (active) {
        setSchedules(result.results);
        setMore(Boolean(result.next));
      }
    }).catch(cause => {
      if (active) setError(formatApiError(cause, 'دریافت اقساط ناموفق بود.'));
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [canRead, patientId, page, revision, onlyPlan, onlyRevision]);

  useEffect(() => {
    if (!canCreate || !creating) return;
    let active = true;
    setEligibleLoading(true);
    setEligible([]);
    setObligationId('');
    setPrincipal('');
    setEligibleError('');
    setMoreEligible(false);
    patientFinanceApi.listEligibleObligations(patientId, eligiblePage).then(result => {
      if (active) {
        setEligible(result.results);
        setMoreEligible(Boolean(result.next));
        if (eligiblePage === 1 && !result.next && result.count === 1 && result.results.length === 1) setObligationId(result.results[0].id);
      }
    }).catch(cause => {
      if (active) setEligibleError(formatApiError(cause, 'دریافت بدهی‌های قابل تقسیط ناموفق بود.'));
    }).finally(() => { if (active) setEligibleLoading(false); });
    return () => { active = false; };
  }, [canCreate, creating, patientId, eligiblePage, revision]);

  async function create(event: React.FormEvent) {
    event.preventDefault();
    if (!canCreate || pending.current || !selected || eligibleLoading) return;
    setEligibleError('');
    setNotice('');
    let dueDates: string[];
    try {
      const installmentCount = Number(count);
      if(!validPrincipal)throw new RangeError('مبلغ تقسیط باید بزرگ‌تر از صفر و حداکثر برابر بدهی قابل تقسیط باشد.');
      if (!Number.isInteger(installmentCount) || installmentCount < 2 || installmentCount > 20 || installmentCount > amount) {
        throw new RangeError('تعداد اقساط باید بین ۲ تا ۲۰ و متناسب با مبلغ طرح باشد.');
      }
      dueDates = installmentDueDates(firstDueDate, installmentCount);
    } catch (cause) {
      setEligibleError(cause instanceof RangeError ? cause.message : 'تاریخ سررسیدها معتبر نیست.');
      return;
    }
    pending.current = true;
    setBusy(true);
    try {
      await patientFinanceApi.createInstallments(patientId, { obligation_entry_id: selected.id, due_dates: dueDates, ...(amount===selected.amount_rial?{}:{principal_rial:amount}), ...(notes.trim() ? { notes: notes.trim() } : {}) });
      setCreating(false);
      setObligationId('');
      setCount('2');
      setFirstDueDate('');
      setNotes('');
      setPage(1);
      setOnlyPlan(undefined);setOnlyRevision(undefined);
      setRevision(value => value + 1);
      setNotice('برنامه اقساط در سرور ثبت شد.');
      onRecorded?.();
    } catch (cause) {
      setEligibleError(formatApiError(cause, 'ثبت اقساط ناموفق بود. پیش از تلاش دوباره، فهرست را تازه‌سازی کنید.'));
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  async function cancelInstallment(event:React.FormEvent){
    event.preventDefault();
    if(!canCancel||!cancelTarget||cancelPending.current||cancelReason.trim().length<3)return;
    cancelPending.current=true;setCancelBusy(true);setCancelError('');
    try{
      const data=await patientFinanceApi.cancelInstallment(patientId,cancelTarget.schedule.plan_id,cancelTarget.row.id,{
        revision_id:cancelTarget.schedule.id,reason:cancelReason.trim(),
      });
      setNotice(money(data.cancelled_amount_rial)+' از ماندهٔ قسط به بدهی عادی برگشت.');
      setCancelTarget(null);setRevision(n=>n+1);onRecorded?.();
    }catch(cause){setCancelError(formatApiError(cause,'لغو ماندهٔ قسط ناموفق بود.'));}
    finally{cancelPending.current=false;setCancelBusy(false);}
  }

  if (payment && canPay) {
    return <div className="installment-payment-overlay" role="dialog" aria-modal="true" aria-label="دریافت اقساط بیمار"><section className="patient-installment-payment space-y-3" dir="rtl">
      <header className="patient-installment-payment-heading">
        <div><h3 className="text-sm font-bold">{payment.installmentId ? 'پرداخت یک قسط' : 'تسویهٔ کل این برنامه'}</h3>
        <p className="text-xs text-[var(--text-muted)]">{patientName} · مبلغ قابل پرداخت: {money(payment.amountRial)}</p></div>
      </header>
      <ApiPatientPaymentPanel key={payment.planId + ':' + (payment.installmentId ?? 'all')} patientId={patientId}
      patientName={patientName} canPrint={grants.includes('finance.patient_payment.print') && grants.includes('finance.patient_payment.view')} canReadChannels={grants.includes('finance.payment_channel.view')}
      installment={payment} embedded onClose={() => {
        setPayment(null);
        setRevision(value => value + 1);
        onRecorded?.();
      }} onRecorded={() => {
        setRevision(value => value + 1);
        onRecorded?.();
      }}/></section></div>;
  }

  return <section ref={installmentRows} className="patient-installment-workspace space-y-4 rounded-2xl border border-[var(--border)] bg-[var(--surface-1)] p-4" dir="rtl">
    <header className="flex flex-wrap items-center justify-between gap-2">
      <h3 className="font-bold">اقساط بیمار</h3>
      {onlyPlan&&<button type="button" className="patient-installment-row-action" onClick={()=>{setOnlyPlan(undefined);setOnlyRevision(undefined);setPage(1);}}>نمایش همهٔ طرح‌ها</button>}
      {canCreate && <button type="button" className={button} disabled={busy} onClick={() => {
        setCreating(value => !value);
        setEligiblePage(1);
      }}>{creating ? 'بستن فرم' : 'ایجاد برنامه اقساط'}</button>}
    </header>
    {cancelTarget&&canCancel&&<div className="installment-payment-overlay" role="dialog" aria-modal="true" aria-label="لغو ماندهٔ قسط">
      <form className="patient-installment-payment space-y-3" onSubmit={cancelInstallment}>
       <h3 className="font-bold">لغو ماندهٔ قسط {toPersianDigits(cancelTarget.row.sequence)}</h3>
       <p>ماندهٔ {money(cancelTarget.row.remaining_amount_rial)} به بدهی عادی بیمار برمی‌گردد. پرداخت‌های قبلی دست نمی‌خورند.</p>
       <label className="block">دلیل لغو<input className={field} required minLength={3} maxLength={500} value={cancelReason} onChange={event=>setCancelReason(event.target.value)} disabled={cancelBusy}/></label>
       {cancelError&&<p role="alert">{cancelError}</p>}
       <div className="flex flex-wrap gap-2"><button type="button" className="patient-installment-row-action" disabled={cancelBusy} onClick={()=>setCancelTarget(null)}>انصراف</button><button type="submit" className={button} disabled={cancelBusy||cancelReason.trim().length<3}>تأیید لغو قسط</button></div>
      </form>
    </div>}
    {linked&&canReadLinks&&<InstallmentPaymentLinks patientId={patientId} installment={linked} canPrint={canPrint} close={()=>setLinked(null)}/>}
    {notice && <p role="status" className="text-emerald-500">{notice}</p>}
    {creating && canCreate && <div className="fixed inset-0 z-[85] flex items-center justify-center bg-black/75 p-4" role="dialog" aria-modal="true" aria-labelledby="create-installment-title">
    <form onSubmit={create} className="max-h-[92vh] w-full max-w-5xl space-y-4 overflow-auto rounded-2xl border border-[var(--border)] bg-[var(--surface-1)] p-4 text-[var(--text-primary)] shadow-xl sm:p-5">
      <header className="flex items-center gap-2 border-b border-[var(--border)] pb-3">
        <CalendarDays size={19} className="text-[var(--primary-text)]" aria-hidden="true"/>
        <div><h4 id="create-installment-title" className="font-bold">ایجاد طرح اقساط ماهانه</h4>
        <p className="mt-1 text-xs text-[var(--text-muted)]">زمان‌بندی بدهی ثبت‌شدهٔ بیمار، بدون پیش‌پرداخت</p></div>
      </header>
      <section aria-label="بیمار انتخاب‌شده" className="flex flex-wrap items-center gap-x-6 gap-y-2 rounded-xl border border-[var(--border)] bg-[var(--surface-2)] px-4 py-3 text-xs">
        <UserRound size={20} className="text-[var(--primary-text)]" aria-hidden="true"/>
        <div><span className="block text-[var(--text-muted)]">بیمار</span><strong className="mt-1 block text-sm">{patientName}</strong></div>
        {scopedPatient?.file_number != null && <div><span className="block text-[var(--text-muted)]">شماره پرونده</span><strong className="mt-1 block">{toPersianDigits(String(scopedPatient.file_number).replace(/^0+(?=\d)/, ''))}</strong></div>}
        {scopedPatient?.primary_doctor?.full_name && <div><span className="block text-[var(--text-muted)]">پزشک معالج</span><strong className="mt-1 block">{scopedPatient.primary_doctor.full_name}</strong></div>}
      </section>
      <div className="grid items-start gap-4 md:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]">
      <section aria-label="اطلاعات طرح" className="min-w-0 space-y-3 rounded-xl border border-[var(--border)] p-4">
      <h5 className="text-sm font-bold">اطلاعات طرح</h5>
      {eligibleLoading && <p role="status">در حال دریافت بدهی‌های قابل تقسیط.</p>}
      <fieldset disabled={busy || eligibleLoading} className="space-y-3">
        {(eligible.length > 1 || eligiblePage > 1 || moreEligible) && <label className="block text-sm">انتخاب بدهی<select className={field} required value={obligationId} onChange={event => {setObligationId(event.target.value);setPrincipal('');}}>
          <option value="">انتخاب بدهی</option>
          {eligible.map(row => <option key={row.id} value={row.id}>{formatRial(row.amount_rial)} ریال · {new Intl.DateTimeFormat('fa-IR', { dateStyle: 'short', timeZone: 'Asia/Tehran' }).format(new Date(row.created_at))} · {row.id.slice(0, 8)}</option>)}
        </select></label>}
        {!eligibleLoading && !eligibleError && !eligible.length && <p>بدهی قابل تقسیط وجود ندارد.</p>}
        {(eligiblePage > 1 || moreEligible) && <div className="flex items-center gap-3 text-sm">
          <button type="button" disabled={eligiblePage === 1} onClick={() => setEligiblePage(value => value - 1)}>قبلی</button>
          <span>صفحه {toPersianDigits(eligiblePage)}</span>
          <button type="button" disabled={!moreEligible} onClick={() => setEligiblePage(value => value + 1)}>بعدی</button>
        </div>}
        <label className="block text-sm">مبلغ کل طرح اقساط (ریال)<CurrencyInput min={1} max={ceiling||undefined} required disabled={!selected} className={field} value={selected?(principal||String(ceiling)): ''} onValueChange={digits=>setPrincipal(digits||'0')}/></label>
        <label className="block text-sm">تعداد اقساط ماهانه<select className={field} value={count} onChange={event => setCount(event.target.value)}>
          {Array.from({ length: 19 }, (_, i) => <option key={i + 2} value={i + 2}>{toPersianDigits(i + 2)} قسط</option>)}
        </select></label>
        <JalaliDateControl monthYearSelect label="تاریخ سررسید قسط اول (شمسی)" value={firstDueDate} onChange={setFirstDueDate}/>
        <label className="block text-sm">یادداشت طرح (اختیاری)<input className={field} maxLength={500} value={notes} onChange={event => setNotes(event.target.value)}/></label>
      </fieldset>
      {eligibleError && <p role="alert" className="text-rose-500">{eligibleError}</p>}
      </section>
      <aside className="min-w-0 space-y-3 rounded-xl border border-[var(--border)] bg-[var(--surface-2)] p-4" aria-label="پیش‌نمایش اقساط">
        <h5 className="flex items-center gap-2 text-sm font-bold"><ClipboardList size={17} className="text-[var(--primary-text)]" aria-hidden="true"/> خلاصه و پیش‌نمایش اقساط</h5>
        {detailLoading && <p className="text-xs text-[var(--text-muted)]" role="status">در حال دریافت مانده حساب…</p>}
        <dl className="grid gap-2 sm:grid-cols-3 md:grid-cols-1 xl:grid-cols-3">
          {[
            ['بدهی عادی', summary?.non_installment_debt_rial],
            ['ماندهٔ اقساط فعلی', summary?.installment_remaining_rial],
            ['مبلغ طرح جدید', validPrincipal?amount:undefined],
            ['بدهی عادی پس از تقسیط',summary?.non_installment_debt_rial!==undefined&&validPrincipal?summary.non_installment_debt_rial-amount:undefined],
          ].map(([label, amount]) => <div key={label} className="rounded-lg border border-[var(--border)] bg-[var(--surface-1)] p-2">
            <dt className="text-xs text-[var(--text-muted)]">{label}</dt>
            <dd className="mt-1 text-xs font-bold tabular-nums">{money(typeof amount === 'number' ? amount : undefined)}</dd>
          </div>)}
        </dl>
        {preview.length ? <div className="max-h-52 overflow-auto rounded-lg border border-[var(--border)] bg-[var(--surface-1)]">
          <table aria-label="جدول پیش‌نمایش سررسیدها" className="w-full text-right text-xs">
            <thead className="sticky top-0 bg-[var(--surface-2)]"><tr>{['قسط','سررسید شمسی','مبلغ (ریال)'].map(title => <th key={title} scope="col" className="px-3 py-2">{title}</th>)}</tr></thead>
            <tbody>{preview.map((row, index) => <tr key={row.date} className="border-t border-[var(--border)]">
              <td className="px-3 py-2">{toPersianDigits(index + 1)}</td><td className="px-3 py-2">{dateLabel(row.date)}</td><td className="px-3 py-2 tabular-nums">{formatRial(row.amount)}</td>
            </tr>)}</tbody>
          </table>
        </div> : <p className="rounded-lg border border-dashed border-[var(--border)] p-3 text-xs text-[var(--text-muted)]">برای نمایش جدول، مبلغ و تاریخ معتبر اولین قسط را وارد کنید.</p>}
        {preview.length > 0 && <p className="flex justify-between gap-2 text-xs"><span>جمع {toPersianDigits(preview.length)} قسط</span><strong className="tabular-nums">{money(amount)}</strong></p>}
      </aside>
      </div>
      <footer className="flex justify-between gap-2 border-t border-[var(--border)] pt-3">
        <button type="button" disabled={busy} onClick={() => setCreating(false)} className="rounded-lg border border-[#3D4050] px-4 py-2 text-sm">انصراف</button>
        <button className={button} disabled={busy || eligibleLoading || !selected}>{busy ? 'در حال ثبت…' : 'ثبت برنامه اقساط'}</button>
      </footer>
    </form></div>}
    {canRead && <>
      {loading && <p role="status">در حال دریافت اقساط…</p>}
      {error && <p role="alert" className="text-rose-500">{error}</p>}
      {!loading && !error && !schedules.length && <p>برنامه اقساطی ثبت نشده است.</p>}
      {schedules.map(schedule => {
        const remaining = schedule.installments.reduce((total, row) => total + row.remaining_amount_rial, 0);
        const safeRemaining = Number.isSafeInteger(remaining) && remaining > 0;
        return <section key={schedule.id} className="patient-installment-schedule rounded-xl border border-[var(--border)]">
          <div className="patient-installment-plan-heading flex flex-wrap justify-between items-center gap-2 text-sm">
            <strong>برنامه {schedule.plan_id.slice(0, 8)} · {toPersianDigits(schedule.installment_count)} قسط</strong>
            <span>مانده: {formatRial(remaining)} ریال</span>
            {schedule.is_current===false&&<span>نسخهٔ قبلی طرح · فقط مشاهده</span>}
            {canPay && schedule.is_current!==false && safeRemaining && <button type="button" className={button} onClick={() => {
              setCreating(false);
              setPayment({ planId: schedule.plan_id, revisionId: schedule.id, amountRial: remaining });
            }}>پرداخت کل برنامه</button>}
          </div>
          <div className="overflow-x-auto"><table aria-label="جدول اقساط بیمار" className="w-full min-w-[590px] text-right text-sm">
            <thead><tr>{['ردیف', 'سررسید', 'مبلغ (ریال)', 'پرداخت‌شده', 'مانده', 'وضعیت', ...(canReadLinks?['پرداخت‌ها']:[]), ...((canPay||canCancel) ? ['عملیات'] : [])].map(label => <th key={label} scope="col" className="p-2">{label}</th>)}</tr></thead>
            <tbody>{schedule.installments.map(row => <tr key={row.id} tabIndex={-1} data-installment-focused={highlight===row.id?true:undefined} onBlur={()=>{if(highlight===row.id)setHighlight(undefined);}} className="border-t border-[var(--border)]">
              <td className="p-2">{toPersianDigits(row.sequence)}</td><td>{dateLabel(row.due_date)}</td>
              <td>{formatRial(row.amount_rial)}</td><td>{formatRial(row.paid_amount_rial)}</td><td>{formatRial(row.remaining_amount_rial)}</td>
              <td><span className={'installment-status installment-status-'+row.status}>{({ paid:'پرداخت‌شده', partial:'پرداخت ناقص', unpaid:'پرداخت‌نشده', overdue:'سررسید گذشته', cancelled:'لغوشده' })[row.status]}</span></td>
              {canReadLinks&&<td>{(row.has_linked_receipts??row.paid_amount_rial>0)?<button type="button" className="patient-installment-row-action" onClick={()=>setLinked(row)}>پرداخت‌ها</button>: '—'}</td>}
              {(canPay||canCancel) && <td>{schedule.is_current!==false&&Number.isSafeInteger(row.remaining_amount_rial) && row.remaining_amount_rial > 0 && <div className="flex flex-wrap gap-1">{canPay&&<button type="button" className="patient-installment-row-action" onClick={() => {
                setCreating(false);
                setPayment({ planId: schedule.plan_id, revisionId: schedule.id, installmentId: row.id, amountRial: row.remaining_amount_rial });
              }}>پرداخت قسط {toPersianDigits(row.sequence)}</button>}{canCancel&&<button type="button" className="patient-installment-row-action" aria-label={'لغو قسط '+toPersianDigits(row.sequence)} onClick={()=>{setCancelReason('');setCancelError('');setCancelTarget({schedule,row});}}>لغو</button>}</div>}</td>}
            </tr>)}</tbody>
          </table></div>
        </section>;
      })}
      <div className="flex items-center gap-3 text-sm">
        <button type="button" disabled={loading || page === 1} onClick={() => setPage(value => value - 1)}>قبلی</button>
        <span>صفحه {toPersianDigits(page)}</span>
        <button type="button" disabled={loading || !more} onClick={() => setPage(value => value + 1)}>بعدی</button>
        <button type="button" disabled={loading} onClick={() => setRevision(value => value + 1)}>تازه‌سازی</button>
      </div>
    </>}
  </section>;
}
