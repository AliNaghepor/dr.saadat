import { useRef, useState } from 'react';
import { createPortal, flushSync } from 'react-dom';
import { apiRequest, formatApiError } from '../api/client';
import type { ClinicProfile } from '../api/settings';
import { toPersianDigits } from '../utils/jalali';

type Props = { statementId: string; doctorId?: never; period?: never } | { statementId?: never; doctorId: string; period: string };
type Sheet = { clinic: ClinicProfile; rows: Record<string, string> };

export function WorkforcePrint(props: Props) {
  const [sheet, setSheet] = useState<Sheet | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const pending = useRef(false);
  const title = props.statementId !== undefined ? 'فیش حقوق کارکنان' : 'فیش تجمیعی پرداخت کمیسیون پزشک';
  async function print() {
    if (pending.current) return;
    pending.current = true;
    setBusy(true); setError('');
    try {
      const path = props.statementId !== undefined
        ? 'api/v1/staff/payroll/statements/' + encodeURIComponent(props.statementId) + '/print/'
        : 'api/v1/staff/payroll/doctor-commission/' + encodeURIComponent(props.doctorId) + '/print/?' + new URLSearchParams({ period_key: props.period });
      const data = await apiRequest<Sheet>(path);
      if (data.clinic.logo) {
        const image = new Image();
        image.src = data.clinic.logo;
        await image.decode();
      }
      await document.fonts.ready;
      flushSync(() => setSheet(data));
      window.print();
    } catch (cause) {
      setError(formatApiError(cause, 'آماده‌سازی فیش چاپی ناموفق بود.'));
    } finally {
      setSheet(null); setBusy(false); pending.current = false;
    }
  }
  return <>
    <button type="button" className="rounded-lg border px-3 py-2 text-sm" disabled={busy} onClick={() => void print()}>{busy ? 'در حال آماده‌سازی…' : props.statementId !== undefined ? 'چاپ فیش حقوق' : 'چاپ فیش دوره'}</button>
    {error && <span role="alert" className="block text-sm">{error}</span>}
    {sheet && createPortal(<article className="patient-print" data-print-active="true" dir="rtl">
      <header className="flex items-center gap-4 border-b pb-4">
        {sheet.clinic.logo && <img alt="لوگوی مطب" className="size-20 object-contain" src={sheet.clinic.logo}/>}
        <div><h1 className="text-xl font-bold">{sheet.clinic.name}</h1>{sheet.clinic.responsible_doctor_name}</div>
      </header>
      <h2 className="my-6 text-lg font-bold">{title}</h2>
      <dl>{Object.entries(sheet.rows).map(([label, value]) => <div key={label} className="flex gap-4 border-b py-2" style={{breakInside:'avoid'}}><dt className="w-48 shrink-0">{label}</dt><dd dir="auto">{toPersianDigits(value || '—')}</dd></div>)}</dl>
      <footer className="mt-8">{sheet.clinic.address} <bdi>{sheet.clinic.phone_number}</bdi></footer>
    </article>, document.body)}
  </>;
}
