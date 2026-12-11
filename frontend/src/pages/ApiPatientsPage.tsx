import React, { useCallback, useEffect, useRef, useState } from 'react';
import { ArrowRight, ChevronLeft, ChevronRight, Pencil, Plus, RefreshCw, Search, UserRound, Save, IdCard, Phone, MapPin } from 'lucide-react';
import { patientsApi, patientOptionsApi, listPatientOrganizations, type PatientOption, type PatientOptionCategory, type PatientOrganization, type ApiPatient, type PatientWriteInput } from '../api/patients';
import { doctorsApi, type ApiDoctor } from '../api/doctors';
import { ApiError, formatApiError } from '../api/client';
import { toApiRequestFailure, type ApiRequestFailure } from '../api/requestState';
import { ApiRequestState } from '../components/common/ApiRequestState';
import { useApiLicenseStatus } from '../components/auth/ApiLicenseActivation';
import { useClinic } from '../context/ClinicContext';
import { toPersianDigits, toEnglishDigits, isValidIranianNationalId, jalaliToGregorian, getCurrentJalaliDate, getDaysInJalaliMonth, JALALI_MONTH_NAMES } from '../utils/jalali';
import { ApiDentalChartPanel } from './ApiDentalChartPanel';
import { ApiTreatmentSessionsPanel } from './ApiTreatmentSessionsPanel';
import { ApiPatientPaymentPanel } from './ApiPatientPaymentPanel';
import { PatientRecordWorkspace, type PatientRecordTab } from './PatientRecordWorkspace';
import { formatPatientPhones } from '../utils/patientDisplay';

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
  primary_doctor_id: string;
  organization_id: string;
};

const emptyDraft = (): PatientDraft => ({
  first_name: '', last_name: '', gender: '', birth_date_jalali: '',
  father_name: '', mobile: '', landline: '', address: '', occupation: '',
  education: '', marital_status: '', referral_source: '', national_id: '',
  alternate_identifier: '', primary_doctor_id: '', organization_id: '',
});

const fromPatient = (patient: ApiPatient): PatientDraft => ({
  ...emptyDraft(),
  national_id: patient.national_id || "",
  alternate_identifier: patient.alternate_identifier || "",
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
  primary_doctor_id: patient.primary_doctor_id || '',
  organization_id: patient.organization_id == null ? '' : String(patient.organization_id),
});

const inputClass = 'mt-1 h-10 w-full rounded-xl border border-[#3D4050] bg-[#171821] px-3 text-sm text-[#F4F3F8] outline-none focus:border-[#8B5CF6] disabled:opacity-70';
const labelClass = 'block text-sm font-medium text-[#B9B8C8]';

export const ApiPatientsPage: React.FC = () => {
  const { currentUser } = useClinic();
  const readOnly=useApiLicenseStatus()?.read_only===true;
  const grants = (currentUser?.apiPermissionCodes ?? []).filter(code=>!readOnly||code.endsWith('.read')||code==='finance.patient_payment.view'||code==='finance.reports'||code==='finance.view_zero_receipt'||code==='finance.view_installment_plan');
  const canRead = grants.includes('patients.read');
  const canCreate = grants.includes('patients.create');
  const canUpdate = grants.includes('patients.update') && canRead;
  const canManageOptions = grants.includes('settings.manage');
  const canAssignDoctor = grants.includes('patients.assign_primary_doctor') && (grants.includes('doctors.read') || grants.includes('workforce.manage'));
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
  const [record, setRecord] = useState<ApiPatient | null>(null);
  const [recordTab, setRecordTab] = useState<PatientRecordTab>('summary');
  const [recordError, setRecordError] = useState('');
  const [genderFilter, setGenderFilter] = useState('');
  const [ordering, setOrdering] = useState<'file_number'|'-file_number'|'last_name'|'-last_name'|'-created_at'>('file_number');
  const [query, setQuery] = useState('');
  const [listing, setListing] = useState(false);
  const listRequest = useRef(0);
  const [appliedQuery, setAppliedQuery] = useState('');
  const [page, setPage] = useState(1);
  const [rows, setRows] = useState<ApiPatient[]>([]);
  const [count, setCount] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<ApiRequestFailure | null>(null);
  const [editorOpen, setEditorOpen] = useState(false);
  const editorHeading = useRef<HTMLHeadingElement>(null);
  useEffect(() => { if (editorOpen) editorHeading.current?.focus(); }, [editorOpen]);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [draft, setDraft] = useState<PatientDraft>(emptyDraft);
  const [original, setOriginal] = useState<ApiPatient | null>(null);
  const [options, setOptions] = useState<PatientOption[]>([]);
  const [doctors, setDoctors] = useState<ApiDoctor[]>([]);
  const [orgSearch,setOrgSearch]=useState("");
  const [organizations, setOrganizations] = useState<PatientOrganization[]>([]);
  const [catalogLoading, setCatalogLoading] = useState(false);
  const [catalogError, setCatalogError] = useState('');
  const [optionsOpen, setOptionsOpen] = useState(false);
  const [optionCategory, setOptionCategory] = useState<PatientOptionCategory>('marital_status');
  const [optionLabel, setOptionLabel] = useState('');
  const [optionEdit, setOptionEdit] = useState<number | null>(null);
  const [optionBusy, setOptionBusy] = useState(false);
  const [optionError, setOptionError] = useState('');
  const [fieldErrors, setFieldErrors] = useState<Partial<Record<keyof PatientDraft, string>>>({});
  const optionLabels: Record<PatientOptionCategory, string> = {
    occupation:'شغل', education:'تحصیلات', marital_status:'وضعیت تأهل', referral_source:'نحوه آشنایی'
  };
  const loadCatalog = useCallback(async () => {
    setCatalogLoading(true);
    setCatalogError('');
    try {
      setOptions(await patientOptionsApi.list(canManageOptions));
      const allOrganizations: PatientOrganization[] = [];
      for (let page = 1; ; page++) {
        const result = await listPatientOrganizations(page);
        allOrganizations.push(...result.results);
        if (!result.next) break;
      }
      setOrganizations(allOrganizations);
      if (canAssignDoctor) {
        const allDoctors: ApiDoctor[] = [];
        for (let page = 1; ; page++) {
          const result = await doctorsApi.list({page, page_size:50});
          allDoctors.push(...result.results);
          if (!result.next) break;
        }
        setDoctors(allDoctors);
      } else setDoctors([]);
    } catch (cause) {
      setCatalogError(formatApiError(cause, 'دریافت گزینه‌های پرونده، پزشکان یا سازمان‌ها ناموفق بود.'));
    } finally { setCatalogLoading(false); }
  }, [canManageOptions, canAssignDoctor]);
  useEffect(() => { if (editorOpen) {setOrgSearch("");void loadCatalog();} }, [editorOpen, loadCatalog]);
  async function saveOption() {
    if (!canManageOptions || optionBusy) return;
    const label = optionLabel.trim();
    const maxLength = optionEdit === null && optionCategory === 'marital_status' ? 32 : 100;
    if (!label || label.length > maxLength) {
      setOptionError('عنوان گزینه الزامی است و باید حداکثر ' + maxLength + ' نویسه داشته باشد.'); return;
    }
    setOptionBusy(true); setOptionError('');
    try {
      if (optionEdit === null) await patientOptionsApi.create({category:optionCategory,value:label,label});
      else await patientOptionsApi.update(optionEdit,{label});
      setOptionLabel(''); setOptionEdit(null);
      setOptions(await patientOptionsApi.list(true));
    } catch (cause) { setOptionError(formatApiError(cause,'ذخیره گزینه ناموفق بود.')); }
    finally { setOptionBusy(false); }
  }
  async function toggleOption(option: PatientOption) {
    if (!canManageOptions || optionBusy) return;
    setOptionBusy(true); setOptionError('');
    try {
      await patientOptionsApi.update(option.id,{is_active:!option.is_active});
      setOptions(await patientOptionsApi.list(true));
    } catch (cause) { setOptionError(formatApiError(cause,'تغییر وضعیت گزینه ناموفق بود.')); }
    finally { setOptionBusy(false); }
  }
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<ApiRequestFailure | null>(null);
  const [success, setSuccess] = useState('');

  const load = useCallback(async () => {
    const requestId = ++listRequest.current;
    if (!canRead || !listing) { setRows([]); setCount(0); setError(null); setLoading(false); return; }
    setLoading(true);
    setError(null);
    try {
      const result = await patientsApi.list({ q: appliedQuery || undefined, page, page_size: 10, ordering, ...(genderFilter ? {gender:genderFilter} : {}) });
      if(requestId !== listRequest.current) return;
      setRows(result.results);
      setCount(result.count);
    } catch (reason) {
      if(requestId !== listRequest.current) return;
      setRows([]);
      setCount(0);
      setError(toApiRequestFailure(reason, 'دریافت فهرست بیماران ناموفق بود.'));
    } finally {
      if(requestId === listRequest.current) setLoading(false);
    }
  }, [appliedQuery, canRead, page, genderFilter, ordering, listing]);

  const invalidateList = useCallback(() => { ++listRequest.current; }, []);
  useEffect(() => { void load(); return invalidateList; }, [load, invalidateList]);

  const openCreate = () => {
    if (!canCreate || saving) return;
    setRecord(null);
    setEditingId(null);
    setDraft(emptyDraft());
    setOriginal(null);
    setFieldErrors({});
    setOptionsOpen(false);
    setSaveError(null);
    setSuccess('');
    setEditorOpen(true);
  };

  const openRecord = async (patient: ApiPatient, tab: PatientRecordTab = 'summary') => {
    if (!canRead || loading) return;
    setLoading(true);
    setError(null);
    try { setRecord(await patientsApi.get(patient.id)); setRecordTab(tab); }
    catch (cause) { setError(toApiRequestFailure(cause,'دریافت پرونده بیمار ناموفق بود.')); }
    finally { setLoading(false); }
  };
  const openEdit = async (patient: ApiPatient) => {
    if (!canUpdate || loading) return;
    setRecordError('');
    setSaveError(null);
    setSuccess('');
    setLoading(true);
    try {
      const detail = await patientsApi.get(patient.id);
      setEditingId(detail.id);
      setDraft(fromPatient(detail));
      setOriginal(detail);
      setFieldErrors({});
      setOptionsOpen(false);
      setEditorOpen(true);
    } catch (reason) {
      if (record) setRecordError(formatApiError(reason, 'دریافت اطلاعات بیمار ناموفق بود.'));
      else setError(toApiRequestFailure(reason, 'دریافت اطلاعات بیمار ناموفق بود.'));
    } finally {
      setLoading(false);
    }
  };

  const change = (key: keyof PatientDraft, value: string) => {
    setDraft(previous => ({ ...previous, [key]: value }));
    setFieldErrors(previous => ({ ...previous, [key]: undefined }));
  };
  const fieldHint = (key: keyof PatientDraft) => fieldErrors[key] ?
    <span id={'patient-error-'+key} className="mt-1 block text-xs text-[#EF5B6B]">{fieldErrors[key]}</span> : null;
  const [birthYear='', birthMonth='', birthDay=''] = toEnglishDigits(draft.birth_date_jalali).split('/');
  const currentYear = Number(toEnglishDigits(getCurrentJalaliDate()).split('/')[0]);
  const availableYears = Array.from({length:Math.max(0,currentYear-1200+1)},(_,index)=>String(currentYear-index));
  const monthDays = birthYear && birthMonth && Number(birthMonth)>=1 && Number(birthMonth)<=12
    ? getDaysInJalaliMonth(Number(birthYear),Number(birthMonth)) : 31;
  const changeBirthPart = (index:number,value:string) => {
    const parts=[birthYear,birthMonth,birthDay];
    parts[index]=value;
    if(index!==2 && parts[0] && parts[1] && parts[2] &&
      Number(parts[2])>getDaysInJalaliMonth(Number(parts[0]),Number(parts[1]))) parts[2]='';
    change('birth_date_jalali',parts.some(Boolean)?parts.join('/'):'');
  };
  const optionSelect = (category: PatientOptionCategory, required = false) => {
    const current = draft[category];
    const active = options.filter(option => option.category === category && option.is_active);
    const retained = Boolean(editingId && current && !active.some(option => option.value === current));
    return <label className={labelClass}>{optionLabels[category]}{required ? ' *' : ''}
      <select aria-label={optionLabels[category]} required={required} value={current} onChange={event => change(category,event.target.value)} className={inputClass} aria-invalid={Boolean(fieldErrors[category])} disabled={catalogLoading}>
        <option value="">انتخاب {optionLabels[category]}</option>
        {retained && <option disabled value={current}>{options.find(option=>option.category===category && option.value===current)?.label || current} (مقدار قبلی)</option>}
        {active.map(option=><option key={option.id} value={option.value}>{option.label}</option>)}
      </select>
      {!active.length && !catalogLoading && <span className="mt-1 block text-xs text-[#85869A]">گزینه فعالی تعریف نشده است.{canManageOptions ? ' از مدیریت فهرست‌ها گزینه اضافه کنید.' : ' از مدیر مطب بخواهید گزینه‌ها را تعریف کند.'}</span>}
      {fieldHint(category)}
    </label>;
  };

  const save = async (event: React.FormEvent) => {
    event.preventDefault();
    if (saving || (editingId ? !canUpdate : !canCreate)) return;
    setSaveError(null);
    setSuccess('');
    const errors: Partial<Record<keyof PatientDraft,string>> = {};
    const required: Partial<Record<keyof PatientDraft,string>> = {
      first_name:'نام بیمار',last_name:'نام خانوادگی بیمار',birth_date_jalali:'تاریخ تولد',
      mobile:'تلفن همراه',landline:'تلفن ثابت',address:'نشانی',marital_status:'وضعیت تأهل'
    };
    for (const [key,label] of Object.entries(required)) {
      if (!draft[key as keyof PatientDraft].trim()) errors[key as keyof PatientDraft] = label + ' الزامی است.';
    }
    if (!['male','female'].includes(draft.gender)) errors.gender = 'جنسیت بیمار را انتخاب کنید.';
    if (canAssignDoctor && !draft.primary_doctor_id) errors.primary_doctor_id = 'پزشک معالج اصلی را انتخاب کنید.';
    const birth = toEnglishDigits(draft.birth_date_jalali.trim()).replaceAll('-','/');
    if (birth) {
      try {
        if (!/^\d{4}\/\d{2}\/\d{2}$/.test(birth)) throw new Error();
        const [year,month,day] = birth.split('/').map(Number);
        jalaliToGregorian(year,month,day);
        const today = toEnglishDigits(getCurrentJalaliDate());
        if (birth > today) errors.birth_date_jalali = 'تاریخ تولد نمی‌تواند در آینده باشد.';
      } catch { errors.birth_date_jalali = 'تاریخ تولد شمسی معتبر با قالب سال/ماه/روز وارد کنید.'; }
    }
    const phone = (value:string) => {
      let normalized=toEnglishDigits(value).replace(/[\s()-]/g,'');
      if(normalized.startsWith('+98')) normalized='0'+normalized.slice(3);
      else if(normalized.startsWith('0098')) normalized='0'+normalized.slice(4);
      else if(normalized.startsWith('00')) normalized='+'+normalized.slice(2);
      return normalized;
    };
    if (draft.mobile.trim() && !/^(09\d{9}|\+[1-9]\d{7,14})$/.test(phone(draft.mobile))) errors.mobile='شماره همراه را با ۰۹ و ۱۱ رقم یا با پیش‌شماره بین‌المللی وارد کنید.';
    if (draft.landline.trim() && !/^(0\d{9,10}|\+[1-9]\d{7,14})$/.test(phone(draft.landline))) errors.landline='تلفن ثابت را با کد شهر یا پیش‌شماره بین‌المللی وارد کنید.';
    if (!editingId || original?.national_id) {
      const national = toEnglishDigits(draft.national_id.trim());
      const alternate = draft.alternate_identifier.trim();
      if (!national && !alternate) errors.national_id = 'کد ملی معتبر یا شناسه رسمی اتباع الزامی است.';
      else if (national && alternate) errors.alternate_identifier = 'فقط یکی از دو شناسه را وارد کنید.';
      else if (national && !isValidIranianNationalId(national)) errors.national_id = 'کد ملی ۱۰ رقمی و معتبر وارد کنید.';
    }
    setFieldErrors(errors);
    if (Object.keys(errors).length) {
      setSaveError({status:'validation',message:Object.values(errors).join('\n')});
      return;
    }
    if (catalogLoading || catalogError || optionBusy) {
      setSaveError({status:'validation',message:'ابتدا دریافت و مدیریت فهرست‌های مطب را تکمیل کنید.'});
      return;
    }
    const payload: PatientWriteInput = {
      first_name: draft.first_name.trim(),
      last_name: draft.last_name.trim(),
      gender: draft.gender,
      birth_date_jalali: birth,
      father_name: draft.father_name.trim(),
      mobile: phone(draft.mobile),
      landline: phone(draft.landline),
      address: draft.address.trim(),
      occupation: draft.occupation.trim(),
      education: draft.education.trim(),
      marital_status: draft.marital_status.trim(),
      referral_source: draft.referral_source.trim(),
    };
    if (editingId && original?.national_id && toEnglishDigits(draft.national_id.trim())!==original.national_id) payload.national_id=toEnglishDigits(draft.national_id.trim());
    if (!editingId) {
      if (draft.national_id.trim()) payload.national_id = toEnglishDigits(draft.national_id.trim());
      else if (draft.alternate_identifier.trim()) payload.alternate_identifier = draft.alternate_identifier.trim();
      else {
        setSaveError({ status: 'validation', message: 'برای ثبت بیمار، کد ملی معتبر یا شناسه جایگزین الزامی است.' });
        return;
      }
    }
    if (canAssignDoctor && draft.primary_doctor_id !== (original?.primary_doctor_id || '')) payload.primary_doctor_id = draft.primary_doctor_id || null;
    if (draft.organization_id !== (original?.organization_id == null ? '' : String(original.organization_id))) payload.organization_id = draft.organization_id ? Number(draft.organization_id) : null;
    setSaving(true);
    try {
      if (editingId) {
        const updated = await patientsApi.update(editingId, payload, original?.updated_at);
        if (record?.id === editingId) setRecord({...updated,financial_summary:record.financial_summary});
        setSuccess('اطلاعات پرونده بیمار با موفقیت به‌روزرسانی شد.');
      } else {
        const created = await patientsApi.create(payload);
        setSuccess('پرونده بیمار با موفقیت ایجاد شد. شماره پرونده: ' + toPersianDigits(created.file_number));
      }
      setEditorOpen(false);
      await load();
    } catch (reason) {
      if (reason instanceof ApiError && [400,422].includes(reason.status) && Array.isArray(reason.details)) {
        const perField: Partial<Record<keyof PatientDraft,string>> = {};
        for (const detail of reason.details) {
          if (!detail || typeof detail !== 'object' || typeof detail.field !== 'string' ||
              !Object.hasOwn(draft,detail.field) || typeof detail.message !== 'string') continue;
          const key = detail.field as keyof PatientDraft;
          const message = new ApiError(reason.status,{code:reason.code,details:[detail]},'مقدار نامعتبر است.').message;
          perField[key] = perField[key] ? perField[key]+'؛ '+message : message;
        }
        setFieldErrors(perField);
      }
      setSaveError(toApiRequestFailure(reason, 'ذخیره اطلاعات بیمار ناموفق بود.'));
    } finally {
      setSaving(false);
    }
  };

  if (!canRead) {
    return <ApiRequestState status="forbidden" message="مجوز patients.read برای مشاهده فهرست بیماران فعال نیست." />;
  }


  // A patient record is a workspace, not a blocking modal. Keep list search and
  // pagination state intact when the operator returns without saving.
  if (editorOpen && (editingId ? canUpdate : canCreate)) {
    const closeEditor = () => {
      if (saving) return;
      setEditorOpen(false);
      setSaveError(null);
    };
    return (
      <section dir="rtl" className="patient-record-editor mx-auto w-full max-w-[1240px] space-y-3">
        <header className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-[#352746] text-[#8B5CF6]"><UserRound size={23}/></div>
            <div>
              <p className="text-xs text-[#85869A]">پرونده بیماران / {editingId ? 'ویرایش' : 'پرونده جدید'}</p>
              <h2 ref={editorHeading} tabIndex={-1} className="mt-1 text-xl font-bold text-[#F4F3F8] outline-none">{editingId ? 'ویرایش اطلاعات پرونده' : 'ایجاد پرونده بیمار'}</h2>
              <p className="mt-1 text-xs text-[#B9B8C8]">{editingId && original ? 'شماره پرونده: '+toPersianDigits(original.file_number)+' — ' : ''}مشخصات بیمار را تکمیل کنید. فیلدهای ستاره‌دار الزامی هستند.</p>
            </div>
          </div>
          <button type="button" disabled={saving} onClick={closeEditor} className="inline-flex h-10 items-center gap-2 rounded-xl border border-[#3D4050] bg-[#242631] px-4 text-sm text-[#F4F3F8]"><ArrowRight size={16}/> {record ? "بازگشت به پرونده بیمار" : "بازگشت به فهرست بیماران"}</button>
        </header>

        {catalogLoading && <p role="status" className="text-sm text-[#B9B8C8]">در حال دریافت فهرست‌های مطب…</p>}
        {catalogError && <div role="alert" className="rounded-xl border border-rose-300 p-3 text-sm text-rose-600">{catalogError} <button type="button" onClick={()=>void loadCatalog()} className="underline">تلاش مجدد</button></div>}
        {canManageOptions && <section className="rounded-2xl border border-[#3D4050] bg-[#242631] p-4">
          <button type="button" disabled={saving} onClick={()=>setOptionsOpen(value=>!value)} aria-expanded={optionsOpen} className="font-bold text-[#8B5CF6]">مدیریت فهرست‌های پرونده {optionsOpen ? '−' : '+'}</button>
          {optionsOpen && <div className="mt-4 space-y-3">
            <p className="text-xs text-[#B9B8C8]">گزینه‌ها روی Host ذخیره می‌شوند. غیرفعال‌کردن گزینه، اطلاعات پرونده‌های قبلی را حذف نمی‌کند.</p>
            <div className="grid gap-3 sm:grid-cols-3">
              <label className={labelClass}>فهرست<select value={optionCategory} onChange={event=>{setOptionCategory(event.target.value as PatientOptionCategory);setOptionEdit(null);setOptionLabel('');}} className={inputClass} disabled={optionBusy}>{Object.entries(optionLabels).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label>
              <label className={labelClass}>عنوان گزینه<input value={optionLabel} onChange={event=>setOptionLabel(event.target.value)} className={inputClass} maxLength={optionEdit===null && optionCategory==='marital_status'?32:100} disabled={optionBusy}/></label>
              <button type="button" disabled={optionBusy || saving} onClick={()=>void saveOption()} className="self-end h-11 rounded-xl bg-[#8B5CF6] text-white font-bold">{optionEdit===null?'افزودن گزینه':'ذخیره عنوان'}</button>
            </div>
            {optionEdit!==null && <button type="button" onClick={()=>{setOptionEdit(null);setOptionLabel('');}} className="text-xs underline">انصراف از ویرایش گزینه</button>}
            {optionError && <p role="alert" className="text-sm text-[#EF5B6B]">{optionError}</p>}
            {options.filter(option=>option.category===optionCategory).map(option=><div key={option.id} className="flex items-center justify-between gap-2 rounded-lg border border-[#30323E] p-2 text-sm"><span>{option.label} — {option.is_active?'فعال':'غیرفعال'}</span><div className="flex gap-3"><button type="button" disabled={optionBusy || saving} onClick={()=>{setOptionEdit(option.id);setOptionLabel(option.label);}} className="text-[#8B5CF6]">ویرایش عنوان</button><button type="button" disabled={optionBusy || saving} onClick={()=>void toggleOption(option)}>{option.is_active?'غیرفعال کردن':'فعال کردن'}</button></div></div>)}
          </div>}
        </section>}
        <form aria-label={editingId ? 'ویرایش پرونده بیمار' : 'ایجاد پرونده بیمار'} aria-busy={saving} noValidate onSubmit={save} className="space-y-3">
          <fieldset disabled={saving} className="min-w-0 space-y-3">
            <section aria-labelledby="patient-identity-title" className="rounded-2xl border border-[#3D4050] bg-[#242631] p-3 lg:p-4">
              <div className="mb-3 flex items-center gap-2 border-b border-[#30323E] pb-2">
                <IdCard size={19} className="text-[#8B5CF6]"/><h3 id="patient-identity-title" className="text-base font-bold text-[#F4F3F8]">اطلاعات هویتی</h3>
              </div>
              {editingId && original?.national_id && <label className={labelClass}>کد ملی *
                <input dir="ltr" required maxLength={10} value={draft.national_id} aria-invalid={!!fieldErrors.national_id} onChange={e=>change('national_id',e.target.value)} className={inputClass}/>
                {fieldHint("national_id")}</label>}
              {!editingId && <div className="mb-3 rounded-xl border border-[#30323E] bg-[#2B2D39] p-4">
                <p className="mb-3 text-xs leading-6 text-[#B9B8C8]">برای تشکیل پرونده، کد ملی معتبر یا در صورت نداشتن کد ملی، شناسه جایگزین وارد کنید. شماره پرونده پس از ثبت اختصاص داده می‌شود.</p>
                <div className="grid gap-4 sm:grid-cols-2">
                  <label className={labelClass}>کد ملی<input aria-label="کد ملی" aria-invalid={Boolean(fieldErrors.national_id)} maxLength={10} value={draft.national_id} onChange={event => change('national_id', event.target.value)} className={inputClass} inputMode="numeric" dir="ltr" placeholder="کد ملی ۱۰ رقمی"/>{fieldHint("national_id")}</label>
                  <label className={labelClass}>شناسه جایگزین<input aria-label="شناسه جایگزین" aria-invalid={Boolean(fieldErrors.alternate_identifier)} maxLength={64} value={draft.alternate_identifier} onChange={event => change('alternate_identifier', event.target.value)} className={inputClass} placeholder="شناسه رسمی اتباع"/>{fieldHint("alternate_identifier")}</label>
                </div>
              </div>}
              <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
                <label className={labelClass}>نام *<input aria-label="نام" aria-invalid={Boolean(fieldErrors.first_name)} required maxLength={100} value={draft.first_name} onChange={event => change('first_name', event.target.value)} className={inputClass}/>{fieldHint("first_name")}</label>
                <label className={labelClass}>نام خانوادگی *<input aria-label="نام خانوادگی" aria-invalid={Boolean(fieldErrors.last_name)} required maxLength={100} value={draft.last_name} onChange={event => change('last_name', event.target.value)} className={inputClass}/>{fieldHint("last_name")}</label>
                <label className={labelClass}>نام پدر<input maxLength={100} value={draft.father_name} onChange={event => change('father_name', event.target.value)} className={inputClass}/>{fieldHint('father_name')}</label>
                <label className={labelClass}>جنسیت *<select aria-label="جنسیت" required aria-invalid={Boolean(fieldErrors.gender)} value={draft.gender} onChange={event => change('gender', event.target.value)} className={inputClass}><option value="">انتخاب جنسیت</option><option value="male">مرد</option><option value="female">زن</option></select>{fieldHint("gender")}</label>
                <div className={labelClass}>
                  <label htmlFor="patient-birth-date">تاریخ تولد شمسی *</label>
                  <input id="patient-birth-date" aria-label="تاریخ تولد شمسی" aria-describedby={fieldErrors.birth_date_jalali?'patient-error-birth_date_jalali':undefined} required aria-invalid={Boolean(fieldErrors.birth_date_jalali)} value={draft.birth_date_jalali} onChange={event => change('birth_date_jalali', event.target.value)} placeholder="۱۳۷۵/۰۱/۱۵" maxLength={10} className={inputClass}/>
                  <div className="mt-2 grid grid-cols-3 gap-1">
                    <select aria-label="سال تولد" value={birthYear} onChange={event=>changeBirthPart(0,event.target.value)} className={inputClass}><option value="">سال</option>{availableYears.map(year=><option key={year} value={year}>{toPersianDigits(year)}</option>)}</select>
                    <select aria-label="ماه تولد" value={birthMonth} onChange={event=>changeBirthPart(1,event.target.value)} className={inputClass}><option value="">ماه</option>{JALALI_MONTH_NAMES.map((month,index)=><option key={month} value={String(index+1).padStart(2,'0')}>{month}</option>)}</select>
                    <select aria-label="روز تولد" value={birthDay} onChange={event=>changeBirthPart(2,event.target.value)} className={inputClass}><option value="">روز</option>{Array.from({length:monthDays},(_,index)=>String(index+1).padStart(2,'0')).map(day=><option key={day} value={day}>{toPersianDigits(day)}</option>)}</select>
                  </div>
                  {fieldHint("birth_date_jalali")}
                </div>
                {optionSelect("marital_status",true)}
              </div>
            </section>

            <section aria-labelledby="patient-contact-title" className="rounded-2xl border border-[#3D4050] bg-[#242631] p-3 lg:p-4">
              <div className="mb-3 flex items-center gap-2 border-b border-[#30323E] pb-2"><Phone size={18} className="text-[#8B5CF6]"/><h3 id="patient-contact-title" className="text-base font-bold text-[#F4F3F8]">اطلاعات تماس و نشانی</h3></div>
              <div className="grid gap-4 sm:grid-cols-2">
                <label className={labelClass}>تلفن همراه *<input aria-label="تلفن همراه" required aria-invalid={Boolean(fieldErrors.mobile)} maxLength={24} value={draft.mobile} onChange={event => change('mobile', event.target.value)} inputMode="tel" dir="ltr" className={inputClass}/>{fieldHint("mobile")}</label>
                <label className={labelClass}>تلفن ثابت *<input aria-label="تلفن ثابت" required aria-invalid={Boolean(fieldErrors.landline)} maxLength={24} value={draft.landline} onChange={event => change('landline', event.target.value)} inputMode="tel" dir="ltr" className={inputClass}/>{fieldHint("landline")}</label>
                <label className={labelClass + ' sm:col-span-2'}>نشانی *<textarea aria-label="نشانی" required aria-invalid={Boolean(fieldErrors.address)} value={draft.address} onChange={event => change('address', event.target.value)} rows={2} className="mt-2 w-full resize-y rounded-xl border border-[#3D4050] bg-[#171821] p-3 text-sm text-[#F4F3F8]"/>{fieldHint("address")}</label>
              </div>
            </section>

            <section aria-labelledby="patient-extra-title" className="rounded-2xl border border-[#3D4050] bg-[#242631] p-3 lg:p-4">
              <div className="mb-3 flex items-center gap-2 border-b border-[#30323E] pb-2"><MapPin size={18} className="text-[#8B5CF6]"/><h3 id="patient-extra-title" className="text-base font-bold text-[#F4F3F8]">اطلاعات تکمیلی</h3></div>
              <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
                {optionSelect("occupation")}
                {optionSelect("education")}
                {optionSelect("referral_source")}
              </div>
            </section>
            <section className="rounded-2xl border border-[#3D4050] bg-[#242631] p-5 space-y-4">
              <h3 className="font-bold text-[#F4F3F8]">سازمان و پزشک معالج</h3>
              <div className="grid gap-4 sm:grid-cols-2">
                <label className={labelClass}>جستجوی سازمان<input type="search" value={orgSearch} onChange={e=>setOrgSearch(e.target.value)} className={inputClass}/></label>
                <label className={labelClass}>سازمان بالادستی<select aria-invalid={Boolean(fieldErrors.organization_id)} value={draft.organization_id} onChange={event=>change('organization_id',event.target.value)} disabled={catalogLoading} className={inputClass}><option value="">بدون سازمان</option>{original?.organization_id!=null && !organizations.some(item=>item.is_active && String(item.id)===String(original.organization_id)) && <option disabled value={String(original.organization_id)}>{original.organization_name || 'سازمان قبلی'}</option>}{organizations.filter(item=>item.is_active&&(String(item.id)===draft.organization_id||item.name.includes(orgSearch.trim()))).map(item=><option key={item.id} value={String(item.id)}>{item.name}</option>)}</select>{fieldHint("organization_id")}</label>
                {canAssignDoctor ? <label className={labelClass}>پزشک معالج اصلی *<select required aria-invalid={Boolean(fieldErrors.primary_doctor_id)} value={draft.primary_doctor_id} onChange={event=>change('primary_doctor_id',event.target.value)} disabled={catalogLoading} className={inputClass}><option value="">انتخاب پزشک معالج</option>{original?.primary_doctor_id && !doctors.some(item=>item.is_active && item.id===original.primary_doctor_id) && <option disabled value={original.primary_doctor_id}>{original.primary_doctor?.full_name || 'پزشک قبلی'}</option>}{doctors.filter(item=>item.is_active).map(item=><option key={item.id} value={item.id}>{item.first_name} {item.last_name}</option>)}</select>{fieldHint("primary_doctor_id")}</label> : <p className="text-sm text-[#B9B8C8]">پزشک معالج: {original?.primary_doctor?.full_name || 'تعیین پزشک نیازمند مجوز مربوطه است.'}</p>}
              </div>
            </section>
          </fieldset>

          <ApiRequestState status={saveError?.status ?? 'idle'} message={saveError?.message}/>
          <footer className="sticky bottom-0 z-10 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#3D4050] bg-[#242631] p-4">
            <p className="text-xs text-[#B9B8C8]">اطلاعات پس از تأیید سرویس مطب ذخیره می‌شوند.</p>
            <div className="flex gap-2">
              <button type="button" disabled={saving} onClick={closeEditor} className="h-11 rounded-xl border border-[#3D4050] px-5 text-sm text-[#B9B8C8]">انصراف</button>
              <button type="submit" disabled={saving || catalogLoading || Boolean(catalogError) || optionBusy} className="inline-flex h-11 items-center gap-2 rounded-xl bg-[#8B5CF6] px-6 text-sm font-bold text-white disabled:opacity-50"><Save size={17}/>{saving ? 'در حال ذخیره...' : editingId ? 'ذخیره تغییرات' : 'ایجاد پرونده'}</button>
            </div>
          </footer>
        </form>
      </section>
    );
  }

  if (record && canRead) {
    const name=record.first_name+' '+record.last_name;
    const refreshFinancialSummary=()=>{
      setRecord(old=>old?.id===record.id?{...old,financial_summary:undefined}:old);
      void patientsApi.get(record.id).then(next=>setRecord(old=>old?.id===next.id?next:old)).catch(()=>setRecordError('مانده حساب را دوباره دریافت کنید.'));
    };
    return <PatientRecordWorkspace key={record.id} patient={record} grants={grants} tab={recordTab} onTab={setRecordTab}
      onBack={()=>{setRecord(null);setSuccess('');setRecordError('');}}
      onEdit={canUpdate?()=>void openEdit(record):undefined}
      notice={success} error={recordError} onFinancialChange={refreshFinancialSummary}
      dental={canReadToothChart ? <ApiDentalChartPanel embedded patientId={record.id} patientName={name} canManage={canManageToothChart} canReadHistory={canReadTreatmentHistory} onClose={()=>setRecordTab('summary')}/> : undefined}
      treatments={canReadTreatmentSessions ? <ApiTreatmentSessionsPanel patientId={record.id} patientName={name} canRead={canReadTreatmentSessions} canCreate={canCreateTreatmentSessions} canUpdate={canUpdateTreatmentSessions} canApprove={canApproveTreatments} canReadHistory={canReadTreatmentHistory} canCreateItem={canCreateTreatmentItems} canUseTariffs={canUseTreatmentTariffs} canUseReferrals={canUseTreatmentReferrals} canUseInsurerTariffItems={canUseInsurerTariffItems} canManageVisibility={grants.includes('treatments.hidden.manage')} canCreateInsuranceOnly={grants.includes('treatments.insurance_only.create')&&grants.includes('treatments.insurance_only.read')} onFinancialChange={refreshFinancialSummary}/> : undefined}
      payment={canRecordPatientPayment ? <ApiPatientPaymentPanel embedded patientId={record.id} patientName={name} canReadChannels={canReadPaymentChannels} onRecorded={refreshFinancialSummary} onClose={()=>setRecordTab('summary')}/> : undefined}
    />;
  }

  const totalPages = Math.max(1, Math.ceil(count / 10));

  return (
    <section className="patient-directory space-y-4" dir="rtl">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold text-[#F4F3F8]">پرونده بیماران</h2>
          <p className="mt-1 text-xs text-[#A6A7B8]">بیمار را با نام، کد ملی، شماره پرونده یا تلفن پیدا کنید.</p>
        </div>
        {canCreate && <button onClick={openCreate} className="inline-flex h-10 items-center gap-2 rounded-lg bg-[#59A7F5] px-4 text-xs font-bold text-white"><Plus size={15}/> ایجاد پرونده بیمار</button>}
      </header>

      <form onSubmit={event => { event.preventDefault(); setPage(1); setAppliedQuery(query.trim()); setListing(Boolean(query.trim())); }} className="flex flex-wrap gap-2 rounded-xl border border-[#3D4050] bg-[#242631] p-3">
        <div className="relative min-w-52 flex-1"><Search size={16} className="absolute right-3 top-3 text-[#85869A]"/><input value={query} onChange={event => setQuery(event.target.value)} placeholder="جستجو بر اساس نام، شماره پرونده، شناسه یا تلفن…" className="h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] pr-9 pl-3 text-sm text-[#F4F3F8]" /></div>
        <button className="rounded-lg bg-[#8B5CF6] px-4 text-xs font-bold text-white">جستجو</button>
        <button type="button" onClick={()=>{setQuery("");setAppliedQuery("");setGenderFilter("");setPage(1);setListing(true);}} className="rounded-lg border border-[#3D4050] px-4 text-xs font-bold text-[#F4F3F8] whitespace-nowrap">نمایش همه بیماران</button>
        <button type="button" onClick={() => { setQuery(''); setAppliedQuery(''); setPage(1); setListing(false); }} className="rounded-lg border border-[#3D4050] px-3 text-xs text-[#B9B8C8]">پاک‌کردن</button>
      </form>

      <div hidden={!listing} className="flex flex-wrap gap-3 items-center rounded-xl border border-[#3D4050] bg-[#242631] p-3"><label className="text-sm text-[#B9B8C8]">جنسیت <select aria-label="فیلتر جنسیت" value={genderFilter} onChange={event=>{setGenderFilter(event.target.value);setPage(1);}} className="rounded-lg border border-[#3D4050] bg-[#171821] p-2"><option value="">همه</option><option value="male">مرد</option><option value="female">زن</option><option value="unspecified">ثبت نشده</option></select></label><label className="text-sm text-[#B9B8C8]">مرتب‌سازی <select aria-label="مرتب‌سازی بیماران" value={ordering} onChange={event=>{setOrdering(event.target.value as typeof ordering);setPage(1);}} className="rounded-lg border border-[#3D4050] bg-[#171821] p-2"><option value="file_number">شماره پرونده</option><option value="-file_number">شماره پرونده نزولی</option><option value="last_name">نام خانوادگی</option><option value="-last_name">نام خانوادگی نزولی</option><option value="-created_at">جدیدترین پرونده</option></select></label></div>
      {success && <p role="status" className="rounded-lg border border-emerald-400/30 bg-emerald-400/10 p-3 text-xs text-emerald-200">{success}</p>}

      <ApiRequestState
        status={!listing ? 'idle' : loading ? 'loading' : error?.status ?? (rows.length === 0 ? 'empty' : 'success')}
        message={error?.message}
        emptyMessage="بیماری برای نمایش وجود ندارد."
        onRetry={error?.status === 'error' ? () => void load() : undefined}
      />

      {!listing && <div className="rounded-xl border border-[#3D4050] bg-[#242631] p-10 text-center text-sm text-[#B9B8C8]">برای مشاهده پرونده‌ها جستجو کنید یا دکمه «نمایش همه بیماران» را بزنید.</div>}
      {listing && <div className="overflow-hidden rounded-xl border border-[#3D4050] bg-[#242631]">
        <div className="flex items-center justify-between border-b border-[#3D4050] px-4 py-3 text-xs text-[#A6A7B8]"><span>{toPersianDigits(count)} بیمار</span><button onClick={() => void load()} className="inline-flex items-center gap-1"><RefreshCw size={13}/> تازه‌سازی</button></div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[900px] text-right text-xs">
            <thead className="bg-[#1D1F29] text-[#85869A]"><tr><th className="px-4 py-3">شماره پرونده</th><th className="px-4 py-3">نام بیمار</th><th className="px-4 py-3">کد ملی / شناسه اتباع</th><th className="px-4 py-3">موبایل - ثابت</th><th className="px-4 py-3">پزشک معالج</th><th>سازمان بالادستی</th>{grants.includes("appointments.read")&&<th>آخرین مراجعه</th>}<th className="px-4 py-3">عملیات</th></tr></thead>
            <tbody className="divide-y divide-[#3D4050]">
              {rows.map(patient => <tr key={patient.id} className="hover:bg-[#2B2D39]"><td className="px-4 py-3 font-mono text-[#59A7F5]">{toPersianDigits(patient.file_number)}</td><td className="px-4 py-3 font-bold text-[#F4F3F8]"><button type="button" disabled={loading} onClick={()=>void openRecord(patient)} className="inline-flex items-center gap-2 hover:underline"><UserRound size={14}/>{patient.first_name} {patient.last_name}</button></td><td className="px-4 py-3 text-[#F4F3F8] tabular-nums" dir="ltr">{patient.national_id || patient.alternate_identifier || "—"}</td><td className="px-4 py-3 text-[#F4F3F8]"><span dir="ltr" className="inline-block whitespace-nowrap rounded-lg border border-[#3D4050] px-2 py-1 tabular-nums">{formatPatientPhones(patient.mobile,patient.landline)}</span></td><td className="px-4 py-3 text-[#B9B8C8]">{patient.primary_doctor?.full_name || '—'}</td><td>{patient.organization_name||'—'}</td>
              {grants.includes("appointments.read")&&<td>{patient.last_visit?new Intl.DateTimeFormat('fa-IR').format(new Date(patient.last_visit)):'—'}</td>}
              <td className="px-3 py-2"><div className="flex gap-2 whitespace-nowrap">
                <button disabled={loading} className="rounded-lg bg-[#8B5CF6] text-white px-3 py-2" onClick={()=>void openRecord(patient)}>مشاهده پرونده</button>
                {canUpdate&&<button disabled={loading} onClick={()=>void openEdit(patient)}><Pencil className="inline" size={13}/> ویرایش</button>}</div></td></tr>)}
            </tbody>
          </table>
        </div>
        <footer className="flex items-center justify-between border-t border-[#3D4050] px-4 py-3 text-xs text-[#A6A7B8]"><span>صفحه {toPersianDigits(page)} از {toPersianDigits(totalPages)}</span><div className="flex gap-2"><button disabled={page <= 1 || loading} onClick={() => setPage(value => value - 1)} className="rounded-lg border border-[#3D4050] p-2 disabled:opacity-40"><ChevronRight size={15}/></button><button disabled={page >= totalPages || loading} onClick={() => setPage(value => value + 1)} className="rounded-lg border border-[#3D4050] p-2 disabled:opacity-40"><ChevronLeft size={15}/></button></div></footer>
      </div>}

    </section>
  );
};
