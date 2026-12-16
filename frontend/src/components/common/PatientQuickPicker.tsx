import { useId, useRef, useState } from 'react';
import { Search } from 'lucide-react';
import { patientsApi, type ApiPatient } from '../../api/patients';
import { formatApiError } from '../../api/client';
import { toEnglishDigits, toPersianDigits } from '../../utils/jalali';

type Props = { title: string; actionLabel: string; onPick: (patient: ApiPatient) => void; label?: string; compact?: boolean; submitText?: string };
export function PatientQuickPicker({ title, actionLabel, onPick, label = 'نام، شمارهٔ پرونده، کد ملی یا تلفن', compact = false, submitText = 'جست‌وجوی بیمار' }: Props) {
  const titleId = useId();
  const [query, setQuery] = useState('');
  const [rows, setRows] = useState<ApiPatient[]>([]);
  const [loading, setLoading] = useState(false);
  const [searched, setSearched] = useState(false);
  const [more, setMore] = useState(false);
  const [error, setError] = useState('');
  const sequence = useRef(0);
  async function search() {
    const current = ++sequence.current;
    const value = toEnglishDigits(query.trim());
    setError(''); setRows([]); setMore(false); setSearched(false);
    if (!value) { setError('نام یا شمارهٔ پرونده را وارد کنید.'); return; }
    setLoading(true);
    try {
      const result = await patientsApi.list({q:value, page:1, page_size:8, ordering:'file_number'});
      if (current === sequence.current) { setRows(result.results); setMore(Boolean(result.next)); setSearched(true); }
    } catch (reason) {
      if (current === sequence.current) setError(formatApiError(reason, 'جست‌وجوی پرونده ناموفق بود.'));
    } finally { if (current === sequence.current) setLoading(false); }
  }
  return <section aria-labelledby={titleId} className={compact?"min-w-[280px] space-y-3":"space-y-3 rounded-2xl border border-[#3D4050] bg-[#242631] p-4"}>
    <div><h3 id={titleId} className={compact?"sr-only":"font-bold text-[#F4F3F8]"}>{title}</h3>
      {!compact&&<p className="mt-1 text-xs text-[#B9B8C8]">پرونده را همین‌جا پیدا کنید و از نتیجهٔ جست‌وجو ادامه دهید.</p>}
    </div>
    <form className="flex flex-wrap items-end gap-2" onSubmit={event => {event.preventDefault(); void search();}}>
      <label className="min-w-[220px] flex-1 text-xs text-[#B9B8C8]"><span className={compact?"sr-only":""}>{label}</span>
        <input type="search" placeholder={label} className="mt-1 h-11 w-full rounded-xl border border-[#3D4050] bg-[#171821] px-3 text-sm text-[#F4F3F8] focus-visible:outline-2 focus-visible:outline-violet-500" value={query} onChange={event=>{sequence.current+=1;setQuery(event.target.value);setRows([]);setError('');setSearched(false);setMore(false);setLoading(false);}}/>
      </label>
      <button type="submit" className="inline-flex h-11 items-center gap-2 rounded-xl bg-[#8B5CF6] px-4 text-sm font-bold text-white disabled:opacity-50" disabled={loading}><Search size={16} aria-hidden="true"/>{submitText}</button>
    </form>
    {loading && <p role="status" className="text-sm text-[#B9B8C8]">در حال جست‌وجو…</p>}
    {error && <p role="alert" className="text-sm text-[#EF8B96]">{error}</p>}
    {searched && rows.length === 0 && <p role="status" className="text-sm text-[#B9B8C8]">پرونده‌ای پیدا نشد. نام یا شمارهٔ پرونده را بررسی کنید.</p>}
    {rows.length > 0 && <ul aria-label="نتایج جست‌وجوی بیمار" className="divide-y divide-[#3D4050] rounded-xl border border-[#3D4050]">
      {rows.map(patient=><li key={patient.id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
        <div><strong>{patient.first_name} {patient.last_name}</strong><p className="text-xs text-[#B9B8C8]">پروندهٔ {toPersianDigits(patient.file_number)}</p></div>
        <button type="button" className="rounded-lg border border-[#3D4050] px-3 py-2 text-sm" aria-label={actionLabel+' برای '+patient.first_name+' '+patient.last_name+'، پروندهٔ '+toPersianDigits(patient.file_number)} onClick={()=>onPick(patient)}>{actionLabel}</button>
      </li>)}
    </ul>}
    {searched && more && <p className="text-xs text-[#B9B8C8]">برای نتیجه‌های دقیق‌تر، نام کامل یا شمارهٔ پرونده را وارد کنید.</p>}
  </section>;
}
