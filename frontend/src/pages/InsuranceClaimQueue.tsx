import { useEffect, useState } from 'react';
import { formatApiError } from '../api/client';
import {
  CLAIM_QUEUE_BATCH_LIMIT, insuranceClaimQueueApi, type ClaimQueueRow,
} from '../api/insuranceClaimQueue';
import type { ApiPage } from '../api/patients';
import { JalaliDateControl } from '../components/common/JalaliDateControl';
import { useOperationNotice } from '../context/operationNotice';
import { getCurrentJalaliDate, toPersianDigits } from '../utils/jalali';
import { jalaliDateIso, jalaliDateLabel } from '../utils/jalaliDateIso';

type Props = { insurerId: string; canCreate: boolean; onCreated?: () => void };
const digits = (value: number | string) => Number(value).toLocaleString('fa-IR');
const rial = (value: string) => /^\d+(?:\.0+)?$/.test(value)
  ? BigInt(value.split('.')[0]).toLocaleString('fa-IR') : '—';
const button = 'rounded-lg border border-current/20 px-3 py-1.5 text-sm disabled:opacity-45';
const receiptLabels = { before: 'عکس قبل', after: 'عکس بعد', cbct: 'CBCT' } as const;

export function InsuranceClaimQueue({ insurerId, canCreate, onCreated }: Props) {
  if (!insurerId) return <p>برای مشاهدهٔ صف خدمات، بیمه‌گر را انتخاب کنید.</p>;
  return <ScopedQueue key={insurerId} insurerId={insurerId} canCreate={canCreate} onCreated={onCreated} />;
}

function ScopedQueue({ insurerId, canCreate, onCreated }: Props) {
  const notify = useOperationNotice();
  const [page, setPage] = useState(1);
  const [queryInput, setQueryInput] = useState('');
  const [query, setQuery] = useState('');
  const [refresh, setRefresh] = useState(0);
  const [result, setResult] = useState<ApiPage<ClaimQueueRow> | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [sentOn, setSentOn] = useState('');
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  useEffect(() => {
    let active = true;
    setLoading(true);
    setResult(null);
    void insuranceClaimQueueApi.list(insurerId, page, query).then((data) => {
      if (active) setResult(data);
    }).catch((cause) => {
      if (active) setError(formatApiError(cause, 'صف خدمات بیمه دریافت نشد.'));
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [insurerId, page, query, refresh]);

  async function selectAll() {
    setError('');
    if (!query && (result?.count ?? 0) > CLAIM_QUEUE_BATCH_LIMIT) {
      setError('هر بسته حداکثر ۱۰۰ معرفی‌نامه دارد. حداکثر ۱۰۰ مورد را دستی انتخاب کنید.');
      return;
    }
    setBusy(true);
    try {
      const selection = new Set<string>();
      let pageNumber = 1;
      let total: number | undefined;
      for (;;) {
        const data = await insuranceClaimQueueApi.list(insurerId, pageNumber++);
        data.results.forEach(row => selection.add(row.referral_id));
        if (data.count > CLAIM_QUEUE_BATCH_LIMIT || selection.size > CLAIM_QUEUE_BATCH_LIMIT) {
          throw new Error('تعداد معرفی‌نامه‌ها بیشتر از ۱۰۰ شد. موارد را دستی انتخاب کنید.');
        }
        if (total !== undefined && total !== data.count) throw new Error('تعداد موارد صف تغییر کرد؛ دوباره تلاش کنید.');
        total = data.count;
        if (!data.next) break;
      }
      if (selection.size !== total) throw new Error('تعداد موارد صف تغییر کرد؛ دوباره تلاش کنید.');
      setSelected(selection);
    } catch (cause) {
      setError(cause instanceof Error && cause.message.startsWith('تعداد')
        ? cause.message : formatApiError(cause, 'انتخاب همهٔ معرفی‌نامه‌ها انجام نشد.'));
    } finally { setBusy(false); }
  }

  async function submit() {
    if (!confirm || !canCreate || !selected.size || selected.size > CLAIM_QUEUE_BATCH_LIMIT) return;
    setBusy(true); setError(''); setNotice('');
    try {
      const batch = await insuranceClaimQueueApi.submit(insurerId, [...selected], sentOn || undefined);
      setSelected(new Set()); setPage(1); setRefresh(value => value + 1);
      setSentOn('');
      setNotice('بسته در برنامه ثبت شد. چیزی برای بیمه‌گر ارسال نشد.');
      if (batch?.tracking_code) notify({ title: 'بستهٔ بیمه ثبت شد', referenceLabel: 'کد پیگیری', reference: batch.tracking_code });
      onCreated?.();
    } catch (cause) {
      if (typeof cause === 'object' && cause && 'status' in cause && cause.status === 409) {
        setError('بسته ثبت نشد. ممکن است صف تغییر کرده باشد؛ فهرست را تازه‌سازی و دوباره بررسی کنید.');
      } else setError(formatApiError(cause, 'بستهٔ بیمه ثبت نشد.'));
    } finally { setConfirm(false); setBusy(false); }
  }

  const toggle = (id: string) => {
    const next = new Set(selected);
    if (next.has(id)) next.delete(id);
    else if (next.size < CLAIM_QUEUE_BATCH_LIMIT) next.add(id);
    else { setError('هر بسته حداکثر ۱۰۰ معرفی‌نامه دارد.'); return; }
    setError('');
    setSelected(next);
  };
  return <section aria-label="صف خدمات آمادهٔ بیمه" className="space-y-3 rounded-xl border border-current/15 p-4">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h3 className="font-bold">خدمات آمادهٔ ثبت در بسته</h3>
      {canCreate && <div className="flex flex-wrap items-center gap-2">
        <button type="button" className={button} disabled={(!query && !result?.count) || busy || confirm} onClick={() => void selectAll()}>
          انتخاب همهٔ صفحات
        </button>
        <button type="button" className={button} disabled={!selected.size || busy || confirm} onClick={() => {setSelected(new Set());setError('');}}>
          پاک کردن انتخاب
        </button>
        <span aria-live="polite">{digits(selected.size)} معرفی‌نامه انتخاب شده</span>
      </div>}
    </div>
    <p className="text-sm">هر ردیف همهٔ خدمات انجام‌شده و ثبت‌نشده در بسته، برای یک معرفی‌نامهٔ ارسال‌شده است.</p>
    <form className="flex flex-wrap items-end gap-2" onSubmit={(event) => {
      event.preventDefault(); setPage(1); setError(''); setQuery(queryInput.trim());
    }}>
      <label className="text-sm">جست‌وجوی صف
        <input className="ms-2 rounded-lg border border-current/20 px-2 py-1.5" value={queryInput} maxLength={100}
          placeholder="نام بیمار، شماره پرونده یا معرفی‌نامه" onChange={event => setQueryInput(event.target.value)} />
      </label>
      <button type="submit" className={button}>جست‌وجو</button>
      {query && <button type="button" className={button} onClick={() => {setQueryInput('');setQuery('');setPage(1);setError('');}}>پاک کردن جست‌وجو</button>}
      {query && <span className="text-xs">انتخاب همه، کل صف بیمه‌گر را در نظر می‌گیرد.</span>}
    </form>
    {loading && <p role="status">در حال دریافت صف…</p>}
    {error && <p role="alert" className="text-red-600">{error}</p>}
    {notice && <p role="status">{notice}</p>}
    {!loading && result?.results.length === 0 && <p>خدمتی برای ثبت در بسته وجود ندارد.</p>}
    {!!result?.results.length && <div className="overflow-auto"><table className="w-full text-start text-sm">
      <thead><tr>{canCreate && <th className="p-2 text-start">انتخاب</th>}<th className="p-2 text-start">معرفی‌نامه</th><th className="p-2 text-start">تاریخ صدور</th><th className="p-2 text-start">بیمار</th><th className="p-2 text-start">مدارک فیزیکی پرونده</th><th className="p-2 text-start">تعداد خدمات</th><th className="p-2 text-start">سهم بیمه (ریال)</th></tr></thead>
      <tbody>{result.results.map(row => <tr key={row.referral_id} className="border-t border-current/10">
        {canCreate && <td className="p-2"><input type="checkbox" aria-label={'انتخاب معرفی‌نامهٔ ' + row.referral_number} checked={selected.has(row.referral_id)} disabled={busy || confirm} onChange={() => toggle(row.referral_id)} /></td>}
        <td className="p-2"><bdi>{row.referral_number}</bdi></td>
        <td className="p-2"><bdi>{row.referral_issued_on ? toPersianDigits(jalaliDateLabel(row.referral_issued_on)) : '—'}</bdi></td>
        <td className="p-2">{row.patient?.full_name || '—'}{row.patient?.file_number && <> <bdi>({row.patient.file_number})</bdi></>}</td>
        <td className="p-2">{row.patient_physical_receipt ? (Object.keys(receiptLabels) as Array<keyof typeof receiptLabels>).map(key => (
          <div className="whitespace-nowrap" key={key}>{receiptLabels[key]}: {row.patient_physical_receipt?.[key] ? 'دریافت شده' : 'ثبت نشده'}</div>
        )) : '—'}</td>
        <td className="p-2">{digits(row.service_count)}</td><td className="p-2">{rial(row.claimed_amount_rial)}</td>
      </tr>)}</tbody>
    </table></div>}
    <div className="flex flex-wrap items-center gap-2">
      <button type="button" className={button} disabled={!result?.previous || busy || confirm} onClick={() => setPage(value => value - 1)}>صفحهٔ قبل</button>
      <button type="button" className={button} disabled={!result?.next || busy || confirm} onClick={() => setPage(value => value + 1)}>صفحهٔ بعد</button>
      <button type="button" className={button} disabled={loading || busy || confirm} onClick={() => {setError('');setSelected(new Set());setPage(1);setRefresh(value => value + 1);}}>تازه‌سازی صف</button>
      {canCreate && !confirm && <button type="button" className={button} disabled={!selected.size || busy} onClick={() => setConfirm(true)}>ثبت بستهٔ بیمه</button>}
    </div>
    {confirm && <div role="group" aria-label="تأیید ثبت بسته" className="space-y-2 rounded-lg border border-current/20 p-3">
      <p>خدمات واجد شرایطِ {digits(selected.size)} معرفی‌نامه در یک بسته ثبت شوند؟ این کار ارسال اینترنتی انجام نمی‌دهد.</p>
      <fieldset disabled={busy}>
        <JalaliDateControl label="تاریخ ارسال ثبت‌شده (اختیاری)" value={sentOn} onChange={setSentOn} max={jalaliDateIso(getCurrentJalaliDate())} optional monthYearSelect />
      </fieldset>
      <button type="button" className={button} disabled={busy} onClick={() => void submit()}>تأیید ثبت بسته</button>
      <button type="button" className={button} disabled={busy} onClick={() => setConfirm(false)}>انصراف</button>
    </div>}
  </section>;
}
