import React, { useEffect, useState } from 'react';
import { AlertCircle, CalendarDays, Printer, RefreshCw } from 'lucide-react';
import { financeReportsApi, type PaymentBreakdownReport } from '../api/finance';
import { useClinic } from '../context/ClinicContext';
import { formatRial, getCurrentJalaliDate, toPersianDigits } from '../utils/jalali';
import { jalaliDateIso } from '../utils/jalaliDateIso';
import { JalaliDateControl } from '../components/common/JalaliDateControl';
import { printElement } from '../utils/printing';

function formatDate(value: string | null): string {
  if (!value) return 'بدون محدودیت';
  return new Intl.DateTimeFormat('fa-IR', { calendar: 'persian', timeZone: 'UTC', dateStyle: 'short' }).format(new Date(value + 'T12:00:00Z'));
}

const Metric: React.FC<{ label: string; value: number; detail?: string }> = ({ label, value, detail }) => (
  <div className="rounded-xl border border-[#3D4050] bg-[#242631] p-4">
    <p className="text-xs text-[#A6A7B8]">{label}</p>
    <p className="mt-2 text-xl font-bold text-[#F4F3F8] tabular-nums">{formatRial(value)} <span className="text-xs font-normal text-[#A6A7B8]">ریال</span></p>
    {detail && <p className="mt-1 text-[11px] text-[#85869A]">{detail}</p>}
  </div>
);

function breakdownRows({ patient_receipts: patients, discounts, insurance_only_waivers: waivers, insurance_receipts: insurers }: PaymentBreakdownReport) {
  const receipts = 'دریافتی از بیماران';
  const discount = 'تخفیف‌ها';
  const insurance = 'دریافتی از بیمه';
  return [
    { group: receipts, label: 'مجموع دریافتی', amount: patients.total_amount_rial, count: patients.count },
    { group: receipts, label: 'نقدی', amount: patients.cash_amount_rial },
    { group: receipts, label: 'کارت‌خوان', amount: patients.card_amount_rial },
    { group: receipts, label: 'انتقال بانکی', amount: patients.bank_transfer_amount_rial },
    { group: receipts, label: 'از حقوق', amount: patients.salary_amount_rial ?? 0 },
    { group: receipts, label: 'روش نامشخص', amount: patients.unclassified_amount_rial, count: patients.unclassified_count },
    { group: discount, label: 'مجموع تخفیف', amount: discounts.total_amount_rial },
    { group: discount, label: 'تخفیف اقلام درمان', amount: discounts.treatment_amount_rial, count: discounts.treatment_item_count },
    { group: discount, label: 'تخفیف ثبت‌شده در دفتر بیمار', amount: discounts.ledger_amount_rial, count: discounts.ledger_entry_count },
    { group: 'خدمات فقط بیمه‌ای', label: 'سهم بخشودهٔ بیمار', amount: waivers.amount_rial, count: waivers.count },
    { group: insurance, label: 'کل دریافتی بیمه', amount: insurers.amount_rial, count: insurers.count },
    { group: insurance, label: 'تخصیص‌یافته به مطالبات', amount: insurers.allocated_amount_rial },
    { group: insurance, label: 'تخصیص‌نیافته', amount: insurers.unallocated_amount_rial },
  ];
}

export const ApiPaymentBreakdownReport: React.FC = () => {
  const { currentUser } = useClinic();
  const canView = currentUser?.role !== 'receptionist' && Boolean(currentUser?.apiPermissionCodes?.includes('finance.reports'));
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState(() => jalaliDateIso(getCurrentJalaliDate()));
  const [report, setReport] = useState<PaymentBreakdownReport | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const loadReport = async () => {
    if (!canView) return;
    setLoading(true);
    setError('');
    try {
      const from = dateFrom || undefined;
      const to = dateTo || undefined;
      if (from && to && from > to) throw new Error('تاریخ شروع نمی‌تواند بعد از تاریخ پایان باشد.');
      const result = await financeReportsApi.paymentBreakdown({ date_from: from, date_to: to });
      setReport(result);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'دریافت گزارش با خطا مواجه شد.');
      setReport(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (canView) void loadReport();
    // Initial request only; date changes are applied explicitly with the filter button.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [canView]);

  const currentRange = report !== null && (report.date_from ?? '') === dateFrom && (report.date_to ?? '') === dateTo;
  const canPrint = canView && currentRange && !loading && !error;

  if (!canView) {
    return (
      <div className="rounded-2xl border border-amber-400/30 bg-amber-400/10 p-6 text-sm text-amber-100" role="alert">
        مجوز مشاهده گزارش مالی (finance.reports) برای این حساب فعال نیست.
      </div>
    );
  }

  return (
    <section className="space-y-5" dir="rtl">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold text-[#F4F3F8]">گزارش تفکیک پرداخت‌ها</h2>
          <p className="mt-1 text-xs text-[#A6A7B8]">گزارش فقط‌خواندنی بر اساس اسناد مالی ثبت‌شده در سرور؛ تمام مبالغ به ریال هستند.</p>
        </div>
        <button type="button" disabled={!canPrint} onClick={() => { if (canPrint) printElement('.api-payment-breakdown-print'); }}
          className="inline-flex items-center gap-2 rounded-lg border border-[#3D4050] px-3 py-2 text-xs font-bold disabled:opacity-40">
          <Printer size={15} aria-hidden="true" /> چاپ خلاصهٔ دریافتی‌ها
        </button>
      </header>

      <div className="rounded-2xl border border-[#3D4050] bg-[#242631] p-4">
        <div className="grid grid-cols-1 gap-3 md:grid-cols-[1fr_1fr_auto] md:items-end">
          <JalaliDateControl label="از تاریخ" value={dateFrom} onChange={setDateFrom} max={dateTo || undefined} optional />
          <JalaliDateControl label="تا تاریخ" value={dateTo} onChange={setDateTo} min={dateFrom || undefined} optional />
          <button type="button" onClick={() => void loadReport()} disabled={loading} className="inline-flex h-10 items-center justify-center gap-2 rounded-lg bg-[#59A7F5] px-5 text-xs font-bold text-white disabled:cursor-not-allowed disabled:opacity-50">
            <RefreshCw size={14} className={loading ? 'animate-spin' : ''} /> دریافت گزارش
          </button>
        </div>
      </div>

      {report && !currentRange && !loading && <p className="text-xs text-[#A6A7B8]">برای مشاهده و چاپ بازهٔ جدید، دریافت گزارش را بزنید.</p>}
      {canPrint && report && <section dir="rtl" className="print-surface api-payment-breakdown-print hidden text-sm">
        <header className="mb-4">
          <h2 className="text-lg font-bold">خلاصهٔ دریافتی‌ها و تخفیف‌ها</h2>
          <p>بازهٔ گزارش: {formatDate(report.date_from)} تا {formatDate(report.date_to)}</p>
          <p>مبلغ‌ها به ریال‌اند. این گزارش فقط جمع‌ها را نشان می‌دهد.</p>
        </header>
        <table>
          <thead><tr>{['بخش', 'شرح', 'مبلغ (ریال)', 'تعداد'].map(label => <th key={label}>{label}</th>)}</tr></thead>
          <tbody>{breakdownRows(report).map(({ group, label, amount, count }) =>
            <tr key={label}><td>{group}</td><td>{label}</td><td>{formatRial(amount)}</td><td>{count === undefined ? '—' : toPersianDigits(count)}</td></tr>
          )}</tbody>
        </table>
      </section>}
      {error && <div role="alert" className="flex items-start gap-2 rounded-xl border border-rose-400/30 bg-rose-400/10 p-3 text-xs leading-6 text-rose-200"><AlertCircle size={16} className="mt-1 shrink-0" />{error}</div>}
      {loading && <div role="status" className="rounded-xl border border-[#3D4050] bg-[#242631] p-5 text-sm text-[#B9B8C8]">در حال دریافت گزارش از سرور...</div>}
      {!loading && report && (
        <>
          <div className="flex items-center gap-2 text-xs text-[#A6A7B8]"><CalendarDays size={14} /> بازه گزارش: {formatDate(report.date_from)} تا {formatDate(report.date_to)}</div>

          <div>
            <h3 className="mb-3 text-sm font-bold text-[#F4F3F8]">دریافتی از بیماران</h3>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <Metric label="مجموع دریافتی" value={report.patient_receipts.total_amount_rial} detail={`${toPersianDigits(report.patient_receipts.count)} سند دریافتی`} />
              <Metric label="نقدی" value={report.patient_receipts.cash_amount_rial} />
              <Metric label="کارت‌خوان" value={report.patient_receipts.card_amount_rial} />
              <Metric label="انتقال بانکی" value={report.patient_receipts.bank_transfer_amount_rial} />
              <Metric label="از حقوق" value={report.patient_receipts.salary_amount_rial ?? 0} />
            </div>
            {report.patient_receipts.unclassified_count > 0 && (
              <p className="mt-2 text-xs text-amber-200">دریافتی‌های با روش نامشخص: {toPersianDigits(report.patient_receipts.unclassified_count)} سند، {formatRial(report.patient_receipts.unclassified_amount_rial)} ریال</p>
            )}
          </div>

          <div>
            <h3 className="mb-3 text-sm font-bold text-[#F4F3F8]">تخفیف‌ها</h3>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
              <Metric label="مجموع تخفیف" value={report.discounts.total_amount_rial} />
              <Metric label="تخفیف اقلام درمانی" value={report.discounts.treatment_amount_rial} detail={`${toPersianDigits(report.discounts.treatment_item_count)} قلم درمانی`} />
              <Metric label="تخفیف ثبت‌شده در دفتر بیمار" value={report.discounts.ledger_amount_rial} detail={`${toPersianDigits(report.discounts.ledger_entry_count)} سند`} />
            </div>
          </div>

          <div>
            <h3 className="mb-3 text-sm font-bold text-[#F4F3F8]">معافیت‌های صرفاً بیمه‌ای</h3>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Metric label="مبلغ معافیت" value={report.insurance_only_waivers.amount_rial} detail={`${toPersianDigits(report.insurance_only_waivers.count)} مورد`} />
            </div>
          </div>

          <div>
            <h3 className="mb-3 text-sm font-bold text-[#F4F3F8]">دریافتی از بیمه</h3>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <Metric label="کل دریافتی بیمه" value={report.insurance_receipts.amount_rial} detail={`${toPersianDigits(report.insurance_receipts.count)} رسید`} />
              <Metric label="تخصیص‌یافته به اسناد" value={report.insurance_receipts.allocated_amount_rial} />
              <Metric label="تخصیص‌نیافته" value={report.insurance_receipts.unallocated_amount_rial} />
            </div>
          </div>
        </>
      )}
      {!loading && !error && !report && <div className="rounded-xl border border-[#3D4050] bg-[#242631] p-5 text-sm text-[#A6A7B8]">برای مشاهده گزارش، بازه زمانی را انتخاب و دریافت گزارش را بزنید.</div>}
    </section>
  );
};
