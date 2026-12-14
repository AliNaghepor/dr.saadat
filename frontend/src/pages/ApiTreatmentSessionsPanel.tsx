import { quoteTreatment } from '../utils/treatmentQuote';
import { staffApi, type ApiStaffMember } from '../api/staff';
import { useOperationNotice } from '../context/operationNotice';
import { InsurerEquivalentPicker } from './InsurerEquivalentPicker';
import { TreatmentAllocationDetails } from './TreatmentAllocationDetails';
import { treatmentFranchiseLabel } from '../utils/treatmentFranchise';
import { ToothShapeArt } from '../components/dental/ToothShapeArt';
import { ToothNumberDisplay, ToothNumberList } from '../components/dental/ToothNumberDisplay';
import { formatApiError } from '../api/client';
import { CurrencyInput } from '../components/common/CurrencyInput';
import React, { useCallback, useEffect, useState } from 'react';
import { AlertCircle, Calculator, ClipboardList, History, PackageMinus, Loader2, Plus, RefreshCw, X } from 'lucide-react';
import { ApiTreatmentConsumptionForm } from './ApiTreatmentConsumptionForm';
import { useApiLicenseStatus } from '../components/auth/ApiLicenseActivation';
import { treatmentsApi, type ApiTreatmentItem, type ApiTreatmentSession } from '../api/treatments';
import { doctorsApi, type ApiDoctor } from '../api/doctors';
import { insuranceApi, type ApiInsuranceReferral, type ApiTariffVersion, type ApiSelectableInsurerTariff } from '../api/insurance';
import { useClinic } from '../context/ClinicContext';
import { toPersianDigits, normalizePersianText, getCurrentJalaliDate, toEnglishDigits, jalaliToGregorian } from '../utils/jalali';

type Props = {
  patientId: string;
  patientName: string;
  primaryDoctorId?: string | null;
  canRead: boolean;
  canCreate: boolean;
  canUpdate: boolean;
  canReadHistory: boolean;
  canCreateItem: boolean;
  canUseTariffs: boolean;
  canUseReferrals: boolean;
  canUseInsurerTariffItems: boolean;
  canManageVisibility?: boolean;
  canCreateInsuranceOnly?: boolean;
  onFinancialChange?: () => void;
  onDraftDirty?: (dirty:boolean)=>void;
  onRegistrationBusy?: (busy:boolean)=>void;
};

const money = (value: string) => {
  const amount = Number(value);
  return Number.isFinite(amount) ? toPersianDigits(new Intl.NumberFormat('fa-IR').format(amount)) : '—';
};

type MainTariff = { id: string; code: string; name: string; insurer?: ApiSelectableInsurerTariff };

const normalizeServiceQuery = (text: string) => normalizePersianText(toEnglishDigits(text).replace(/[\u200c\u200d]/g, ' '));

const displayDate=(iso:string)=>new Intl.DateTimeFormat('fa-IR',{timeZone:'Asia/Tehran'}).format(new Date(iso));
function sessionIso(input:string){
  const [y,m,d]=toEnglishDigits(input).split('/').map(Number);
  const [gy,gm,gd]=jalaliToGregorian(y,m,d);
  return [gy,String(gm).padStart(2,'0'),String(gd).padStart(2,'0')].join('-');
}

export const ApiTreatmentSessionsPanel: React.FC<Props> = ({
  patientId, patientName, primaryDoctorId, canRead, canCreate, canUpdate, canReadHistory, canCreateItem, canUseTariffs, canUseReferrals, canUseInsurerTariffItems,
  canManageVisibility = false, canCreateInsuranceOnly = false, onFinancialChange, onDraftDirty, onRegistrationBusy,
}) => {
  const {currentUser,updateOwnToothNumberDisplay}=useClinic();
  const palmer=currentUser?.toothNumberDisplay==="palmer";
  const license=useApiLicenseStatus();
  const canConsume=license?.read_only!==true&&['inventory.stock.consume_for_treatment','inventory.catalog.view','inventory.warehouse.view','patients.read','treatments.read'].every(code=>currentUser?.apiPermissionCodes?.includes(code));
  const [consumptionId,setConsumptionId]=useState<string|null>(null);
  const [sessions, setSessions] = useState<ApiTreatmentSession[]>([]);
  const [count, setCount] = useState(0);
  const [sessionPage, setSessionPage] = useState(1);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const [success, setSuccess] = useState('');
  const [selected, setSelected] = useState<ApiTreatmentSession | null>(null);
  const [selectedItemId, setSelectedItemId] = useState<string | null>(null);
  const [history, setHistory] = useState<Array<Record<string, unknown>> | null>(null);
  const [historyError, setHistoryError] = useState('');
  const notify=useOperationNotice();
  const [itemCreateOpen, setItemCreateOpen] = useState(false);
  const [treatmentDate, setTreatmentDate] = useState(() => getCurrentJalaliDate());
  const [selectedTooth, setSelectedTooth] = useState<number | null>(null);
  const teeth = selectedTooth === null ? [] : [selectedTooth];
  const [dentition, setDentition] = useState<'adult' | 'primary'>('adult');
  const [doctors, setDoctors] = useState<ApiDoctor[]>([]);
  const [doctorsLoading, setDoctorsLoading] = useState(false);
  const [itemName, setItemName] = useState('');
  const [itemPrice, setItemPrice] = useState('');
  const [itemDoctorId, setItemDoctorId] = useState('');
  const [itemNote, setItemNote] = useState('');
  const [discountInput,setDiscountInput]=useState('');
  const [discountReason,setDiscountReason]=useState('');
  const [assistantId,setAssistantId]=useState('');
  const [staff,setStaff]=useState<ApiStaffMember[]>([]);
  const [assistantsLoading,setAssistantsLoading]=useState(false);
  const [assistantError,setAssistantError]=useState('');
  const canListAssistants=['staff.directory.view','staff.directory.manage'].some(code=>currentUser?.apiPermissionCodes?.includes(code));
  const [wantsAlternate,setWantsAlternate]=useState(false);
  const [itemMode, setItemMode] = useState<'manual' | 'tariff'>('manual');
  const [tariffs, setTariffs] = useState<MainTariff[]>([]);
  const [tariffsLoading, setTariffsLoading] = useState(false);
  const [tariffQuery, setTariffQuery] = useState('');
  const [tariffPage, setTariffPage] = useState(1);
  const [tariffMore, setTariffMore] = useState(false);
  const [tariffAttempt, setTariffAttempt] = useState(0);
  const normalizedTariffQuery = normalizeServiceQuery(tariffQuery);
  const [pickedTariff, setPickedTariff] = useState<MainTariff | null>(null);
  const [catalogSource, setCatalogSource] = useState<'clinic' | 'insurer'>('clinic');
  const [hiddenFromReception, setHiddenFromReception] = useState(false);
  const [insuranceOnly, setInsuranceOnly] = useState(false);
  const [selectedTariffId, setSelectedTariffId] = useState('');
  const [resolvedTariff, setResolvedTariff] = useState<ApiTariffVersion | null>(null);
  const [tariffVersionLoading, setTariffVersionLoading] = useState(false);
  const [tariffError, setTariffError] = useState('');
  const [referrals, setReferrals] = useState<ApiInsuranceReferral[]>([]);
  const [referralsLoading, setReferralsLoading] = useState(false);
  const [hasReferralHistory, setHasReferralHistory] = useState(false);
  const [selectedReferralId, setSelectedReferralId] = useState('');
  const [referralError, setReferralError] = useState('');
  const [equivalent, setEquivalent] = useState<ApiSelectableInsurerTariff | null>(null);
  const selectedReferral = referrals.find(referral => referral.id === selectedReferralId);
  const selectedSessionDate = sessionIso(treatmentDate);
  const selectedInsurerId = selectedReferral?.insurer_id;
  const isInsuranceCatalog = Boolean(selectedInsurerId) || catalogSource === 'insurer';
  const canSearchMain = isInsuranceCatalog ? canUseInsurerTariffItems : canUseTariffs;
  const mainPrice = pickedTariff?.insurer ? Number(pickedTariff.insurer.price_rial)
    : resolvedTariff ? Number(resolvedTariff.price_rial) : null;
  const mode=!selectedReferralId?'free':insuranceOnly?'only':wantsAlternate?'alternate':'insured';
  const displayPrice=itemMode==='tariff'?mainPrice:/^\d+$/.test(itemPrice)?Number(itemPrice):null;
  const basis=selectedReferral&&displayPrice!==null?(equivalent?Number(equivalent.price_rial):displayPrice):0;
  const estimation=selectedReferral&&displayPrice!==null&&(!wantsAlternate||equivalent)
    ?quoteTreatment(displayPrice,basis,selectedReferral.franchise_percent,Number(selectedReferral.remaining_cap_rial)):null;
  const discount=Number(discountInput||0);
  const estimatedPatient=insuranceOnly&&selectedReferral?0:selectedReferral?
    (estimation?Math.max(0,estimation.patient-discount):null):displayPrice===null?null:Math.max(0,displayPrice-discount);
  const dirty=itemCreateOpen&&Boolean(selectedTooth||pickedTariff||itemName.trim()||itemPrice||itemNote.trim()||discountInput||assistantId||hiddenFromReception||selectedReferralId);
  useEffect(()=>{onDraftDirty?.(dirty);},[dirty,onDraftDirty]);
  useEffect(()=>{onRegistrationBusy?.(saving);},[saving,onRegistrationBusy]);
  useEffect(()=>{
    if(!itemCreateOpen||!canListAssistants)return;
    let active=true;
    setAssistantsLoading(true);setAssistantError('');
    void (async()=>{
      try{
        let page=1;
        let result=await staffApi.list({status:'active',page_size:50,page});
        const members=[...result.results];
        while(active&&result.next){result=await staffApi.list({status:'active',page_size:50,page:++page});members.push(...result.results);}
        if(active)setStaff(members.filter(member=>member.linked_user!==null&&member.status==='active'));
      }catch{if(active)setAssistantError('فهرست دستیاران دریافت نشد.');}
      finally{if(active)setAssistantsLoading(false);}
    })();
    return()=>{active=false;};
  },[itemCreateOpen,canListAssistants]);

  function resetMainTariff() {
    setTariffQuery('');
    setTariffPage(1);
    setTariffs([]);
    setTariffError('');
    setPickedTariff(null);
    setSelectedTariffId('');
    setResolvedTariff(null);
    setEquivalent(null);
  }

  function chooseBillingMode(value:'free'|'insured'|'alternate'|'only'){
    setError('');
    if(value==='free'){
      if(selectedReferralId)resetMainTariff();
      setSelectedReferralId('');setInsuranceOnly(false);setWantsAlternate(false);return;
    }
    const referral=selectedReferral??referrals[0];
    if(!referral)return;
    if(referral.id!==selectedReferralId)resetMainTariff();
    setSelectedReferralId(referral.id);setItemMode('tariff');
    setWantsAlternate(value==='alternate'||(value==='only'&&wantsAlternate));
    setInsuranceOnly(value==='only');
    if(value==='insured')setEquivalent(null);
    if(value==='only'){setDiscountInput('');setDiscountReason('');}
  }

  function chooseTariff(tariff: MainTariff) {
    if (tariff.id === selectedTariffId || Boolean(tariff.insurer) !== isInsuranceCatalog) return;
    if (selectedInsurerId && tariff.insurer?.insurer_id !== selectedInsurerId) return;
    setPickedTariff(tariff);
    setSelectedTariffId(tariff.id);
    setResolvedTariff(null);
    setEquivalent(null);
  }

  const load = useCallback(async () => {
    if (!canRead) return;
    setLoading(true);
    setError('');
    try {
      const result = await treatmentsApi.listSessions({ patient_id: patientId, page: sessionPage, page_size: 20 });
      setSessions(result.results);
      setCount(result.count);
      setSelected(current => current ? result.results.find(item => item.id === current.id) ?? current : null);
    } catch (reason) {
      setSessions([]);
      setCount(0);
      setError(reason instanceof Error ? reason.message : 'دریافت درمان‌ها ناموفق بود.');
    } finally {
      setLoading(false);
    }
  }, [canRead, patientId, sessionPage]);

  useEffect(() => { void load(); }, [load]);

  useEffect(() => {
    if (!itemCreateOpen || itemMode !== 'tariff' || !canSearchMain || !normalizedTariffQuery) {
      setTariffsLoading(false);
      setTariffs([]);
      setTariffMore(false);
      return;
    }
    let active = true;
    setTariffsLoading(true);
    setTariffs([]);
    setTariffMore(false);
    setTariffError('');
    const timer = setTimeout(() => {
      const params = { q: normalizedTariffQuery, page: tariffPage, page_size: 12 };
      const request = isInsuranceCatalog
        ? insuranceApi.searchInsurerTariffs({ ...params, insurer_id: selectedInsurerId }).then(result => ({
          ...result, results: result.results
            .filter(item => !selectedInsurerId || item.insurer_id === selectedInsurerId)
            .map(item => ({ id: item.id, code: item.code, name: item.description, insurer: item })),
        }))
        : insuranceApi.listTariffs(params);
      request.then(result => { if (active) { setTariffs(result.results); setTariffMore(Boolean(result.next)); } })
        .catch(reason => { if (active) setTariffError(reason instanceof Error ? reason.message : 'دریافت تعرفه‌ها ناموفق بود.'); })
        .finally(() => { if (active) setTariffsLoading(false); });
    }, 200);
    return () => { active = false; clearTimeout(timer); };
  }, [itemCreateOpen, itemMode, canSearchMain, isInsuranceCatalog, selectedInsurerId, normalizedTariffQuery, tariffPage, tariffAttempt]);

  useEffect(() => {
    if (!itemCreateOpen || itemMode !== 'tariff' || !selectedTariffId || pickedTariff?.insurer || !selectedSessionDate) {
      setResolvedTariff(null);
      setTariffVersionLoading(false);
      return;
    }
    let active = true;
    setTariffVersionLoading(true);
    setTariffError('');
    insuranceApi.resolveTariffVersion(selectedTariffId, selectedSessionDate)
      .then(version => { if (active) setResolvedTariff(version); })
      .catch(reason => {
        if (active) {
          setResolvedTariff(null);
          setTariffError(reason instanceof Error ? reason.message : 'تعرفه در تاریخ درمان معتبر نیست.');
        }
      })
      .finally(() => { if (active) setTariffVersionLoading(false); });
    return () => { active = false; };
  }, [itemCreateOpen, itemMode, pickedTariff, selectedTariffId, selectedSessionDate]);

  function openTreatment(group: ApiTreatmentSession, item: ApiTreatmentItem) {
    setSelected(group);
    setSelectedItemId(item.id);
    setConsumptionId(null);
    setHistory(null);
    setHistoryError('');
    setError('');
  }

  const openItemCreate = useCallback(async () => {
    if (!canCreateItem || !canCreate) return;
    setTreatmentDate(getCurrentJalaliDate());
    setSelectedTooth(null);
    setDentition('adult');
    setItemName('');
    setItemPrice('');
    setItemDoctorId('');
    setItemNote('');
    setDiscountInput('');setDiscountReason('');setAssistantId('');setWantsAlternate(false);
    setItemMode(canUseTariffs || canUseInsurerTariffItems ? 'tariff' : 'manual');
    setCatalogSource(canUseTariffs ? 'clinic' : 'insurer');
    setTariffQuery('');
    setTariffPage(1);
    setHiddenFromReception(false);
    setInsuranceOnly(false);
    setTariffs([]);
    setPickedTariff(null);
    setSelectedTariffId('');
    setResolvedTariff(null);
    setTariffError('');
    setReferrals([]);
    setSelectedReferralId('');

    setReferralError('');
    setEquivalent(null);
    setItemCreateOpen(true);
    setDoctorsLoading(true);
    setTariffsLoading(canUseTariffs);
    setReferralsLoading(canUseReferrals);
    setError('');
    setSuccess('');
    try {
      const activeDoctors: ApiDoctor[] = [];
      let page = 1;
      while (true) {
        const result = await doctorsApi.list({ page, page_size: 50 });
        activeDoctors.push(...result.results.filter(doctor => doctor.is_active));
        if (!result.next) break;
        page += 1;
      }
      setDoctors(activeDoctors);
      setItemDoctorId(activeDoctors.some(doctor => doctor.id === primaryDoctorId) ? primaryDoctorId! : activeDoctors.length === 1 ? activeDoctors[0].id : '');
      if (activeDoctors.length === 0) setError('پزشک فعالی برای انتخاب در فهرست سرور وجود ندارد.');
    } catch (reason) {
      setDoctors([]);
      setError(reason instanceof Error ? reason.message : 'دریافت فهرست پزشکان ناموفق بود.');
    } finally {
      setDoctorsLoading(false);
    }
  }, [canCreate, canCreateItem, canUseReferrals, canUseTariffs, canUseInsurerTariffItems, primaryDoctorId]);


  useEffect(() => {
    if (!itemCreateOpen || !selectedSessionDate || !canUseReferrals) {
      setReferralsLoading(false);
      return;
    }
    let active = true;
    setReferralsLoading(true);
    setReferrals([]);
    setHasReferralHistory(false);
    setReferralError('');
    void insuranceApi.listPatientReferrals(patientId).then(result => {
      if (!active) return;
      setHasReferralHistory(result.length > 0);
      setReferrals(result.filter(referral => referral.available_for_service &&
        (!referral.issued_on || referral.issued_on <= selectedSessionDate) &&
        (!referral.expires_at || referral.expires_at >= selectedSessionDate)));
    }).catch(reason => {
      if (active) setReferralError(formatApiError(reason, 'دریافت معرفی‌نامه‌های بیمار ناموفق بود.'));
    }).finally(() => { if (active) setReferralsLoading(false); });
    return () => { active = false; };
  }, [itemCreateOpen, selectedSessionDate, canUseReferrals, patientId]);

  const createItem = async (event: React.FormEvent) => {
    event.preventDefault();
    if (saving || !canCreateItem || !canCreate) return;
    setError('');
    const today = getCurrentJalaliDate();
    if (treatmentDate !== today) {
      setTreatmentDate(today);
      resetMainTariff();
      setSelectedReferralId('');

      setInsuranceOnly(false);
      setError('روز عوض شده است. تاریخ به‌روز شد؛ تعرفه و معرفی‌نامه را دوباره بررسی کنید.');
      return;
    }
    if (!itemDoctorId) { setError('پزشک معالج را انتخاب کنید.'); return; }
    if (selectedTooth === null) { setError('شمارهٔ دندان را از چارت انتخاب کنید.'); return; }
    if (itemMode === 'manual' && !itemName.trim()) { setError('نام خدمت را وارد کنید.'); return; }
    const normalizedPrice = toEnglishDigits(itemPrice.trim());
    if (itemMode === 'manual' && (!/^\d{1,12}$/.test(normalizedPrice) || !Number.isFinite(Number(normalizedPrice)) || Number(normalizedPrice) < 0)) {
      setError('مبلغ خدمت باید یک عدد معتبر و غیرمنفی بر حسب ریال باشد.');
      return;
    }
    if (selectedReferralId && (itemMode !== 'tariff' || !pickedTariff?.insurer
      || pickedTariff.insurer.insurer_id !== selectedInsurerId)) {
      setError('برای ثبت با معرفی‌نامه، خدمت اصلی را از تعرفهٔ همان بیمه انتخاب کنید.');
      return;
    }
    if (itemMode === 'tariff' && (!pickedTariff || mainPrice === null)) {
      setTariffError('برای ثبت، یک خدمت با تعرفهٔ معتبر انتخاب کنید.');
      setError('خدمت اصلی را انتخاب کنید.');
      return;
    }
    if(wantsAlternate&&selectedReferralId&&!equivalent){setError('خدمت جایگزین بیمه را انتخاب کنید.');return;}
    if(!Number.isSafeInteger(discount)||discount<0||(displayPrice!==null&&discount>(estimation?.patient??displayPrice))){
      setError('تخفیف نمی‌تواند بیشتر از سهم بیمار باشد.');return;
    }
    if(discount>0&&!discountReason.trim()){setError('دلیل تخفیف را وارد کنید.');return;}
    if (equivalent && (equivalent.insurer_id !== selectedInsurerId || mainPrice === null || Number(equivalent.price_rial) > mainPrice)) {
      setError('تعرفهٔ معادل باید از همان بیمه باشد و از قیمت خدمت اصلی بیشتر نباشد.');
      return;
    }
    setSaving(true);
    setError('');
    setSuccess('');
    try {
      const commonInput = {
        doctor_id: itemDoctorId,
        note: itemNote.trim(),
        ...(canListAssistants&&assistantId ? {assistant_user_id:Number(assistantId)}:{}),
        ...(!insuranceOnly&&discount>0 ? {discount_amount:String(discount),discount_reason:discountReason.trim()}:{}),
        tooth_links: [{ fdi_code: String(selectedTooth) }],
        ...(canManageVisibility && hiddenFromReception ? { hidden_from_reception: true } : {}),
        ...(canCreateInsuranceOnly && selectedReferralId && insuranceOnly ? { insurance_only: true } : {}),
        ...(selectedReferralId ? {
          insurance_referral_id: selectedReferralId,
          ...(equivalent ? { insurance_alternative_tariff_item_id: equivalent.id } : {}),
        } : {}),
      };
      const entry = itemMode === 'tariff'
        ? pickedTariff?.insurer ? { ...commonInput, primary_insurer_tariff_item_id: pickedTariff.id } : { ...commonInput, tariff_reference_id: selectedTariffId }
        : { ...commonInput, treatment_name_snapshot: itemName.trim(), treatment_price_snapshot: normalizedPrice };
      const result=await treatmentsApi.createSession({ patient_id: patientId, initial_item: entry });
      if(result?.tracking_code)notify({title:'درمان ثبت شد',referenceLabel:'شمارهٔ پیگیری',reference:result.tracking_code});
      if (sessionPage === 1) await load();
      else setSessionPage(1);
      setItemCreateOpen(false);
      setSuccess('درمان ثبت شد و در سوابق همین بیمار قابل مشاهده است.');
      onFinancialChange?.();
    } catch (reason) {
      setError(formatApiError(reason, 'ثبت درمان ناموفق بود. اطلاعات یا وضعیت روز کاری را بررسی کنید.'));
    } finally {
      setSaving(false);
    }
  };

  const changeVisibility = async (item: ApiTreatmentItem) => {
    if (!selected || !canManageVisibility || !canUpdate || saving) return;
    setSaving(true);
    setError('');
    try {
      const updated = await treatmentsApi.updateItem(item.id, { hidden_from_reception: !item.hidden_from_reception });
      setSelected(current => current ? { ...current, items: current.items.map(row => row.id === updated.id ? updated : row) } : current);
      setSessions(current => current.map(session => session.id === selected.id
        ? { ...session, items: session.items.map(row => row.id === updated.id ? updated : row) }
        : session));
      setSuccess('نمایش خدمت برای منشی به‌روزرسانی شد.');
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'تغییر نمایش خدمت ناموفق بود.');
    } finally { setSaving(false); }
  };

  const selectedItem = selected?.items.find(item => item.id === selectedItemId);
  const canEditSelected = canUpdate && Boolean(selected && ['open', 'in_progress'].includes(selected.status));
  const rows = sessions.flatMap(group => group.items.map(item => ({ group, item })));

  const loadHistory = async () => {
    if (!selected || !selectedItemId || !canReadHistory) return;
    setHistoryError('');
    try {
      const result = await treatmentsApi.getSessionHistory(selected.id);
      setHistory(result.item_history.find(entry => entry.treatment_item_id === selectedItemId)?.history ?? []);
    } catch (reason) {
      setHistoryError(formatApiError(reason, 'دریافت تاریخچهٔ درمان ناموفق بود.'));
    }
  };

  const quadrants = dentition === 'adult'
    ? [[18,17,16,15,14,13,12,11],[21,22,23,24,25,26,27,28],[48,47,46,45,44,43,42,41],[31,32,33,34,35,36,37,38]]
    : [[55,54,53,52,51],[61,62,63,64,65],[85,84,83,82,81],[71,72,73,74,75]];

  if (!canRead) {
    return <div role="alert" className="rounded-xl border border-amber-400/30 bg-amber-400/10 p-4 text-xs text-amber-100">مجوز مشاهدهٔ سوابق درمان این بیمار را ندارید.</div>;
  }

  return (
    <section className="treatment-workspace" dir="rtl" aria-label={"درمان‌های "+patientName}>
      {itemCreateOpen && <form noValidate onSubmit={createItem} className="treatment-entry" aria-label="ثبت خدمت جدید">
          <section className="treatment-card treatment-service" aria-labelledby="treatment-service-title">
            <div className="treatment-card-header"><div><h4 id="treatment-service-title">مشخصات خدمت</h4><p>تاریخ درمان: <time dateTime={selectedSessionDate}>{treatmentDate}</time> (خودکار)</p></div></div>
              <fieldset className="treatment-mode-buttons"><legend>نوع ثبت</legend>
                <button type="button" aria-pressed={mode==='free'} onClick={()=>chooseBillingMode('free')}>تعرفه آزاد</button>
                <button type="button" aria-pressed={mode==='insured'} disabled={!referrals.length||!canUseInsurerTariffItems} onClick={()=>chooseBillingMode('insured')}>بیمه با خدمت واقعی</button>
                <button type="button" aria-pressed={mode==='alternate'} disabled={!referrals.length||!canUseInsurerTariffItems} onClick={()=>chooseBillingMode('alternate')}>بیمه با خدمت جایگزین</button>
                {canCreateInsuranceOnly&&<button type="button" aria-pressed={mode==='only'} disabled={!referrals.length||!canUseInsurerTariffItems} onClick={()=>chooseBillingMode('only')}>صرفاً بیمه‌ای</button>}
              </fieldset>
              {!doctorsLoading && doctors.length === 0 && <p role="alert" className="rounded-lg bg-rose-400/10 p-2 text-[11px] text-rose-200">فهرست پزشکان فعال دریافت نشد یا پزشک فعالی در دسترس نیست؛ ثبت خدمت ممکن نیست.</p>}
              {canUseReferrals && canUseInsurerTariffItems && <div className="space-y-2 rounded-lg border border-[#3D4050] bg-[var(--surface-2)] p-3">
                <label className="block text-xs text-[var(--text-muted)]">ارجاع بیمه (اختیاری)<select aria-label="معرفی‌نامه بیمه" value={selectedReferralId} onChange={event => { resetMainTariff(); setSelectedReferralId(event.target.value); if (event.target.value) setItemMode('tariff'); setInsuranceOnly(false); setWantsAlternate(false); }} disabled={referralsLoading || !canUseInsurerTariffItems} className="mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-white"><option value="">تعرفه آزاد</option>{referrals.map(referral => <option key={referral.id} value={referral.id}>{referral.insurer_name} · {referral.referral_number}{referral.policy_number ? ' · ' + referral.policy_number : ''}</option>)}</select>{referralsLoading && <span className="mt-1 block text-[10px]">در حال دریافت ارجاع‌های بیمار...</span>}</label>
                {!referralsLoading && !referralError && referrals.length === 0 && <p role="status" className="text-[11px] text-[var(--text-muted)]">{hasReferralHistory
                  ? 'آخرین معرفی‌نامه برای ثبت درمان قابل استفاده نیست. برای ثبت بیمه‌ای، معرفی‌نامهٔ معتبر لازم است.'
                  : 'برای این بیمار معرفی‌نامه‌ای ثبت نشده است.'} خدمات آزاد همچنان قابل ثبت‌اند.</p>}
                {referralError && <p role="alert" className="text-[10px] text-rose-200">{referralError}</p>}
                {selectedReferral && <div className="space-y-1 text-[10px] text-[var(--text-muted)]"><p>سقف اولیه: {money(String(selectedReferral.cap_amount_rial))} ریال · مانده اعلام‌شده سرور: {money(String(selectedReferral.remaining_cap_rial))} ریال</p><p>فرانشیز: {toPersianDigits(selectedReferral.franchise_percent)}٪ · انقضا: {selectedReferral.expires_at ? displayDate(selectedReferral.expires_at) : 'طبق قرارداد'}</p><p>اگر سقف بیمه کافی نباشد، مازاد به‌صورت خودکار به سهم بیمار اضافه می‌شود (به‌جز خدمات صرفاً بیمه‌ای).</p></div>}
              </div>}
              {!selectedReferralId && (canUseTariffs || canUseInsurerTariffItems) && <div className="flex gap-2 rounded-lg bg-[var(--surface-2)] p-1"><button type="button" aria-pressed={itemMode === 'manual'} onClick={() => {resetMainTariff(); setItemMode('manual');}} className={itemMode === 'manual' ? 'flex-1 rounded-md border border-[var(--primary)] bg-[var(--surface-1)] px-3 py-2 text-sm font-bold text-[var(--text-primary)]' : 'flex-1 rounded-md px-3 py-2 text-sm text-[var(--text-primary)]'}>خدمت دستی</button><button type="button" aria-pressed={itemMode === 'tariff'} onClick={() => {resetMainTariff(); setItemMode('tariff');}} className={itemMode === 'tariff' ? 'flex-1 rounded-md border border-[var(--primary)] bg-[var(--surface-1)] px-3 py-2 text-sm font-bold text-[var(--text-primary)]' : 'flex-1 rounded-md px-3 py-2 text-sm text-[var(--text-primary)]'}>خدمت تعرفه‌ای</button></div>}
              {itemMode === 'manual' ? <div className="treatment-manual-fields">
                <label className="block text-xs text-[var(--text-muted)]">عنوان خدمت *<input required maxLength={250} value={itemName} onChange={event => setItemName(event.target.value)} className="mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-white"/></label>
                <label className="block text-xs text-[var(--text-muted)]">مبلغ خدمت (ریال) *<CurrencyInput required min={0} value={itemPrice} onValueChange={digits => setItemPrice(digits)} className="mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-white"/></label>
              </div> : <>
                {!selectedReferralId && canUseTariffs && canUseInsurerTariffItems && <label className="block text-xs">
                  منبع تعرفهٔ خدمت اصلی
                  <select aria-label="منبع تعرفهٔ خدمت اصلی" className="mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-white" value={catalogSource}
                    onChange={event => { resetMainTariff(); setCatalogSource(event.target.value as 'clinic' | 'insurer'); }}>
                    <option value="clinic">تعرفه آزاد (کلینیک)</option><option value="insurer">تعرفهٔ بیمه‌ها (ثبت آزاد)</option>
                  </select>
                </label>}
                {selectedReferral && <p className="text-sm">تعرفهٔ خدمت اصلی: <strong>{selectedReferral.insurer_name}</strong></p>}
                <div className="space-y-2">
                  <label className="block text-xs text-[var(--text-muted)]">جستجوی کد یا نام خدمت
                    <input type="search" disabled={!canSearchMain} value={tariffQuery} maxLength={120} placeholder="مثلاً ترمیم یا کد تعرفه" onChange={event => {
                      setTariffQuery(event.target.value); setTariffPage(1);
                    }} onKeyDown={event => {
                      if (event.key !== 'Enter') return;
                      event.preventDefault();
                      if (normalizedTariffQuery && !tariffsLoading && !tariffMore && tariffPage === 1 && tariffs.length === 1) {
                        chooseTariff(tariffs[0]);
                      }
                    }} className="mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-white"/>
                  </label>
                  {pickedTariff && <p className="rounded-lg border border-[var(--primary)] bg-[var(--surface-2)] p-2 text-sm"><strong>خدمت انتخاب‌شده:</strong> {pickedTariff.name} · <bdi>{pickedTariff.code}</bdi></p>}
                  {normalizedTariffQuery && (tariffsLoading ? <p role="status" className="text-xs">در حال جست‌وجوی خدمت…</p>
                    : tariffs.length ? <ul aria-label="نتیجهٔ جست‌وجوی خدمت" className="max-h-44 overflow-y-auto rounded-lg border border-[#3D4050] divide-y divide-[#3D4050]/40">
                      {tariffs.map(tariff => <li key={tariff.id}><button type="button" aria-pressed={selectedTariffId === tariff.id}
                        onClick={() => chooseTariff(tariff)}
                        className="flex w-full items-center justify-between gap-2 px-3 py-2 text-right text-xs hover:bg-[var(--surface-2)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--primary)]">
                        <span>{tariff.name}{tariff.insurer && <small className="mt-0.5 block">{tariff.insurer.insurer_name} · {money(String(tariff.insurer.price_rial))} ریال</small>}</span><bdi className="text-[var(--text-muted)]">{tariff.code}</bdi></button></li>)}
                    </ul> : !tariffError && <p className="text-xs text-[var(--text-muted)]">خدمتی پیدا نشد. کد یا نام دیگری وارد کنید.</p>)}
                  {normalizedTariffQuery && (tariffPage > 1 || tariffMore) && <div className="flex gap-2 text-xs"><button type="button" disabled={tariffsLoading || tariffPage === 1} onClick={() => setTariffPage(value => value - 1)}>قبلی</button><span>صفحه {toPersianDigits(tariffPage)}</span><button type="button" disabled={tariffsLoading || !tariffMore} onClick={() => setTariffPage(value => value + 1)}>بعدی</button></div>}
                  {normalizedTariffQuery && !tariffsLoading && tariffError && tariffs.length === 0 && <button type="button" onClick={() => setTariffAttempt(n => n + 1)} className="treatment-secondary">تلاش دوباره</button>}
                </div>
                {tariffVersionLoading && <p className="text-[11px] text-[#A6A7B8]">در حال بررسی نسخه معتبر برای تاریخ درمان...</p>}
                {pickedTariff?.insurer && <p className="rounded-lg bg-[var(--surface-2)] p-3 text-xs">{pickedTariff.insurer.insurer_name} · مبلغ مصوب: {money(String(mainPrice))} ریال</p>}
                {resolvedTariff && <p className="rounded-lg bg-[var(--surface-2)] p-3 text-xs text-[var(--text-primary)]">نسخه {toPersianDigits(resolvedTariff.version_number)} · مبلغ مصوب: {money(String(resolvedTariff.price_rial))} ریال · اعتبار از {displayDate(resolvedTariff.valid_from)}{resolvedTariff.valid_to ? ' تا ' + displayDate(resolvedTariff.valid_to) : ''}</p>}
                {(normalizedTariffQuery || selectedTariffId) && tariffError && <p role="alert" className="text-[11px] text-rose-200">{tariffError}</p>}
              </>}
              {selectedInsurerId && wantsAlternate && itemMode === 'tariff' && canUseInsurerTariffItems &&
                <InsurerEquivalentPicker key={selectedReferralId + ':' + selectedTariffId} insurerId={selectedInsurerId}
                  maxPrice={mainPrice} selected={equivalent} onSelect={setEquivalent}/>}
              {insuranceOnly&&<label className="flex gap-2 text-sm"><input type="checkbox" checked={wantsAlternate} onChange={event=>{setWantsAlternate(event.target.checked);if(!event.target.checked)setEquivalent(null);}}/> انتخاب خدمت جایگزین بیمه</label>}
              <div className="grid items-start gap-3 sm:grid-cols-2">
                <label className="block text-xs text-[var(--text-muted)]">پزشک مسئول *<select required value={itemDoctorId} onChange={event=>setItemDoctorId(event.target.value)} disabled={doctorsLoading||doctors.length===0} className="mt-1 h-10 w-full rounded-lg border px-3 text-sm"><option value="">انتخاب پزشک</option>{doctors.map(doctor=><option key={doctor.id} value={doctor.id}>{doctor.first_name} {doctor.last_name}</option>)}</select></label>
                {canListAssistants&&<label className="block text-xs text-[var(--text-muted)]">دستیار (اختیاری)<select disabled={assistantsLoading} className="mt-1 h-10 w-full rounded-lg border px-3 text-sm" value={assistantId} onChange={event=>setAssistantId(event.target.value)}>
                  <option value="">انتخاب دستیار</option>{staff.map(member=><option key={member.id} value={String(member.linked_user)}>{member.full_name}</option>)}
                </select>{assistantError&&<span role="status">{assistantError}</span>}</label>}
              </div>
              {!insuranceOnly&&<div className="grid gap-3 sm:grid-cols-2">
                <label className="text-xs">تخفیف (ریال)<CurrencyInput min={0} value={discountInput} onValueChange={setDiscountInput} className="mt-1 h-10 w-full rounded-lg border px-3 text-sm"/></label>
                {discount>0&&<label className="text-xs">دلیل تخفیف<input maxLength={250} value={discountReason} onChange={event=>setDiscountReason(event.target.value)} className="mt-1 h-10 w-full rounded-lg border px-3 text-sm"/></label>}
              </div>}
              {canManageVisibility && <label className="flex gap-2 text-sm"><input type="checkbox" checked={hiddenFromReception} onChange={event => setHiddenFromReception(event.target.checked)}/> مخفی از منشی</label>}
              <label className="block text-xs text-[var(--text-muted)]">یادداشت<textarea value={itemNote} onChange={event => setItemNote(event.target.value)} rows={2} maxLength={4000} className="mt-1 w-full rounded-lg border border-[#3D4050] bg-[#171821] p-2 text-sm text-white"/></label>
          </section>
           <div className="treatment-entry-side">
        <section className="treatment-card treatment-chart" aria-label="انتخاب دندان‌ها">
          <div className="treatment-card-header">
            <div><h4>چارت دندانی <span className="treatment-notation-chip">{palmer ? 'پالمر' : 'FDI'}</span></h4><p>برای هر خدمت یک دندان انتخاب کنید.</p></div>
            {typeof updateOwnToothNumberDisplay==='function'&&<div className="treatment-toggle" role="group" aria-label="شیوه شماره‌گذاری دندان">
              <button type="button" aria-pressed={!palmer} onClick={()=>void updateOwnToothNumberDisplay('fdi')}>FDI</button>
              <button type="button" aria-pressed={palmer} onClick={()=>void updateOwnToothNumberDisplay('palmer')}>پالمر</button>
            </div>}
            <div className="treatment-toggle" role="group" aria-label="نوع دندان">
              <button type="button" aria-pressed={dentition === 'adult'} onClick={() => setDentition('adult')}>دائم</button>
              <button type="button" aria-pressed={dentition === 'primary'} onClick={() => setDentition('primary')}>شیری</button>
            </div>
          </div>
          <div dir="ltr" className="treatment-arches">
            <div className="treatment-arch treatment-sides" aria-hidden="true">
              <span className="treatment-side-spacer"/><strong dir="rtl">راست بیمار</strong><strong dir="rtl">چپ بیمار</strong>
            </div>
            {['فک بالا','فک پایین'].map((jaw, row) => <div key={jaw} className="treatment-arch" role="group" aria-label={jaw}>
              <span dir="rtl" className="treatment-arch-label">{jaw}</span>
              {quadrants.slice(row*2,row*2+2).map((quad, index) => <div key={index} className="treatment-quadrant" role="group" aria-label={index === 0 ? "راست بیمار" : "چپ بیمار"}>
                {quad.map(tooth => <button key={tooth} type="button" aria-pressed={teeth.includes(tooth)}
                  title={'دندان '+tooth} onClick={() => setSelectedTooth(old => old === tooth ? null : tooth)}>
                  <ToothNumberDisplay toothNumber={tooth} notation={palmer ? 'palmer' : 'fdi'}/>
                  <ToothShapeArt />
                </button>)}
              </div>)}
            </div>)}
          </div>
          <div className="treatment-selection" aria-live="polite">
            <span>انتخاب‌شده: {toPersianDigits(teeth.length)}</span>
            {teeth.length > 0 && <span className="treatment-chips">{teeth.map(tooth => <button key={tooth} type="button"
              aria-label={'برداشتن انتخاب دندان '+toPersianDigits(tooth)} onClick={() => setSelectedTooth(null)}>
              <ToothNumberDisplay toothNumber={tooth} notation={palmer ? 'palmer' : 'fdi'}/> ×
            </button>)}</span>}
          </div>
        </section>
          <aside className="treatment-card treatment-billing" aria-label="بیمه و مبلغ درمان">
            <div className="treatment-card-header"><div><h4 className="treatment-summary-title"><Calculator size={17} aria-hidden="true"/> محاسبه مالی درمان</h4><p>مبلغ نهایی با سقف روزِ معرفی‌نامه در سرور تأیید می‌شود.</p></div></div>
            <dl className="treatment-payment-split treatment-live-quote" aria-label="برآورد سهم‌ها">
              {[
                ['تعرفه واقعی',displayPrice],['مبنای بیمه',selectedReferral?(estimation?basis:null):0],['فرانشیز',selectedReferral?(estimation?.franchise??null):0],
                ['سهم بیمه',selectedReferral?(estimation?.insurance??null):0],['تخفیف',discount],['سهم نهایی بیمار',estimatedPatient],
              ].map(([label,amount],index)=><div key={label} className={index===5?'treatment-live-patient-share':index===3?'treatment-live-insurance-share':undefined}>
                <dt>{label}</dt><dd><bdi>{amount===null?'—':money(String(amount))}</bdi>{amount!==null&&' ریال'}</dd>
              </div>)}
            </dl>
            {error && <p role="alert" className="treatment-form-error">{error}</p>}
              <div className="treatment-form-actions"><button type="button" disabled={saving} onClick={() => setItemCreateOpen(false)} className="rounded-lg border border-[#3D4050] px-3 py-2 text-xs text-[var(--text-muted)]">انصراف</button><button type="submit" disabled={saving || doctorsLoading || !itemDoctorId || referralsLoading || (itemMode === 'tariff' && (tariffsLoading || tariffVersionLoading))} className="treatment-save-button">{saving ? 'در حال ثبت…' : 'ثبت درمان'}</button></div>
          </aside>
        </div>
      </form>}

      {!itemCreateOpen&&<section className="treatment-history-card" aria-labelledby="treatment-history-title">
      <header className="treatment-history-header flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <ClipboardList size={17} className="text-[#59A7F5}" />
          <div>
            <h3 id="treatment-history-title" className="text-base font-bold text-[#F4F3F8]">سوابق درمان</h3>

          </div>
        </div>
        <div className="flex gap-2">
          <button type="button" onClick={() => void load()} disabled={loading} className="inline-flex items-center gap-1 rounded-lg border border-[#3D4050] px-3 py-2 text-xs text-[#B9B8C8] disabled:opacity-50"><RefreshCw size={13}/> تازه‌سازی</button>
          {canCreate && canCreateItem && !itemCreateOpen && <button type="button" onClick={() => void openItemCreate()} className="inline-flex items-center gap-1 rounded-lg bg-[#8B5CF6] px-4 py-2 text-sm font-bold text-white"><Plus size={15}/> ثبت خدمت جدید</button>}
        </div>
      </header>

      {success && <p role="status" className="rounded-lg border border-emerald-400/30 bg-emerald-400/10 p-2 text-xs text-emerald-200">{success}</p>}
      {error && !itemCreateOpen && !selectedItemId && <div role="alert" className="flex items-center gap-2 rounded-lg border border-rose-400/30 bg-rose-400/10 p-2 text-xs text-rose-200"><AlertCircle size={14}/>{error}</div>}

      <>
        {loading ? <div role="status" className="p-6 text-center text-sm text-[#A6A7B8]"><Loader2 size={17} className="mx-auto animate-spin"/>در حال دریافت درمان‌ها…</div>
          : rows.length === 0 ? <p className="rounded-lg bg-[var(--surface-2)] p-4 text-center text-sm text-[var(--text-muted)]">درمانی برای نمایش در این صفحه نیست.</p>
          : <div className="treatment-history-table overflow-x-auto rounded-xl border border-[#3D4050]">
            <table aria-label="فهرست درمان‌های بیمار" className="w-full min-w-[850px] text-right text-sm">
              <thead className="bg-[var(--surface-2)] text-[var(--text-primary)]"><tr>{['تاریخ درمان','نام خدمت','دندان','پزشک معالج','قیمت کل (ریال)','سهم بیمه (ریال)','سهم بیمار (ریال)','جزئیات'].map(label =>
                <th scope="col" key={label} className="p-3">{label}</th>)}</tr></thead>
              <tbody className="divide-y divide-[#3D4050]/30">{rows.map(({group,item}) => <tr key={item.id}>
                <td className="whitespace-nowrap p-3">{displayDate(group.session_date)}</td>
                <td className="p-3 font-semibold">{item.treatment_name_snapshot}{canManageVisibility && item.hidden_from_reception && <small className="mr-2">مخفی از منشی</small>}<TreatmentAllocationDetails item={item}/></td>
                <td className="p-3"><ToothNumberList toothNumbers={item.tooth_links.map(link => link.fdi_code)} notation={palmer ? 'palmer' : 'fdi'} /></td>
                <td className="p-3">{item.doctor_name || '—'}</td>
                <td className="p-3"><bdi>{money(item.treatment_price_snapshot)}</bdi></td>
                <td className="p-3"><bdi>{money(item.insurance_share)}</bdi></td>
                <td className="p-3"><bdi>{money(item.patient_share)}</bdi></td>
                <td className="p-3"><button type="button" className="rounded-lg border border-[#3D4050] px-3 py-1.5" aria-label={'جزئیات درمان: ' + item.treatment_name_snapshot} onClick={() => openTreatment(group,item)}>جزئیات</button></td>
              </tr>)}</tbody>
            </table>
          </div>}
        {count > 20 && <footer className="flex items-center justify-between text-xs text-[#A6A7B8]"><span>صفحه {toPersianDigits(sessionPage)}</span><div className="flex gap-2"><button type="button" disabled={sessionPage <= 1 || loading} onClick={() => setSessionPage(value => value - 1)} className="rounded-md border border-[#3D4050] px-3 py-1 disabled:opacity-40">قبلی</button><button type="button" disabled={sessionPage >= Math.ceil(count / 20) || loading} onClick={() => setSessionPage(value => value + 1)} className="rounded-md border border-[#3D4050] px-3 py-1 disabled:opacity-40">بعدی</button></div></footer>}
      </>
      </section>}

      {selected && selectedItem && !itemCreateOpen && <div className="fixed inset-0 z-[75] flex items-center justify-center bg-black/70 p-4">
        <section role="dialog" aria-modal="true" aria-label="جزئیات درمان" className="max-h-[90vh] w-full max-w-2xl space-y-4 overflow-y-auto rounded-2xl border border-[#3D4050] bg-[#242631] p-5">
          <header className="flex items-start justify-between gap-2">
            <div><h4 className="text-lg font-bold">{selectedItem.treatment_name_snapshot}</h4>
              <p className="text-xs text-[#A6A7B8]">{displayDate(selected.session_date)} · {selectedItem.doctor_name || '—'}</p></div>
            <button type="button" disabled={saving} aria-label="بستن جزئیات درمان" onClick={() => {setSelected(null);setSelectedItemId(null);setConsumptionId(null);}} className="p-2"><X size={17}/></button>
          </header>
          {error && <p role="alert" className="text-sm text-rose-500">{error}</p>}
          <dl className="grid gap-3 rounded-xl bg-[var(--surface-2)] p-3 text-sm sm:grid-cols-2">
            <div><dt>مبلغ درمان</dt><dd>{money(selectedItem.treatment_price_snapshot)} ریال</dd></div>
            <div><dt>سهم بیمار</dt><dd>{money(selectedItem.patient_share)} ریال</dd></div>
            <div><dt>سهم بیمه</dt><dd>{money(selectedItem.insurance_share)} ریال</dd></div>
            <div><dt>نام بیمه</dt><dd>{String(selectedItem.insurance_letter_snapshot?.insurer_name || '—')}</dd></div>
            <div><dt>درصد فرانشیز</dt><dd><bdi>{treatmentFranchiseLabel(selectedItem)}</bdi></dd></div>
            <div><dt>دندان</dt><dd><ToothNumberList toothNumbers={selectedItem.tooth_links.map(link => link.fdi_code)} notation={palmer ? 'palmer' : 'fdi'} /></dd></div>
            <div><dt>نوع خدمت</dt><dd>{selectedItem.insurance_only ? 'صرفاً بیمه‌ای' : selectedItem.insurance_alternative_tariff_item_id || selectedItem.insurance_alternative_id ? 'معادل بیمه‌ای' : selectedItem.insurance_referral_id ? 'بیمه‌ای' : 'آزاد'}</dd></div>
          </dl>
          <TreatmentAllocationDetails item={selectedItem} expanded/>
          {selectedItem.note && <p className="whitespace-pre-wrap text-sm">یادداشت: {selectedItem.note}</p>}
          {selected.note && <p className="whitespace-pre-wrap text-sm">یادداشت ثبت قبلی: {selected.note}</p>}
          <div className="flex flex-wrap gap-2 text-sm">

            {canManageVisibility && canEditSelected && <button type="button" disabled={saving} onClick={() => void changeVisibility(selectedItem)} className="rounded-lg border border-[#3D4050] px-3 py-1.5">{selectedItem.hidden_from_reception ? 'نمایش به منشی' : 'مخفی از منشی'}</button>}
            {canConsume && selectedItem.status === 'completed' && !selectedItem.insurance_only && <button type="button" onClick={() => setConsumptionId(selectedItem.id)} className="inline-flex min-h-10 items-center gap-2 rounded-xl border border-[var(--border)] bg-[var(--surface-2)] px-3 py-2 font-semibold text-[var(--text-primary)] hover:bg-[var(--surface-3)]"><PackageMinus size={16} aria-hidden="true"/>ثبت مصرف</button>}
            {canReadHistory && <button type="button" onClick={() => void loadHistory()} className="inline-flex min-h-10 items-center gap-2 rounded-xl border border-[var(--border)] bg-[var(--surface-2)] px-3 py-2 font-semibold text-[var(--text-primary)] hover:bg-[var(--surface-3)]"><History size={16} aria-hidden="true"/>تاریخچهٔ تغییرات درمان</button>}
          </div>
          {canConsume && selectedItem.id === consumptionId && selectedItem.status === 'completed' && !selectedItem.insurance_only && <ApiTreatmentConsumptionForm key={selectedItem.id} treatmentId={selectedItem.id} treatmentName={selectedItem.treatment_name_snapshot} onClose={() => setConsumptionId(null)}/>}
          {historyError && <p role="alert" className="text-sm text-rose-500">{historyError}</p>}
          {history && <section aria-label="سوابق تغییرات درمان" className="space-y-4 rounded-2xl border border-[var(--border)] bg-[var(--surface-1)] p-4">
            <header className="flex items-center gap-3 rounded-xl bg-[var(--surface-2)] p-3">
              <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[var(--surface-3)] text-[var(--primary-text)]"><History size={20} aria-hidden="true"/></span>
              <div className="flex-1"><h5 className="font-bold">سوابق تغییرات درمان</h5><p className="text-xs text-[var(--text-muted)]">{toPersianDigits(history.length)} رویداد ثبت‌شده</p></div>
              <button type="button" aria-label="بستن تاریخچه درمان" className="rounded-lg border border-[var(--border)] p-2 hover:bg-[var(--surface-3)]" onClick={()=>setHistory(null)}><X size={16}/></button>
            </header>
            {history.length ? <ol className="space-y-3 border-s-2 border-[var(--border)] ps-4">
              {[...history].reverse().map((entry,index)=>{
                const type=String(entry.change_type??'');
                const labels:Record<string,string>={created:'ثبت درمان',updated:'ویرایش درمان',status:'تغییر وضعیت'};
                const timestamp=entry.changed_at?new Date(String(entry.changed_at)):null;
                const dateLabel=timestamp&&!Number.isNaN(timestamp.getTime())?new Intl.DateTimeFormat('fa-IR',{timeZone:'Asia/Tehran',dateStyle:'medium',timeStyle:'short',hourCycle:'h23'}).format(timestamp):'—';
                return <li key={String(entry.id??index)} className="relative rounded-xl border border-[var(--border)] bg-[var(--surface-2)] p-3 text-sm">
                  <span aria-hidden="true" className="absolute -start-[22px] top-4 h-2.5 w-2.5 rounded-full bg-[var(--primary-action)]"/>
                  <div className="flex flex-wrap items-center justify-between gap-2"><strong>{labels[type]??(type||'تغییر درمان')}</strong><span className="text-xs text-[var(--text-muted)]">{dateLabel}</span></div>
                  {entry.note ? <p className="mt-2 whitespace-pre-wrap text-[var(--text-secondary)]">{String(entry.note)}</p>:null}
                </li>;
              })}
            </ol>:<p className="rounded-xl bg-[var(--surface-2)] p-4 text-center text-sm text-[var(--text-muted)]">تغییری برای این درمان ثبت نشده است.</p>}
          </section>}
        </section>
      </div>}

    </section>
  );
};
