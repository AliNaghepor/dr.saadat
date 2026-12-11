import { useEffect, useState } from 'react';
import { treatmentsApi, type ApiTreatmentSession } from '../api/treatments';
import { patientsApi } from '../api/patients';
import { formatApiError } from '../api/client';
import { useClinic } from '../context/ClinicContext';
import { useApiLicenseStatus } from '../components/auth/ApiLicenseActivation';
import { formatRial, toPersianDigits } from '../utils/jalali';
import { ApiTreatmentSessionsPanel } from './ApiTreatmentSessionsPanel';
import { ApiLaboratoryOrdersPanel } from './ApiLaboratoryOrdersPanel';

type PatientLabel = { name: string; fileNumber: string };
const button = 'rounded-lg bg-[#8B5CF6] px-4 py-2 text-sm text-white disabled:opacity-40';
const date = (value: string) => new Intl.DateTimeFormat('fa-IR', { timeZone: 'Asia/Tehran', dateStyle: 'short' }).format(new Date(value));
const states = { planned: 'برنامه‌ریزی‌شده', in_progress: 'در حال انجام', completed: 'تکمیل‌شده', needs_correction: 'نیازمند اصلاح', stopped: 'متوقف‌شده', cancelled: 'لغوشده' };

export function ApiTreatmentsPage() {
  const { currentUser } = useClinic();
  const readOnly = useApiLicenseStatus()?.read_only === true;
  const grants = currentUser?.apiPermissionCodes ?? [];
  const can = (code: string) => grants.includes(code);
  const canRead = can('patients.read') && can('treatments.read');
  const canLab = can('patients.read') && can('treatments.lab.read');
  const [laboratory, setLaboratory] = useState(false);
  const showLab = canLab && (laboratory || !canRead);
  const [sessions, setSessions] = useState<ApiTreatmentSession[]>([]);
  const [labels, setLabels] = useState<Record<string, PatientLabel>>({});
  const [page, setPage] = useState(1);
  const [more, setMore] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [revision, setRevision] = useState(0);
  const [selectedPatient, setSelectedPatient] = useState<string | null>(null);

  useEffect(() => {
    if (!canRead || selectedPatient || showLab) return;
    let active = true;
    setLoading(true);
    setError('');
    setSessions([]);
    setLabels({});
    setMore(false);
    void (async () => {
      try {
        // Never add a patient filter to the clinic-wide list. The server applies
        // the receptionist's ten-item limit before filtering or pagination.
        const result = await treatmentsApi.listSessions({ page, page_size: 10 });
        if (!active) return;
        setSessions(result.results);
        setMore(Boolean(result.next));
        const ids = [...new Set(result.results.filter(row => row.items.length > 0).map(row => row.patient_id))];
        const entries = await Promise.allSettled(ids.map(async id => {
          const patient = await patientsApi.get(id);
          return [id, { name: patient.first_name + ' ' + patient.last_name, fileNumber: String(patient.file_number) }] as const;
        }));
        if (active) {
          const values: Record<string, PatientLabel> = {};
          for (const entry of entries) if (entry.status === 'fulfilled') values[entry.value[0]] = entry.value[1];
          setLabels(values);
        }
      } catch (cause) {
        if (active) setError(formatApiError(cause, 'دریافت درمان‌ها ناموفق بود.'));
      } finally { if (active) setLoading(false); }
    })();
    return () => { active = false; };
  }, [canRead, selectedPatient, page, revision, showLab]);

  if (showLab) return <section className="space-y-3" dir="rtl">{canRead && <button className={button} type="button" onClick={() => setLaboratory(false)}>بازگشت به درمان‌های مطب</button>}<ApiLaboratoryOrdersPanel grants={grants} readOnly={readOnly}/></section>;
  if (!canRead) return <p role="alert">مجوز مشاهده بیماران و درمان‌ها لازم است.</p>;
  if (selectedPatient) return <section className="space-y-3" dir="rtl">
    <button className={button} type="button" onClick={() => setSelectedPatient(null)}>بازگشت به درمان‌های مطب</button>
    <ApiTreatmentSessionsPanel key={selectedPatient} patientId={selectedPatient} patientName={labels[selectedPatient]?.name ?? 'بیمار'}
      canRead canCreate={!readOnly && can('treatments.create')} canUpdate={!readOnly && can('treatments.update')}
      canApprove={!readOnly && can('treatments.approve')} canReadHistory={can('treatments.history.read')}
      canCreateItem={!readOnly && can('treatments.create') && (can('doctors.read') || can('workforce.manage'))}
      canUseTariffs={can('insurance.tariffs.read') && can('insurance.tariff_versions.read')}
      canUseReferrals={can('insurance.referrals.read')} canUseInsurerTariffItems={can('insurance.tariff_versions.read')}
      canManageVisibility={!readOnly && can('treatments.hidden.manage')}
      canCreateInsuranceOnly={!readOnly && can('treatments.insurance_only.create') && can('treatments.insurance_only.read')}/>
  </section>;
  const rows = sessions.flatMap(session => session.items.map(item => ({ session, item })));
  return <section dir="rtl" className="space-y-4">
    <header className="flex flex-wrap justify-between gap-3">
      <div><h2 className="text-lg font-bold">درمان‌های مطب</h2><p className="text-sm">فهرست خدمات مجاز برای این حساب، از سرور دریافت می‌شود.</p></div>
      <div className="flex gap-2">{canLab && <button type="button" className={button} onClick={() => setLaboratory(true)}>پیگیری لابراتوار</button>}<button type="button" className={button} disabled={loading} onClick={() => setRevision(value => value + 1)}>تازه‌سازی</button></div>
    </header>
    {error && <p role="alert" className="text-rose-500">{error}</p>}
    {loading && <p role="status">در حال دریافت درمان‌ها…</p>}
    {!loading && !error && !rows.length && <p>خدمتی برای نمایش وجود ندارد.</p>}
    <div className="overflow-x-auto rounded-xl border border-[#3D4050] bg-[#242631] p-3">
      <table className="w-full text-right text-xs">
        <thead><tr>{['پرونده', 'بیمار', 'تاریخ جلسه', 'خدمت واقعی', 'پزشک', 'مبلغ واقعی (ریال)', 'سهم بیمه', 'سهم بیمار', 'وضعیت', 'عملیات'].map(label => <th key={label} className="p-2">{label}</th>)}</tr></thead>
        <tbody>{rows.map(({ session, item }) => <tr key={item.id} className="border-t border-[#3D4050]">
          <td className="p-2">{toPersianDigits(labels[session.patient_id]?.fileNumber ?? '—')}</td><td>{labels[session.patient_id]?.name ?? '—'}</td>
          <td>{date(session.session_date)}</td><td>{item.treatment_name_snapshot}{can('treatments.hidden.manage') && item.hidden_from_reception && <small className="block text-amber-400">مخفی از منشی</small>}</td>
          <td>{item.doctor_name || '—'}</td><td>{formatRial(Number(item.treatment_price_snapshot))}</td><td>{formatRial(Number(item.insurance_share))}</td><td>{formatRial(Number(item.patient_share))}</td>
          <td>{states[item.status]}</td><td><button type="button" disabled={loading} className="rounded border px-2 py-1" onClick={() => setSelectedPatient(session.patient_id)}>درمان‌های بیمار</button></td>
        </tr>)}</tbody>
      </table>
    </div>
    <footer className="flex gap-3 text-sm">
      <button type="button" disabled={loading || page === 1} onClick={() => setPage(value => value - 1)}>قبلی</button>
      <span>صفحه {toPersianDigits(page)}</span>
      <button type="button" disabled={loading || !more} onClick={() => setPage(value => value + 1)}>بعدی</button>
    </footer>
  </section>;
}
