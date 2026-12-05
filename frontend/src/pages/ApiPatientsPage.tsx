import React, { useCallback, useEffect, useState } from 'react';
import { AlertCircle, ChevronLeft, ChevronRight, Loader2, Pencil, Plus, RefreshCw, Search, UserRound, X } from 'lucide-react';
import { patientsApi, type ApiPage, type ApiPatient, type PatientWriteInput } from '../api/patients';
import { useApiRequest } from '../hooks/useApiRequest';
import { useClinic } from '../context/ClinicContext';
import { toPersianDigits } from '../utils/jalali';
import { ApiDentalChartPanel } from './ApiDentalChartPanel';
import { ApiTreatmentSessionsPanel } from './ApiTreatmentSessionsPanel';
import { ApiPatientPaymentPanel } from './ApiPatientPaymentPanel';

type PatientDraft = {
  first_name: string;
  last_name: string;
  gender: string;
  birth_date_jalali: string;
  father_name: string;
  mobile: string;
  landline: string;
  address: string;
  occupation: string;
  education: string;
  marital_status: string;
  referral_source: string;
  national_id: string;
  alternate_identifier: string;
};

const emptyDraft = (): PatientDraft => ({
  first_name: '', last_name: '', gender: 'unspecified', birth_date_jalali: '',
  father_name: '', mobile: '', landline: '', address: '', occupation: '',
  education: '', marital_status: '', referral_source: '', national_id: '',
  alternate_identifier: '',
});

const fromPatient = (patient: ApiPatient): PatientDraft => ({
  ...emptyDraft(),
  first_name: patient.first_name,
  last_name: patient.last_name,
  gender: patient.gender,
  birth_date_jalali: patient.birth_date_jalali || '',
  father_name: patient.father_name || '',
  mobile: patient.mobile || '',
  landline: patient.landline || '',
  address: patient.address || '',
  occupation: patient.occupation || '',
  education: patient.education || '',
  marital_status: patient.marital_status || '',
  referral_source: patient.referral_source || '',
});

const inputClass = 'mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-[#F4F3F8] outline-none focus:border-[#59A7F5]';
const labelClass = 'block text-xs text-[#B9B8C8]';

export const ApiPatientsPage: React.FC = () => {
  const { currentUser } = useClinic();
  const grants = currentUser?.apiPermissionCodes ?? [];
  const canRead = grants.includes('patients.read');
  const canCreate = grants.includes('patients.create');
  const canUpdate = grants.includes('patients.update') && canRead;
  const canReadToothChart = canRead && grants.includes('treatments.tooth_chart.read');
  const canManageToothChart = canReadToothChart && grants.includes('treatments.tooth_chart.manage');
  const canReadTreatmentHistory = canRead && grants.includes('treatments.history.read');
  const canReadTreatmentSessions = canRead && grants.includes('treatments.read');
  const canCreateTreatmentSessions = canReadTreatmentSessions && grants.includes('treatments.create');
  const canUpdateTreatmentSessions = canReadTreatmentSessions && grants.includes('treatments.update');
  const canApproveTreatments = grants.includes('treatments.approve');
  const canCreateTreatmentItems = canCreateTreatmentSessions && (grants.includes('doctors.read') || grants.includes('workforce.manage'));
  const canUseTreatmentTariffs = grants.includes('insurance.tariffs.read') && grants.includes('insurance.tariff_versions.read');
  const canUseTreatmentReferrals = grants.includes('insurance.referrals.read');
  const canUseInsurerTariffItems = grants.includes('insurance.tariff_versions.read');
  const canRecordPatientPayment = grants.includes('finance.patient_payment.record');
  const canReadPaymentChannels = grants.includes('finance.payment_channel.view');
  const [query, setQuery] = useState('');
  const [appliedQuery, setAppliedQuery] = useState('');
  const [page, setPage] = useState(1);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState('');
  const {
    state: patientListState,
    execute: executePatientList,
    retry: retryPatientList,
  } = useApiRequest<ApiPage<ApiPatient>>({
    isEmpty: result => result.results.length === 0,
    allowRetry: true,
  });
  const rows = patientListState.data?.results ?? [];
  const count = patientListState.data?.count ?? 0;
  const loading = patientListState.status === 'loading' || detailLoading;
  const error = detailError || patientListState.error?.message || '';
  const [editorOpen, setEditorOpen] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [draft, setDraft] = useState<PatientDraft>(emptyDraft);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState('');
  const [success, setSuccess] = useState('');
  const [dentalPatient, setDentalPatient] = useState<ApiPatient | null>(null);
  const [treatmentPatient, setTreatmentPatient] = useState<ApiPatient | null>(null);
  const [paymentPatient, setPaymentPatient] = useState<ApiPatient | null>(null);

  const load = useCallback(async () => {
    if (!canRead) return;
    setDetailError('');
    await executePatientList(() => patientsApi.list({
      q: appliedQuery || undefined,
      page,
      page_size: 10,
      ordering: 'file_number',
    }));
  }, [appliedQuery, canRead, executePatientList, page]);

  useEffect(() => { void load(); }, [load]);

  const openCreate = () => {
    setEditingId(null);
    setDraft(emptyDraft());
    setSaveError('');
    setSuccess('');
    setEditorOpen(true);
  };

  const openEdit = async (patient: ApiPatient) => {
    if (!canUpdate) return;
    setSaveError('');
    setSuccess('');
    setDetailError('');
    setDetailLoading(true);
    try {
      const detail = await patientsApi.get(patient.id);
      setEditingId(detail.id);
      setDraft(fromPatient(detail));
      setEditorOpen(true);
    } catch (reason) {
      setDetailError(reason instanceof Error ? reason.message : 'دریافت اطلاعات بیمار ناموفق بود.');
    } finally {
      setDetailLoading(false);
    }
  };

  const change = (key: keyof PatientDraft, value: string) => setDraft(previous => ({ ...previous, [key]: value }));

  const save = async (event: React.FormEvent) => {
    event.preventDefault();
    setSaveError('');
    setSuccess('');
    if (!draft.first_name.trim() || !draft.last_name.trim()) {
      setSaveError('نام و نام خانوادگی الزامی است.');
      return;
    }
    const payload: PatientWriteInput = {
      first_name: draft.first_name.trim(),
      last_name: draft.last_name.trim(),
      gender: draft.gender,
      birth_date_jalali: draft.birth_date_jalali.trim(),
      father_name: draft.father_name.trim(),
      mobile: draft.mobile.trim(),
      landline: draft.landline.trim(),
      address: draft.address.trim(),
      occupation: draft.occupation.trim(),
      education: draft.education.trim(),
      marital_status: draft.marital_status.trim(),
      referral_source: draft.referral_source.trim(),
    };
    if (!editingId) {
      if (draft.national_id.trim()) payload.national_id = draft.national_id.trim();
      else if (draft.alternate_identifier.trim()) payload.alternate_identifier = draft.alternate_identifier.trim();
      else {
        setSaveError('برای ثبت بیمار، کد ملی معتبر یا شناسه جایگزین الزامی است.');
        return;
      }
    }
    setSaving(true);
    try {
      if (editingId) await patientsApi.update(editingId, payload);
      else await patientsApi.create(payload);
      setEditorOpen(false);
      setSuccess(editingId ? 'اطلاعات بیمار به‌روزرسانی شد.' : 'بیمار با موفقیت ثبت شد.');
      setPage(1);
      await load();
    } catch (reason) {
      setSaveError(reason instanceof Error ? reason.message : 'ذخیره اطلاعات بیمار ناموفق بود.');
    } finally {
      setSaving(false);
    }
  };

  if (!canRead) {
    return <div role="alert" className="rounded-2xl border border-amber-400/30 bg-amber-400/10 p-6 text-sm text-amber-100">مجوز patients.read برای مشاهده فهرست بیماران فعال نیست.</div>;
  }

  const totalPages = Math.max(1, Math.ceil(count / 10));

  return (
    <section className="space-y-4" dir="rtl">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold text-[#F4F3F8]">فهرست بیماران</h2>
          <p className="mt-1 text-xs text-[#A6A7B8]">اطلاعات هویتی از Django دریافت و ذخیره می‌شود؛ جزئیات کامل پرونده پزشکی و مالی هنوز در این صفحه ارائه نمی‌شود.</p>
        </div>
        {canCreate && <button onClick={openCreate} className="inline-flex h-10 items-center gap-2 rounded-lg bg-[#59A7F5] px-4 text-xs font-bold text-white"><Plus size={15}/> ثبت بیمار جدید</button>}
      </header>

      <form onSubmit={event => { event.preventDefault(); setPage(1); setAppliedQuery(query.trim()); }} className="flex gap-2 rounded-xl border border-[#3D4050] bg-[#242631] p-3">
        <div className="relative flex-1"><Search size={16} className="absolute right-3 top-3 text-[#85869A]"/><input value={query} onChange={event => setQuery(event.target.value)} placeholder="جستجو بر اساس نام، شماره پرونده یا شناسه..." className="h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] pr-9 pl-3 text-sm text-[#F4F3F8]" /></div>
        <button className="rounded-lg bg-[#343644] px-4 text-xs font-bold text-white">جستجو</button>
        <button type="button" onClick={() => { setQuery(''); setAppliedQuery(''); setPage(1); }} className="rounded-lg border border-[#3D4050] px-3 text-xs text-[#B9B8C8]">پاک‌کردن</button>
      </form>

      {success && <p role="status" className="rounded-lg border border-emerald-400/30 bg-emerald-400/10 p-3 text-xs text-emerald-200">{success}</p>}
      {error && <div role="alert" className="flex gap-2 rounded-lg border border-rose-400/30 bg-rose-400/10 p-3 text-xs text-rose-200"><AlertCircle size={16}/>{error}{!detailError && patientListState.error?.retryable && <button onClick={() => void retryPatientList()} className="mr-auto underline">تلاش مجدد</button>}</div>}

      <div className="overflow-hidden rounded-xl border border-[#3D4050] bg-[#242631]">
        <div className="flex items-center justify-between border-b border-[#3D4050] px-4 py-3 text-xs text-[#A6A7B8]"><span>{toPersianDigits(count)} بیمار</span><button onClick={() => void load()} className="inline-flex items-center gap-1"><RefreshCw size={13}/> تازه‌سازی</button></div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[680px] text-right text-xs">
            <thead className="bg-[#1D1F29] text-[#85869A]"><tr><th className="px-4 py-3">شماره پرونده</th><th className="px-4 py-3">نام بیمار</th><th className="px-4 py-3">موبایل</th><th className="px-4 py-3">پزشک اصلی</th><th className="px-4 py-3">عملیات</th></tr></thead>
            <tbody className="divide-y divide-[#3D4050]">
              {loading ? <tr><td colSpan={5} className="p-8 text-center text-[#A6A7B8]"><Loader2 className="mx-auto animate-spin" size={18}/><span className="mt-2 block">در حال دریافت اطلاعات...</span></td></tr>
                : rows.length === 0 ? <tr><td colSpan={5} className="p-8 text-center text-[#85869A]">بیماری برای نمایش وجود ندارد.</td></tr>
                : rows.map(patient => <tr key={patient.id} className="hover:bg-[#2B2D39]"><td className="px-4 py-3 font-mono text-[#59A7F5]">{toPersianDigits(patient.file_number)}</td><td className="px-4 py-3 font-bold text-[#F4F3F8]"><span className="inline-flex items-center gap-2"><UserRound size={14}/>{patient.first_name} {patient.last_name}</span></td><td className="px-4 py-3 text-[#B9B8C8]">{patient.mobile || '—'}</td><td className="px-4 py-3 text-[#B9B8C8]">{patient.primary_doctor?.full_name || '—'}</td><td className="px-4 py-3"><div className="flex flex-wrap gap-2">{canUpdate && <button onClick={() => void openEdit(patient)} className="inline-flex items-center gap-1 rounded-md border border-[#3D4050] px-2 py-1 text-[#B9B8C8]"><Pencil size={12}/> ویرایش</button>}{canReadToothChart && <button onClick={() => setDentalPatient(patient)} className="inline-flex items-center gap-1 rounded-md border border-[#3D4050] px-2 py-1 text-[#B9B8C8]">چارت دندان</button>}{canReadTreatmentSessions && <button onClick={() => setTreatmentPatient(patient)} className="inline-flex items-center gap-1 rounded-md border border-[#3D4050] px-2 py-1 text-[#B9B8C8]">جلسات درمان</button>}{canRecordPatientPayment && <button onClick={() => setPaymentPatient(patient)} className="inline-flex items-center gap-1 rounded-md border border-[#3D4050] px-2 py-1 text-[#B9B8C8]">ثبت دریافت وجه</button>}</div></td></tr>)}
            </tbody>
          </table>
        </div>
        <footer className="flex items-center justify-between border-t border-[#3D4050] px-4 py-3 text-xs text-[#A6A7B8]"><span>صفحه {toPersianDigits(page)} از {toPersianDigits(totalPages)}</span><div className="flex gap-2"><button disabled={page <= 1 || loading} onClick={() => setPage(value => value - 1)} className="rounded-lg border border-[#3D4050] p-2 disabled:opacity-40"><ChevronRight size={15}/></button><button disabled={page >= totalPages || loading} onClick={() => setPage(value => value + 1)} className="rounded-lg border border-[#3D4050] p-2 disabled:opacity-40"><ChevronLeft size={15}/></button></div></footer>
      </div>

      {dentalPatient && <ApiDentalChartPanel patientId={dentalPatient.id} patientName={dentalPatient.first_name + ' ' + dentalPatient.last_name} canManage={canManageToothChart} canReadHistory={canReadTreatmentHistory} onClose={() => setDentalPatient(null)} />}
      {treatmentPatient && <div className="fixed inset-0 z-[65] flex items-center justify-center overflow-y-auto bg-black/70 p-4"><div className="my-auto w-full max-w-4xl"><div className="mb-2 flex justify-end"><button onClick={() => setTreatmentPatient(null)} className="rounded-lg border border-[#3D4050] bg-[#242631] p-2 text-[#B9B8C8]"><X size={16}/></button></div><ApiTreatmentSessionsPanel patientId={treatmentPatient.id} patientName={treatmentPatient.first_name + ' ' + treatmentPatient.last_name} canRead={canReadTreatmentSessions} canCreate={canCreateTreatmentSessions} canUpdate={canUpdateTreatmentSessions} canApprove={canApproveTreatments} canReadHistory={canReadTreatmentHistory} canCreateItem={canCreateTreatmentItems} canUseTariffs={canUseTreatmentTariffs} canUseReferrals={canUseTreatmentReferrals} canUseInsurerTariffItems={canUseInsurerTariffItems} /></div></div>}
      {paymentPatient && <ApiPatientPaymentPanel patientId={paymentPatient.id} patientName={paymentPatient.first_name + ' ' + paymentPatient.last_name} canReadChannels={canReadPaymentChannels} onClose={() => setPaymentPatient(null)} />}
      {editorOpen && <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"><form onSubmit={save} className="max-h-[90vh] w-full max-w-3xl overflow-y-auto rounded-2xl border border-[#3D4050] bg-[#242631] p-5 shadow-2xl">
        <div className="mb-4 flex items-center justify-between"><h3 className="text-base font-bold text-[#F4F3F8]">{editingId ? 'ویرایش اطلاعات هویتی بیمار' : 'ثبت بیمار جدید'}</h3><button type="button" onClick={() => setEditorOpen(false)} className="rounded-lg p-2 text-[#A6A7B8]"><X size={17}/></button></div>
        {!editingId && <div className="mb-4 grid grid-cols-1 gap-3 sm:grid-cols-2"><label className={labelClass}>کد ملی<input value={draft.national_id} onChange={event => change('national_id', event.target.value)} className={inputClass} inputMode="numeric" /></label><label className={labelClass}>شناسه جایگزین (در صورت نداشتن کد ملی)<input value={draft.alternate_identifier} onChange={event => change('alternate_identifier', event.target.value)} className={inputClass}/></label></div>}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <label className={labelClass}>نام *<input required value={draft.first_name} onChange={event => change('first_name', event.target.value)} className={inputClass}/></label>
          <label className={labelClass}>نام خانوادگی *<input required value={draft.last_name} onChange={event => change('last_name', event.target.value)} className={inputClass}/></label>
          <label className={labelClass}>جنسیت<select value={draft.gender} onChange={event => change('gender', event.target.value)} className={inputClass}><option value="unspecified">نامشخص</option><option value="male">مرد</option><option value="female">زن</option></select></label>
          <label className={labelClass}>تاریخ تولد شمسی<input value={draft.birth_date_jalali} onChange={event => change('birth_date_jalali', event.target.value)} placeholder="۱۴۰۵/۰۱/۰۱" className={inputClass}/></label>
          <label className={labelClass}>نام پدر<input value={draft.father_name} onChange={event => change('father_name', event.target.value)} className={inputClass}/></label>
          <label className={labelClass}>موبایل<input value={draft.mobile} onChange={event => change('mobile', event.target.value)} inputMode="tel" className={inputClass}/></label>
          <label className={labelClass}>تلفن ثابت<input value={draft.landline} onChange={event => change('landline', event.target.value)} inputMode="tel" className={inputClass}/></label>
          <label className={labelClass}>شغل<input value={draft.occupation} onChange={event => change('occupation', event.target.value)} className={inputClass}/></label>
          <label className={labelClass}>تحصیلات<input value={draft.education} onChange={event => change('education', event.target.value)} className={inputClass}/></label>
          <label className={labelClass}>وضعیت تأهل<input value={draft.marital_status} onChange={event => change('marital_status', event.target.value)} className={inputClass}/></label>
          <label className={labelClass}>معرف / منبع آشنایی<input value={draft.referral_source} onChange={event => change('referral_source', event.target.value)} className={inputClass}/></label>
          <label className={labelClass + ' sm:col-span-2'}>نشانی<textarea value={draft.address} onChange={event => change('address', event.target.value)} rows={2} className="mt-1 w-full rounded-lg border border-[#3D4050] bg-[#171821] p-3 text-sm text-[#F4F3F8]"/></label>
        </div>
        {saveError && <p role="alert" className="mt-4 rounded-lg border border-rose-400/30 bg-rose-400/10 p-3 text-xs text-rose-200">{saveError}</p>}
        <div className="mt-5 flex justify-end gap-2"><button type="button" onClick={() => setEditorOpen(false)} className="rounded-lg border border-[#3D4050] px-4 py-2 text-xs text-[#B9B8C8]">انصراف</button><button disabled={saving} className="rounded-lg bg-[#59A7F5] px-5 py-2 text-xs font-bold text-white disabled:opacity-50">{saving ? 'در حال ذخیره...' : 'ذخیره در سرور'}</button></div>
      </form></div>}
    </section>
  );
};
