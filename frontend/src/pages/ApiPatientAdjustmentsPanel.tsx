import { CurrencyInput } from '../components/common/CurrencyInput';
import React, { useEffect, useRef, useState } from 'react';
import { patientFinanceApi, type ApiZeroReceipt } from '../api/finance';
import { formatApiError } from '../api/client';
import type { PatientFinancialSummary } from '../api/patients';
import { createRecordId } from '../utils/ids';
import { formatRial, toEnglishDigits, toPersianDigits } from '../utils/jalali';
import { PatientPrint } from './PatientPrint';

type Props = {
  patientId: string;
  grants: string[];
  summary?: PatientFinancialSummary;
  onRecorded?: () => void;
};

const field = 'mt-1 w-full rounded-lg border border-[#3D4050] bg-[#171821] p-2 text-sm text-[#F4F3F8]';
const button = 'rounded-lg bg-[#8B5CF6] px-4 py-2 text-sm font-bold text-white disabled:opacity-40';

export function ApiPatientAdjustmentsPanel({ patientId, grants, summary, onRecorded }: Props) {
  const canRead = grants.includes('finance.view_zero_receipt');
  const canZero = grants.includes('finance.create_zero_receipt');
  const canDiscount = grants.includes('finance.apply_patient_discount');
  const canPrint = canRead && grants.includes('finance.patient_payment.print');
  const [mode, setMode] = useState<'zero' | 'discount'>('zero');
  const [reason, setReason] = useState('');
  const [amount, setAmount] = useState('');
  const [sourceKey, setSourceKey] = useState('');
  const [busy, setBusy] = useState(false);
  const pending = useRef(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [created, setCreated] = useState<ApiZeroReceipt | null>(null);
  const [rows, setRows] = useState<ApiZeroReceipt[]>([]);
  const [page, setPage] = useState(1);
  const [more, setMore] = useState(false);
  const [loading, setLoading] = useState(false);
  const [listError, setListError] = useState('');
  const [revision, setRevision] = useState(0);
  const activeMode = mode === 'zero' && canZero ? 'zero' : canDiscount ? 'discount' : 'zero';
  const canSubmit = activeMode === 'zero' ? canZero : canDiscount;
  const debt = summary ? summary.non_installment_debt_rial ?? Math.max(0, summary.balance_rial - summary.installment_remaining_rial) : undefined;
  const numericAmount = Number(toEnglishDigits(amount.trim()));
  const validAmount = Number.isSafeInteger(numericAmount) && numericAmount > 0 && (debt === undefined || numericAmount <= debt);

  useEffect(() => {
    if (!canRead) return;
    let active = true;
    setLoading(true);
    setRows([]);
    setMore(false);
    setListError('');
    patientFinanceApi.listZeroReceipts(patientId, page).then(result => {
      if (active) {
        setRows(result.results);
        setMore(Boolean(result.next));
      }
    }).catch(cause => {
      if (active) setListError(formatApiError(cause, 'دریافت رسیدهای صفر ناموفق بود.'));
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [patientId, page, revision, canRead]);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (pending.current || !canSubmit || !reason.trim() || (activeMode === 'discount' && !validAmount)) return;
    pending.current = true;
    setBusy(true);
    setError('');
    setNotice('');
    setCreated(null);
    try {
      const key = sourceKey || createRecordId('patient-adjustment');
      setSourceKey(key);
      const input = { reason: reason.trim(), source_key: key };
      if (activeMode === 'zero') {
        const receipt = await patientFinanceApi.createZeroReceipt(patientId, input);
        setCreated(receipt);
        setNotice('رسید صفر ثبت شد؛ مانده حساب تغییر نکرد.');
        setPage(1);
        setRevision(value => value + 1);
      } else {
        await patientFinanceApi.createDiscount(patientId, { ...input, amount_rial: numericAmount });
        setNotice('تخفیف با موفقیت ثبت شد.');
      }
      setReason('');
      setAmount('');
      setSourceKey('');
      onRecorded?.();
    } catch (cause) {
      setError(formatApiError(cause, 'ثبت عملیات مالی ناموفق بود.'));
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  return <section className="space-y-4 rounded-2xl border border-[#3D4050] bg-[#242631] p-4" dir="rtl">
    <h3 className="font-bold">{canSubmit ? 'تخفیف و رسید صفر' : 'سوابق رسید صفر'}</h3>
    {canSubmit && <form onSubmit={submit} className="space-y-3">
      <fieldset disabled={busy || Boolean(sourceKey)} className="space-y-3">
        <label className="block text-sm">نوع عملیات<select className={field} value={activeMode} onChange={event => {
          setMode(event.target.value === 'discount' ? 'discount' : 'zero');
          setNotice('');
          setError('');
        }}>
          {canZero && <option value="zero">رسید صفر</option>}
          {canDiscount && <option value="discount">تخفیف بدهی عادی</option>}
        </select></label>
        {activeMode === 'discount' ? <>
          {debt !== undefined && <p className="text-sm">سقف تخفیف قابل ثبت: {formatRial(debt)} ریال</p>}
          <label className="block text-sm">مبلغ تخفیف (ریال)<CurrencyInput required className={field} value={amount} onValueChange={digits => setAmount(digits)}/></label>
        </> : <p className="text-sm">این رسید مبلغ صفر دارد و بدهی یا صندوق را تغییر نمی‌دهد.</p>}
        <label className="block text-sm">علت عملیات<textarea required maxLength={500} className={field} value={reason} onChange={event => setReason(event.target.value)}/></label>
      </fieldset>
      {sourceKey && !busy && <p role="status" className="text-sm text-amber-500">نتیجه ثبت تأیید نشده است. برای جلوگیری از ثبت تکراری، با همان اطلاعات دوباره تلاش کنید یا پیش از ثبت جدید سوابق را بررسی کنید.</p>}
      <button className={button} disabled={busy || !reason.trim() || (activeMode === 'discount' && !validAmount)}>{busy ? 'در حال ثبت…' : sourceKey ? 'تلاش مجدد' : 'ثبت عملیات'}</button>
      {sourceKey && !busy && <button type="button" className="mx-3 text-sm underline" onClick={() => {
        if (window.confirm('آیا بررسی کرده‌اید که عملیات قبلی ثبت نشده است؟')) {
          setSourceKey('');
          setError('');
        }
      }}>بازگشت به ویرایش</button>}
    </form>}
    {error && <p role="alert" className="text-sm text-rose-500">{error}</p>}
    {notice && <p role="status" className="text-sm text-emerald-500">{notice}</p>}
    {created && canPrint && <PatientPrint patientId={patientId} kind="zero_receipt" id={created.id}/>}
    {canRead && <section className="space-y-2 border-t border-[#3D4050] pt-3">
      <h4 className="font-bold">رسیدهای صفر</h4>
      {loading && <p role="status">در حال دریافت…</p>}
      {listError && <p role="alert">{listError}</p>}
      {!loading && !listError && !rows.length && <p>رسیدی برای نمایش وجود ندارد.</p>}
      {rows.map(row => <div key={row.id} className="flex flex-wrap items-center justify-between gap-2 border-b border-[#3D4050] py-2 text-sm">
        <span>{new Intl.DateTimeFormat('fa-IR', { dateStyle: 'short', timeStyle: 'short', hourCycle: 'h23', timeZone: 'Asia/Tehran' }).format(new Date(row.created_at))} · {row.reason} · {formatRial(row.net_amount_rial)} ریال</span>
        {canPrint && <PatientPrint patientId={patientId} kind="zero_receipt" id={row.id}/>}
      </div>)}
      <div className="flex items-center gap-3 text-sm">
        <button type="button" disabled={page === 1 || loading} onClick={() => setPage(value => value - 1)}>قبلی</button>
        <span>صفحه {toPersianDigits(page)}</span>
        <button type="button" disabled={!more || loading} onClick={() => setPage(value => value + 1)}>بعدی</button>
        <button type="button" disabled={loading} onClick={() => setRevision(value => value + 1)}>تازه‌سازی</button>
      </div>
    </section>}
  </section>;
}
