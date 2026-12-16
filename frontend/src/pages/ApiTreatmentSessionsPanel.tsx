import React, { useCallback, useEffect, useState } from 'react';
import { AlertCircle, CalendarDays, ClipboardList, Loader2, Plus, RefreshCw, X } from 'lucide-react';
import { treatmentsApi, type ApiTreatmentItem, type ApiTreatmentSession, type ApiTreatmentSessionUpdateInput } from '../api/treatments';
import { doctorsApi, type ApiDoctor } from '../api/doctors';
import { insuranceApi, type ApiInsuranceReferral, type ApiTariff, type ApiTariffVersion } from '../api/insurance';
import { toPersianDigits } from '../utils/jalali';

type Props = {
  patientId: string;
  patientName: string;
  canRead: boolean;
  canCreate: boolean;
  canUpdate: boolean;
  canApprove: boolean;
  canReadHistory: boolean;
  canCreateItem: boolean;
  canUseTariffs: boolean;
  canUseReferrals: boolean;
  canUseInsurerTariffItems: boolean;
};

const sessionStatusLabels: Record<ApiTreatmentSession['status'], string> = {
  open: 'باز',
  in_progress: 'در حال انجام',
  completed: 'تکمیل‌شده',
  cancelled: 'لغوشده',
};

const itemStatusLabels: Record<string, string> = {
  planned: 'برنامه‌ریزی‌شده',
  in_progress: 'در حال انجام',
  completed: 'تکمیل‌شده',
  needs_correction: 'نیازمند اصلاح',
  stopped: 'متوقف‌شده',
  cancelled: 'لغوشده',
};

const itemTransitions: Record<ApiTreatmentItem['status'], ApiTreatmentItem['status'][]> = {
  planned: ['in_progress', 'cancelled'],
  in_progress: ['completed', 'needs_correction', 'stopped', 'cancelled'],
  completed: ['needs_correction'],
  needs_correction: ['in_progress', 'completed', 'cancelled'],
  stopped: ['in_progress', 'completed', 'cancelled'],
  cancelled: [],
};

const money = (value: string) => {
  const amount = Number(value);
  return Number.isFinite(amount) ? toPersianDigits(new Intl.NumberFormat('fa-IR').format(amount)) : '—';
};

const todayIso = () => {
  const now = new Date();
  const local = new Date(now.getTime() - now.getTimezoneOffset() * 60000);
  return local.toISOString().slice(0, 10);
};

export const ApiTreatmentSessionsPanel: React.FC<Props> = ({
  patientId, patientName, canRead, canCreate, canUpdate, canApprove, canReadHistory, canCreateItem, canUseTariffs, canUseReferrals, canUseInsurerTariffItems,
}) => {
  const [sessions, setSessions] = useState<ApiTreatmentSession[]>([]);
  const [count, setCount] = useState(0);
  const [sessionPage, setSessionPage] = useState(1);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const [success, setSuccess] = useState('');
  const [createOpen, setCreateOpen] = useState(false);
  const [sessionDate, setSessionDate] = useState(todayIso);
  const [sessionNote, setSessionNote] = useState('');
  const [selected, setSelected] = useState<ApiTreatmentSession | null>(null);
  const [editNote, setEditNote] = useState('');
  const [history, setHistory] = useState<{ session_history: Array<Record<string, unknown>>; item_history: Array<{ treatment_item_id: string; history: Array<Record<string, unknown>> }> } | null>(null);
  const [historyError, setHistoryError] = useState('');
  const [itemCreateOpen, setItemCreateOpen] = useState(false);
  const [doctors, setDoctors] = useState<ApiDoctor[]>([]);
  const [doctorsLoading, setDoctorsLoading] = useState(false);
  const [itemName, setItemName] = useState('');
  const [itemPrice, setItemPrice] = useState('');
  const [itemDoctorId, setItemDoctorId] = useState('');
  const [itemNote, setItemNote] = useState('');
  const [itemMode, setItemMode] = useState<'manual' | 'tariff'>('manual');
  const [tariffs, setTariffs] = useState<ApiTariff[]>([]);
  const [tariffsLoading, setTariffsLoading] = useState(false);
  const [selectedTariffId, setSelectedTariffId] = useState('');
  const [resolvedTariff, setResolvedTariff] = useState<ApiTariffVersion | null>(null);
  const [tariffVersionLoading, setTariffVersionLoading] = useState(false);
  const [tariffError, setTariffError] = useState('');
  const [referrals, setReferrals] = useState<ApiInsuranceReferral[]>([]);
  const [referralsLoading, setReferralsLoading] = useState(false);
  const [selectedReferralId, setSelectedReferralId] = useState('');
  const [confirmReferralCapOverflow, setConfirmReferralCapOverflow] = useState(false);
  const [referralError, setReferralError] = useState('');
  const [insurerTariffItems, setInsurerTariffItems] = useState<Array<{ id: string; code: string; description: string; price_rial: number }>>([]);
  const [insurerTariffLoading, setInsurerTariffLoading] = useState(false);
  const [selectedInsurerTariffItemId, setSelectedInsurerTariffItemId] = useState('');
  const [insurerTariffError, setInsurerTariffError] = useState('');
  const [toothCatalog, setToothCatalog] = useState<Array<{ fdi_code: string; display_code: string; tooth_name: string }>>([]);
  const [toothCatalogLoading, setToothCatalogLoading] = useState(false);
  const [selectedToothCode, setSelectedToothCode] = useState('');
  const [selectedToothCodes, setSelectedToothCodes] = useState<string[]>([]);
  const selectedReferral = referrals.find(referral => referral.id === selectedReferralId);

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
      setError(reason instanceof Error ? reason.message : 'دریافت جلسات درمان ناموفق بود.');
    } finally {
      setLoading(false);
    }
  }, [canRead, patientId, sessionPage]);

  useEffect(() => { void load(); }, [load]);

  useEffect(() => {
    if (!itemCreateOpen) return;
    let active = true;
    setToothCatalogLoading(true);
    treatmentsApi.getToothCatalog()
      .then(result => { if (active) setToothCatalog(result); })
      .catch(reason => {
        if (active) {
          setToothCatalog([]);
          setError(reason instanceof Error ? reason.message : 'دریافت فهرست دندان‌ها ناموفق بود.');
        }
      })
      .finally(() => { if (active) setToothCatalogLoading(false); });
    return () => { active = false; };
  }, [itemCreateOpen]);

  useEffect(() => {
    if (!itemCreateOpen || itemMode !== 'tariff' || !selectedTariffId || !selected) {
      setResolvedTariff(null);
      setTariffVersionLoading(false);
      return;
    }
    let active = true;
    setTariffVersionLoading(true);
    setTariffError('');
    insuranceApi.resolveTariffVersion(selectedTariffId, selected.session_date)
      .then(version => { if (active) setResolvedTariff(version); })
      .catch(reason => {
        if (active) {
          setResolvedTariff(null);
          setTariffError(reason instanceof Error ? reason.message : 'تعرفه در تاریخ جلسه معتبر نیست.');
        }
      })
      .finally(() => { if (active) setTariffVersionLoading(false); });
    return () => { active = false; };
  }, [itemCreateOpen, itemMode, selectedTariffId, selected?.session_date]);

  useEffect(() => {
    if (!itemCreateOpen || itemMode !== 'tariff' || !selectedReferralId || !canUseInsurerTariffItems || !selectedReferral) {
      setInsurerTariffItems([]);
      setSelectedInsurerTariffItemId('');
      setInsurerTariffLoading(false);
      return;
    }
    let active = true;
    setInsurerTariffLoading(true);
    setInsurerTariffError('');
    insuranceApi.listInsurerTariffVersions(selectedReferral.insurer_id)
      .then(result => {
        if (active) {
          const activeVersion = result.results.find(version => version.is_active);
          setInsurerTariffItems(activeVersion?.items ?? []);
          setSelectedInsurerTariffItemId('');
        }
      })
      .catch(reason => {
        if (active) {
          setInsurerTariffItems([]);
          setInsurerTariffError(reason instanceof Error ? reason.message : 'دریافت تعرفه جایگزین بیمه ناموفق بود.');
        }
      })
      .finally(() => { if (active) setInsurerTariffLoading(false); });
    return () => { active = false; };
  }, [itemCreateOpen, itemMode, selectedReferralId, canUseInsurerTariffItems, selectedReferral?.insurer_id]);

  const create = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!canCreate || !sessionDate) return;
    setSaving(true);
    setError('');
    setSuccess('');
    try {
      await treatmentsApi.createSession({
        patient_id: patientId,
        session_date: sessionDate,
        note: sessionNote.trim(),
      });
      setCreateOpen(false);
      setSessionNote('');
      setSuccess('جلسه درمان در سرور ثبت شد.');
      if (sessionPage === 1) await load();
      else setSessionPage(1);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'ثبت جلسه درمان ناموفق بود.');
    } finally {
      setSaving(false);
    }
  };

  const update = async (input: ApiTreatmentSessionUpdateInput) => {
    if (!selected || !canUpdate) return;
    setSaving(true);
    setError('');
    setSuccess('');
    try {
      const updated = await treatmentsApi.updateSession(selected.id, input);
      setSelected(updated);
      setEditNote(updated.note);
      setSessions(current => current.map(item => item.id === updated.id ? updated : item));
      setSuccess('جلسه درمان به‌روزرسانی شد.');
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'به‌روزرسانی جلسه درمان ناموفق بود.');
    } finally {
      setSaving(false);
    }
  };

  const openSession = (session: ApiTreatmentSession) => {
    setSelected(session);
    setEditNote(session.note);
    setHistory(null);
    setHistoryError('');
  };

  const openItemCreate = async () => {
    if (!selected || !canCreateItem || !['open', 'in_progress'].includes(selected.status)) return;
    setItemName('');
    setItemPrice('');
    setItemDoctorId('');
    setItemNote('');
    setItemMode('manual');
    setTariffs([]);
    setSelectedTariffId('');
    setResolvedTariff(null);
    setTariffError('');
    setReferrals([]);
    setSelectedReferralId('');
    setConfirmReferralCapOverflow(false);
    setReferralError('');
    setInsurerTariffItems([]);
    setSelectedInsurerTariffItemId('');
    setInsurerTariffError('');
    setSelectedToothCode('');
    setSelectedToothCodes([]);
    setItemCreateOpen(true);
    setDoctorsLoading(true);
    setTariffsLoading(canUseTariffs);
    setReferralsLoading(canUseReferrals);
    setError('');
    try {
      const result = await doctorsApi.list({ page: 1, page_size: 50 });
      const activeDoctors = result.results.filter(doctor => doctor.is_active);
      setDoctors(activeDoctors);
      setItemDoctorId(activeDoctors[0]?.id ?? '');
      if (activeDoctors.length === 0) setError('پزشک فعالی برای انتخاب در فهرست سرور وجود ندارد.');
    } catch (reason) {
      setDoctors([]);
      setError(reason instanceof Error ? reason.message : 'دریافت فهرست پزشکان ناموفق بود.');
    } finally {
      setDoctorsLoading(false);
    }
    if (canUseTariffs) {
      try {
        const result = await insuranceApi.listTariffs({ page: 1, page_size: 50 });
        setTariffs(result.results);
        setSelectedTariffId(result.results[0]?.id ?? '');
      } catch (reason) {
        setTariffError(reason instanceof Error ? reason.message : 'دریافت فهرست تعرفه‌ها ناموفق بود.');
      } finally {
        setTariffsLoading(false);
      }
    }
    if (canUseReferrals) {
      try {
        const result = await insuranceApi.listPatientReferrals(patientId);
        setReferrals(result.filter(referral => !referral.is_sent && (!referral.expires_at || referral.expires_at >= selected.session_date)));
      } catch (reason) {
        setReferralError(reason instanceof Error ? reason.message : 'دریافت ارجاع‌های بیمه ناموفق بود.');
      } finally {
        setReferralsLoading(false);
      }
    }
  };

  const createItem = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!selected || !canCreateItem || !itemDoctorId || (itemMode === 'manual' && !itemName.trim())) return;
    const normalizedPrice = itemPrice.trim();
    if (itemMode === 'manual' && (!/^\d{1,12}(\.\d{1,2})?$/.test(normalizedPrice) || !Number.isFinite(Number(normalizedPrice)) || Number(normalizedPrice) < 0)) {
      setError('مبلغ خدمت باید یک عدد معتبر و غیرمنفی بر حسب ریال باشد.');
      return;
    }
    if (itemMode === 'tariff' && (!selectedTariffId || !resolvedTariff)) {
      setTariffError('برای تاریخ این جلسه، نسخه معتبر تعرفه را انتخاب کنید.');
      return;
    }
    if (selectedReferralId && itemMode === 'manual' && !/^\d{1,12}$/.test(normalizedPrice)) {
      setError('برای خدمت دارای ارجاع بیمه، مبلغ دستی باید عدد صحیح ریال باشد.');
      return;
    }
    setSaving(true);
    setError('');
    setSuccess('');
    try {
      const commonInput = {
        doctor_id: itemDoctorId,
        note: itemNote.trim(),
        ...(selectedToothCodes.length ? { tooth_links: selectedToothCodes.map(fdi_code => ({ fdi_code })) } : {}),
        ...(selectedReferralId ? {
          insurance_referral_id: selectedReferralId,
          confirm_referral_cap_overflow: confirmReferralCapOverflow,
          ...(itemMode === 'tariff' && selectedInsurerTariffItemId ? { insurance_alternative_tariff_item_id: selectedInsurerTariffItemId } : {}),
        } : {}),
      };
      const created = await treatmentsApi.createItem(selected.id, itemMode === 'tariff'
        ? { ...commonInput, tariff_reference_id: selectedTariffId }
        : { ...commonInput, treatment_name_snapshot: itemName.trim(), treatment_price_snapshot: normalizedPrice });
      setSelected(current => current ? { ...current, items: [...current.items, created] } : current);
      setSessions(current => current.map(item => item.id === selected.id ? { ...item, items: [...item.items, created] } : item));
      setItemCreateOpen(false);
      setSuccess('خدمت به جلسه درمان اضافه شد.');
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'ثبت خدمت درمانی ناموفق بود.');
    } finally {
      setSaving(false);
    }
  };

  const changeItemStatus = async (itemId: string, status: ApiTreatmentItem['status']) => {
    if (!selected || !canUpdate) return;
    setSaving(true);
    setError('');
    setSuccess('');
    try {
      const updated = await treatmentsApi.updateItem(itemId, { status });
      setSelected(current => current ? { ...current, items: current.items.map(item => item.id === updated.id ? updated : item) } : current);
      setSessions(current => current.map(session => session.id === selected.id
        ? { ...session, items: session.items.map(item => item.id === updated.id ? updated : item) }
        : session));
      setSuccess('وضعیت خدمت به‌روزرسانی شد.');
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'تغییر وضعیت خدمت ناموفق بود.');
    } finally {
      setSaving(false);
    }
  };

  const loadHistory = async () => {
    if (!selected || !canReadHistory) return;
    setHistoryError('');
    try {
      setHistory(await treatmentsApi.getSessionHistory(selected.id));
    } catch (reason) {
      setHistoryError(reason instanceof Error ? reason.message : 'دریافت تاریخچه ناموفق بود.');
    }
  };

  const sessionItemsClosed = selected?.items.every(item => ['completed', 'cancelled', 'stopped'].includes(item.status)) ?? false;

  const nextStatuses = selected?.status === 'open'
    ? (['in_progress', ...(sessionItemsClosed ? ['cancelled', ...(canApprove ? ['completed' as const] : [])] : [])] as ApiTreatmentSession['status'][])
    : selected?.status === 'in_progress'
      ? (sessionItemsClosed ? (['cancelled', ...(canApprove ? ['completed' as const] : [])] as ApiTreatmentSession['status'][]) : [])
      : [];

  if (!canRead) {
    return <div role="alert" className="rounded-xl border border-amber-400/30 bg-amber-400/10 p-4 text-xs text-amber-100">برای مشاهده جلسات درمان، مجوزهای patients.read و treatments.read لازم است.</div>;
  }

  return (
    <section className="space-y-3 rounded-xl border border-[#3D4050] bg-[#242631] p-4" dir="rtl">
      <header className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <ClipboardList size={17} className="text-[#59A7F5}" />
          <div>
            <h3 className="text-sm font-bold text-[#F4F3F8]">جلسات درمان</h3>
            <p className="mt-1 text-[11px] text-[#A6A7B8]">{patientName} · {toPersianDigits(count)} جلسه ثبت‌شده</p>
          </div>
        </div>
        <div className="flex gap-2">
          <button type="button" onClick={() => void load()} disabled={loading} className="inline-flex items-center gap-1 rounded-lg border border-[#3D4050] px-3 py-2 text-xs text-[#B9B8C8] disabled:opacity-50"><RefreshCw size={13}/> تازه‌سازی</button>
          {canCreate && <button type="button" onClick={() => { setSessionDate(todayIso()); setSessionNote(''); setCreateOpen(true); }} className="inline-flex items-center gap-1 rounded-lg bg-[#59A7F5] px-3 py-2 text-xs font-bold text-white"><Plus size={13}/> جلسه جدید</button>}
        </div>
      </header>

      {success && <p role="status" className="rounded-lg border border-emerald-400/30 bg-emerald-400/10 p-2 text-xs text-emerald-200">{success}</p>}
      {error && <div role="alert" className="flex items-center gap-2 rounded-lg border border-rose-400/30 bg-rose-400/10 p-2 text-xs text-rose-200"><AlertCircle size={14}/>{error}</div>}

      <div className="space-y-2">
        {loading ? <div className="p-6 text-center text-xs text-[#A6A7B8]"><Loader2 size={17} className="mx-auto animate-spin"/>در حال دریافت جلسات...</div>
          : sessions.length === 0 ? <p className="rounded-lg bg-[#1D1F29] p-4 text-center text-xs text-[#85869A]">برای این بیمار هنوز جلسه درمانی ثبت نشده است.</p>
          : sessions.map(session => <button key={session.id} type="button" onClick={() => openSession(session)} className="flex w-full flex-wrap items-center justify-between gap-3 rounded-lg border border-[#3D4050] bg-[#1D1F29] p-3 text-right hover:border-[#59A7F5]/60">
            <span className="flex items-center gap-2"><CalendarDays size={15} className="text-[#59A7F5]"/><span><strong className="block text-xs text-[#F4F3F8]">{session.session_number}</strong><span className="mt-1 block text-[11px] text-[#A6A7B8]">{toPersianDigits(session.session_date)} · {toPersianDigits(session.items.length)} خدمت</span></span></span>
            <span className="rounded-md bg-[#343644] px-2 py-1 text-[11px] text-[#D4D3DF]">{sessionStatusLabels[session.status]}</span>
          </button>)}
      </div>
      {count > 20 && <footer className="flex items-center justify-between text-[11px] text-[#A6A7B8]"><span>صفحه {toPersianDigits(sessionPage)} از {toPersianDigits(Math.ceil(count / 20))}</span><div className="flex gap-2"><button type="button" disabled={sessionPage <= 1 || loading} onClick={() => setSessionPage(value => value - 1)} className="rounded-md border border-[#3D4050] px-3 py-1 disabled:opacity-40">قبلی</button><button type="button" disabled={sessionPage >= Math.ceil(count / 20) || loading} onClick={() => setSessionPage(value => value + 1)} className="rounded-md border border-[#3D4050] px-3 py-1 disabled:opacity-40">بعدی</button></div></footer>}

      {createOpen && <div className="fixed inset-0 z-[80] flex items-center justify-center bg-black/70 p-4">
        <form onSubmit={create} className="w-full max-w-lg space-y-4 rounded-2xl border border-[#3D4050] bg-[#242631] p-5">
          <div className="flex items-center justify-between"><h4 className="text-sm font-bold text-[#F4F3F8]">ثبت جلسه درمان جدید</h4><button type="button" onClick={() => setCreateOpen(false)} className="p-1 text-[#A6A7B8]"><X size={17}/></button></div>
          <label className="block text-xs text-[#B9B8C8]">تاریخ جلسه<input required type="date" value={sessionDate} onChange={event => setSessionDate(event.target.value)} className="mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-white"/></label>
          <label className="block text-xs text-[#B9B8C8]">یادداشت<textarea value={sessionNote} onChange={event => setSessionNote(event.target.value)} rows={3} maxLength={4000} className="mt-1 w-full rounded-lg border border-[#3D4050] bg-[#171821] p-3 text-sm text-white"/></label>
          <p className="text-[11px] text-[#85869A]">شماره جلسه و سوابق آن به‌صورت خودکار در سرور ایجاد می‌شود.</p>
          <div className="flex justify-end gap-2"><button type="button" onClick={() => setCreateOpen(false)} className="rounded-lg border border-[#3D4050] px-4 py-2 text-xs text-[#B9B8C8]">انصراف</button><button disabled={saving} className="rounded-lg bg-[#59A7F5] px-4 py-2 text-xs font-bold text-white disabled:opacity-50">{saving ? 'در حال ثبت...' : 'ثبت جلسه'}</button></div>
        </form>
      </div>}

      {selected && <div className="fixed inset-0 z-[75] flex items-center justify-center bg-black/70 p-4">
        <section className="max-h-[90vh] w-full max-w-3xl space-y-4 overflow-y-auto rounded-2xl border border-[#3D4050] bg-[#242631] p-5">
          <header className="flex items-center justify-between"><div><h4 className="text-sm font-bold text-[#F4F3F8]">{selected.session_number}</h4><p className="mt-1 text-[11px] text-[#A6A7B8]">{toPersianDigits(selected.session_date)} · {sessionStatusLabels[selected.status]}</p></div><button type="button" onClick={() => setSelected(null)} className="p-2 text-[#A6A7B8]"><X size={17}/></button></header>
          {canUpdate && <div className="space-y-2 rounded-lg bg-[#1D1F29] p-3">
            <label className="block text-xs text-[#B9B8C8]">یادداشت جلسه<textarea value={editNote} onChange={event => setEditNote(event.target.value)} rows={2} maxLength={4000} className="mt-1 w-full rounded-lg border border-[#3D4050] bg-[#171821] p-2 text-sm text-white"/></label>
            <div className="flex flex-wrap justify-end gap-2"><button type="button" disabled={saving || editNote === selected.note} onClick={() => void update({ note: editNote })} className="rounded-lg border border-[#3D4050] px-3 py-2 text-xs text-[#D4D3DF] disabled:opacity-40">ذخیره یادداشت</button>
              {nextStatuses.map(status => <button key={status} type="button" disabled={saving} onClick={() => void update({ status })} className="rounded-lg bg-[#343644] px-3 py-2 text-xs text-[#F4F3F8] disabled:opacity-40">{status === 'in_progress' ? 'شروع جلسه' : status === 'completed' ? 'تکمیل جلسه' : 'لغو جلسه'}</button>)}
            </div>
            {!sessionItemsClosed && <p className="text-[10px] text-[#85869A]">برای بستن جلسه، ابتدا همه خدمات باید تکمیل، لغو یا متوقف شوند.</p>}
            {sessionItemsClosed && !canApprove && <p className="text-[10px] text-[#85869A]">برای تکمیل جلسه، مجوز treatments.approve لازم است.</p>}
          </div>}
          <div><div className="mb-2 flex flex-wrap items-center justify-between gap-2"><h5 className="text-xs font-bold text-[#F4F3F8]">خدمات ثبت‌شده ({toPersianDigits(selected.items.length)})</h5>{canCreateItem && ['open', 'in_progress'].includes(selected.status) && <button type="button" onClick={() => void openItemCreate()} className="rounded-lg bg-[#59A7F5] px-3 py-2 text-[11px] font-bold text-white">ثبت خدمت</button>}</div><p className="mb-2 text-[10px] text-[#85869A]">ثبت خدمت دستی متصل است؛ با مجوزهای مربوطه، تعرفه فعال و ارجاع بیمه نیز قابل انتخاب‌اند. انتخاب خدمت جایگزین از تعرفه بیمه پشتیبانی می‌شود؛ حالت بیمه‌محورِ معاف از سهم بیمار و گردش ارسال ارجاع هنوز در این فرم فعال نیست.</p>
            {selected.items.length ? <div className="space-y-2">{selected.items.map(item => <article key={item.id} className="rounded-lg border border-[#3D4050] bg-[#1D1F29] p-3">
              <div className="flex flex-wrap items-start justify-between gap-2"><strong className="text-xs text-[#F4F3F8]">{item.treatment_name_snapshot}</strong><span className="text-[11px] text-[#B9B8C8]">{itemStatusLabels[item.status] || item.status}</span></div>
              <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-[#A6A7B8]"><span>مبلغ: {money(item.treatment_price_snapshot)} ریال</span><span>سهم بیمار: {money(item.patient_share)} ریال</span><span>سهم بیمه: {money(item.insurance_share)} ریال</span>{item.tooth_links.length > 0 && <span>دندان: {item.tooth_links.map(link => link.fdi_code).join('، ')}</span>}</div>
              {item.note && <p className="mt-2 text-[11px] text-[#85869A]">{item.note}</p>}
              {canUpdate && itemTransitions[item.status].filter(status => status !== 'completed' || canApprove).length > 0 && <div className="mt-2 flex justify-end"><select value="" disabled={saving} onChange={event => { if (event.target.value) void changeItemStatus(item.id, event.target.value as ApiTreatmentItem['status']); }} className="rounded-md border border-[#3D4050] bg-[#171821] px-2 py-1 text-[10px] text-[#D4D3DF]"><option value="" disabled>تغییر وضعیت خدمت</option>{itemTransitions[item.status].filter(status => status !== 'completed' || canApprove).map(status => <option key={status} value={status}>{itemStatusLabels[status]}</option>)}</select></div>}
            </article>)}</div> : <p className="rounded-lg bg-[#1D1F29] p-3 text-xs text-[#85869A]">هنوز خدمتی برای این جلسه ثبت نشده است.</p>}
          </div>
          {itemCreateOpen && <div className="fixed inset-0 z-[90] flex items-center justify-center bg-black/75 p-4">
            <form onSubmit={createItem} className="w-full max-w-lg space-y-3 rounded-2xl border border-[#3D4050] bg-[#242631] p-5">
              <div className="flex items-center justify-between"><h5 className="text-sm font-bold text-[#F4F3F8]">{itemMode === 'tariff' ? 'ثبت خدمت تعرفه‌ای' : 'ثبت خدمت دستی'}</h5><button type="button" onClick={() => setItemCreateOpen(false)} className="p-1 text-[#A6A7B8]"><X size={16}/></button></div>
              <p className="text-[11px] text-[#85869A]">سهم بیمار و سهم بیمه در صورت انتخاب ارجاع، فقط توسط سرور محاسبه می‌شوند؛ در حالت تعرفه‌ای مبلغ نیز از نسخه معتبر تاریخ جلسه دریافت می‌شود.</p>
              {canUseTariffs && <div className="flex gap-2 rounded-lg bg-[#1D1F29] p-1"><button type="button" onClick={() => setItemMode('manual')} className={itemMode === 'manual' ? 'flex-1 rounded-md bg-[#343644] px-3 py-2 text-xs text-white' : 'flex-1 px-3 py-2 text-xs text-[#A6A7B8]'}>خدمت دستی</button><button type="button" onClick={() => setItemMode('tariff')} className={itemMode === 'tariff' ? 'flex-1 rounded-md bg-[#343644] px-3 py-2 text-xs text-white' : 'flex-1 px-3 py-2 text-xs text-[#A6A7B8]'}>خدمت تعرفه‌ای</button></div>}
              {itemMode === 'manual' ? <>
                <label className="block text-xs text-[#B9B8C8]">عنوان خدمت *<input required maxLength={250} value={itemName} onChange={event => setItemName(event.target.value)} className="mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-white"/></label>
                <label className="block text-xs text-[#B9B8C8]">مبلغ خدمت (ریال) *<input required type="number" min="0" step="0.01" value={itemPrice} onChange={event => setItemPrice(event.target.value)} className="mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-white"/></label>
              </> : <>
                <label className="block text-xs text-[#B9B8C8]">تعرفه فعال *<select required value={selectedTariffId} onChange={event => { setSelectedTariffId(event.target.value); setResolvedTariff(null); }} disabled={tariffsLoading || tariffs.length === 0} className="mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-white"><option value="">انتخاب تعرفه</option>{tariffs.map(tariff => <option key={tariff.id} value={tariff.id}>{tariff.code} · {tariff.name}</option>)}</select>{tariffsLoading && <span className="mt-1 block text-[10px]">در حال دریافت تعرفه‌ها...</span>}</label>
                {tariffVersionLoading && <p className="text-[11px] text-[#A6A7B8]">در حال بررسی نسخه معتبر برای تاریخ جلسه...</p>}
                {resolvedTariff && <p className="rounded-lg bg-[#1D1F29] p-3 text-xs text-[#D4D3DF]">نسخه {toPersianDigits(resolvedTariff.version_number)} · مبلغ مصوب: {money(String(resolvedTariff.price_rial))} ریال · اعتبار از {toPersianDigits(resolvedTariff.valid_from)}{resolvedTariff.valid_to ? ' تا ' + toPersianDigits(resolvedTariff.valid_to) : ''}</p>}
                {tariffError && <p role="alert" className="text-[11px] text-rose-200">{tariffError}</p>}
                {!tariffsLoading && tariffs.length === 0 && <p className="text-[11px] text-[#85869A]">تعرفه فعالی در سرور پیدا نشد.</p>}
              </>}
              <label className="block text-xs text-[#B9B8C8]">پزشک مسئول *<select required value={itemDoctorId} onChange={event => setItemDoctorId(event.target.value)} disabled={doctorsLoading || doctors.length === 0} className="mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-white"><option value="">انتخاب پزشک</option>{doctors.map(doctor => <option key={doctor.id} value={doctor.id}>{doctor.first_name} {doctor.last_name}{doctor.specialty ? ' · ' + doctor.specialty : ''}</option>)}</select>{doctorsLoading && <span className="mt-1 block text-[10px]">در حال دریافت فهرست پزشکان...</span>}</label>
              {!doctorsLoading && doctors.length === 0 && <p role="alert" className="rounded-lg bg-rose-400/10 p-2 text-[11px] text-rose-200">فهرست پزشکان فعال دریافت نشد یا پزشک فعالی در دسترس نیست؛ ثبت خدمت ممکن نیست.</p>}
              {canUseReferrals && selectedReferralId && itemMode === 'tariff' && canUseInsurerTariffItems && <label className="block rounded-lg border border-[#3D4050] bg-[#1D1F29] p-3 text-xs text-[#B9B8C8]">خدمت جایگزین از تعرفه بیمه (اختیاری)<select value={selectedInsurerTariffItemId} onChange={event => setSelectedInsurerTariffItemId(event.target.value)} disabled={insurerTariffLoading || insurerTariffItems.length === 0} className="mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-white"><option value="">استفاده از تعرفه کلینیک</option>{insurerTariffItems.map(item => <option key={item.id} value={item.id}>{item.code} · {item.description} · {money(String(item.price_rial))} ریال</option>)}</select>{insurerTariffLoading && <span className="mt-1 block text-[10px]">در حال دریافت تعرفه فعال بیمه...</span>}{insurerTariffError && <span role="alert" className="mt-1 block text-[10px] text-rose-200">{insurerTariffError}</span>}{!insurerTariffLoading && insurerTariffItems.length === 0 && !insurerTariffError && <span className="mt-1 block text-[10px] text-[#85869A]">نسخه فعال یا خدمت جایگزین بیمه‌ای موجود نیست؛ تعرفه کلینیک استفاده می‌شود.</span>}</label>}
              <div className="space-y-2 rounded-lg border border-[#3D4050] bg-[#1D1F29] p-3">
                <label className="block text-xs text-[#B9B8C8]">دندان‌های مرتبط با این خدمت (اختیاری)
                  <div className="mt-1 flex gap-2">
                    <select aria-label="انتخاب دندان" value={selectedToothCode} onChange={event => setSelectedToothCode(event.target.value)} disabled={toothCatalogLoading || toothCatalog.length === 0} className="h-10 min-w-0 flex-1 rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-white">
                      <option value="">انتخاب دندان</option>
                      {toothCatalog.filter(tooth => !selectedToothCodes.includes(tooth.fdi_code)).map(tooth => <option key={tooth.fdi_code} value={tooth.fdi_code}>{tooth.display_code} · {tooth.tooth_name}</option>)}
                    </select>
                    <button type="button" disabled={!selectedToothCode} onClick={() => { setSelectedToothCodes(current => current.includes(selectedToothCode) ? current : [...current, selectedToothCode]); setSelectedToothCode(''); }} className="rounded-lg border border-[#3D4050] px-3 text-xs text-[#B9B8C8] disabled:opacity-40">افزودن دندان</button>
                  </div>
                </label>
                {toothCatalogLoading && <p className="text-[10px] text-[#A6A7B8]">در حال دریافت فهرست دندان‌ها...</p>}
                {!toothCatalogLoading && toothCatalog.length === 0 && <p role="alert" className="text-[10px] text-rose-200">فهرست دندان‌ها دریافت نشد؛ خدمت بدون اتصال دندان ثبت خواهد شد.</p>}
                {selectedToothCodes.length > 0 && <ul className="flex flex-wrap gap-2">{selectedToothCodes.map(code => { const tooth = toothCatalog.find(item => item.fdi_code === code); return <li key={code} className="inline-flex items-center gap-2 rounded-md bg-[#343644] px-2 py-1 text-[11px] text-[#D4D3DF]"><span>{tooth?.display_code ?? code} · {tooth?.tooth_name ?? 'دندان'}</span><button type="button" aria-label={`حذف دندان ${code}`} onClick={() => setSelectedToothCodes(current => current.filter(value => value !== code))} className="text-[#F3A5A5]">×</button></li>; })}</ul>}
              </div>
              {canUseReferrals && <div className="space-y-2 rounded-lg border border-[#3D4050] bg-[#1D1F29] p-3">
                <label className="block text-xs text-[#B9B8C8]">ارجاع بیمه (اختیاری)<select value={selectedReferralId} onChange={event => { setSelectedReferralId(event.target.value); setConfirmReferralCapOverflow(false); }} disabled={referralsLoading} className="mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-white"><option value="">بدون ارجاع بیمه</option>{referrals.map(referral => <option key={referral.id} value={referral.id}>{referral.insurer_name} · {referral.referral_number}{referral.policy_number ? ' · ' + referral.policy_number : ''}</option>)}</select>{referralsLoading && <span className="mt-1 block text-[10px]">در حال دریافت ارجاع‌های بیمار...</span>}</label>
                {!referralsLoading && referrals.length === 0 && <p className="text-[10px] text-[#85869A]">ارجاع بیمه قابل استفاده‌ای برای این بیمار و تاریخ جلسه پیدا نشد.</p>}
                {referralError && <p role="alert" className="text-[10px] text-rose-200">{referralError}</p>}
                {selectedReferral && <div className="space-y-1 text-[10px] text-[#B9B8C8]"><p>سقف اولیه: {money(String(selectedReferral.cap_amount_rial))} ریال · مانده اعلام‌شده سرور: {money(String(selectedReferral.remaining_cap_rial))} ریال</p><p>فرانشیز: {toPersianDigits(selectedReferral.franchise_percent)}٪ · انقضا: {selectedReferral.expires_at ? toPersianDigits(selectedReferral.expires_at) : 'طبق قرارداد'}</p><label className="flex items-start gap-2 pt-1"><input type="checkbox" checked={confirmReferralCapOverflow} onChange={event => setConfirmReferralCapOverflow(event.target.checked)} className="mt-0.5"/><span>در صورت کافی نبودن سقف ارجاع، ثبت خدمت با انتقال مازاد به سهم بیمار را تأیید می‌کنم.</span></label></div>}
              </div>}
              <label className="block text-xs text-[#B9B8C8]">یادداشت<textarea value={itemNote} onChange={event => setItemNote(event.target.value)} rows={2} maxLength={4000} className="mt-1 w-full rounded-lg border border-[#3D4050] bg-[#171821] p-2 text-sm text-white"/></label>
              <div className="flex justify-end gap-2"><button type="button" onClick={() => setItemCreateOpen(false)} className="rounded-lg border border-[#3D4050] px-3 py-2 text-xs text-[#B9B8C8]">انصراف</button><button disabled={saving || doctorsLoading || !itemDoctorId || referralsLoading || insurerTariffLoading || (itemMode === 'tariff' && (tariffsLoading || tariffVersionLoading || !resolvedTariff || !selectedTariffId))} className="rounded-lg bg-[#59A7F5] px-4 py-2 text-xs font-bold text-white disabled:opacity-40">{saving ? 'در حال ثبت...' : 'ثبت خدمت در سرور'}</button></div>
            </form>
          </div>}
          {canReadHistory && <div className="border-t border-[#3D4050] pt-3"><button type="button" onClick={() => void loadHistory()} className="text-xs text-[#59A7F5]">دریافت تاریخچه تغییرات جلسه</button>
            {historyError && <p role="alert" className="mt-2 text-xs text-rose-300">{historyError}</p>}
            {history && <div className="mt-2 space-y-2 text-[11px] text-[#B9B8C8]"><p>تغییرات جلسه: {toPersianDigits(history.session_history.length)}</p>{history.session_history.map((entry, index) => <p key={String(entry.id ?? index)}>{String(entry.changed_at ?? '')} · {String(entry.change_type ?? '')} · {String(entry.note ?? '')}</p>)}<p>گروه‌های تاریخچه خدمات: {toPersianDigits(history.item_history.length)}</p></div>}
          </div>}
          <div className="flex justify-end"><button type="button" onClick={() => setSelected(null)} className="rounded-lg border border-[#3D4050] px-4 py-2 text-xs text-[#B9B8C8]">بستن</button></div>
        </section>
      </div>}
    </section>
  );
};
