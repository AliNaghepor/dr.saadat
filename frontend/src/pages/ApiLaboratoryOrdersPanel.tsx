import { useEffect, useRef, useState, type FormEvent } from 'react';
import { LABORATORY_CHANGED, laboratoryApi, type LaboratoryOrder, type LaboratoryUpdateInput } from '../api/laboratory';
import { patientsApi } from '../api/patients';
import { formatApiError } from '../api/client';
import { getCurrentJalaliDate, getDaysInJalaliMonth, jalaliToGregorian, gregorianToJalali, toEnglishDigits, toPersianDigits } from '../utils/jalali';

type Props = { patientId?: string; grants: string[]; readOnly?: boolean };
type Action = 'edit' | 'receive' | 'cancel';
const button = 'rounded-lg bg-[#8B5CF6] px-4 py-2 text-sm text-white disabled:opacity-40';
const field = 'mt-1 w-full rounded-lg border border-[#3D4050] bg-[#171821] p-2 text-sm text-[#F4F3F8]';
const labels = { sent: 'ارسال‌شده', received: 'دریافت‌شده', cancelled: 'لغوشده' };
function isoDate(input: string): string {
  const match = /^(\d{4})\/(\d{1,2})\/(\d{1,2})$/.exec(toEnglishDigits(input.trim()));
  if (!match) throw new RangeError('تاریخ شمسی را به صورت سال/ماه/روز وارد کنید.');
  const [y, m, d] = match.slice(1).map(Number);
  if (y < 1300 || y > 1600 || m < 1 || m > 12 || d < 1 || d > getDaysInJalaliMonth(y, m)) throw new RangeError('تاریخ معتبر نیست.');
  const [gy, gm, gd] = jalaliToGregorian(y, m, d);
  return [gy, String(gm).padStart(2, '0'), String(gd).padStart(2, '0')].join('-');
}
function jalaliDate(value: string): string {
  const [y, m, d] = value.split('-').map(Number);
  const [jy, jm, jd] = gregorianToJalali(y, m, d);
  return [jy, String(jm).padStart(2, '0'), String(jd).padStart(2, '0')].join('/');
}
export function ApiLaboratoryOrdersPanel({ patientId, grants, readOnly = false }: Props) {
  const canRead = grants.includes('patients.read') && grants.includes('treatments.lab.read');
  const canCreate = Boolean(patientId) && !readOnly && grants.includes('patients.read') && grants.includes('treatments.lab.create');
  const canUpdate = canRead && !readOnly && grants.includes('treatments.lab.update');
  const canCancel = canRead && !readOnly && grants.includes('treatments.lab.cancel');
  const [rows, setRows] = useState<LaboratoryOrder[]>([]);
  const [names, setNames] = useState<Record<string, string>>({});
  const [overdue, setOverdue] = useState(!patientId);
  const [page, setPage] = useState(1);
  const [more, setMore] = useState(false);
  const [count, setCount] = useState(0);
  const [revision, setRevision] = useState(0);
  const [loading, setLoading] = useState(false);
  const [listError, setListError] = useState('');
  const [creating, setCreating] = useState(false);
  const [selected, setSelected] = useState<LaboratoryOrder | null>(null);
  const [action, setAction] = useState<Action>('edit');
  const [lab, setLab] = useState('');
  const [work, setWork] = useState('');
  const [sent, setSent] = useState(getCurrentJalaliDate);
  const [expected, setExpected] = useState('');
  const [received, setReceived] = useState(getCurrentJalaliDate);
  const [note, setNote] = useState('');
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const pending = useRef(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  useEffect(() => {
    if (!canRead) return;
    let active = true;
    setLoading(true); setListError(''); setRows([]); setMore(false); setCount(0); setNames({});
    void (async () => {
      try {
        const result = await laboratoryApi.list({ patient_id: patientId, ...(overdue ? { overdue: true } : {}), page, page_size: 20 });
        if (!active) return;
        setRows(result.results); setMore(Boolean(result.next)); setCount(result.count);
        if (!patientId) {
          const ids = [...new Set(result.results.map(row => row.patient_id))];
          const entries = await Promise.allSettled(ids.map(async id => {
            const patient = await patientsApi.get(id);
            return [id, patient.first_name + ' ' + patient.last_name + ' · ' + toPersianDigits(patient.file_number)] as const;
          }));
          if (active) {
            const next: Record<string, string> = {};
            for (const entry of entries) if (entry.status === 'fulfilled') next[entry.value[0]] = entry.value[1];
            setNames(next);
          }
        }
      } catch (cause) {
        if (active) setListError(formatApiError(cause, 'دریافت اطلاعات لابراتوار ناموفق بود.'));
      } finally { if (active) setLoading(false); }
    })();
    return () => { active = false; };
  }, [canRead, patientId, overdue, page, revision]);

  function beginCreate() {
    setSelected(null); setCreating(true); setLab(''); setWork(''); setSent(getCurrentJalaliDate()); setExpected(''); setNote(''); setError(''); setNotice('');
  }
  function beginUpdate(row: LaboratoryOrder, next: Action) {
    setCreating(false); setSelected(row); setAction(next); setExpected(jalaliDate(row.expected_on)); setNote(row.note);
    setReceived(getCurrentJalaliDate()); setReason(''); setError(''); setNotice('');
  }
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (pending.current || (creating ? !canCreate : !selected || (action === 'cancel' ? !canCancel : !canUpdate))) return;
    pending.current = true; setBusy(true); setError(''); setNotice('');
    try {
      if (creating && patientId) {
        const sentOn = isoDate(sent), expectedOn = isoDate(expected);
        if (expectedOn < sentOn) throw new RangeError('تاریخ تحویل نباید قبل از تاریخ ارسال باشد.');
        await laboratoryApi.create({ patient_id: patientId, laboratory_name: lab.trim(), work_description: work.trim(), sent_on: sentOn, expected_on: expectedOn, note: note.trim() });
      } else if (selected) {
        let input: LaboratoryUpdateInput;
        if (action === 'edit') input = { updated_at: selected.updated_at, expected_on: isoDate(expected), note: note.trim() };
        else if (action === 'receive') input = { updated_at: selected.updated_at, status: 'received', received_on: isoDate(received) };
        else input = { updated_at: selected.updated_at, status: 'cancelled', reason: reason.trim() };
        await laboratoryApi.update(selected.id, input);
      }
      setSelected(null); setCreating(false); setNotice('عملیات لابراتوار ثبت شد.'); window.dispatchEvent(new Event(LABORATORY_CHANGED)); setPage(1); setRevision(value => value + 1);
    } catch (cause) {
      setError(cause instanceof RangeError ? cause.message : formatApiError(cause, 'ثبت عملیات ناموفق بود. قبل از تلاش دوباره سوابق را بررسی کنید.'));
    } finally { pending.current = false; setBusy(false); }
  }
  if (!canRead && !canCreate) return <p role="alert">مجوز لابراتوار برای این حساب فعال نیست.</p>;
  return <section className="space-y-4 rounded-xl border border-[#3D4050] p-4" dir="rtl">
    <header className="flex flex-wrap justify-between gap-2"><h3 className="font-bold">ارسال به لابراتوار</h3>
      <div className="flex gap-2">{canCreate && <button className={button} type="button" disabled={busy} onClick={beginCreate}>ثبت ارسال جدید</button>}
        {canRead && <button className={button} type="button" disabled={loading || busy} onClick={() => setRevision(value => value + 1)}>تازه‌سازی</button>}</div></header>
    {notice && <p role="status" className="text-emerald-500">{notice}</p>}
    {((creating && canCreate) || (selected && (action === 'cancel' ? canCancel : canUpdate))) && <form onSubmit={submit} className="space-y-3 rounded-xl border p-3">
      <fieldset disabled={busy} className="grid gap-3 md:grid-cols-2">
        {creating && <>
          <label>نام لابراتوار<input required maxLength={200} className={field} value={lab} onChange={event => setLab(event.target.value)}/></label>
          <label>شرح کار<input required maxLength={250} className={field} value={work} onChange={event => setWork(event.target.value)}/></label>
          <label>تاریخ ارسال (شمسی)<input required dir="ltr" className={field} value={sent} onChange={event => setSent(event.target.value)}/></label>
        </>}
        {(creating || action === 'edit') && <>
          <label>تاریخ تحویل پیش‌بینی‌شده (شمسی)<input required dir="ltr" className={field} value={expected} onChange={event => setExpected(event.target.value)}/></label>
          <label>یادداشت<textarea maxLength={2000} className={field} value={note} onChange={event => setNote(event.target.value)}/></label>
        </>}
        {!creating && action === 'receive' && <label>تاریخ دریافت (شمسی)<input required dir="ltr" className={field} value={received} onChange={event => setReceived(event.target.value)}/></label>}
        {!creating && action === 'cancel' && <label>علت لغو<textarea required maxLength={500} className={field} value={reason} onChange={event => setReason(event.target.value)}/></label>}
      </fieldset>
      {error && <p role="alert" className="text-rose-500">{error}</p>}
      <button className={button} disabled={busy}>{busy ? 'در حال ثبت…' : creating ? 'ثبت ارسال' : action === 'receive' ? 'ثبت دریافت' : action === 'cancel' ? 'تأیید لغو' : 'ذخیره تغییرات'}</button>
      <button type="button" className="mx-3 underline" disabled={busy} onClick={() => {setSelected(null);setCreating(false);setError('');}}>انصراف</button>
    </form>}
    {canRead && <>
      <label className="flex gap-2"><input type="checkbox" checked={overdue} onChange={event => {setOverdue(event.target.checked);setPage(1);}}/> فقط موارد معوق</label>
      {loading && <p role="status">در حال دریافت…</p>}
      {listError && <p role="alert" className="text-rose-500">{listError}</p>}
      {!loading && !listError && <p className={overdue && count ? 'font-bold text-rose-500' : 'text-sm'}>{toPersianDigits(count)} {overdue ? 'مورد معوق' : 'سفارش'}</p>}
      <div className="overflow-x-auto"><table className="w-full text-right text-sm">
        <thead><tr>{[...(!patientId ? ['بیمار'] : []), 'لابراتوار', 'کار', 'ارسال', 'تحویل پیش‌بینی‌شده', 'دریافت', 'وضعیت', 'عملیات'].map(label => <th key={label} className="p-2">{label}</th>)}</tr></thead>
        <tbody>{rows.map(row => <tr key={row.id} className="border-t border-[#3D4050]">
          {!patientId && <td className="p-2">{names[row.patient_id] ?? '—'}</td>}
          <td className="p-2">{row.laboratory_name}</td><td>{row.work_description}{row.note && <small className="block">{row.note}</small>}</td>
          <td>{toPersianDigits(jalaliDate(row.sent_on))}</td><td>{toPersianDigits(jalaliDate(row.expected_on))}</td><td>{row.received_on ? toPersianDigits(jalaliDate(row.received_on)) : '—'}</td>
          <td className={row.is_overdue ? 'text-rose-500 font-bold' : ''}>{row.is_overdue ? toPersianDigits(row.overdue_days) + ' روز تأخیر' : labels[row.status]}</td>
          <td>{row.status === 'sent' && <div className="flex flex-wrap gap-2">
            {canUpdate && <><button type="button" disabled={busy} onClick={() => beginUpdate(row, 'edit')}>تغییر تحویل</button><button type="button" disabled={busy} onClick={() => beginUpdate(row, 'receive')}>دریافت</button></>}
            {canCancel && <button type="button" disabled={busy} className="text-rose-500" onClick={() => beginUpdate(row, 'cancel')}>لغو</button>}
          </div>}</td>
        </tr>)}</tbody>
      </table></div>
      <footer className="flex gap-3 text-sm"><button type="button" disabled={loading || page === 1} onClick={() => setPage(value => value - 1)}>قبلی</button><span>صفحه {toPersianDigits(page)}</span><button type="button" disabled={loading || !more} onClick={() => setPage(value => value + 1)}>بعدی</button></footer>
    </>}
  </section>;
}
