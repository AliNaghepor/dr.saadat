import { useEffect, useState } from 'react';
import { ClipboardPlus, Search, UserRound } from 'lucide-react';
import { treatmentsApi, type ApiTreatmentSession } from '../api/treatments';
import { patientsApi } from '../api/patients';
import { formatApiError } from '../api/client';
import { useClinic } from '../context/ClinicContext';
import { useApiLicenseStatus } from '../components/auth/ApiLicenseActivation';
import { formatRial, toPersianDigits } from '../utils/jalali';
import { TreatmentPatientLookup } from './TreatmentPatientLookup';
import { TreatmentAllocationDetails } from './TreatmentAllocationDetails';
import { ApiTreatmentSessionsPanel } from './ApiTreatmentSessionsPanel';


type PatientLabel = { name: string; fileNumber: string; primaryDoctorId?: string | null; primaryDoctorName?: string | null };
const button = 'rounded-lg bg-[#8B5CF6] px-4 py-2 text-sm text-white disabled:opacity-40';
const date = (value: string) => new Intl.DateTimeFormat('fa-IR', { timeZone: 'Asia/Tehran', dateStyle: 'short' }).format(new Date(value));

export function ApiTreatmentsPage() {
  const { currentUser } = useClinic();
  const readOnly = useApiLicenseStatus()?.read_only === true;
  const grants = currentUser?.apiPermissionCodes ?? [];
  const can = (code: string) => grants.includes(code);
  const canRead = can('patients.read') && can('treatments.read');
  const [sessions, setSessions] = useState<ApiTreatmentSession[]>([]);
  const [labels, setLabels] = useState<Record<string, PatientLabel>>({});
  const [page, setPage] = useState(1);
  const [more, setMore] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [revision, setRevision] = useState(0);
  const [selectedPatient, setSelectedPatient] = useState<string | null>(null);

  useEffect(() => {
    if (!canRead || selectedPatient) return;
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
          return [id, { name: patient.first_name + ' ' + patient.last_name, fileNumber: String(patient.file_number), primaryDoctorId: patient.primary_doctor_id, primaryDoctorName: patient.primary_doctor?.full_name }] as const;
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
  }, [canRead, selectedPatient, page, revision]);

  if (!canRead) return <p role="alert">مجوز مشاهده بیماران و درمان‌ها لازم است.</p>;
  if (selectedPatient) return <section className="treatment-page space-y-3" dir="rtl">
    <div className="treatment-page-title"><ClipboardPlus size={23} aria-hidden="true"/><div><h2>ثبت درمان</h2><p>ثبت خدمت و مرور سوابق درمان بیمار</p></div></div>
    <header className="treatment-patient-bar">
      <div className="treatment-patient-identity">
        <span className="treatment-patient-avatar" aria-hidden="true"><UserRound size={20}/></span>
        <div><p>بیمار انتخاب‌شده</p><h3>{labels[selectedPatient]?.name ?? 'بیمار'}</h3></div>
        <div className="treatment-patient-facts">
          <div className="treatment-file-mark"><span>شماره پرونده</span><strong>{toPersianDigits(labels[selectedPatient]?.fileNumber.replace(/^0+(?=\d)/, '') ?? '-')}</strong></div>
          {labels[selectedPatient]?.primaryDoctorName && <div className="treatment-file-mark treatment-provider-mark"><span>پزشک پرونده</span><strong>{labels[selectedPatient]?.primaryDoctorName}</strong></div>}
        </div>
      </div>
      <div className="treatment-patient-actions">
        <button className="treatment-secondary treatment-change-patient" type="button" onClick={() => {setSelectedPatient(null);}}><Search size={15} aria-hidden="true"/> تغییر بیمار</button>
      </div>
    </header>
    <ApiTreatmentSessionsPanel key={selectedPatient} patientId={selectedPatient} primaryDoctorId={labels[selectedPatient]?.primaryDoctorId} patientName={labels[selectedPatient]?.name ?? 'بیمار'}
      canRead canCreate={!readOnly && can('treatments.create')} canUpdate={!readOnly && can('treatments.update')}
      canReadHistory={can('treatments.history.read')}
      canCreateItem={!readOnly && can('treatments.create') && (can('doctors.read') || can('workforce.manage'))}
      canUseTariffs={can('insurance.tariffs.read') && can('insurance.tariff_versions.read')}
      canUseReferrals={can('insurance.referrals.read')} canUseInsurerTariffItems={can('insurance.tariff_versions.read')}
      canManageVisibility={!readOnly && can('treatments.hidden.manage')}
      canCreateInsuranceOnly={!readOnly && can('treatments.insurance_only.create') && can('treatments.insurance_only.read')}/>
  </section>;
  const rows = sessions.flatMap(session => session.items.map(item => ({ session, item })));
  return <section dir="rtl" className="space-y-4">
    <header className="treatment-patient-bar">
      <div className="treatment-patient-identity"><div><h2>ثبت درمان</h2><p>برای شروع، پروندهٔ بیمار را پیدا و انتخاب کنید.</p></div></div>
    </header>
    <TreatmentPatientLookup onSelect={patient=>{
      setLabels(old=>({...old,[patient.id]:{name:patient.first_name+' '+patient.last_name,fileNumber:String(patient.file_number),primaryDoctorId:patient.primary_doctor_id,primaryDoctorName:patient.primary_doctor?.full_name}}));
      setSelectedPatient(patient.id);
    }}/>

    <header className="flex flex-wrap items-center justify-between gap-2"><h3 className="text-sm font-bold">درمان‌های اخیر مطب</h3><button type="button" className={button} disabled={loading} onClick={()=>setRevision(value=>value+1)}>تازه‌سازی</button></header>
    {error && <p role="alert" className="text-rose-500">{error}</p>}
    {loading && <p role="status">در حال دریافت درمان‌ها…</p>}
    {!loading && !error && !rows.length && <p>خدمتی برای نمایش وجود ندارد.</p>}
    <div className="overflow-x-auto rounded-xl border border-[#3D4050] bg-[#242631] p-3">
      <table className="w-full text-right text-xs">
        <thead><tr>{['پرونده', 'بیمار', 'تاریخ درمان', 'خدمت واقعی', 'پزشک', 'مبلغ واقعی (ریال)', 'سهم بیمه (ریال)', 'سهم بیمار (ریال)', 'عملیات'].map(label => <th key={label} className="p-2">{label}</th>)}</tr></thead>
        <tbody>{rows.map(({ session, item }) => <tr key={item.id} className="border-t border-[#3D4050]">
          <td className="p-2">{toPersianDigits(labels[session.patient_id]?.fileNumber ?? '—')}</td><td>{labels[session.patient_id]?.name ?? '—'}</td>
          <td>{date(session.session_date)}</td><td>{item.treatment_name_snapshot}{can('treatments.hidden.manage') && item.hidden_from_reception && <small className="block text-amber-400">مخفی از منشی</small>}<TreatmentAllocationDetails item={item}/></td>
          <td>{item.doctor_name || '—'}</td><td>{formatRial(Number(item.treatment_price_snapshot))}</td><td>{formatRial(Number(item.insurance_share))}</td><td>{formatRial(Number(item.patient_share))}</td>
          <td><button type="button" disabled={loading} className="rounded border px-2 py-1" onClick={() => {setSelectedPatient(session.patient_id);}}>درمان‌های بیمار</button></td>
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
