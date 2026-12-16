import { useEffect, useState } from 'react';
import { financeReportsApi, type ClinicReport, type ClinicReportSection, type PaymentBreakdownReport } from '../api/finance';
import { useClinic } from '../context/ClinicContext';
import { useClinicNavigationOptional } from '../context/ClinicNavigationContext';
import { ApiDashboardOverview } from './ApiDashboardOverview';
import { formatApiError } from '../api/client';
import { formatRial, getCurrentJalaliDate, getDaysInJalaliMonth, jalaliToGregorian, JALALI_MONTH_NAMES, toEnglishDigits, toPersianDigits } from '../utils/jalali';

const field = 'rounded-lg border border-[#3D4050] bg-[#171821] p-2 text-sm text-[#F4F3F8]';
const button = 'rounded-lg bg-[#8B5CF6] px-4 py-2 text-sm text-white disabled:opacity-40';
const card = 'rounded-xl border border-[#3D4050] bg-[#242631] p-4';
const statusLabels: Record<string, string> = { scheduled: 'رزروشده', confirmed: 'تأییدشده', arrived: 'حاضر', in_progress: 'در حال انجام', completed: 'تکمیل‌شده', cancelled: 'لغوشده', no_show: 'عدم مراجعه', planned: 'برنامه‌ریزی‌شده', needs_correction: 'نیازمند اصلاح', stopped: 'متوقف‌شده' };
const iso = (year: number, month: number, day: number) => {
  const [y, m, d] = jalaliToGregorian(year, month, day);
  return [y, String(m).padStart(2, '0'), String(d).padStart(2, '0')].join('-');
};
const persianDate = (value: string | null) => value ? new Intl.DateTimeFormat('fa-IR', { calendar: 'persian', timeZone: 'UTC', dateStyle: 'short' }).format(new Date(value + 'T12:00:00Z')) : '—';

function Metric({ label, value, money = false }: { label: string; value: number; money?: boolean }) {
  return <div className={card}><p className="text-sm text-[#B9B8C8]">{label}</p>
    <strong className="mt-2 block text-xl tabular-nums">{money ? formatRial(value) : toPersianDigits(value)} {money && <small className="text-xs font-normal">ریال</small>}</strong></div>;
}
type Period = { label: string; report: PaymentBreakdownReport | null };
export function ApiDashboardPage({ reportMode = false }: { reportMode?: boolean }) {
  const { currentUser } = useClinic();
  const navigation = useClinicNavigationOptional();
  const grants = currentUser?.apiPermissionCodes ?? [];
  const canView = currentUser?.role !== 'receptionist' && grants.includes('finance.reports');
  const sections: ClinicReportSection[] = [
    ...(grants.includes('patients.read') ? ['patients' as const] : []),
    ...(grants.includes('appointments.read') ? ['appointments' as const] : []),
    ...(grants.includes('patients.read') && grants.includes('treatments.read') ? ['treatments' as const] : []),
    'finance',
  ];
  const sectionKey = sections.join(',');
  const [year, setYear] = useState(() => Number(toEnglishDigits(getCurrentJalaliDate()).split('/')[0]));
  const [month, setMonth] = useState(() => Number(toEnglishDigits(getCurrentJalaliDate()).split('/')[1]));
  const [scope, setScope] = useState<'month' | 'year'>('month');
  const [chartPeriod, setChartPeriod] = useState<'weekly' | 'daily'>('weekly');
  const [revision, setRevision] = useState(0);
  const [report, setReport] = useState<ClinicReport | null>(null);
  const [periods, setPeriods] = useState<Period[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!canView) return;
    let active = true;
    setLoading(true); setError(''); setReport(null); setPeriods([]);
    void (async () => {
      try {
        const endMonth = scope === 'year' ? 12 : month;
        const endDay = getDaysInJalaliMonth(year, endMonth);
        const result = await financeReportsApi.clinic({
          date_from: iso(year, scope === 'year' ? 1 : month, 1),
          date_to: iso(year, endMonth, endDay),
          sections: sectionKey.split(',') as ClinicReportSection[],
        });
        if (!active) return;
        setReport(result);
        if (scope === 'month') {
          // Weekly follows the clinic's four-period convention, so days 29–31
          // remain in the final period rather than being dropped.
          const count = chartPeriod === 'daily' ? endDay : 4;
          const values: Period[] = new Array(count);
          let next = 0;
          const worker = async () => {
            while (active && next < count) {
              const index = next++;
              const start = chartPeriod === 'daily' ? index + 1 : index * 7 + 1;
              const end = chartPeriod === 'daily' ? start : index === 3 ? endDay : start + 6;
              const label = start === end ? toPersianDigits(start) : toPersianDigits(start) + ' تا ' + toPersianDigits(end);
              try {
                const payment = await financeReportsApi.paymentBreakdown({ date_from: iso(year, month, start), date_to: iso(year, month, end) });
                values[index] = { label, report: payment };
              } catch {
                values[index] = { label, report: null };
              }
            }
          };
          // Bound request fan-out for the Windows Host. Stop scheduling work
          // when filters change, and never show stale reports.
          await Promise.all(Array.from({ length: Math.min(count, 4) }, worker));
          if (active) setPeriods(values);
        }
      } catch (cause) {
        if (active) setError(formatApiError(cause, 'دریافت گزارش مطب ناموفق بود.'));
      } finally { if (active) setLoading(false); }
    })();
    return () => { active = false; };
  }, [canView, sectionKey, year, month, scope, chartPeriod, revision]);

  if (!canView) return <p role="alert">مجوز مشاهده گزارش مدیریتی برای این حساب فعال نیست.</p>;
  const patient = report?.sections.patients;
  const appointment = report?.sections.appointments;
  const treatment = report?.sections.treatments;
  const finance = report?.sections.finance;
  const payments = finance?.payment_breakdown;
  const ledger = finance?.ledger_reconciliation;
  const maxPeriod = Math.max(1, ...periods.map(period => period.report ? period.report.patient_receipts.total_amount_rial + period.report.insurance_receipts.amount_rial : 0));
  const currentYear = Number(toEnglishDigits(getCurrentJalaliDate()).split('/')[0]);
  return <section className="space-y-5" dir="rtl">
    {!reportMode && navigation && <ApiDashboardOverview chartPeriod={chartPeriod} onChartPeriodChange={scope === "month" ? setChartPeriod : undefined} periods={periods.map(({label,report})=>({label,amount:report?report.patient_receipts.total_amount_rial+report.insurance_receipts.amount_rial:null}))} refresh={revision} periodReceipts={payments ? payments.patient_receipts.total_amount_rial + payments.insurance_receipts.amount_rial : null} periodLabel={report ? persianDate(report.date_from)+' تا '+persianDate(report.date_to) : 'در انتظار گزارش بازه'}/>}
    <header id={reportMode?undefined:"dashboard-interval-report"} className="flex flex-wrap items-center justify-between gap-3">
      <div><h2 className="text-xl font-bold">{reportMode ? 'گزارش عملکرد مطب' : 'جزئیات گزارش مالی'}</h2><p className="text-sm text-[#B9B8C8]">آمار و مبالغ ثبت‌شده در سرور، بر حسب ریال</p></div>
      <button type="button" className={button} disabled={loading} onClick={() => setRevision(value => value + 1)}>تازه‌سازی</button>
    </header>
    <div className={card + ' flex flex-wrap items-center gap-3'}>
      <label>بازه <select className={field} value={scope} onChange={event => setScope(event.target.value === 'year' ? 'year' : 'month')}><option value="month">ماهانه</option><option value="year">سالانه</option></select></label>
      <label>سال <select className={field} value={year} onChange={event => setYear(Number(event.target.value))}>{Array.from({ length: Math.max(1, currentYear - 1390 + 1) }, (_, index) => 1390 + index).map(value => <option key={value} value={value}>{toPersianDigits(value)}</option>)}</select></label>
      {scope === 'month' && <label>ماه <select className={field} value={month} onChange={event => setMonth(Number(event.target.value))}>{JALALI_MONTH_NAMES.map((name, index) => <option key={name} value={index + 1}>{name}</option>)}</select></label>}
    </div>
    {loading && <p role="status">در حال دریافت آمار از سرور…</p>}
    {error && <p role="alert" className="text-rose-500">{error}</p>}
    {report && <>
      <p className="text-sm text-[#B9B8C8]">بازه گزارش: {persianDate(report.date_from)} تا {persianDate(report.date_to)}</p>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {patient && <Metric label="پرونده‌های جدید" value={patient.created_count}/>}
        {appointment && <Metric label="نوبت‌ها" value={appointment.total_count}/>}
        {treatment && <Metric label="خدمات ثبت‌شده" value={treatment.item_count}/>}
        {treatment && <Metric label="خدمات تکمیل‌شده" value={treatment.completed_item_count}/>}
      </div>
      {payments && <section className="space-y-3"><h3 className="font-bold">دریافتی‌های ثبت‌شده</h3><div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Metric label="دریافتی بیماران" value={payments.patient_receipts.total_amount_rial} money/>
        <Metric label="دریافتی بیمه" value={payments.insurance_receipts.amount_rial} money/>
        <Metric label="نقدی بیماران" value={payments.patient_receipts.cash_amount_rial} money/>
        <Metric label="کارت‌خوان بیماران" value={payments.patient_receipts.card_amount_rial} money/>
        <Metric label="واریز بانکی بیماران" value={payments.patient_receipts.bank_transfer_amount_rial} money/>
        <Metric label="از حقوق بیماران" value={payments.patient_receipts.salary_amount_rial ?? 0} money/>
        <Metric label="تخفیف‌های ثبت‌شده" value={payments.discounts.total_amount_rial} money/>
      </div><p className="text-xs">دریافتی با ارزش خدمات و سود خالص یکسان نیست. هزینه‌ها در این API گزارش نشده‌اند.</p></section>}
      {scope === 'month' && periods.length > 0 && <section className={card + ' space-y-3'}><h3 className="font-bold">دریافتی در چهار بازه ماه</h3>
        {periods.map(period => <div key={period.label} className="space-y-1">
          <div className="flex justify-between gap-2 text-sm"><span>روز {period.label}</span><span>{period.report ? formatRial(period.report.patient_receipts.total_amount_rial + period.report.insurance_receipts.amount_rial) + ' ریال' : 'دریافت ناموفق'}</span></div>
          {period.report && <div className="h-3 rounded bg-[#171821]"><div className="h-full rounded bg-[#8B5CF6]" style={{ width: Math.max(0, Math.min(100, 100 * (period.report.patient_receipts.total_amount_rial + period.report.insurance_receipts.amount_rial) / maxPeriod)) + '%' }}/></div>}
        </div>)}
      </section>}
      {appointment && <section className={card}><h3 className="mb-3 font-bold">وضعیت نوبت‌ها</h3><div className="flex flex-wrap gap-4">{Object.entries(appointment.by_status).map(([status, count]) => <span key={status}>{statusLabels[status] ?? status}: {toPersianDigits(count)}</span>)}</div></section>}
      {treatment && <section className="space-y-3"><h3 className="font-bold">ارزش خدمات تکمیل‌شده</h3><div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Metric label="مبلغ واقعی خدمت" value={treatment.completed_treatment_price_snapshot_rial} money/>
        <Metric label="سهم بیمار" value={treatment.completed_patient_share_snapshot_rial} money/>
        <Metric label="سهم بیمه" value={treatment.completed_insurance_share_snapshot_rial} money/>
        <Metric label="تخفیف خدمات" value={treatment.completed_discount_snapshot_rial} money/>
        {treatment.mode_d_included && <Metric label="معافیت صرفاً بیمه‌ای" value={treatment.completed_insurance_only_waiver_snapshot_rial} money/>}
      </div>{!treatment.is_snapshot_reconciled && <p role="alert" className="text-rose-500">مغایرت سهم‌های خدمات: {formatRial(treatment.snapshot_allocation_difference_rial)} ریال</p>}</section>}
      {ledger && <section className={card}><h3 className="font-bold">کنترل سازگاری حساب‌ها (کل تاریخ، مستقل از بازه انتخابی)</h3>
        <div className="mt-3 grid gap-3 sm:grid-cols-3"><Metric label="مانده خالص دفتر" value={ledger.ledger_balance_delta_rial} money/><Metric label="مانده خالص حساب‌ها" value={ledger.account_projection_balance_rial} money/><Metric label="اختلاف" value={ledger.difference_rial} money/></div>
        <p className={'mt-3 text-sm ' + (ledger.is_reconciled ? 'text-emerald-500' : 'text-rose-500')} role={ledger.is_reconciled ? 'status' : 'alert'}>{ledger.is_reconciled ? 'جمع دفتر و حساب‌ها سازگار است.' : 'مغایرت حساب‌ها نیازمند بررسی مدیر است.'}</p>
      </section>}
    </>}
  </section>;
}
