import React, { useEffect, useRef, useState } from 'react';
import { patientFinanceApi, type ApiEligibleObligation, type ApiInstallmentSchedule } from '../api/finance';
import { formatApiError } from '../api/client';
import { formatRial, getDaysInJalaliMonth, jalaliToGregorian, toEnglishDigits, toPersianDigits } from '../utils/jalali';
import { ApiPatientPaymentPanel, type InstallmentPaymentTarget } from './ApiPatientPaymentPanel';

type Props = {
  patientId: string;
  patientName: string;
  grants: string[];
  onRecorded?: () => void;
};

const button = 'rounded-lg bg-[#8B5CF6] px-4 py-2 text-sm font-bold text-white disabled:opacity-40';
const field = 'mt-1 w-full rounded-lg border border-[#3D4050] bg-[#171821] p-2 text-sm text-[#F4F3F8]';
const card = 'space-y-3 rounded-xl border border-[#3D4050] p-4';

function installmentDueDate(value: string): string {
  const match = /^(\d{4})\/(\d{1,2})\/(\d{1,2})$/.exec(toEnglishDigits(value.trim()));
  if (!match) throw new RangeError('تاریخ سررسید را به صورت سال/ماه/روز وارد کنید.');
  const [, y, m, d] = match;
  const [year, month, day] = [Number(y), Number(m), Number(d)];
  if (year < 1300 || year > 1600 || month < 1 || month > 12 || day < 1 || day > getDaysInJalaliMonth(year, month)) {
    throw new RangeError('تاریخ سررسید شمسی معتبر نیست.');
  }
  const [gy, gm, gd] = jalaliToGregorian(year, month, day);
  return [gy, String(gm).padStart(2, '0'), String(gd).padStart(2, '0')].join('-');
}

const dateLabel = (iso: string) => new Intl.DateTimeFormat('fa-IR', { timeZone: 'UTC', dateStyle: 'medium' }).format(new Date(iso + 'T12:00:00Z'));

export function ApiPatientInstallmentsPanel({ patientId, patientName, grants, onRecorded }: Props) {
  const canRead = grants.includes('finance.view_installment_plan');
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
  const [dates, setDates] = useState(['']);
  const [payment, setPayment] = useState<InstallmentPaymentTarget | null>(null);
  const selected = eligible.find(row => row.id === obligationId);

  useEffect(() => {
    if (!canRead) return;
    let active = true;
    setLoading(true);
    setError('');
    setSchedules([]);
    setMore(false);
    patientFinanceApi.listInstallments(patientId, page).then(result => {
      if (active) {
        setSchedules(result.results);
        setMore(Boolean(result.next));
      }
    }).catch(cause => {
      if (active) setError(formatApiError(cause, 'دریافت اقساط ناموفق بود.'));
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [canRead, patientId, page, revision]);

  useEffect(() => {
    if (!canCreate || !creating) return;
    let active = true;
    setEligibleLoading(true);
    setEligible([]);
    setObligationId('');
    setEligibleError('');
    setMoreEligible(false);
    patientFinanceApi.listEligibleObligations(patientId, eligiblePage).then(result => {
      if (active) {
        setEligible(result.results);
        setMoreEligible(Boolean(result.next));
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
      dueDates = dates.map(installmentDueDate);
      if (dueDates.some((date, index) => index > 0 && date <= dueDates[index - 1])) {
        throw new RangeError('تاریخ سررسیدها باید به ترتیب و بدون تکرار باشند.');
      }
      if (dates.length > selected.amount_rial) throw new RangeError('تعداد اقساط از مبلغ ریالی بیشتر است.');
    } catch (cause) {
      setEligibleError(cause instanceof RangeError ? cause.message : 'تاریخ سررسیدها معتبر نیست.');
      return;
    }
    pending.current = true;
    setBusy(true);
    try {
      await patientFinanceApi.createInstallments(patientId, { obligation_entry_id: selected.id, due_dates: dueDates });
      setCreating(false);
      setObligationId('');
      setDates(['']);
      setPage(1);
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

  if (payment && canPay) {
    return <ApiPatientPaymentPanel key={payment.planId + ':' + (payment.installmentId ?? 'all')} patientId={patientId}
      patientName={patientName} canPrint={grants.includes('finance.patient_payment.print') && grants.includes('finance.patient_payment.view')} canReadChannels={grants.includes('finance.payment_channel.view')}
      installment={payment} embedded onClose={() => {
        setPayment(null);
        setRevision(value => value + 1);
        onRecorded?.();
      }} onRecorded={() => {
        setRevision(value => value + 1);
        onRecorded?.();
      }}/>;
  }

  return <section className="space-y-4 rounded-2xl border border-[#3D4050] bg-[#242631] p-4" dir="rtl">
    <header className="flex flex-wrap items-center justify-between gap-2">
      <h3 className="font-bold">اقساط بیمار</h3>
      {canCreate && <button type="button" className={button} disabled={busy} onClick={() => {
        setCreating(value => !value);
        setEligiblePage(1);
      }}>{creating ? 'بستن فرم' : 'ایجاد برنامه اقساط'}</button>}
    </header>
    {notice && <p role="status" className="text-emerald-500">{notice}</p>}
    {creating && canCreate && <form onSubmit={create} className={card}>
      <p className="text-sm">یک بدهی قابل تقسیط را انتخاب کنید. پیش‌پرداخت لازم نیست؛ مبلغ اقساط را سرور تعیین می‌کند.</p>
      {eligibleLoading && <p role="status">در حال دریافت بدهی‌ها…</p>}
      <fieldset disabled={busy || eligibleLoading} className="space-y-3">
        <label className="block text-sm">بدهی قابل تقسیط<select className={field} required value={obligationId} onChange={event => setObligationId(event.target.value)}>
          <option value="">انتخاب بدهی</option>
          {eligible.map(row => <option key={row.id} value={row.id}>{formatRial(row.amount_rial)} ریال · {new Intl.DateTimeFormat('fa-IR', { dateStyle: 'short', timeZone: 'Asia/Tehran' }).format(new Date(row.created_at))} · {row.id.slice(0, 8)}</option>)}
        </select></label>
        {!eligibleLoading && !eligibleError && !eligible.length && <p>بدهی قابل تقسیط وجود ندارد.</p>}
        <div className="flex items-center gap-3 text-sm">
          <button type="button" disabled={eligiblePage === 1} onClick={() => setEligiblePage(value => value - 1)}>قبلی</button>
          <span>صفحه {toPersianDigits(eligiblePage)}</span>
          <button type="button" disabled={!moreEligible} onClick={() => setEligiblePage(value => value + 1)}>بعدی</button>
          <button type="button" onClick={() => setRevision(value => value + 1)}>تازه‌سازی</button>
        </div>
        {selected && <p>مبلغ کل برنامه: {formatRial(selected.amount_rial)} ریال</p>}
        <div className="flex items-center gap-2">
          <span>تعداد اقساط: {toPersianDigits(dates.length)}</span>
          <button type="button" className={button} disabled={dates.length >= 120} onClick={() => setDates(value => [...value, ''])}>افزودن قسط</button>
          <button type="button" disabled={dates.length <= 1} onClick={() => setDates(value => value.slice(0, -1))}>حذف آخرین سررسید</button>
        </div>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {dates.map((date, index) => <label key={index} className="block text-sm">سررسید {toPersianDigits(index + 1)} (شمسی)
            <input required className={field} dir="ltr" placeholder="۱۴۰۵/۱۰/۰۱" value={date}
              onChange={event => setDates(value => value.map((entry, row) => row === index ? event.target.value : entry))}/>
          </label>)}
        </div>
      </fieldset>
      {eligibleError && <p role="alert" className="text-rose-500">{eligibleError}</p>}
      <button className={button} disabled={busy || eligibleLoading || !selected}>{busy ? 'در حال ثبت…' : 'ثبت برنامه اقساط'}</button>
    </form>}
    {canRead && <>
      {loading && <p role="status">در حال دریافت اقساط…</p>}
      {error && <p role="alert" className="text-rose-500">{error}</p>}
      {!loading && !error && !schedules.length && <p>برنامه اقساطی ثبت نشده است.</p>}
      {schedules.map(schedule => {
        const remaining = schedule.installments.reduce((total, row) => total + row.remaining_amount_rial, 0);
        const safeRemaining = Number.isSafeInteger(remaining) && remaining > 0;
        return <section key={schedule.id} className={card}>
          <div className="flex flex-wrap justify-between items-center gap-2 text-sm">
            <strong>برنامه {schedule.plan_id.slice(0, 8)} · {toPersianDigits(schedule.installment_count)} قسط</strong>
            <span>مانده: {formatRial(remaining)} ریال</span>
            {canPay && safeRemaining && <button type="button" className={button} onClick={() => {
              setCreating(false);
              setPayment({ planId: schedule.plan_id, revisionId: schedule.id, amountRial: remaining });
            }}>پرداخت کل برنامه</button>}
          </div>
          <div className="overflow-x-auto"><table className="w-full text-right text-sm">
            <thead><tr>{['ردیف', 'سررسید', 'مبلغ (ریال)', 'پرداخت‌شده', 'مانده', 'وضعیت', ...(canPay ? ['عملیات'] : [])].map(label => <th key={label} className="p-2">{label}</th>)}</tr></thead>
            <tbody>{schedule.installments.map(row => <tr key={row.id} className="border-t border-[#3D4050]">
              <td className="p-2">{toPersianDigits(row.sequence)}</td><td>{dateLabel(row.due_date)}</td>
              <td>{formatRial(row.amount_rial)}</td><td>{formatRial(row.paid_amount_rial)}</td><td>{formatRial(row.remaining_amount_rial)}</td>
              <td className={row.is_overdue ? 'text-rose-500' : row.status === 'paid' ? 'text-emerald-500' : ''}>
                {row.is_overdue ? 'معوق' : ({ paid: 'پرداخت‌شده', partial: 'پرداخت جزئی', unpaid: 'پرداخت‌نشده', overdue: 'معوق' })[row.status]}
              </td>
              {canPay && <td>{Number.isSafeInteger(row.remaining_amount_rial) && row.remaining_amount_rial > 0 && <button type="button" className={button} onClick={() => {
                setCreating(false);
                setPayment({ planId: schedule.plan_id, revisionId: schedule.id, installmentId: row.id, amountRial: row.remaining_amount_rial });
              }}>پرداخت قسط {toPersianDigits(row.sequence)}</button>}</td>}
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
