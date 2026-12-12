import { PhysicalReceiptFields, type PhysicalReceipts } from '../components/common/PhysicalReceiptFields';
import { useOperationNotice } from '../context/operationNotice';
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { ArrowRight, ChevronLeft, ChevronRight, Pencil, Plus, RefreshCw, Search, UserRound, FolderOpen, SlidersHorizontal, Save, IdCard, Phone, MapPin } from 'lucide-react';
import { patientsApi, patientOptionsApi, listPatientOrganizations, type PatientOption, type PatientOptionCategory, type PatientOrganization, type ApiPatient, type PatientWriteInput, type PatientMedicalWriteInput } from '../api/patients';
import type { PatientAssignmentDoctor } from '../api/patients';
import { ApiError, formatApiError } from '../api/client';
import { toApiRequestFailure, type ApiRequestFailure } from '../api/requestState';
import { ApiRequestState } from '../components/common/ApiRequestState';
import { useApiLicenseStatus } from '../components/auth/ApiLicenseActivation';
import { useClinic } from '../context/ClinicContext';
import { useClinicNavigationOptional } from '../context/ClinicNavigationContext';
import { toPersianDigits, toEnglishDigits, isValidIranianNationalId, jalaliToGregorian, getCurrentJalaliDate, getDaysInJalaliMonth, JALALI_MONTH_NAMES } from '../utils/jalali';
import { PatientRecordWorkspace, type PatientRecordTab } from './PatientRecordWorkspace';
import { formatPatientPhones } from '../utils/patientDisplay';
import { medicalTextPayload, medicalTextValues } from '../utils/patientMedicalText';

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

const medicalTextFields = [
  { key: 'allergies', label: 'حساسیت‌های دارویی و پزشکی' },
  { key: 'conditions', label: 'بیماری‌های زمینه‌ای' },
  { key: 'medications', label: 'داروهای مصرفی' },
] as const;
type MedicalText = Record<(typeof medicalTextFields)[number]['key'], string>;
const emptyMedicalText = (): MedicalText => ({allergies: '', conditions: '', medications: ''});
const inputClass = 'mt-1 h-10 w-full rounded-xl border border-[#3D4050] bg-[#171821] px-3 text-sm text-[#F4F3F8] outline-none focus:border-[#8B5CF6] disabled:opacity-70';
const labelClass = 'block text-sm font-medium text-[#B9B8C8]';

export const ApiPatientsPage: React.FC = () => {
  const { currentUser } = useClinic();
  const navigation = useClinicNavigationOptional();
  const readOnly=useApiLicenseStatus()?.read_only===true;
  const grants = (currentUser?.apiPermissionCodes ?? []).filter(code=>!readOnly||code.endsWith('.read')||code==='finance.patient_payment.view'||code==='finance.reports'||code==='finance.view_zero_receipt'||code==='finance.view_installment_plan');
  const canRead = grants.includes('patients.read');
  const canCreate = grants.includes('patients.create');
  const canUpdate = grants.includes('patients.update') && canRead;
  const canManageOptions = grants.includes('settings.manage');
  const canWriteMedical = canUpdate && grants.includes('clinical.confidential.read');
  const canReassignDoctor = canUpdate && currentUser?.role!=='receptionist' && grants.includes('patients.assign_primary_doctor');
  const [record, setRecord] = useState<ApiPatient | null>(null);
  const [recordTab, setRecordTab] = useState<PatientRecordTab>('summary');
  const [recordError, setRecordError] = useState('');
  const [ordering, setOrdering] = useState<'file_number'|'-file_number'|'last_name'|'-last_name'|'-created_at'>('file_number');
  const initialSearch = canRead && navigation?.activePanel?.startsWith('search:') ? navigation.activePanel.slice(7,127).trim() : '';
  const [query, setQuery] = useState(initialSearch);
  const [listing, setListing] = useState(Boolean(initialSearch));
  const listRequest = useRef(0);
  const [appliedQuery, setAppliedQuery] = useState(initialSearch);
  const [page, setPage] = useState(1);
  const [rows, setRows] = useState<ApiPatient[]>([]);
  const [count, setCount] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<ApiRequestFailure | null>(null);
  const notify=useOperationNotice();
  const [editorOpen, setEditorOpen] = useState(() => canCreate && navigation?.activePanel === 'new-patient');
  const editorHeading = useRef<HTMLHeadingElement>(null);
  useEffect(() => { if (editorOpen) editorHeading.current?.focus(); }, [editorOpen]);
  const [editingId, setEditingId] = useState<string | null>(null);
  const canChooseDoctor = editingId ? canReassignDoctor : canCreate;
  const [draft, setDraft] = useState<PatientDraft>(emptyDraft);
  const [original, setOriginal] = useState<ApiPatient | null>(null);
  const [options, setOptions] = useState<PatientOption[]>([]);
  const [doctors, setDoctors] = useState<PatientAssignmentDoctor[]>([]);
  const [orgSearch,setOrgSearch]=useState("");
  const [organizations, setOrganizations] = useState<PatientOrganization[]>([]);
  const [catalogLoading, setCatalogLoading] = useState(false);
  const [catalogError, setCatalogError] = useState('');
  const [physical,setPhysical]=useState<PhysicalReceipts>({});
  const [editMedicalDraft,setEditMedicalDraft]=useState<PatientMedicalWriteInput|null>(null);
  const [editMedicalError,setEditMedicalError]=useState('');
  const [initialMedical, setInitialMedical] = useState<MedicalText>(emptyMedicalText);
  const [fieldErrors, setFieldErrors] = useState<Partial<Record<keyof PatientDraft, string>>>({});
  const optionLabels: Record<PatientOptionCategory, string> = {
    occupation:'شغل', education:'تحصیلات', marital_status:'وضعیت تأهل', referral_source:'نحوه آشنایی'
  };
  const loadCatalog = useCallback(async () => {
    setCatalogLoading(true);
    setCatalogError('');
    try {
      setOptions(await patientOptionsApi.list(false));
      const allOrganizations: PatientOrganization[] = [];
      for (let page = 1; ; page++) {
        const result = await listPatientOrganizations(page);
        allOrganizations.push(...result.results);
        if (!result.next) break;
      }
      setOrganizations(allOrganizations);
      if (canChooseDoctor) {
        const allDoctors: PatientAssignmentDoctor[] = [];
        for (let page = 1; ; page++) {
          const result = await patientsApi.listAssignmentDoctors(page);
          allDoctors.push(...result.results);
          if (!result.next) break;
        }
        setDoctors(allDoctors);
      } else setDoctors([]);
    } catch (cause) {
      setCatalogError(formatApiError(cause, 'دریافت گزینه‌های پرونده، پزشکان یا سازمان‌ها ناموفق بود.'));
    } finally { setCatalogLoading(false); }
  }, [canChooseDoctor]);
  useEffect(() => { if (editorOpen) {setOrgSearch("");void loadCatalog();} }, [editorOpen, loadCatalog]);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<ApiRequestFailure | null>(null);
  const [success, setSuccess] = useState('');

  const load = useCallback(async () => {
    const requestId = ++listRequest.current;
    if (!canRead || !listing) { setRows([]); setCount(0); setError(null); setLoading(false); return; }
    setLoading(true);
    setError(null);
    try {
      const result = await patientsApi.list({ q: appliedQuery || undefined, page, page_size: 10, ordering });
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
  }, [appliedQuery, canRead, page, ordering, listing]);

  const invalidateList = useCallback(() => { ++listRequest.current; }, []);
  useEffect(() => { void load(); return invalidateList; }, [load, invalidateList]);

  const openCreate = () => {
    if (!canCreate || saving) return;
    setRecord(null);
    setEditingId(null);
    setDraft(emptyDraft());
    setOriginal(null);
    setPhysical({});
    setFieldErrors({});
    setInitialMedical(emptyMedicalText());
    setEditMedicalDraft(null);setEditMedicalError("");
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
      setPhysical({physical_pre_treatment_photo_received:detail.physical_pre_treatment_photo_received,physical_post_treatment_photo_received:detail.physical_post_treatment_photo_received,physical_cbct_received:detail.physical_cbct_received});
      setFieldErrors({});
      setInitialMedical(emptyMedicalText());
    setEditMedicalDraft(null);setEditMedicalError("");
      if(canWriteMedical) {
        try {
          const saved=await patientsApi.getMedical(detail.id);
          const safe:PatientMedicalWriteInput={
            allergies:saved.allergies.map(({substance,reaction,severity,notes})=>({substance,reaction,severity,notes})),
            conditions:saved.conditions.map(({name,description,diagnosed_on})=>({name,description,diagnosed_on})),
            medications:saved.medications.map(({name,dose,frequency,notes})=>({name,dose,frequency,notes})),
          };
          setEditMedicalDraft(safe);
          setInitialMedical(medicalTextValues(safe));
        }catch(reason){
          setEditMedicalError(formatApiError(reason,'سوابق پزشکی بارگذاری نشد؛ تغییرات این بخش قابل ثبت نیست.'));
        }
      }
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
      {!active.length && !catalogLoading && <span className="mt-1 block text-xs text-[#85869A]">گزینه فعالی تعریف نشده است.{canManageOptions ? ' در تنظیمات ← فهرست‌های پایه، گزینهٔ این فهرست را تعریف کنید.' : ' از مدیر مطب بخواهید گزینه‌ها را تعریف کند.'}</span>}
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
      mobile:'تلفن همراه',landline:'تلفن ثابت',address:'نشانی'
    };
    for (const [key,label] of Object.entries(required)) {
      if (!draft[key as keyof PatientDraft].trim()) errors[key as keyof PatientDraft] = label + ' الزامی است.';
    }
    if (!['male','female'].includes(draft.gender)) errors.gender = 'جنسیت بیمار را انتخاب کنید.';
    if ((!editingId || (canReassignDoctor && original?.primary_doctor_id)) && !draft.primary_doctor_id) errors.primary_doctor_id = 'پزشک معالج اصلی را انتخاب کنید.';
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
    {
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
    if (catalogLoading || catalogError) {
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
      ...physical,
    };
    if (editingId && original) {
      const national=toEnglishDigits(draft.national_id.trim());
      const alternate=draft.alternate_identifier.trim();
      if(national!==original.national_id)payload.national_id=national;
      if(alternate!==original.alternate_identifier)payload.alternate_identifier=alternate;
    }
    if (!editingId) {
      if (draft.national_id.trim()) payload.national_id = toEnglishDigits(draft.national_id.trim());
      else if (draft.alternate_identifier.trim()) payload.alternate_identifier = draft.alternate_identifier.trim();
      else {
        setSaveError({ status: 'validation', message: 'برای ثبت بیمار، کد ملی معتبر یا شناسه جایگزین الزامی است.' });
        return;
      }
    }
    if (!editingId || (canReassignDoctor && draft.primary_doctor_id !== (original?.primary_doctor_id || ''))) payload.primary_doctor_id = draft.primary_doctor_id;
    if (draft.organization_id !== (original?.organization_id == null ? '' : String(original.organization_id))) payload.organization_id = draft.organization_id ? Number(draft.organization_id) : null;
    const rowsFor = (key: keyof MedicalText) => initialMedical[key].split(/\r?\n/).map(line=>line.trim()).filter(Boolean);
    let initialHistory: PatientMedicalWriteInput | null = null;
    if (canWriteMedical && (!editingId || editMedicalDraft)) {
      const tooMany = medicalTextFields.find(({key})=>rowsFor(key).length>100);
      if (tooMany) {
        setSaveError({status:'validation',message:tooMany.label+': حداکثر ۱۰۰ مورد در هر بخش وارد کنید.'});
        return;
      }
      const bad = medicalTextFields.find(({key})=>rowsFor(key).some(line=>line.length>150));
      if (bad) {
        setSaveError({status:'validation',message:bad.label+': هر مورد را در یک خط و حداکثر با ۱۵۰ نویسه وارد کنید.'});
        return;
      }
      initialHistory = {
        allergies: rowsFor('allergies').map(substance => ({substance})),
        conditions: rowsFor('conditions').map(name => ({name})),
        medications: rowsFor('medications').map(name => ({name})),
      };
      if (!initialHistory.allergies?.length && !initialHistory.conditions?.length && !initialHistory.medications?.length) initialHistory = null;
      if(editingId && editMedicalDraft){
        const previous=medicalTextValues(editMedicalDraft);
        const changed=medicalTextPayload(editMedicalDraft,initialMedical);
        const delta:PatientWriteInput['medical_update']={};
        if(initialMedical.allergies!==previous.allergies)delta.allergies=changed.allergies;
        if(initialMedical.conditions!==previous.conditions)delta.conditions=changed.conditions;
        if(initialMedical.medications!==previous.medications)delta.medications=changed.medications;
        if(Object.keys(delta).length)payload.medical_update=delta;
        initialHistory=null;
      }
    }
    setSaving(true);
    try {
      if (editingId) {
        const updated = await patientsApi.update(editingId, payload, original?.updated_at);
        if (record?.id === editingId) setRecord({...updated,financial_summary:record.financial_summary});
        const code=updated.tracking_code;
        if(code)notify({title:"تغییرات پرونده ذخیره شد",referenceLabel:"شمارهٔ پیگیری",reference:code});
        setSuccess(updated.operation_id?'اطلاعات پرونده بیمار با موفقیت به‌روزرسانی شد.':'تغییر تازه‌ای برای ثبت وجود نداشت.');
      } else {
        const created = await patientsApi.create(initialHistory ? {...payload, initial_medical: initialHistory} : payload);
        notify({title:"پرونده تشکیل شد",referenceLabel:"شمارهٔ پرونده",reference:created.file_number});
        setSuccess((initialHistory ? 'پرونده و سابقهٔ پزشکی ذخیره شد. شماره پرونده: ' : 'پرونده بیمار با موفقیت ایجاد شد. شماره پرونده: ') + toPersianDigits(created.file_number));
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
      <section dir="rtl" className={"patient-record-editor patient-intake-reference mx-auto w-full space-y-3"+(editingId?" patient-record-edit-mode":"")}>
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
        <form aria-label={editingId ? 'ویرایش پرونده بیمار' : 'ایجاد پرونده بیمار'} aria-busy={saving} noValidate onSubmit={save} className="space-y-3">
          <fieldset disabled={saving} className="min-w-0 patient-record-edit-grid">
            <section aria-labelledby="patient-identity-title" className="patient-intake-card rounded-2xl border border-[#3D4050] bg-[#242631] p-3 lg:p-4">
              <div className="mb-3 flex items-center gap-2 border-b border-[#30323E] pb-2">
                <IdCard size={19} className="text-[#8B5CF6]"/><h3 id="patient-identity-title" className="text-base font-bold text-[#F4F3F8]">اطلاعات هویتی</h3>
              </div>
              <div className="mb-3 rounded-xl border border-[#30323E] bg-[#2B2D39] p-4">
                <p className="mb-3 text-xs leading-6 text-[#B9B8C8]">{editingId?"یک شناسهٔ معتبر نگه دارید: کد ملی یا شناسهٔ اتباع.":"برای تشکیل پرونده، کد ملی معتبر یا در صورت نداشتن کد ملی، شناسه جایگزین وارد کنید. شماره پرونده پس از ثبت اختصاص داده می‌شود."}</p>
                <div className="patient-form-fields intake-two grid gap-3">
                  <label className={labelClass}>کد ملی<input aria-label="کد ملی" aria-invalid={Boolean(fieldErrors.national_id)} maxLength={10} value={draft.national_id} onChange={event => change('national_id', event.target.value)} className={inputClass} inputMode="numeric" dir="ltr" placeholder="کد ملی ۱۰ رقمی"/>{fieldHint("national_id")}</label>
                  <label className={labelClass}>شناسه جایگزین<input aria-label={editingId?"شناسهٔ اتباع":"شناسه جایگزین"} aria-invalid={Boolean(fieldErrors.alternate_identifier)} maxLength={64} value={draft.alternate_identifier} onChange={event => change('alternate_identifier', event.target.value)} className={inputClass} placeholder="شناسه رسمی اتباع"/>{fieldHint("alternate_identifier")}</label>
                </div>
              </div>
              <div className="patient-form-fields intake-identity-fields grid gap-3">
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
              </div>
            </section>

            <section aria-labelledby="patient-contact-title" className="patient-intake-card rounded-2xl border border-[#3D4050] bg-[#242631] p-3 lg:p-4">
              <div className="mb-3 flex items-center gap-2 border-b border-[#30323E] pb-2"><Phone size={18} className="text-[#8B5CF6]"/><h3 id="patient-contact-title" className="text-base font-bold text-[#F4F3F8]">اطلاعات تماس و نشانی</h3></div>
              <div className="patient-form-fields intake-contact-fields grid gap-3">
                <label className={labelClass}>تلفن همراه *<input aria-label="تلفن همراه" required aria-invalid={Boolean(fieldErrors.mobile)} maxLength={24} value={draft.mobile} onChange={event => change('mobile', event.target.value)} inputMode="tel" dir="ltr" className={inputClass}/>{fieldHint("mobile")}</label>
                <label className={labelClass}>تلفن ثابت *<input aria-label="تلفن ثابت" required aria-invalid={Boolean(fieldErrors.landline)} maxLength={24} value={draft.landline} onChange={event => change('landline', event.target.value)} inputMode="tel" dir="ltr" className={inputClass}/>{fieldHint("landline")}</label>
                <label className={labelClass}>نشانی *<textarea aria-label="نشانی" required aria-invalid={Boolean(fieldErrors.address)} value={draft.address} onChange={event => change('address', event.target.value)} rows={2} className="mt-2 w-full resize-y rounded-xl border border-[#3D4050] bg-[#171821] p-3 text-sm text-[#F4F3F8]"/>{fieldHint("address")}</label>
              </div>
            </section>

            <section aria-labelledby="patient-extra-title" className="patient-intake-card rounded-2xl border border-[#3D4050] bg-[#242631] p-3 lg:p-4">
              <div className="mb-3 flex items-center gap-2 border-b border-[#30323E] pb-2"><MapPin size={18} className="text-[#8B5CF6]"/><h3 id="patient-extra-title" className="text-base font-bold text-[#F4F3F8]">اطلاعات تکمیلی</h3></div>
              <div className="patient-form-fields intake-three grid gap-3">
                <label className={labelClass}>جستجوی سازمان<input type="search" value={orgSearch} onChange={e=>setOrgSearch(e.target.value)} className={inputClass}/></label>
                <label className={labelClass}>سازمان بالادستی<select aria-invalid={Boolean(fieldErrors.organization_id)} value={draft.organization_id} onChange={event=>change('organization_id',event.target.value)} disabled={catalogLoading} className={inputClass}><option value="">بدون سازمان</option>{original?.organization_id!=null && !organizations.some(item=>item.is_active && String(item.id)===String(original.organization_id)) && <option disabled value={String(original.organization_id)}>{original.organization_name || 'سازمان قبلی'}</option>}{organizations.filter(item=>item.is_active&&(String(item.id)===draft.organization_id||item.name.includes(orgSearch.trim()))).map(item=><option key={item.id} value={String(item.id)}>{item.name}</option>)}</select>{fieldHint("organization_id")}</label>
                {canChooseDoctor ? <label className={labelClass}>پزشک معالج اصلی{!editingId&&' *'}<select required={!editingId} aria-invalid={Boolean(fieldErrors.primary_doctor_id)} value={draft.primary_doctor_id} onChange={event=>change('primary_doctor_id',event.target.value)} disabled={catalogLoading} aria-label="پزشک معالج اصلی" className={inputClass}><option value="">انتخاب پزشک معالج</option>{original?.primary_doctor_id && !doctors.some(item=>item.id===original.primary_doctor_id) && <option disabled value={original.primary_doctor_id}>{original.primary_doctor?.full_name || 'پزشک قبلی'}</option>}{doctors.map(item=><option key={item.id} value={item.id}>{item.full_name}</option>)}</select>{fieldHint("primary_doctor_id")}</label> : <label className={labelClass}>پزشک معالج اصلی
                  <select aria-label="پزشک معالج اصلی" disabled value="current" className={inputClass}><option value="current">{original?.primary_doctor?.full_name||'تعیین نشده'}</option></select>
                  <small>برای تغییر پزشک، مجوز مربوطه لازم است.</small>
                </label>}
                {optionSelect("marital_status")}
                {optionSelect("occupation")}
                {optionSelect("education")}
                {optionSelect("referral_source")}
              </div>
            </section>
          </fieldset>
          {(canWriteMedical && (!editingId || editMedicalDraft)) ? <section aria-labelledby="patient-medical-title" className="patient-intake-card rounded-2xl border border-[#3D4050] bg-[#242631] p-4">
            <h3 id="patient-medical-title" className="text-base font-bold text-[#F4F3F8]">سابقهٔ پزشکی</h3>
            <p className="mb-3 mt-1 text-xs text-[#B9B8C8]">اختیاری است؛ هر مورد را در یک خط بنویسید.</p>
            <div className="patient-form-fields intake-three grid gap-3">
              {medicalTextFields.map(({key,label})=><label key={key} className={labelClass}>{label}
                <textarea rows={3} maxLength={1500} disabled={saving} value={initialMedical[key]} onChange={event=>setInitialMedical(old=>({...old,[key]:event.target.value}))}
                  className="mt-2 w-full resize-y rounded-xl border border-[#3D4050] bg-[#171821] p-3 text-sm text-[#F4F3F8]"/>
              </label>)}
            </div>
            <PhysicalReceiptFields values={physical} onChange={setPhysical} disabled={saving} compact/>
          </section>:<PhysicalReceiptFields values={physical} onChange={setPhysical} disabled={saving} compact/>}

          {editMedicalError&&<p role="alert" className="text-sm text-rose-600">{editMedicalError}</p>}
          <ApiRequestState status={saveError?.status ?? 'idle'} message={saveError?.message}/>
          <footer className="sticky bottom-0 z-10 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#3D4050] bg-[#242631] p-4">
            <p className="text-xs text-[#B9B8C8]">اطلاعات پس از تأیید سرویس مطب ذخیره می‌شوند.</p>
            <div className="flex gap-2">
              <button type="button" disabled={saving} onClick={closeEditor} className="h-11 rounded-xl border border-[#3D4050] px-5 text-sm text-[#B9B8C8]">انصراف</button>
              <button type="submit" disabled={saving || catalogLoading || Boolean(catalogError)} className="inline-flex h-11 items-center gap-2 rounded-xl bg-[#8B5CF6] px-6 text-sm font-bold text-white disabled:opacity-50"><Save size={17}/>{saving ? 'در حال ذخیره...' : editingId ? 'ذخیره تغییرات' : 'ایجاد پرونده'}</button>
            </div>
          </footer>
        </form>
      </section>
    );
  }

  if (record && canRead) {
    return <PatientRecordWorkspace key={record.id} patient={record} grants={grants} tab={recordTab} onTab={setRecordTab}
      onBack={()=>{setRecord(null);setSuccess('');setRecordError('');}}
      onEdit={canUpdate?()=>void openEdit(record):undefined}
      notice={success} error={recordError}
    />;
  }

  const totalPages = Math.max(1, Math.ceil(count / 10));

  return (
    <section className="patient-directory reference-directory" dir="rtl">
      <header className="directory-heading">
        <div>
          <p>خانه <span aria-hidden="true">/</span> بیماران</p>
          <h2><FolderOpen aria-hidden="true" size={23}/> فهرست بیماران</h2>
        </div>
        {canCreate&&<button type="button" aria-label="ایجاد پرونده بیمار" onClick={openCreate} className="directory-action directory-primary"><Plus size={16}/> ایجاد پرونده جدید</button>}
      </header>
      <form className="directory-tools" onSubmit={event => { event.preventDefault(); setPage(1); setAppliedQuery(query.trim()); setListing(Boolean(query.trim())); }}>
        <div className="directory-search">
          <label htmlFor="directory-patient-query">جست‌وجوی بیمار</label>
          <div><Search size={16} aria-hidden="true"/><input id="directory-patient-query" aria-label="جستجوی پرونده بیمار" value={query} onChange={event => setQuery(event.target.value)} placeholder="جستجو بر اساس نام، شماره پرونده، کد ملی یا تلفن" /></div>
        </div>
        <div className="directory-filters" aria-label="فیلترهای فهرست">
          <label>مرتب‌سازی <select aria-label="مرتب‌سازی بیماران" value={ordering} onChange={event=>{setOrdering(event.target.value as typeof ordering);setPage(1);}}><option value="file_number">شماره پرونده</option><option value="-file_number">شماره پرونده نزولی</option><option value="last_name">نام خانوادگی</option><option value="-last_name">نام خانوادگی نزولی</option><option value="-created_at">جدیدترین پرونده</option></select></label>
        </div>
        <button type="submit" className="directory-action"><SlidersHorizontal size={15}/> جستجو</button>
        <button type="button" onClick={()=>{setQuery("");setAppliedQuery("");setPage(1);setListing(true);}} className="directory-action">نمایش همه بیماران</button>
      </form>
      {success && <p role="status" className="rounded-lg border border-emerald-400/30 bg-emerald-400/10 p-3 text-xs text-emerald-200">{success}</p>}

      <ApiRequestState
        status={!listing ? 'idle' : loading ? 'loading' : error?.status ?? (rows.length === 0 ? 'empty' : 'success')}
        message={error?.message}
        emptyMessage="بیماری برای نمایش وجود ندارد."
        onRetry={error?.status === 'error' ? () => void load() : undefined}
      />

      {!listing && <div className="directory-empty flex min-h-[235px] flex-col items-center justify-center gap-3 rounded-2xl border border-[#3D4050] bg-[#242631] p-8 text-center">
        <span aria-hidden="true" className="rounded-2xl border border-[#3D4050] bg-[#2B2D39] p-4 text-[#8B5CF6]"><Search size={25}/></span>
        <h3 className="text-sm font-bold text-[#F4F3F8]">هیچ پرونده‌ای انتخاب نشده است</h3>
        <p className="max-w-[440px] text-xs leading-6 text-[#B9B8C8]">برای مشاهده سوابق، درمان‌ها و تراکنش‌ها، بیمار را جستجو کنید یا «نمایش همه بیماران» را بزنید.</p>
      </div>}
      {listing && <div className="directory-table-card">
        <div className="directory-scroll" role="region" aria-label="نتایج فهرست بیماران" tabIndex={0}>
          <table>
            <thead><tr><th>شماره پرونده</th><th>نام و نام خانوادگی</th><th>کد ملی / شناسه اتباع</th><th>شماره‌های تماس</th><th>پزشک معالج</th><th>بیمه</th>{grants.includes("appointments.read")&&<th>آخرین مراجعه</th>}<th>عملیات</th></tr></thead>
            <tbody>
              {rows.map(patient => <tr key={patient.id}>
                <td><bdi className="directory-file">{toPersianDigits(String(patient.file_number).replace(/^0+(?=\d)/,''))}</bdi></td>
                <td><button type="button" disabled={loading} onClick={()=>void openRecord(patient)} className="directory-name"><span aria-hidden="true">{patient.first_name.slice(0,1)}{patient.last_name.slice(0,1)}</span>{patient.first_name} {patient.last_name}</button></td>
                <td><bdi dir="ltr">{patient.national_id || patient.alternate_identifier || "—"}</bdi></td>
                <td><bdi dir="ltr" className="directory-phone">{formatPatientPhones(patient.mobile,patient.landline)||'—'}</bdi></td>
                <td>{patient.primary_doctor?.full_name || '—'}</td>
                <td><span className="directory-insurer" title={patient.insurer_name||undefined}>{patient.insurer_name||'—'}</span></td>
                {grants.includes("appointments.read")&&<td>{patient.last_visit?new Intl.DateTimeFormat('fa-IR').format(new Date(patient.last_visit)):'—'}</td>}
                <td><div className="directory-row-actions">
                  <button type="button" aria-label="مشاهده پرونده" title="مشاهده پرونده" disabled={loading} onClick={()=>void openRecord(patient)}><FolderOpen size={16}/></button>
                  {canUpdate&&<button type="button" aria-label="ویرایش" title="ویرایش" disabled={loading} onClick={()=>void openEdit(patient)}><Pencil size={15}/></button>}
                </div></td>
              </tr>)}
            </tbody>
          </table>
        </div>
        <footer className="directory-footer">
          <span>{count?'نمایش '+toPersianDigits((page-1)*10+1)+' تا '+toPersianDigits(Math.min(count,page*10))+' از ':''}{toPersianDigits(count)} پرونده</span>
          <nav aria-label="صفحه‌های فهرست بیماران">
            <button type="button" aria-label="صفحهٔ قبل" disabled={page<=1||loading} onClick={()=>setPage(value=>value-1)}><ChevronRight size={15}/></button>
            {Array.from({length:Math.min(5,totalPages)},(_,i)=>Math.min(Math.max(1,page-2),Math.max(1,totalPages-4))+i).map(n=><button type="button" key={n} disabled={loading} onClick={()=>setPage(n)} aria-current={page===n?'page':undefined} aria-label={'صفحهٔ '+toPersianDigits(n)}>{toPersianDigits(n)}</button>)}
            <button type="button" aria-label="صفحهٔ بعد" disabled={page>=totalPages||loading} onClick={()=>setPage(value=>value+1)}><ChevronLeft size={15}/></button>
          </nav>
          <button type="button" onClick={()=>void load()} className="directory-action"><RefreshCw size={13}/> تازه‌سازی</button>
        </footer>
      </div>}

    </section>
  );
};
