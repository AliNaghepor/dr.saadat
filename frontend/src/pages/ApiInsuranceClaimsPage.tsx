import { formatApiError } from '../api/client';
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { AlertCircle, CheckCircle2, Loader2, Plus, RefreshCw, ShieldCheck, X } from 'lucide-react';
import { insuranceApi, insuranceClaimsApi, type ApiInsuranceClaimBatch, type ApiInsuranceClaimLine, type ApiInsuranceReceipt, type ApiInsurer } from '../api/insurance';
import { patientsApi, type ApiPatient } from '../api/patients';
import { toPersianDigits, formatRial } from '../utils/jalali';
import { useClinic } from '../context/ClinicContext';

type Section = 'claims' | 'receipts';
type AllocationLine = ApiInsuranceClaimLine & { batch_number: string; insurer_name: string };
const todayIso = () => { const now = new Date(); return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`; };
const dateLabel = (value: string) => {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : toPersianDigits(date.toLocaleDateString('fa-IR'));
};
const dateTimeLabel = (value: string) => {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : toPersianDigits(date.toLocaleString('fa-IR'));
};
const batchStatus: Record<string, string> = {
  submitted: 'ارسال‌شده', partially_reviewed: 'بررسی ناقص', reviewed: 'بررسی‌شده',
  partially_paid: 'پرداخت ناقص', paid: 'تسویه‌شده',
};
const lineStatus: Record<string, string> = {
  submitted: 'در انتظار بررسی', approved: 'تأییدشده', partially_approved: 'تأیید جزئی',
  rejected: 'ردشده', partially_paid: 'پرداخت جزئی', paid: 'پرداخت‌شده',
};

export const ApiInsuranceClaimsPage: React.FC = () => {
  const { currentUser } = useClinic();
  const grants = currentUser?.apiPermissionCodes ?? [];
  const patientsRead = grants.includes('patients.read');
  const insurersRead = grants.includes('insurance.insurers.read');
  const referralsRead = grants.includes('insurance.referrals.read');
  const claimsRead = grants.includes('insurance.claims.read') && patientsRead;
  const claimsCreate = grants.includes('insurance.claims.create') && patientsRead && referralsRead && insurersRead;
  const claimsReview = grants.includes('insurance.claims.review') && patientsRead;
  const receiptsRead = grants.includes('insurance.receipts.read') && patientsRead;
  const receiptsCreate = grants.includes('insurance.receipts.create') && patientsRead && insurersRead && claimsRead;

  const sections = useMemo(() => ([
    ...(claimsRead || claimsCreate ? [{ id: 'claims' as const, label: 'صورت‌حساب‌های بیمه' }] : []),
    ...(receiptsRead || receiptsCreate ? [{ id: 'receipts' as const, label: 'دریافت‌های بیمه' }] : []),
  ]), [claimsRead, claimsCreate, receiptsRead, receiptsCreate]);
  const [section, setSection] = useState<Section>(sections[0]?.id ?? 'claims');
  const [insurers, setInsurers] = useState<ApiInsurer[]>([]);
  const [insurersLoading, setInsurersLoading] = useState(false);
  const [selectedInsurerId, setSelectedInsurerId] = useState('');
  const [batches, setBatches] = useState<ApiInsuranceClaimBatch[]>([]);
  const [receipts, setReceipts] = useState<ApiInsuranceReceipt[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [page, setPage] = useState(1);
  const [count, setCount] = useState(0);
  const [hasNext, setHasNext] = useState(false);
  const [statusFilter, setStatusFilter] = useState('');
  const [receivedDate, setReceivedDate] = useState('');
  const [patientQuery, setPatientQuery] = useState('');
  const [patientResults, setPatientResults] = useState<ApiPatient[]>([]);
  const [patientSearchLoading, setPatientSearchLoading] = useState(false);
  const [selectedPatient, setSelectedPatient] = useState<ApiPatient | null>(null);
  const [referrals, setReferrals] = useState<Awaited<ReturnType<typeof insuranceApi.listPatientReferrals>>>([]);
  const [referralsLoading, setReferralsLoading] = useState(false);
  const [selectedReferralIds, setSelectedReferralIds] = useState<string[]>([]);
  const [claimNote, setClaimNote] = useState('');
  const [claimSaving, setClaimSaving] = useState(false);
  const [formError, setFormError] = useState('');
  const [reviewLine, setReviewLine] = useState<{ batchId: string; line: ApiInsuranceClaimLine } | null>(null);
  const [approvedAmount, setApprovedAmount] = useState('');
  const [rejectionReason, setRejectionReason] = useState('');
  const [reviewNote, setReviewNote] = useState('');
  const [reviewSaving, setReviewSaving] = useState(false);
  const [receiptModal, setReceiptModal] = useState(false);
  const [receiptNumber, setReceiptNumber] = useState('');
  const [receiptDate, setReceiptDate] = useState(todayIso);
  const [receiptAmount, setReceiptAmount] = useState('');
  const [receiptReference, setReceiptReference] = useState('');
  const [receiptNote, setReceiptNote] = useState('');
  const [allocationLines, setAllocationLines] = useState<AllocationLine[]>([]);
  const [allocationValues, setAllocationValues] = useState<Record<string, string>>({});
  const [allocationLoading, setAllocationLoading] = useState(false);
  const [receiptSaving, setReceiptSaving] = useState(false);

  const loadInsurers = useCallback(async () => {
    if (!insurersRead) return;
    setInsurersLoading(true);
    try {
      const result = await insuranceClaimsApi.listInsurers();
      setInsurers(result.results.filter(item => item.is_active));
    } catch (reason) {
      setError(formatApiError(reason, 'دریافت فهرست بیمه‌گران ناموفق بود.'));
    } finally { setInsurersLoading(false); }
  }, [insurersRead]);

  const loadBatches = useCallback(async () => {
    if (!claimsRead) { setBatches([]); return; }
    setLoading(true);
    setError('');
    try {
      const result = await insuranceClaimsApi.listClaimBatches({
        insurer_id: selectedInsurerId || undefined,
        status: statusFilter || undefined,
        page,
        page_size: 20,
      });
      setBatches(result.results);
      setCount(result.count);
      setHasNext(Boolean(result.next));
    } catch (reason) {
      setBatches([]);
      setCount(0);
      setHasNext(false);
      setError(formatApiError(reason, 'دریافت صورت‌حساب‌های بیمه ناموفق بود.'));
    } finally { setLoading(false); }
  }, [claimsRead, selectedInsurerId, statusFilter, page]);

  const loadReceipts = useCallback(async () => {
    if (!receiptsRead) { setReceipts([]); return; }
    setLoading(true);
    setError('');
    try {
      const result = await insuranceClaimsApi.listReceipts({
        insurer_id: selectedInsurerId || undefined,
        received_date: receivedDate || undefined,
        page,
        page_size: 20,
      });
      setReceipts(result.results);
      setCount(result.count);
      setHasNext(Boolean(result.next));
    } catch (reason) {
      setReceipts([]);
      setCount(0);
      setHasNext(false);
      setError(formatApiError(reason, 'دریافت رسیدهای بیمه ناموفق بود.'));
    } finally { setLoading(false); }
  }, [receiptsRead, selectedInsurerId, receivedDate, page]);

  useEffect(() => { void loadInsurers(); }, [loadInsurers]);
  useEffect(() => { if (section === 'claims') void loadBatches(); }, [section, loadBatches]);
  useEffect(() => { if (section === 'receipts') void loadReceipts(); }, [section, loadReceipts]);

  const selectedReferrals = referrals.filter(item => item.is_sent && item.insurer_id === selectedInsurerId);
  const canCreateClaimNow = claimsCreate && Boolean(selectedInsurerId) && Boolean(selectedPatient) && selectedReferralIds.length > 0 && selectedReferralIds.length <= 100;
  const pageCount = Math.max(1, Math.ceil(count / 20));

  const searchPatients = async () => {
    setFormError('');
    if (!patientsRead) { setFormError('برای جستجوی بیمار مجوز patients.read لازم است.'); return; }
    if (patientQuery.trim().length < 2) { setFormError('حداقل دو نویسه از نام یا شماره پرونده را وارد کنید.'); return; }
    setSelectedPatient(null);
    setReferrals([]);
    setSelectedReferralIds([]);
    setPatientSearchLoading(true);
    try {
      const result = await patientsApi.list({ q: patientQuery.trim(), page: 1, page_size: 10, ordering: 'file_number' });
      setPatientResults(result.results);
      if (result.results.length === 0) setFormError('بیماری با این عبارت پیدا نشد.');
    } catch (reason) {
      setFormError(formatApiError(reason, 'جستجوی بیمار ناموفق بود.'));
      setPatientResults([]);
    } finally { setPatientSearchLoading(false); }
  };

  const selectPatient = async (patient: ApiPatient) => {
    setSelectedPatient(patient);
    setPatientResults([]);
    setSelectedReferralIds([]);
    setReferrals([]);
    setFormError('');
    if (!referralsRead) return;
    setReferralsLoading(true);
    try {
      const result = await insuranceApi.listPatientReferrals(patient.id);
      setReferrals(result.filter(item => item.is_sent));
    } catch (reason) {
      setFormError(formatApiError(reason, 'دریافت ارجاع‌های بیمار ناموفق بود.'));
    } finally { setReferralsLoading(false); }
  };

  const toggleReferral = (referralId: string, checked: boolean) => {
    if (checked && !selectedReferralIds.includes(referralId) && selectedReferralIds.length >= 100) {
      setFormError('در هر صورت‌حساب حداکثر ۱۰۰ ارجاع قابل انتخاب است.');
      return;
    }
    setSelectedReferralIds(previous => checked
      ? (previous.includes(referralId) ? previous : [...previous, referralId])
      : previous.filter(id => id !== referralId));
  };

  const createClaimBatch = async (event: React.FormEvent) => {
    event.preventDefault();
    setFormError('');
    if (!canCreateClaimNow) { setFormError('بیمه‌گر، بیمار و حداقل یک ارجاع ارسال‌شده را انتخاب کنید.'); return; }
    setClaimSaving(true);
    try {
      await insuranceClaimsApi.createClaimBatch({
        insurer_id: selectedInsurerId,
        referral_ids: selectedReferralIds,
        note: claimNote.trim(),
      });
      setNotice('صورت‌حساب بیمه در سرور ایجاد و ارسال شد. اقلام واجد شرایط توسط بک‌اند انتخاب شدند.');
      setSelectedReferralIds([]);
      setClaimNote('');
      setSelectedPatient(null);
      setReferrals([]);
      setPatientQuery('');
      const reloadCurrentPage = page === 1;
      setPage(1);
      if (reloadCurrentPage) await loadBatches();
    } catch (reason) {
      setFormError(formatApiError(reason, 'ایجاد صورت‌حساب بیمه ناموفق بود.'));
    } finally { setClaimSaving(false); }
  };

  const openReview = (batchId: string, line: ApiInsuranceClaimLine) => {
    setReviewLine({ batchId, line });
    setApprovedAmount('');
    setRejectionReason('');
    setReviewNote('');
    setFormError('');
  };

  const submitReview = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!reviewLine) return;
    const approved = Number(approvedAmount);
    const rejected = reviewLine.line.claimed_amount_rial - approved;
    if (approvedAmount.trim() === '' || !Number.isSafeInteger(approved) || approved < 0 || approved > reviewLine.line.claimed_amount_rial) {
      setFormError('مبلغ تأیید باید عدد صحیح بین صفر و مبلغ مطالبه باشد.');
      return;
    }
    if (rejected > 0 && rejectionReason.trim().length === 0) {
      setFormError('برای مبلغ ردشده، دلیل رد الزامی است.');
      return;
    }
    setReviewSaving(true);
    setFormError('');
    try {
      await insuranceClaimsApi.reviewClaimBatch(reviewLine.batchId, {
        decisions: [{
          claim_line_id: reviewLine.line.id,
          approved_amount_rial: approved,
          rejected_amount_rial: rejected,
          rejection_reason: rejectionReason.trim(),
          note: reviewNote.trim(),
        }],
      });
      setReviewLine(null);
      setNotice('نتیجه بررسی ردیف مطالبه در سرور ثبت شد.');
      await loadBatches();
    } catch (reason) {
      setFormError(formatApiError(reason, 'ثبت نتیجه بررسی ناموفق بود.'));
    } finally { setReviewSaving(false); }
  };

  const openReceiptModal = async () => {
    setFormError('');
    if (!selectedInsurerId) { setFormError('ابتدا بیمه‌گر را انتخاب کنید.'); return; }
    if (!claimsRead) { setFormError('برای تخصیص رسید، مجوز مشاهده صورت‌حساب‌ها لازم است.'); return; }
    setReceiptModal(true);
    setAllocationLoading(true);
    setAllocationLines([]);
    setAllocationValues({});
    try {
      const result = await insuranceClaimsApi.listClaimBatches({ insurer_id: selectedInsurerId, page: 1, page_size: 50 });
      const lines = result.results.flatMap(batch => batch.lines
        .filter(line => line.approved_amount_rial > line.received_amount_rial)
        .map(line => ({ ...line, batch_number: batch.batch_number, insurer_name: batch.insurer_name })));
      setAllocationLines(lines);
      if (result.count > result.results.length) {
        setFormError('فقط ۵۰ صورت‌حساب اول برای انتخاب تخصیص بارگذاری شد؛ برای موارد قدیمی‌تر ابتدا فیلترهای فهرست صورت‌حساب را محدود کنید.');
      }
    } catch (reason) {
      setFormError(formatApiError(reason, 'دریافت ردیف‌های قابل تخصیص ناموفق بود.'));
    } finally { setAllocationLoading(false); }
  };

  const submitReceipt = async (event: React.FormEvent) => {
    event.preventDefault();
    setFormError('');
    const amount = Number(receiptAmount);
    const enteredAllocations = Object.entries(allocationValues).filter(([, raw]) => raw.trim() !== '');
    const allocations = enteredAllocations.map(([claim_line_id, raw]) => ({ claim_line_id, amount_rial: Number(raw) }));
    const allocationTotal = allocations.reduce((sum, item) => sum + item.amount_rial, 0);
    if (!selectedInsurerId || !receiptNumber.trim() || !receiptDate || !Number.isSafeInteger(amount) || amount <= 0) {
      setFormError('بیمه‌گر، شماره رسید، تاریخ و مبلغ صحیح و مثبت الزامی است.');
      return;
    }
    if (allocations.length === 0 || allocations.some(item => !Number.isSafeInteger(item.amount_rial) || item.amount_rial <= 0)) {
      setFormError('حداقل یک تخصیص با مبلغ صحیح و مثبت انتخاب کنید.');
      return;
    }
    if (allocationTotal > amount) { setFormError('مجموع تخصیص‌ها نمی‌تواند از مبلغ رسید بیشتر باشد.'); return; }
    for (const allocation of allocations) {
      const line = allocationLines.find(item => item.id === allocation.claim_line_id);
      if (!line || allocation.amount_rial > line.approved_amount_rial - line.received_amount_rial) {
        setFormError('مبلغ تخصیص از مانده تأییدشده یکی از ردیف‌ها بیشتر است.');
        return;
      }
    }
    setReceiptSaving(true);
    try {
      await insuranceClaimsApi.createReceipt({
        insurer_id: selectedInsurerId,
        receipt_number: receiptNumber.trim(),
        received_date: receiptDate,
        amount_rial: amount,
        reference: receiptReference.trim(),
        note: receiptNote.trim(),
        allocations,
      });
      setReceiptModal(false);
      setNotice('رسید بیمه ثبت و تخصیص‌ها در سرور اعمال شد.');
      setReceiptNumber(''); setReceiptAmount(''); setReceiptReference(''); setReceiptNote('');
      const reloadCurrentPage = page === 1;
      setPage(1);
      if (reloadCurrentPage) await loadReceipts();
    } catch (reason) {
      setFormError(formatApiError(reason, 'ثبت رسید بیمه ناموفق بود.'));
    } finally { setReceiptSaving(false); }
  };

  const fieldClass = 'mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-[#F4F3F8]';
  const tabClass = (active: boolean) => `rounded-lg px-4 py-2 text-xs font-bold ${active ? 'bg-[#59A7F5] text-white' : 'border border-[#3D4050] text-[#B9B8C8]'}`;
  const money = (value: number) => `${formatRial(value)} ریال`;

  if (sections.length === 0) return <div role="alert" className="rounded-2xl border border-amber-400/30 bg-amber-400/10 p-6 text-sm text-amber-100">مجوزهای لازم برای مشاهده یا مدیریت صورت‌حساب‌ها و رسیدهای بیمه برای این حساب فعال نیست.</div>;

  return (
    <section className="space-y-5" dir="rtl">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div><h2 className="text-lg font-bold text-[#F4F3F8]">صورت‌حساب‌ها و دریافت‌های بیمه</h2><p className="mt-1 text-xs text-[#A6A7B8]">ارسال مطالبه، بررسی ردیف‌ها و تخصیص رسید بیمه مستقیماً در سرور ثبت می‌شود؛ همه مبالغ به ریال هستند.</p></div>
        <span className="inline-flex items-center gap-2 rounded-lg border border-emerald-400/30 bg-emerald-400/10 px-3 py-2 text-xs text-emerald-200"><ShieldCheck size={15}/> متصل به Django</span>
      </header>

      <nav className="flex flex-wrap gap-2">{sections.map(item => <button key={item.id} type="button" onClick={() => { setSection(item.id); setPage(1); setError(''); }} className={tabClass(section === item.id)}>{item.label}</button>)}</nav>

      <div className="flex flex-wrap items-end gap-3 rounded-xl border border-[#3D4050] bg-[#242631] p-3">
        <label className="min-w-[220px] flex-1 text-xs text-[#B9B8C8]">بیمه‌گر<select value={selectedInsurerId} onChange={event => { setSelectedInsurerId(event.target.value); setPage(1); setSelectedReferralIds([]); }} className={fieldClass}><option value="">همه بیمه‌گران</option>{insurers.map(insurer => <option key={insurer.id} value={insurer.id}>{insurer.code} · {insurer.name}</option>)}</select></label>
        {section === 'claims' && <label className="min-w-[180px] flex-1 text-xs text-[#B9B8C8]">وضعیت<select value={statusFilter} onChange={event => { setStatusFilter(event.target.value); setPage(1); }} className={fieldClass}><option value="">همه وضعیت‌ها</option><option value="submitted">ارسال‌شده</option><option value="partially_reviewed">بررسی ناقص</option><option value="reviewed">بررسی‌شده</option><option value="partially_paid">پرداخت ناقص</option><option value="paid">تسویه‌شده</option></select></label>}
        {section === 'receipts' && <label className="min-w-[180px] flex-1 text-xs text-[#B9B8C8]">تاریخ دریافت<input type="date" value={receivedDate} onChange={event => { setReceivedDate(event.target.value); setPage(1); }} className={fieldClass}/></label>}
        <button type="button" onClick={() => section === 'claims' ? void loadBatches() : void loadReceipts()} disabled={loading} className="inline-flex h-10 items-center gap-2 rounded-lg bg-[#343644] px-4 text-xs font-bold text-white disabled:opacity-50"><RefreshCw size={14} className={loading ? 'animate-spin' : ''}/> به‌روزرسانی</button>
      </div>

      {notice && <div role="status" className="flex items-center gap-2 rounded-lg border border-emerald-400/30 bg-emerald-400/10 p-3 text-xs text-emerald-200"><CheckCircle2 size={15}/>{notice}</div>}
      {error && <div role="alert" className="flex items-start gap-2 rounded-lg border border-rose-400/30 bg-rose-400/10 p-3 text-xs text-rose-200"><AlertCircle size={15}/>{error}</div>}
      {insurersLoading && <p role="status" className="text-xs text-[#A6A7B8]">در حال دریافت فهرست بیمه‌گران...</p>}
      {insurersRead && insurers.length === 0 && !insurersLoading && <p className="rounded-lg border border-amber-400/30 bg-amber-400/10 p-3 text-xs text-amber-100">بیمه‌گر فعالی برای انتخاب دریافت نشد.</p>}
      {!insurersRead && <p className="rounded-lg border border-amber-400/30 bg-amber-400/10 p-3 text-xs text-amber-100">برای انتخاب بیمه‌گر و ایجاد اسناد جدید، مجوز insurance.insurers.read لازم است.</p>}
      {loading && <div role="status" className="flex items-center gap-2 rounded-lg border border-[#3D4050] bg-[#242631] p-4 text-xs text-[#B9B8C8]"><Loader2 size={15} className="animate-spin"/>در حال دریافت اطلاعات...</div>}

      {!loading && section === 'claims' && <div className="space-y-4">
        {claimsCreate && <form onSubmit={createClaimBatch} className="space-y-3 rounded-xl border border-[#3D4050] bg-[#242631] p-4">
          <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="text-sm font-bold text-[#F4F3F8]">ایجاد صورت‌حساب از ارجاع‌های ارسال‌شده</h3><span className="text-[10px] text-[#85869A]">بک‌اند فقط خدمات تکمیل‌شده با سهم بیمه مثبت را انتخاب می‌کند.</span></div>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-[1fr_auto]"><input value={patientQuery} onChange={event => setPatientQuery(event.target.value)} placeholder="جستجوی بیمار با نام یا شماره پرونده" className={fieldClass}/><button type="button" onClick={() => void searchPatients()} disabled={patientSearchLoading} className="rounded-lg bg-[#343644] px-4 text-xs text-white">{patientSearchLoading ? 'در حال جستجو...' : 'جستجوی بیمار'}</button></div>
          {patientResults.length > 0 && <div className="space-y-1 rounded-lg bg-[#1D1F29] p-2">{patientResults.map(patient => <button key={patient.id} type="button" onClick={() => void selectPatient(patient)} className="flex w-full items-center justify-between rounded-md px-3 py-2 text-right text-xs text-[#D4D3DF] hover:bg-[#343644]"><span>{patient.first_name} {patient.last_name}</span><span className="text-[#85869A]">پرونده {toPersianDigits(patient.file_number)}</span></button>)}</div>}
          {selectedPatient && <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[#3D4050] bg-[#1D1F29] p-3 text-xs"><span>بیمار انتخاب‌شده: <strong>{selectedPatient.first_name} {selectedPatient.last_name}</strong> · پرونده {toPersianDigits(selectedPatient.file_number)}</span><button type="button" onClick={() => { setSelectedPatient(null); setReferrals([]); setSelectedReferralIds([]); }} className="text-[#A6A7B8]">تغییر بیمار</button></div>}
          {selectedPatient && referralsLoading && <p className="text-xs text-[#A6A7B8]">در حال دریافت ارجاع‌های بیمار...</p>}
          {selectedPatient && !referralsRead && <p className="text-xs text-amber-200">مجوز insurance.referrals.read برای انتخاب ارجاع لازم است.</p>}
          {selectedPatient && !referralsLoading && referralsRead && <div className="space-y-2"><p className="text-xs text-[#B9B8C8]">ارجاع‌های ارسال‌شده متعلق به بیمه‌گر انتخابی</p>{selectedReferrals.length === 0 ? <p className="text-xs text-[#85869A]">ارجاع ارسال‌شده‌ای برای این بیمار و بیمه‌گر وجود ندارد.</p> : selectedReferrals.map(referral => <label key={referral.id} className="flex items-center gap-2 rounded-lg border border-[#3D4050] bg-[#1D1F29] p-3 text-xs"><input type="checkbox" checked={selectedReferralIds.includes(referral.id)} onChange={event => toggleReferral(referral.id, event.target.checked)}/><span className="flex-1">{referral.referral_number} · {referral.insurer_name}</span><span className="text-[#A6A7B8]">مانده سقف {money(referral.remaining_cap_rial)}</span></label>)}</div>}
          <label className="block text-xs text-[#B9B8C8]">یادداشت صورت‌حساب (اختیاری)<input value={claimNote} onChange={event => setClaimNote(event.target.value)} maxLength={2000} className={fieldClass}/></label>
          {formError && !reviewLine && !receiptModal && <p role="alert" className="text-xs text-rose-200">{formError}</p>}
          <div className="flex justify-end"><button type="submit" disabled={!canCreateClaimNow || claimSaving} className="rounded-lg bg-[#59A7F5] px-4 py-2 text-xs font-bold text-white disabled:opacity-40">{claimSaving ? 'در حال ارسال...' : 'ایجاد و ارسال صورت‌حساب'}</button></div>
        </form>}

        {claimsRead && <><div className="flex flex-wrap items-center justify-between gap-2"><h3 className="text-sm font-bold text-[#F4F3F8]">صورت‌حساب‌های ثبت‌شده ({toPersianDigits(count)})</h3><span className="text-[10px] text-[#85869A]">صفحه {toPersianDigits(page)} از {toPersianDigits(pageCount)}</span></div>
          <div className="space-y-3">{batches.map(batch => <article key={batch.id} className="space-y-3 rounded-xl border border-[#3D4050] bg-[#242631] p-4"><header className="flex flex-wrap items-start justify-between gap-2"><div><h4 className="text-sm font-bold text-[#F4F3F8]">{batch.batch_number} · {batch.insurer_name}</h4><p className="mt-1 text-[11px] text-[#A6A7B8]">{dateTimeLabel(batch.submitted_at)} · {batchStatus[batch.status] || batch.status}</p></div><div className="text-left text-xs"><p>مطالبه: {money(batch.claimed_total_rial)}</p><p className="text-emerald-200">تأیید: {money(batch.approved_total_rial)}</p><p className="text-[#A6A7B8]">دریافت: {money(batch.received_total_rial)}</p></div></header>
            <div className="space-y-2">{batch.lines.map(line => {
              const reviewed = line.approved_amount_rial + line.rejected_amount_rial > 0;
              const canReviewLine = claimsReview && !reviewed && !['paid', 'partially_paid'].includes(batch.status);
              return <div key={line.id} className="rounded-lg bg-[#1D1F29] p-3"><div className="flex flex-wrap items-start justify-between gap-2"><div><p className="text-xs font-bold text-[#F4F3F8]">{line.service_snapshot.claim_service_name || line.service_snapshot.treatment_name || line.service_snapshot.treatment_code || 'خدمت درمانی'}</p><p className="mt-1 text-[10px] text-[#A6A7B8]">{line.service_snapshot.claim_service_code || line.service_snapshot.treatment_code || '—'} · ارجاع {line.referral_number} · {dateLabel(line.treatment_date)} · {lineStatus[line.status] || line.status}</p></div><div className="text-left text-[11px]"><p>مطالبه {money(line.claimed_amount_rial)}</p><p className="text-emerald-200">تأیید {money(line.approved_amount_rial)}</p><p className="text-[#A6A7B8]">دریافت {money(line.received_amount_rial)}</p></div></div>{line.reviews.length > 0 && <p className="mt-2 text-[10px] text-[#A6A7B8]">{line.reviews.map(review => review.rejection_reason).filter(Boolean).join(' · ')}</p>}{canReviewLine && <div className="mt-2 flex justify-end"><button type="button" onClick={() => openReview(batch.id, line)} className="rounded-lg border border-[#3D4050] px-3 py-1.5 text-[11px] text-[#B9B8C8]">بررسی ردیف</button></div>}</div>;
            })}</div>
            {batch.note && <p className="text-[11px] text-[#A6A7B8]">{batch.note}</p>}
          </article>)}{batches.length === 0 && <div className="rounded-xl border border-[#3D4050] bg-[#242631] p-8 text-center text-sm text-[#85869A]">صورت‌حسابی برای نمایش وجود ندارد.</div>}</div>
          <div className="flex justify-center gap-2"><button type="button" disabled={page <= 1 || loading} onClick={() => setPage(value => value - 1)} className="rounded-lg border border-[#3D4050] px-3 py-2 text-xs disabled:opacity-40">قبلی</button><button type="button" disabled={!hasNext || loading} onClick={() => setPage(value => value + 1)} className="rounded-lg border border-[#3D4050] px-3 py-2 text-xs disabled:opacity-40">بعدی</button></div>
        </>}
      </div>}

      {!loading && section === 'receipts' && <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="text-sm font-bold text-[#F4F3F8]">رسیدهای دریافت‌شده از بیمه ({toPersianDigits(count)})</h3>{receiptsCreate && claimsRead && <button type="button" disabled={!selectedInsurerId || insurersLoading} onClick={() => void openReceiptModal()} className="inline-flex items-center gap-2 rounded-lg bg-[#59A7F5] px-3 py-2 text-xs font-bold text-white disabled:opacity-40"><Plus size={14}/> ثبت رسید و تخصیص</button>}</div>
        {receiptsRead ? <div className="space-y-3">{receipts.map(receipt => <article key={receipt.id} className="rounded-xl border border-[#3D4050] bg-[#242631] p-4"><div className="flex flex-wrap items-start justify-between gap-2"><div><h4 className="text-sm font-bold">{receipt.receipt_number} · {receipt.insurer_name}</h4><p className="mt-1 text-[11px] text-[#A6A7B8]">{dateLabel(receipt.received_date)} · {receipt.reference || 'بدون شناسه پیگیری'}</p></div><div className="text-left text-xs"><p>کل رسید: {money(receipt.amount_rial)}</p><p className="text-emerald-200">تخصیص‌یافته: {money(receipt.allocated_amount_rial)}</p><p className="text-amber-200">تخصیص‌نیافته: {money(receipt.unallocated_amount_rial)}</p></div></div>{receipt.allocations.length > 0 && <details className="mt-3 rounded-lg bg-[#1D1F29] p-3"><summary className="cursor-pointer text-xs text-[#B9B8C8]">جزئیات تخصیص ({toPersianDigits(receipt.allocations.length)})</summary><ul className="mt-2 space-y-1">{receipt.allocations.map(item => <li key={item.id} className="text-[11px] text-[#A6A7B8]">{item.claim_batch_number} · {item.treatment_item_id.slice(0, 8)} · {money(item.amount_rial)}</li>)}</ul></details>}</article>)}{receipts.length === 0 && <div className="rounded-xl border border-[#3D4050] bg-[#242631] p-8 text-center text-sm text-[#85869A]">رسیدی برای نمایش وجود ندارد.</div>}</div> : <p className="rounded-lg border border-amber-400/30 bg-amber-400/10 p-3 text-xs text-amber-100">مجوز insurance.receipts.read برای مشاهده تاریخچه رسیدها فعال نیست.</p>}
        {receiptsRead && <div className="flex justify-center gap-2"><button type="button" disabled={page <= 1 || loading} onClick={() => setPage(value => value - 1)} className="rounded-lg border border-[#3D4050] px-3 py-2 text-xs disabled:opacity-40">قبلی</button><button type="button" disabled={!hasNext || loading} onClick={() => setPage(value => value + 1)} className="rounded-lg border border-[#3D4050] px-3 py-2 text-xs disabled:opacity-40">بعدی</button></div>}
      </div>}

      {reviewLine && <div className="fixed inset-0 z-[90] flex items-center justify-center bg-black/75 p-4"><form onSubmit={submitReview} className="w-full max-w-lg space-y-3 rounded-2xl border border-[#3D4050] bg-[#242631] p-5"><header className="flex items-center justify-between"><h3 className="text-sm font-bold">بررسی مطالبه بیمه</h3><button type="button" disabled={reviewSaving} onClick={() => setReviewLine(null)} className="text-[#A6A7B8]"><X size={16}/></button></header><p className="text-xs text-[#A6A7B8]">مبلغ مطالبه: {money(reviewLine.line.claimed_amount_rial)}</p><label className="block text-xs text-[#B9B8C8]">مبلغ تأییدشده (ریال)<input type="number" min="0" max={reviewLine.line.claimed_amount_rial} step="1" required value={approvedAmount} onChange={event => setApprovedAmount(event.target.value)} className={fieldClass}/></label><p className="text-xs text-[#A6A7B8]">مبلغ ردشده به‌صورت خودکار: {approvedAmount.trim() !== '' && Number.isFinite(Number(approvedAmount)) ? money(Math.max(0, reviewLine.line.claimed_amount_rial - Number(approvedAmount))) : '—'}</p><label className="block text-xs text-[#B9B8C8]">دلیل رد (در صورت رد بخشی از مبلغ)<input maxLength={500} value={rejectionReason} onChange={event => setRejectionReason(event.target.value)} className={fieldClass}/></label><label className="block text-xs text-[#B9B8C8]">یادداشت بررسی<input maxLength={500} value={reviewNote} onChange={event => setReviewNote(event.target.value)} className={fieldClass}/></label>{formError && <p role="alert" className="text-xs text-rose-200">{formError}</p>}<div className="flex justify-end gap-2"><button type="button" disabled={reviewSaving} onClick={() => setReviewLine(null)} className="rounded-lg border border-[#3D4050] px-4 py-2 text-xs">انصراف</button><button disabled={reviewSaving} className="rounded-lg bg-[#59A7F5] px-4 py-2 text-xs font-bold text-white">{reviewSaving ? 'در حال ثبت...' : 'ثبت بررسی'}</button></div></form></div>}

      {receiptModal && <div className="fixed inset-0 z-[90] flex items-center justify-center bg-black/75 p-4"><form onSubmit={submitReceipt} className="max-h-[92vh] w-full max-w-3xl space-y-3 overflow-y-auto rounded-2xl border border-[#3D4050] bg-[#242631] p-5"><header className="flex items-center justify-between"><h3 className="text-sm font-bold">ثبت رسید بیمه و تخصیص به مطالبات</h3><button type="button" disabled={receiptSaving} onClick={() => setReceiptModal(false)} className="text-[#A6A7B8]"><X size={16}/></button></header><div className="grid grid-cols-1 gap-3 sm:grid-cols-2"><label className="text-xs text-[#B9B8C8]">شماره رسید *<input required maxLength={64} value={receiptNumber} onChange={event => setReceiptNumber(event.target.value)} className={fieldClass}/></label><label className="text-xs text-[#B9B8C8]">تاریخ دریافت *<input required type="date" value={receiptDate} onChange={event => setReceiptDate(event.target.value)} className={fieldClass}/></label><label className="text-xs text-[#B9B8C8]">مبلغ رسید (ریال) *<input required type="number" min="1" step="1" value={receiptAmount} onChange={event => setReceiptAmount(event.target.value)} className={fieldClass}/></label><label className="text-xs text-[#B9B8C8]">شناسه پیگیری<input maxLength={128} value={receiptReference} onChange={event => setReceiptReference(event.target.value)} className={fieldClass}/></label><label className="text-xs text-[#B9B8C8] sm:col-span-2">یادداشت<input maxLength={500} value={receiptNote} onChange={event => setReceiptNote(event.target.value)} className={fieldClass}/></label></div><div className="space-y-2"><h4 className="text-xs font-bold text-[#F4F3F8]">ردیف‌های تأییدشده با مانده دریافت</h4>{allocationLoading && <p className="text-xs text-[#A6A7B8]">در حال دریافت مطالبات قابل تخصیص...</p>}{!allocationLoading && allocationLines.length === 0 && <p className="rounded-lg bg-[#1D1F29] p-3 text-xs text-[#A6A7B8]">ردیف تأییدشده با مانده قابل تخصیص پیدا نشد.</p>}{allocationLines.map(line => { const outstanding = line.approved_amount_rial - line.received_amount_rial; return <div key={line.id} className="grid grid-cols-1 gap-2 rounded-lg bg-[#1D1F29] p-3 sm:grid-cols-[1fr_180px] sm:items-center"><div><p className="text-xs font-bold">{line.service_snapshot.claim_service_name || line.service_snapshot.treatment_name || line.service_snapshot.treatment_code || 'خدمت درمانی'}</p><p className="mt-1 text-[10px] text-[#A6A7B8]">{line.batch_number} · {line.service_snapshot.claim_service_code || line.service_snapshot.treatment_code || '—'} · ارجاع {line.referral_number} · مانده {money(outstanding)}</p></div><input type="number" min="0" max={outstanding} step="1" placeholder="مبلغ تخصیص (ریال)" value={allocationValues[line.id] || ''} onChange={event => setAllocationValues(previous => ({ ...previous, [line.id]: event.target.value }))} className={fieldClass}/></div>; })}</div>{formError && <p role="alert" className="text-xs text-rose-200">{formError}</p>}<div className="flex justify-end gap-2"><button type="button" disabled={receiptSaving} onClick={() => setReceiptModal(false)} className="rounded-lg border border-[#3D4050] px-4 py-2 text-xs">انصراف</button><button disabled={receiptSaving || allocationLoading || allocationLines.length === 0} className="rounded-lg bg-[#59A7F5] px-4 py-2 text-xs font-bold text-white disabled:opacity-40">{receiptSaving ? 'در حال ثبت...' : 'ثبت رسید و تخصیص'}</button></div></form></div>}
    </section>
  );
};
