import React, { useEffect, useState } from 'react';
import { AlertCircle, CalendarDays, RefreshCw, ShieldCheck } from 'lucide-react';
import { financeReportsApi, type PaymentBreakdownReport } from '../api/finance';
import { useClinic } from '../context/ClinicContext';
import { jalaliToGregorian, toEnglishDigits, toPersianDigits, formatRial, getCurrentJalaliDate } from '../utils/jalali';

function jalaliDateToIso(value: string): string {
  const normalized = toEnglishDigits(value).trim().replace(/-/g, '/');
  const match = /^(\d{4})\/(\d{1,2})\/(\d{1,2})$/.exec(normalized);
  if (!match) throw new Error('تاریخ را با قالب سال/ماه/روز وارد کنید.');
  const [, year, month, day] = match;
  const [gy, gm, gd] = jalaliToGregorian(Number(year), Number(month), Number(day));
  const iso = `${gy}-${String(gm).padStart(2, '0')}-${String(gd).padStart(2, '0')}`;
  const roundTrip = jalaliToGregorian(Number(year), Number(month), Number(day));
  if (roundTrip[0] !== gy || roundTrip[1] !== gm || roundTrip[2] !== gd) {
    throw new Error('تاریخ شمسی معتبر نیست.');
  }
  return iso;
}

function formatDate(value: string | null): string {
  if (!value) return 'بدون محدودیت';
  const [year, month, day] = value.split('-').map(Number);
  return toPersianDigits(`${year}/${String(month).padStart(2, '0')}/${String(day).padStart(2, '0')}`);
}

const Metric: React.FC<{ label: string; value: number; detail?: string }> = ({ label, value, detail }) => (
  <div className="rounded-xl border border-[#3D4050] bg-[#242631] p-4">
    <p className="text-xs text-[#A6A7B8]">{label}</p>
    <p className="mt-2 text-xl font-bold text-[#F4F3F8] tabular-nums">{formatRial(value)} <span className="text-xs font-normal text-[#A6A7B8]">ریال</span></p>
    {detail && <p className="mt-1 text-[11px] text-[#85869A]">{detail}</p>}
  </div>
);

export const ApiPaymentBreakdownReport: React.FC = () => {
  const { currentUser } = useClinic();
  const canView = Boolean(currentUser?.apiPermissionCodes?.includes('finance.reports'));
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState(getCurrentJalaliDate());
  const [report, setReport] = useState<PaymentBreakdownReport | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const loadReport = async () => {
    if (!canView) return;
    setLoading(true);
    setError('');
    try {
      const from = dateFrom ? jalaliDateToIso(dateFrom) : undefined;
      const to = dateTo ? jalaliDateToIso(dateTo) : undefined;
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
        <span className="inline-flex items-center gap-2 rounded-lg border border-emerald-400/30 bg-emerald-400/10 px-3 py-2 text-xs text-emerald-200">
          <ShieldCheck size={15} /> داده مستقیم از Django
        </span>
      </header>

      <div className="rounded-2xl border border-[#3D4050] bg-[#242631] p-4">
        <div className="grid grid-cols-1 gap-3 md:grid-cols-[1fr_1fr_auto] md:items-end">
          <label className="text-xs text-[#B9B8C8]">
            از تاریخ (شمسی)
            <input value={dateFrom} onChange={(event) => setDateFrom(event.target.value)} placeholder="۱۴۰۵/۰۱/۰۱" className="mt-2 h-10 w-full rounded-lg border border-[#3D4050] bg-[#343644] px-3 text-sm text-[#F4F3F8]" dir="ltr" />
          </label>
          <label className="text-xs text-[#B9B8C8]">
            تا تاریخ (شمسی)
            <input value={dateTo} onChange={(event) => setDateTo(event.target.value)} placeholder="۱۴۰۵/۰۱/۳۱" className="mt-2 h-10 w-full rounded-lg border border-[#3D4050] bg-[#343644] px-3 text-sm text-[#F4F3F8]" dir="ltr" />
          </label>
          <button type="button" onClick={() => void loadReport()} disabled={loading} className="inline-flex h-10 items-center justify-center gap-2 rounded-lg bg-[#59A7F5] px-5 text-xs font-bold text-white disabled:cursor-not-allowed disabled:opacity-50">
            <RefreshCw size={14} className={loading ? 'animate-spin' : ''} /> دریافت گزارش
          </button>
        </div>
      </div>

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
