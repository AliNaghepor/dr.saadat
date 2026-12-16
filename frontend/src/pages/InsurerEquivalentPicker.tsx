import { useEffect, useState } from 'react';
import { formatApiError } from '../api/client';
import { insuranceApi, type ApiSelectableInsurerTariff } from '../api/insurance';
import { normalizePersianText, toEnglishDigits, toPersianDigits } from '../utils/jalali';

const rial = new Intl.NumberFormat('fa-IR');

export function InsurerEquivalentPicker({ insurerId, maxPrice, selected, onSelect }: {
  insurerId: string;
  maxPrice: number | null;
  selected: ApiSelectableInsurerTariff | null;
  onSelect: (item: ApiSelectableInsurerTariff | null) => void;
}) {
  const [query, setQuery] = useState('');
  const [page, setPage] = useState(1);
  const [attempt, setAttempt] = useState(0);
  const [response, setResponse] = useState<{ key: string; items: ApiSelectableInsurerTariff[]; more: boolean; error?: string } | null>(null);
  const q = normalizePersianText(toEnglishDigits(query).replace(/[\u200c\u200d]/g, ' '));
  const key = JSON.stringify([insurerId, maxPrice, q, page, attempt]);
  const current = response?.key === key ? response : null;
  useEffect(() => {
    if (!q || maxPrice === null) return;
    let active = true;
    const timer = setTimeout(() => {
      insuranceApi.searchInsurerTariffs({ q, insurer_id: insurerId, max_price_rial: maxPrice, page, page_size: 12 })
        .then(result => {
          if (active) setResponse({key, items: result.results.filter(item => item.insurer_id === insurerId && Number(item.price_rial) <= maxPrice), more: Boolean(result.next)});
        })
        .catch(reason => {
          if (active) setResponse({key, items: [], more: false, error:formatApiError(reason, 'جست‌وجوی خدمت جایگزین ناموفق بود.')});
        });
    }, 180);
    return () => {active = false; clearTimeout(timer);};
  }, [q, insurerId, maxPrice, page, key]);

  return <section className="space-y-2 rounded-lg border border-[#3D4050] bg-[var(--surface-2)] p-3 text-xs" aria-label="خدمت جایگزین بیمه">
    <label className="block">خدمت جایگزین (اختیاری)
      <input type="search" aria-label="جستجوی خدمت معادل بیمه" maxLength={120} placeholder="نام یا کد تعرفهٔ همین بیمه"
        value={query} disabled={maxPrice === null} onChange={event => {setQuery(event.target.value); setPage(1);}}
        onKeyDown={event => {
          if (event.key !== 'Enter') return;
          event.preventDefault();
          if (q && current?.items.length === 1 && page === 1 && !current.more) onSelect(current.items[0]);
        }}
        className="mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-white"/>
    </label>
    {maxPrice === null && <p>اول خدمت اصلی را انتخاب کنید.</p>}
    {selected && <div className="flex flex-wrap items-center justify-between gap-2">
      <span><strong>معادل انتخاب‌شده:</strong> {selected.description} · <bdi>{selected.code}</bdi></span>
      <button type="button" className="underline" onClick={() => onSelect(null)}>برداشتن خدمت معادل</button>
    </div>}
    {q && maxPrice !== null && (!current ? <p role="status">در حال جست‌وجوی معادل…</p>
      : current.error ? <p role="alert">{current.error} <button type="button" className="underline" onClick={() => setAttempt(n => n + 1)}>تلاش دوباره</button></p>
      : current.items.length ? <ul aria-label="نتیجهٔ جست‌وجوی خدمت معادل" className="max-h-44 overflow-y-auto rounded-lg border border-[#3D4050] divide-y divide-[#3D4050]/40">
          {current.items.map(item => <li key={item.id}><button type="button" aria-pressed={selected?.id === item.id}
            onClick={() => onSelect(item)} className="flex w-full items-center justify-between gap-2 px-3 py-2 text-right hover:bg-[var(--surface-1)] focus-visible:outline">
            <span>{item.description}<small className="block"><bdi>{item.code}</bdi></small></span><bdi className="whitespace-nowrap">{rial.format(item.price_rial)} ریال</bdi>
          </button></li>)}
        </ul>
        : <p>تعرفه‌ای با این نام یا کد از همین بیمه و در محدودهٔ قیمت خدمت اصلی پیدا نشد.</p>)}
    {q && current && (page > 1 || current.more) && <nav aria-label="صفحه‌های جست‌وجوی معادل" className="flex gap-2">
      <button type="button" disabled={page === 1} onClick={() => setPage(n => n - 1)}>قبلی</button>
      <span>صفحه {toPersianDigits(page)}</span>
      <button type="button" disabled={!current.more} onClick={() => setPage(n => n + 1)}>بعدی</button>
    </nav>}
  </section>;
}
