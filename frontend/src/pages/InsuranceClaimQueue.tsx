import { useEffect, useState } from 'react';
import { CheckCircle2, ClipboardList, FileText, Search, RefreshCw, ShieldCheck, X } from 'lucide-react';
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
const button = 'inline-flex min-h-10 items-center justify-center gap-2 rounded-lg border border-[var(--border)] bg-[var(--surface-1)] px-3 py-2 text-sm font-medium text-[var(--text-primary)] hover:bg-[var(--surface-2)] disabled:cursor-not-allowed disabled:opacity-45';
const primary = 'record-button record-primary min-h-10 inline-flex items-center justify-center gap-2 disabled:opacity-45';
const receiptLabels = { before: 'عکس قبل', after: 'عکس بعد', cbct: 'CBCT' } as const;

export function InsuranceClaimQueue({ insurerId, canCreate, onCreated }: Props) {
  if (!insurerId) return <section dir="rtl" className="flex min-h-48 flex-col items-center justify-center gap-3 rounded-2xl border border-dashed border-[var(--border)] bg-[var(--surface-1)] p-6 text-center"><ShieldCheck size={32} className="text-[var(--primary-text)]" aria-hidden="true"/><h3 className="font-bold">انتخاب شرکت بیمه</h3><p className="text-sm text-[var(--text-muted)]">برای مشاهدهٔ صف خدمات، بیمه‌گر را انتخاب کنید.</p></section>;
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
  const visibleRows = result?.results ?? [];
  const pageAmount = visibleRows.every(row => /^\d+(?:\.0+)?$/.test(row.claimed_amount_rial))
    ? visibleRows.reduce((sum,row) => sum + BigInt(row.claimed_amount_rial.split('.')[0]), 0n).toString() : '';
  return <section dir="rtl" aria-label="صف خدمات آمادهٔ بیمه" className="space-y-4 rounded-2xl border border-[var(--border)] bg-[var(--surface-1)] p-4 text-[var(--text-primary)] sm:p-5">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <div className="flex items-center gap-3"><span className="flex h-11 w-11 items-center justify-center rounded-xl bg-[var(--surface-2)] text-[var(--primary-text)]"><ClipboardList size={22} aria-hidden="true"/></span><div><h3 className="text-base font-bold">خدمات آمادهٔ ثبت در بسته</h3><p className="mt-1 text-xs text-[var(--text-muted)]">مدیریت معرفی‌نامه‌ها و آماده‌سازی اسناد بیمه</p></div></div>
      {canCreate && <div className="flex flex-wrap items-center gap-2">
        <button type="button" className={button} disabled={(!query && !result?.count) || busy || confirm} onClick={() => void selectAll()}>
          انتخاب همهٔ صفحات
        </button>
        <button type="button" className={button} disabled={!selected.size || busy || confirm} onClick={() => {setSelected(new Set());setError('');}}>
          پاک کردن انتخاب
        </button>
        <span aria-live="polite" className="rounded-lg bg-[var(--surface-2)] px-3 py-2 text-sm font-semibold">{digits(selected.size)} معرفی‌نامه انتخاب شده</span>
      </div>}
    </div>
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
      <div className="rounded-xl border border-[var(--border)] bg-[var(--surface-2)] p-3"><p className="text-xs text-[var(--text-muted)]">{query?'معرفی‌نامه‌های مطابق جست‌وجو':'معرفی‌نامه‌های آماده'}</p><strong className="mt-2 block text-xl tabular-nums">{result?digits(result.count):'—'}</strong></div>
      <div className="rounded-xl border border-[var(--border)] bg-[var(--surface-2)] p-3"><p className="text-xs text-[var(--text-muted)]">تعداد خدمات همین صفحه</p><strong className="mt-2 block text-xl tabular-nums">{result?digits(visibleRows.reduce((sum,row)=>sum+row.service_count,0)):'—'}</strong></div>
      <div className="rounded-xl border border-[var(--border)] bg-[var(--surface-2)] p-3"><p className="text-xs text-[var(--text-muted)]">سهم بیمه در همین صفحه (ریال)</p><strong className="mt-2 block text-xl tabular-nums">{result?rial(pageAmount):'—'}</strong></div>
    </div>
    <p className="text-sm leading-relaxed text-[var(--text-muted)]">هر ردیف همهٔ خدمات انجام‌شده و ثبت‌نشده در بسته، برای یک معرفی‌نامهٔ ارسال‌شده است.</p>
    <form className="flex flex-wrap items-end gap-2 rounded-xl border border-[var(--border)] bg-[var(--surface-2)] p-3" onSubmit={(event) => {
      event.preventDefault(); setPage(1); setError(''); setQuery(queryInput.trim());
    }}>
      <label className="min-w-[200px] flex-1 text-sm font-medium">جست‌وجوی صف
        <input className="mt-2 block min-h-10 w-full rounded-lg border border-[var(--border)] bg-[var(--surface-1)] px-3 text-[var(--text-primary)]" value={queryInput} maxLength={100}
          placeholder="نام بیمار، شماره پرونده یا معرفی‌نامه" onChange={event => setQueryInput(event.target.value)} />
      </label>
      <button type="submit" className={primary}><Search size={16} aria-hidden="true"/>جست‌وجو</button>
      {query && <button type="button" className={button} onClick={() => {setQueryInput('');setQuery('');setPage(1);setError('');}}>پاک کردن جست‌وجو</button>}
      {query && <span className="text-xs">انتخاب همه، کل صف بیمه‌گر را در نظر می‌گیرد.</span>}
    </form>
    {loading && <p role="status" className="rounded-xl bg-[var(--surface-2)] p-4 text-sm text-[var(--text-muted)]">در حال دریافت صف…</p>}
    {error && <p role="alert" className="rounded-lg border border-rose-500/40 p-3 text-sm text-[var(--text-primary)]">{error}</p>}
    {notice && <p role="status" className="flex items-center gap-2 rounded-lg border border-emerald-500/40 p-3 text-sm"><CheckCircle2 size={18} aria-hidden="true"/>{notice}</p>}
    {!loading && result?.results.length === 0 && <div className="flex flex-col items-center gap-3 rounded-xl border border-dashed border-[var(--border)] p-8 text-center text-[var(--text-muted)]"><FileText size={28} aria-hidden="true"/><p>خدمتی برای ثبت در بسته وجود ندارد.</p></div>}
    {!!result?.results.length && <div className="insurance-results overflow-auto rounded-xl border border-[var(--border)]"><table className="w-full min-w-[850px] text-start text-sm">
      <thead className="bg-[var(--surface-2)] text-xs text-[var(--text-muted)]"><tr>{canCreate && <th className="whitespace-nowrap px-3 py-3 text-start font-semibold">انتخاب</th>}<th className="whitespace-nowrap px-3 py-3 text-start font-semibold">معرفی‌نامه</th><th className="whitespace-nowrap px-3 py-3 text-start font-semibold">تاریخ صدور</th><th className="whitespace-nowrap px-3 py-3 text-start font-semibold">بیمار</th><th className="whitespace-nowrap px-3 py-3 text-start font-semibold">مدارک فیزیکی پرونده</th><th className="whitespace-nowrap px-3 py-3 text-start font-semibold">تعداد خدمات</th><th className="whitespace-nowrap px-3 py-3 text-start font-semibold">سهم بیمه (ریال)</th></tr></thead>
      <tbody>{result.results.map(row => <tr key={row.referral_id} className={`border-t border-[var(--border)] transition-colors ${selected.has(row.referral_id)?'bg-[var(--surface-2)]':'hover:bg-[var(--surface-2)]'}`}>
        {canCreate && <td className="px-3 py-3 align-middle"><input type="checkbox" aria-label={'انتخاب معرفی‌نامهٔ ' + row.referral_number} checked={selected.has(row.referral_id)} disabled={busy || confirm} onChange={() => toggle(row.referral_id)} /></td>}
        <td className="px-3 py-3 align-middle"><bdi>{row.referral_number}</bdi></td>
        <td className="px-3 py-3 align-middle"><bdi>{row.referral_issued_on ? toPersianDigits(jalaliDateLabel(row.referral_issued_on)) : '—'}</bdi></td>
        <td className="px-3 py-3 align-middle"><strong className="block">{row.patient?.full_name || '—'}</strong>{row.patient?.file_number && <span className="mt-1 block text-xs text-[var(--text-muted)]">پروندهٔ <bdi>{toPersianDigits(row.patient.file_number)}</bdi></span>}</td>
        <td className="px-3 py-3 align-middle">{row.patient_physical_receipt ? (Object.keys(receiptLabels) as Array<keyof typeof receiptLabels>).map(key => (
          <div className={`my-1 flex items-center gap-1.5 whitespace-nowrap text-xs ${row.patient_physical_receipt?.[key]?'text-[var(--text-primary)]':'text-[var(--text-muted)]'}`} key={key}>{row.patient_physical_receipt?.[key]?<CheckCircle2 size={13} className="shrink-0 text-emerald-500" aria-hidden="true"/>:<X size={13} className="shrink-0 text-[var(--text-muted)]" aria-hidden="true"/>}<span>{receiptLabels[key]}: {row.patient_physical_receipt?.[key] ? 'دریافت شده' : 'ثبت نشده'}</span></div>
        )) : '—'}</td>
        <td className="px-3 py-3 align-middle tabular-nums">{digits(row.service_count)}</td><td className="whitespace-nowrap px-3 py-3 align-middle font-bold tabular-nums text-[var(--primary-text)]">{rial(row.claimed_amount_rial)}</td>
      </tr>)}</tbody>
    </table></div>}
    <div className="flex flex-wrap items-center gap-2 border-t border-[var(--border)] pt-3">
      <button type="button" className={button} disabled={!result?.previous || busy || confirm} onClick={() => setPage(value => value - 1)}>صفحهٔ قبل</button>
      <button type="button" className={button} disabled={!result?.next || busy || confirm} onClick={() => setPage(value => value + 1)}>صفحهٔ بعد</button>
      <button type="button" className={button} disabled={loading || busy || confirm} onClick={() => {setError('');setSelected(new Set());setPage(1);setRefresh(value => value + 1);}}><RefreshCw size={15} aria-hidden="true"/>تازه‌سازی صف</button>
      <span className="text-xs text-[var(--text-muted)]">صفحهٔ {digits(page)}</span><div className="flex-1"/>{canCreate && !confirm && <button type="button" className={primary} disabled={!selected.size || busy || loading} onClick={() => setConfirm(true)}><ShieldCheck size={17} aria-hidden="true"/>ثبت بستهٔ بیمه</button>}
    </div>
    {confirm && <div role="group" aria-label="تأیید ثبت بسته" className="space-y-3 rounded-xl border border-[var(--border)] bg-[var(--surface-2)] p-4">
      <p>خدمات واجد شرایطِ {digits(selected.size)} معرفی‌نامه در یک بسته ثبت شوند؟ این کار ارسال اینترنتی انجام نمی‌دهد.</p>
      <fieldset disabled={busy}>
        <JalaliDateControl label="تاریخ ارسال ثبت‌شده (اختیاری)" value={sentOn} onChange={setSentOn} max={jalaliDateIso(getCurrentJalaliDate())} optional monthYearSelect />
      </fieldset>
      <button type="button" className={primary} disabled={busy} onClick={() => void submit()}>{busy?'در حال ثبت بسته…':'تأیید ثبت بسته'}</button>
      <button type="button" className={button} disabled={busy} onClick={() => setConfirm(false)}>انصراف</button>
    </div>}
  </section>;
}
