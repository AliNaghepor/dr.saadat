import React, { useCallback, useEffect, useRef, useState } from 'react';
import { CheckCircle, Loader2, LockKeyhole, RotateCcw, X } from 'lucide-react';
import { useClinic } from '../../context/ClinicContext';
import { workdaysApi, type ApiWorkday } from '../../api/workdays';
import { toApiRequestFailure, type ApiRequestFailure } from '../../api/requestState';
import { ApiRequestState } from '../common/ApiRequestState';
import { formatRial, gregorianToJalali, parseRialInput, toPersianDigits } from '../../utils/jalali';

type Props = {
  onClose: () => void;
};

const snapshotMetrics = [
  { key: 'appointment_count', label: 'تعداد نوبت‌ها', kind: 'count' },
  { key: 'performed_treatment_count', label: 'درمان‌های تکمیل‌شده', kind: 'count' },
  { key: 'patient_payment_amount_rial', label: 'دریافت بیمار', kind: 'rial' },
  { key: 'expense_amount_rial', label: 'هزینه‌ها', kind: 'rial' },
  { key: 'cashbox_closing_balance_rial', label: 'مانده پایانی صندوق', kind: 'rial' },
  { key: 'cashbox_counted_rial', label: 'وجه نقد شمارش‌شده', kind: 'rial' },
  { key: 'cashbox_variance_rial', label: 'مغایرت صندوق', kind: 'rial' },
] as const;

function formatBusinessDate(value: string): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  if (!match) return value;
  const [year, month, day] = gregorianToJalali(Number(match[1]), Number(match[2]), Number(match[3]));
  return toPersianDigits(`${year}/${String(month).padStart(2, '0')}/${String(day).padStart(2, '0')}`);
}

function formatTimestamp(value: string | null): string {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '—';
  return new Intl.DateTimeFormat('fa-IR', {
    dateStyle: 'short',
    timeStyle: 'short', hourCycle: 'h23',
    timeZone: 'Asia/Tehran',
  }).format(date);
}

export const ApiWorkdayModal: React.FC<Props> = ({ onClose }) => {
  const { currentUser } = useClinic();
  const permissionCodes = currentUser?.apiPermissionCodes || [];
  const canView = permissionCodes.includes('workday.date.view');
  const canClose = permissionCodes.includes('workday.close');
  const canReopen = permissionCodes.includes('workday.reopen');

  const [workday, setWorkday] = useState<ApiWorkday | null>(null);
  const [loadStatus, setLoadStatus] = useState<'loading' | 'success'>('loading');
  const [loadFailure, setLoadFailure] = useState<ApiRequestFailure | null>(null);
  const [mutationFailure, setMutationFailure] = useState<ApiRequestFailure | null>(null);
  const [isMutating, setIsMutating] = useState(false);
  const [showCloseConfirmation, setShowCloseConfirmation] = useState(false);
  const [cashCount, setCashCount] = useState('');
  const [varianceReason, setVarianceReason] = useState('');
  const [cashInputError, setCashInputError] = useState('');
  const [reopenReason, setReopenReason] = useState('');
  const [reasonError, setReasonError] = useState('');
  const requestSequence = useRef(0);

  const loadWorkday = useCallback(async () => {
    if (!canView) return;
    const sequence = ++requestSequence.current;
    setLoadStatus('loading');
    setLoadFailure(null);
    try {
      const result = await workdaysApi.current();
      if (sequence !== requestSequence.current) return;
      setWorkday(result);
      setLoadStatus('success');
    } catch (error) {
      if (sequence !== requestSequence.current) return;
      setLoadFailure(toApiRequestFailure(error, 'بارگیری وضعیت روز کاری ناموفق بود.'));
      setLoadStatus('success');
    }
  }, [canView]);

  useEffect(() => {
    void loadWorkday();
    return () => {
      requestSequence.current += 1;
    };
  }, [loadWorkday]);

  const handleCloseWorkday = async () => {
    if (!canClose || !workday || workday.state !== 'open' || isMutating) return;
    const counted = cashCount.trim() ? parseRialInput(cashCount) : undefined;
    const reason = varianceReason.trim();
    if ((counted !== undefined && !Number.isSafeInteger(counted)) || (reason && (counted === undefined || reason.length < 3))) {
      setCashInputError('مبلغ را به ریال و به‌صورت عدد صحیح وارد کنید. دلیل مغایرت باید حداقل ۳ نویسه باشد و به مبلغ شمارش‌شده نیاز دارد.');
      return;
    }
    setCashInputError('');
    setIsMutating(true);
    setMutationFailure(null);
    try {
      await workdaysApi.close({
        ...(counted === undefined ? {} : { cash_counted_rial: counted }),
        ...(reason ? { cash_variance_reason: reason } : {}),
      });
      await loadWorkday();
    } catch (error) {
      setMutationFailure(toApiRequestFailure(error, 'بستن روز کاری ناموفق بود.'));
    } finally {
      setIsMutating(false);
    }
  };

  const handleReopenWorkday = async () => {
    if (!canReopen || !workday || workday.state !== 'closed' || isMutating) return;
    const reason = reopenReason.trim();
    if (reason.length < 3 || reason.length > 500) {
      setReasonError('دلیل بازگشایی باید بین ۳ تا ۵۰۰ نویسه باشد.');
      return;
    }
    setReasonError('');
    setIsMutating(true);
    setMutationFailure(null);
    try {
      await workdaysApi.reopen({ business_date: workday.business_date, reason });
      setReopenReason('');
      await loadWorkday();
    } catch (error) {
      setMutationFailure(toApiRequestFailure(error, 'بازگشایی روز کاری ناموفق بود.'));
    } finally {
      setIsMutating(false);
    }
  };

  const snapshot = workday?.latest_snapshot;
  const visibleMetrics = snapshot
    ? snapshotMetrics.flatMap((metric) => {
        const value = snapshot.totals[metric.key];
        if (typeof value !== 'number' && typeof value !== 'string') return [];
        const numericValue = Number(value);
        if (!Number.isFinite(numericValue)) return [];
        return [{
          label: metric.label,
          value: metric.kind === 'rial'
            ? `${numericValue < 0 ? '−' : ''}${formatRial(Math.abs(numericValue))} ریال`
            : toPersianDigits(numericValue),
        }];
      })
    : [];

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4" role="presentation">
      <section
        role="dialog"
        aria-modal="true"
        aria-labelledby="api-workday-title"
        className="w-full max-w-2xl rounded-3xl border border-[#3D4050] bg-[#242631] p-6 text-right text-[#F4F3F8] shadow-2xl"
        dir="rtl"
      >
        <header className="mb-5 flex items-center justify-between border-b border-[#30323E] pb-4">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#352746] text-[#8B5CF6]">
              <CheckCircle size={21} />
            </div>
            <div>
              <h2 id="api-workday-title" className="text-base font-bold">وضعیت روز کاری</h2>
              <p className="text-xs text-[#A6A7B8]">اطلاعات و snapshot مستقیماً از سرور دریافت می‌شود.</p>
            </div>
          </div>
          <button type="button" onClick={onClose} aria-label="بستن پنجره" className="rounded-lg p-2 text-[#A6A7B8] hover:bg-white/10">
            <X size={18} />
          </button>
        </header>

        {!canView ? (
          <div role="alert" className="flex items-center gap-2 rounded-xl border border-amber-400/30 bg-amber-400/10 p-4 text-sm text-amber-100">
            <LockKeyhole size={18} />
            مجوز مشاهده وضعیت روز کاری (workday.date.view) برای این حساب فعال نیست.
          </div>
        ) : (
          <>
            {loadStatus === 'loading' && <ApiRequestState status="loading" message="در حال دریافت وضعیت روز کاری..." />}
            {loadFailure && (
              <ApiRequestState
                status={loadFailure.status}
                message={loadFailure.message}
                onRetry={loadFailure.status === 'error' ? () => void loadWorkday() : undefined}
              />
            )}

            {workday && !loadFailure && (
              <>
                <div className="mb-5 rounded-2xl border border-[#3D4050] bg-[#2B2D39] p-4">
                  <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <p className="text-xs text-[#A6A7B8]">تاریخ تجاری</p>
                      <p className="mt-1 text-lg font-bold tabular-nums">{formatBusinessDate(workday.business_date)}</p>
                    </div>
                    <span className={`inline-flex items-center gap-2 rounded-full px-3 py-1.5 text-xs font-semibold ${workday.state === 'open' ? 'bg-emerald-400/10 text-emerald-200' : 'bg-rose-400/10 text-rose-200'}`}>
                      <span className={`h-2 w-2 rounded-full ${workday.state === 'open' ? 'bg-emerald-400' : 'bg-rose-400'}`} />
                      {workday.state === 'open' ? 'روز باز' : 'روز بسته'}
                    </span>
                  </div>
                  <div className="grid grid-cols-1 gap-3 text-xs sm:grid-cols-2">
                    <div><span className="text-[#A6A7B8]">زمان شروع: </span>{formatTimestamp(workday.opened_at)}</div>
                    <div><span className="text-[#A6A7B8]">زمان بستن: </span>{formatTimestamp(workday.closed_at)}</div>
                    {workday.closed_by_label_snapshot && (
                      <div><span className="text-[#A6A7B8]">بسته‌شده توسط: </span>{workday.closed_by_label_snapshot}</div>
                    )}
                    {workday.reopen_reason && (
                      <div className="sm:col-span-2"><span className="text-[#A6A7B8]">دلیل آخرین بازگشایی: </span>{workday.reopen_reason}</div>
                    )}
                  </div>
                </div>

                {snapshot && (
                  <section className="mb-5 rounded-2xl border border-[#3D4050] bg-[#171821] p-4" aria-label="آخرین snapshot روز کاری">
                    <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                      <h3 className="text-sm font-bold">آخرین snapshot ثبت‌شده</h3>
                      <span className="text-xs text-[#A6A7B8]">نسخه {toPersianDigits(snapshot.version)} · {formatTimestamp(snapshot.captured_at)}</span>
                    </div>
                    {visibleMetrics.length > 0 ? (
                      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
                        {visibleMetrics.map((metric) => (
                          <div key={metric.label} className="rounded-xl bg-[#242631] p-3">
                            <p className="text-[11px] text-[#A6A7B8]">{metric.label}</p>
                            <p className="mt-1 text-sm font-bold tabular-nums">{metric.value}</p>
                          </div>
                        ))}
                      </div>
                    ) : (
                      <p className="text-xs text-[#A6A7B8]">جزئیات قابل نمایش در snapshot موجود نیست.</p>
                    )}
                    {snapshot.totals.cashbox_variance_reason && <p className="mt-3 text-xs">دلیل مغایرت: {snapshot.totals.cashbox_variance_reason}</p>}
                    <p className="mt-3 break-all text-[10px] text-[#85869A]">SHA-256: {snapshot.sha256}</p>
                  </section>
                )}

                {workday.state === 'open' && (
                  <div className="space-y-3">
                    <p className="rounded-xl border border-sky-400/20 bg-sky-400/5 p-3 text-xs leading-6 text-sky-100">
                      پیش‌نمایش totals قبل از بستن در قرارداد فعلی API وجود ندارد؛ ارقام نهایی فقط پس از ثبت snapshot سرور نمایش داده می‌شوند. مجوز و نقش مدیر در سمت سرور کنترل می‌شود.
                    </p>
                    {canClose && !showCloseConfirmation ? (
                      <button type="button" onClick={() => setShowCloseConfirmation(true)} className="inline-flex items-center gap-2 rounded-xl bg-emerald-600 px-4 py-2.5 text-sm font-semibold text-white">
                        <CheckCircle size={16} />
                        درخواست بستن روز کاری
                      </button>
                    ) : canClose ? (
                      <div className="space-y-3 rounded-xl border border-emerald-400/20 bg-emerald-400/5 p-4">
                        <p className="text-xs leading-6 text-emerald-100">با تأیید نهایی، سرور روز کاری را می‌بندد و snapshot تغییرناپذیر ثبت می‌کند. این عملیات فقط پس از بررسی مجوز و پیش‌شرط‌های مالی سرور انجام می‌شود.</p>
                        <label className="block text-xs">وجه نقد شمارش‌شده (ریال)
                          <input inputMode="numeric" value={cashCount} onChange={(event) => setCashCount(event.target.value)} className="mt-1 block w-full rounded-lg bg-[#171821] p-2" />
                        </label>
                        <label className="block text-xs">دلیل مغایرت صندوق
                          <textarea maxLength={500} value={varianceReason} onChange={(event) => setVarianceReason(event.target.value)} className="mt-1 block w-full rounded-lg bg-[#171821] p-2" />
                        </label>
                        {cashInputError && <p role="alert" className="text-xs text-rose-300">{cashInputError}</p>}
                        <div className="flex flex-wrap gap-2">
                          <button type="button" disabled={isMutating} onClick={() => void handleCloseWorkday()} className="inline-flex items-center gap-2 rounded-xl bg-emerald-600 px-4 py-2.5 text-sm font-semibold text-white disabled:cursor-not-allowed disabled:opacity-50">
                            {isMutating ? <Loader2 className="animate-spin" size={16} /> : <CheckCircle size={16} />}
                            تأیید نهایی بستن روز کاری
                          </button>
                          <button type="button" disabled={isMutating} onClick={() => setShowCloseConfirmation(false)} className="rounded-xl bg-[#343644] px-4 py-2.5 text-xs text-[#F4F3F8] disabled:opacity-50">انصراف</button>
                        </div>
                      </div>
                    ) : (
                      <p className="text-xs text-[#A6A7B8]">مجوز بستن روز کاری (workday.close) برای این حساب فعال نیست.</p>
                    )}
                  </div>
                )}

                {workday.state === 'closed' && (
                  <div className="space-y-3">
                    {canReopen ? (
                      <div className="space-y-3 rounded-xl border border-amber-400/20 bg-amber-400/5 p-4">
                        <label htmlFor="api-workday-reopen-reason" className="block text-xs font-semibold">دلیل بازگشایی (اجباری)</label>
                        <textarea
                          id="api-workday-reopen-reason"
                          value={reopenReason}
                          onChange={(event) => {
                            setReopenReason(event.target.value);
                            setReasonError('');
                          }}
                          maxLength={500}
                          rows={3}
                          placeholder="دلیل بازگشایی روز کاری را بنویسید..."
                          className="w-full rounded-xl border border-[#3D4050] bg-[#171821] p-3 text-sm text-white outline-none focus:border-amber-400"
                        />
                        {reasonError && <p role="alert" className="text-xs text-rose-300">{reasonError}</p>}
                        <button type="button" disabled={isMutating} onClick={() => void handleReopenWorkday()} className="inline-flex items-center gap-2 rounded-xl bg-amber-600 px-4 py-2.5 text-sm font-semibold text-white disabled:cursor-not-allowed disabled:opacity-50">
                          {isMutating ? <Loader2 className="animate-spin" size={16} /> : <RotateCcw size={16} />}
                          بازگشایی روز کاری
                        </button>
                      </div>
                    ) : (
                      <p className="text-xs text-[#A6A7B8]">مجوز بازگشایی روز کاری (workday.reopen) برای این حساب فعال نیست.</p>
                    )}
                  </div>
                )}
              </>
            )}

            {mutationFailure && (
              <div className="mt-4">
                <ApiRequestState status={mutationFailure.status} message={mutationFailure.message} />
              </div>
            )}
          </>
        )}

        <footer className="mt-6 flex justify-end border-t border-[#30323E] pt-4">
          <button type="button" onClick={onClose} className="rounded-xl bg-[#343644] px-4 py-2 text-xs text-[#F4F3F8] hover:bg-[#414351]">
            بستن
          </button>
        </footer>
      </section>
    </div>
  );
};
