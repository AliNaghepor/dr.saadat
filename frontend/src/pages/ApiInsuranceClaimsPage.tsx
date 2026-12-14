import { CurrencyInput } from '../components/common/CurrencyInput';
import { JalaliDateControl } from '../components/common/JalaliDateControl';
import { useOperationNotice } from '../context/operationNotice';
import { TreatmentPatientLookup } from './TreatmentPatientLookup';
import { ApiInsuranceCatalog } from './ApiInsuranceCatalog';
import { ApiInsuranceCompaniesWorkspace } from './ApiInsuranceCompaniesWorkspace';
import { ApiInsuranceDeductionsPanel } from './ApiInsuranceDeductionsPanel';
import { ApiInsurancePrintPanel } from './ApiInsurancePrintPanel';
import { InsuranceClaimQueue } from './InsuranceClaimQueue';
import { PatientReferralsPanel } from './PatientRecordWorkspace';
import { useApiLicenseStatus } from '../components/auth/ApiLicenseActivation';
import { formatApiError } from '../api/client';
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { AlertCircle, Building2, CalendarDays, ChevronDown, CheckCircle2, FileText, Layers, Loader2, Plus, Printer, RefreshCw, Scale, Send, ShieldPlus, X } from 'lucide-react';
import { insuranceClaimsApi, type InsuranceBatchReviewBucket, type InsuranceBatchReviewCounts, type InsurancePrintPatient, type ApiInsuranceClaimBatch, type ApiInsuranceClaimLine, type ApiInsuranceReceipt, type ApiInsurer } from '../api/insurance';
import type { ApiPatient } from '../api/patients';
import { jalaliDateLabel } from '../utils/jalaliDateIso';
import { toPersianDigits, formatRial } from '../utils/jalali';
import { useClinic } from '../context/ClinicContext';

type Section = 'submit' | 'claims' | 'deductions' | 'receipts' | 'insurers' | 'tariffs';
type AllocationLine = ApiInsuranceClaimLine & { batch_number: string; insurer_name: string };
const sectionIcons = { submit: FileText, claims: Send, insurers: Building2, tariffs: Layers, deductions: Scale, receipts: FileText };
const todayIso = () => { const now = new Date(); return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`; };
const dateLabel = (value: string) => {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : toPersianDigits(date.toLocaleDateString('fa-IR'));
};
function submittedDate(value: string) {
  const d = new Date(value);
  if (!Number.isFinite(d.getTime())) return '';
  const parts = new Intl.DateTimeFormat('en-CA', { timeZone:'Asia/Tehran', year:'numeric', month:'2-digit', day:'2-digit' }).formatToParts(d);
  return ['year','month','day'].map(k => parts.find(part => part.type === k)?.value ?? '').join('-');
}
const batchSentDate = (b: ApiInsuranceClaimBatch) => b.sent_on ?? submittedDate(b.submitted_at);
const batchStatus: Record<string, string> = {
  submitted: 'ارسال‌شده', partially_reviewed: 'بررسی ناقص', reviewed: 'بررسی‌شده',
  partially_paid: 'پرداخت ناقص', paid: 'تسویه‌شده',
};
function byReferral(batch:ApiInsuranceClaimBatch) {
  const groups = new Map<string,ApiInsuranceClaimLine[]>();
  for (const line of batch.lines) groups.set(line.referral_id,[...(groups.get(line.referral_id)??[]),line]);
  return [...groups.values()];
}
const totalBasis = (lines:ApiInsuranceClaimLine[]) => {
  const amounts=lines.map(line=>line.service_snapshot.claim_service_price_rial?.trim());
  if(amounts.some(raw=>!raw||!/^\d+(?:\.0+)?$/.test(raw)))return null;
  const total=amounts.reduce((sum,amount)=>sum+Number(amount),0);
  return Number.isSafeInteger(total)?total:null;
};
const emptyCounts={total:0,pending:0,accepted:0,rejected:0};

export const ApiInsuranceClaimsPage: React.FC = () => {
  const { currentUser, clinicIdentity } = useClinic();
  const notify = useOperationNotice();
  const grants = currentUser?.apiPermissionCodes ?? [];
  const patientsRead = grants.includes('patients.read');
  const insurersRead = grants.includes('insurance.insurers.read');
  const referralsRead = grants.includes('insurance.referrals.read');
  const claimsRead = grants.includes('insurance.claims.read') && patientsRead;
  const claimsCreate = grants.includes('insurance.claims.create') && patientsRead && referralsRead && insurersRead;
  const canEditBatchDates = claimsRead && grants.includes('insurance.claims.create');
  const claimsReview = grants.includes('insurance.claims.review') && patientsRead;
  const receiptsRead = grants.includes('insurance.receipts.read') && patientsRead;
  const receiptsCreate = grants.includes('insurance.receipts.create') && patientsRead && insurersRead && claimsRead;

  const readOnly=useApiLicenseStatus()?.read_only===true;
  const canListInsurers = insurersRead || (!readOnly && grants.includes('insurance.insurers.create'));
  const canListTariffs = grants.includes('insurance.tariffs.read') || (!readOnly && grants.includes('insurance.tariffs.create') && grants.includes('insurance.tariff_categories.read'));
  const sections = useMemo(() => ([
    ...(claimsCreate && !readOnly ? [{ id: 'submit' as const, label: 'خدمات بیمه‌ای بیماران' }] : []),
    ...(claimsRead ? [{ id: 'claims' as const, label: 'تاریخچهٔ ارسال' }] : []),
    ...(canListInsurers ? [{ id: 'insurers' as const, label: 'شرکت‌های بیمه' }] : []),
    ...(canListTariffs ? [{ id: 'tariffs' as const, label: 'تعرفه خدمات' }] : []),
    ...(claimsRead ? [{id:'deductions' as const,label:'رسیدگی به کسورات'}] : []),
    ...(receiptsRead || receiptsCreate ? [{ id: 'receipts' as const, label: 'دریافت‌های بیمه' }] : []),
  ]), [claimsRead, claimsCreate, receiptsRead, receiptsCreate, readOnly, canListInsurers, canListTariffs]);
  const [section, setSection] = useState<Section>(sections[0]?.id ?? 'claims');
  const [insurers, setInsurers] = useState<ApiInsurer[]>([]);
  const [insurersLoading, setInsurersLoading] = useState(false);
  const [selectedInsurerId, setSelectedInsurerId] = useState('');
  const [openedBatch, setOpenedBatch] = useState<string | null>(null);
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
  const canManageReferrals=grants.includes('patients.read')&&grants.includes('insurance.referrals.read');
  const [referralMode,setReferralMode]=useState(false);
  const [referralPatient,setReferralPatient]=useState<ApiPatient|null>(null);
  const [historySearch,setHistorySearch]=useState('');
  const [historyQuery,setHistoryQuery]=useState('');
  const [sentFrom,setSentFrom]=useState('');
  const [sentUntil,setSentUntil]=useState('');
  const [bucket,setBucket]=useState<InsuranceBatchReviewBucket>('');
  const [reviewCounts,setReviewCounts]=useState<InsuranceBatchReviewCounts>(emptyCounts);
  const [printState,setPrintState]=useState<{batches:ApiInsuranceClaimBatch[];mode:'history'|'batch'|'patient';batchId?:string;referralId?:string;patient?:InsurancePrintPatient}|null>(null);
  const [printLoading,setPrintLoading]=useState(false);
  const [companyCatalog,setCompanyCatalog]=useState(false);
  const [dates, setDates] = useState<{ id:string; sent:string; delivered:string } | null>(null);
  const [datesSaving, setDatesSaving] = useState(false);
  const [datesError, setDatesError] = useState('');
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
        status: section==='claims' ? statusFilter || undefined : undefined,
        q: section==='claims' ? historyQuery||undefined : undefined,
        sent_from: section==='claims' ? sentFrom||undefined : undefined,
        sent_until: section==='claims' ? sentUntil||undefined : undefined,
        bucket: section==='claims' ? bucket||undefined : undefined,
        page,
        page_size: 20,
      });
      setBatches(result.results);
      setReviewCounts(result.review_counts??emptyCounts);
      setOpenedBatch(result.results[0]?.id ?? null);
      setCount(result.count);
      setHasNext(Boolean(result.next));
    } catch (reason) {
      setBatches([]);
      setReviewCounts(emptyCounts);
      setCount(0);
      setHasNext(false);
      setError(formatApiError(reason, 'دریافت صورت‌حساب‌های بیمه ناموفق بود.'));
    } finally { setLoading(false); }
  }, [claimsRead, selectedInsurerId, statusFilter, page, historyQuery, sentFrom, sentUntil, bucket, section]);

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
  useEffect(() => { if (section === 'claims' || section==='deductions') void loadBatches(); }, [section, loadBatches]);
  useEffect(() => { if (section === 'receipts') void loadReceipts(); }, [section, loadReceipts]);

  const pageCount = Math.max(1, Math.ceil(count / 20));

  async function showPrint(mode:'history'|'batch'|'patient', batch?:ApiInsuranceClaimBatch, line?:ApiInsuranceClaimLine) {
    if (printLoading||!claimsRead) return;
    setError('');
    if(mode==='batch'&&batch){setPrintState({mode,batches:[batch],batchId:batch.id});return;}
    setPrintLoading(true);
    try {
      if(mode==='patient'&&batch&&line){
        const patient=await insuranceClaimsApi.getReferralPrintPatient(batch.id,line.referral_id);
        setPrintState({mode,batches:[batch],batchId:batch.id,referralId:line.referral_id,patient});
      } else if(mode==='history'){
        if(count>300)throw new Error('برای چاپ حداکثر ۳۰۰ ارسال، بازه یا بیمه‌گر را محدود کنید.');
        const query={insurer_id:selectedInsurerId||undefined,status:statusFilter||undefined,q:historyQuery||undefined,
          sent_from:sentFrom||undefined,sent_until:sentUntil||undefined,bucket:bucket||undefined,page_size:50};
        const results:ApiInsuranceClaimBatch[]=[];
        const seen=new Set<string>();
        for(let p=1;p<=6;p++){
          const response=await insuranceClaimsApi.listClaimBatches({...query,page:p});
          if(response.count>300)throw new Error('برای چاپ حداکثر ۳۰۰ ارسال، بازه یا بیمه‌گر را محدود کنید.');
          for(const row of response.results){if(!seen.has(row.id)){results.push(row);seen.add(row.id);}}
          if(!response.next){
            if(results.length!==response.count)throw new Error('فهرست حین آماده‌سازی تغییر کرد؛ دوباره چاپ را بزنید.');
            setPrintState({mode,batches:results});
            return;
          }
        }
        throw new Error('فهرست حین آماده‌سازی تغییر کرد؛ دوباره چاپ را بزنید.');
      }
    } catch (reason) {setError(formatApiError(reason,reason instanceof Error?reason.message:'آماده‌سازی چاپ ناموفق بود.'));}
    finally {setPrintLoading(false);}
  }
  async function saveBatchDates(event: React.FormEvent) {
    event.preventDefault();
    if (!dates || !dates.sent || !canEditBatchDates || readOnly || datesSaving) return;
    const original=batches.find(batch=>batch.id===dates.id);
    if (!original) return;
    const patch={
      ...(dates.sent!==batchSentDate(original)?{sent_on:dates.sent}:{}),
      ...(dates.delivered!==(original.documents_delivered_on||'')?{documents_delivered_on:dates.delivered||null}:{}),
    };
    if (!Object.keys(patch).length) return;
    setDatesSaving(true);
    setDatesError('');
    try {
      const updated = await insuranceClaimsApi.updateClaimBatchDates(dates.id,patch);
      setBatches(rows=>rows.map(b=>b.id===updated.id?updated:b));
      setDates(null);
      if (updated.tracking_code) notify({title:'تاریخ‌های ارسال بیمه ذخیره شد',referenceLabel:'کد پیگیری',reference:updated.tracking_code});
    } catch (reason) {
      setDatesError(formatApiError(reason,'ذخیرهٔ تاریخ‌های ارسال ناموفق بود.'));
    } finally {setDatesSaving(false);}
  }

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
      setFormError('مبلغ تأیید باید عدد صحیح بین صفر و سقف تأیید سهم بیمه باشد.');
      return;
    }
    if (rejected > 0 && rejectionReason.trim().length === 0) {
      setFormError('برای مبلغ ردشده، دلیل رد الزامی است.');
      return;
    }
    setReviewSaving(true);
    setFormError('');
    try {
      const reviewed=await insuranceClaimsApi.reviewClaimBatch(reviewLine.batchId, {
        decisions: [{
          claim_line_id: reviewLine.line.id,
          approved_amount_rial: approved,
          rejected_amount_rial: rejected,
          rejection_reason: rejectionReason.trim(),
          note: reviewNote.trim(),
        }],
      });
      setReviewLine(null);
      setNotice('نتیجه بررسی ردیف مطالبه ثبت شد.');
      if(reviewed.tracking_code)notify({title:'رسیدگی به کسورات ثبت شد',referenceLabel:'کد پیگیری',reference:reviewed.tracking_code});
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
  const claimBasisLabel=(line:ApiInsuranceClaimLine)=>{
    const total=totalBasis([line]);
    return total===null?'—':money(total);
  };
  if(canManageReferrals&&(referralMode||!sections.length)) return <section className="space-y-4" dir="rtl">
    <header className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#3D4050] bg-[#242631] p-5"><div><h2 className="text-xl font-bold">معرفی‌نامه‌های بیمه</h2><p className="text-sm text-[#B9B8C8]">ایجاد و ویرایش معرفی‌نامه از همین بخش انجام می‌شود.</p></div>
      {sections.length>0&&<button className={tabClass(false)} type="button" onClick={()=>{setReferralMode(false);setReferralPatient(null);}}>بازگشت به بیمه و تعرفه</button>}
    </header>
    {!referralPatient?<TreatmentPatientLookup title="انتخاب بیمار برای معرفی‌نامه" autoSelectExact={false} onSelect={setReferralPatient}/>:<>
      <div className="flex items-center justify-between gap-3 rounded-xl border border-[#3D4050] bg-[#242631] p-4"><strong>{referralPatient.first_name} {referralPatient.last_name}</strong><button className={tabClass(false)} type="button" onClick={()=>setReferralPatient(null)}>انتخاب بیمار دیگر</button></div>
      <PatientReferralsPanel key={referralPatient.id} id={referralPatient.id} canPrint={grants.includes('insurance.referrals.print')}
        canSubmit={!readOnly&&grants.includes('insurance.referrals.submit')} canRevert={!readOnly&&grants.includes('insurance.referrals.revert')}
        canUpdate={!readOnly&&grants.includes('insurance.referrals.update')} canCreate={!readOnly&&grants.includes('insurance.referrals.create')&&grants.includes('insurance.insurers.read')}/>
    </>}
  </section>;
  if (sections.length === 0) return <div role="alert" className="rounded-2xl border border-amber-400/30 bg-amber-400/10 p-6 text-sm text-amber-100">مجوزهای لازم برای مشاهده یا مدیریت صورت‌حساب‌ها و رسیدهای بیمه برای این حساب فعال نیست.</div>;

  return (
    <section className="insurance-workspace" dir="rtl">
      <header className="insurance-page-header">
        <div><p className="insurance-breadcrumb">خانه / بیمه و تعرفه‌ها</p><h2><ShieldPlus size={26} aria-hidden="true"/>مدیریت بیمه‌ها و تعرفه‌ها</h2></div>
        {canManageReferrals && <button type="button" className={tabClass(false)} onClick={() => setReferralMode(true)}>معرفی‌نامه‌های بیمار</button>}
      </header>

      <nav aria-label="بخش‌های بیمه" className="insurance-tabs">{sections.map(item => { const Icon = sectionIcons[item.id]; return <button key={item.id} type="button" aria-pressed={section === item.id} onClick={() => { setSection(item.id); setPage(1); setError(''); setPrintState(null); }} className="insurance-tab"><Icon size={17} aria-hidden="true"/>{item.label}</button>; })}</nav>

      {section==="insurers"&&<>
        {insurersRead&&<><button type="button" className={tabClass(false)} onClick={()=>setCompanyCatalog(!companyCatalog)}>{companyCatalog?'فهرست شرکت‌ها':'مدیریت قراردادها'}</button>
        {!companyCatalog&&<ApiInsuranceCompaniesWorkspace/>}</>}
        {(companyCatalog||!insurersRead)&&<ApiInsuranceCatalog view="insurers" grants={grants} readOnly={readOnly}/>}
      </>}
      {section==="tariffs"&&<ApiInsuranceCatalog view="tariffs" grants={grants} readOnly={readOnly}/>}
      {section!=="insurers"&&section!=="tariffs"&&<>
      <div className="insurance-filters">
        <label className="min-w-[220px] flex-1 text-xs text-[#B9B8C8]">بیمه‌گر<select value={selectedInsurerId} onChange={event => { setSelectedInsurerId(event.target.value); setPage(1); }} className={fieldClass}><option value="">{section==='submit'?'انتخاب شرکت بیمه':'همه بیمه‌گران'}</option>{insurers.map(insurer => <option key={insurer.id} value={insurer.id}>{insurer.code} · {insurer.name}</option>)}</select></label>
        {section === 'claims' && <label className="min-w-[180px] flex-1 text-xs text-[#B9B8C8]">وضعیت<select value={statusFilter} onChange={event => { setStatusFilter(event.target.value); setPage(1); }} className={fieldClass}><option value="">همه وضعیت‌ها</option><option value="submitted">ارسال‌شده</option><option value="partially_reviewed">بررسی ناقص</option><option value="reviewed">بررسی‌شده</option><option value="partially_paid">پرداخت ناقص</option><option value="paid">تسویه‌شده</option></select></label>}
        {section === 'receipts' && <label className="min-w-[180px] flex-1 text-xs text-[#B9B8C8]">تاریخ دریافت<input type="date" value={receivedDate} onChange={event => { setReceivedDate(event.target.value); setPage(1); }} className={fieldClass}/></label>}
        {section==='claims'&&<>
          <form onSubmit={event=>{event.preventDefault();setHistoryQuery(historySearch.trim());setPage(1);}} className="flex items-end gap-2">
           <label>جست‌وجوی ارسال<input type="search" className={fieldClass} value={historySearch} maxLength={160} onChange={event=>{setHistorySearch(event.target.value);if(!event.target.value){setHistoryQuery('');setPage(1);}}} placeholder="بیمار، پرونده یا شماره ارسال"/></label>
           <button type="submit" className="claim-history-cta">جست‌وجو</button>
          </form>
          <JalaliDateControl label="از تاریخ ارسال" value={sentFrom} max={sentUntil||undefined} onChange={d=>{setSentFrom(d);setPage(1)}} optional/>
          <JalaliDateControl label="تا تاریخ ارسال" value={sentUntil} min={sentFrom||undefined} onChange={d=>{setSentUntil(d);setPage(1)}} optional/>
          <button type="button" disabled={loading||printLoading||count===0} className="claim-history-cta" onClick={()=>void showPrint('history')}><Printer size={15}/> چاپ گزارش ارسال‌ها</button>
        </>}
        {section === 'claims' && claimsCreate && !readOnly && <button type="button" className="claim-history-cta" onClick={() => { setSection('submit'); setPage(1); setError(''); }}><Plus size={15} aria-hidden="true"/> ثبت ارسال جدید</button>}
        <button type="button" onClick={() => section === 'submit' ? void loadInsurers() : (section === 'claims'||section==='deductions') ? void loadBatches() : void loadReceipts()} disabled={loading} className="inline-flex h-10 items-center gap-2 rounded-lg insurance-refresh px-4 text-xs font-bold disabled:opacity-50"><RefreshCw size={14} className={loading ? 'animate-spin' : ''}/> به‌روزرسانی</button>
      </div>

      {notice && <div role="status" className="flex items-center gap-2 rounded-lg border border-emerald-400/30 bg-emerald-400/10 p-3 text-xs text-emerald-200"><CheckCircle2 size={15}/>{notice}</div>}
      {error && <div role="alert" className="flex items-start gap-2 rounded-lg border border-rose-400/30 bg-rose-400/10 p-3 text-xs text-rose-200"><AlertCircle size={15}/>{error}</div>}
      {insurersLoading && <p role="status" className="text-xs text-[#A6A7B8]">در حال دریافت فهرست بیمه‌گران...</p>}
      {insurersRead && insurers.length === 0 && !insurersLoading && <p className="rounded-lg border border-amber-400/30 bg-amber-400/10 p-3 text-xs text-amber-100">بیمه‌گر فعالی برای انتخاب دریافت نشد.</p>}
      {!insurersRead && <p className="rounded-lg border border-amber-400/30 bg-amber-400/10 p-3 text-xs text-amber-100">برای انتخاب بیمه‌گر و ایجاد اسناد جدید، مجوز insurance.insurers.read لازم است.</p>}
      {loading && <div role="status" className="flex items-center gap-2 rounded-lg border border-[#3D4050] bg-[#242631] p-4 text-xs text-[#B9B8C8]"><Loader2 size={15} className="animate-spin"/>در حال دریافت اطلاعات...</div>}

      {!loading && (section === 'claims' || section === 'submit') && <div className="space-y-4">
        {section==='submit'&&claimsCreate&&!readOnly&&
          <InsuranceClaimQueue insurerId={selectedInsurerId} canCreate={claimsCreate&&!readOnly} onCreated={()=>{setPage(1);setSection('claims')}}/>}

        {section==='claims' && claimsRead && <section className="claim-history" aria-label="تاریخچه ارسال‌ها و کسورات">
          <div className="insurance-history-stats" role="group" aria-label="فیلتر وضعیت ارسال‌ها">
            {([['','کل ارسال‌ها','total'],['pending','در حال رسیدگی','pending'],['accepted','پذیرفته‌شده کامل یا جزئی','accepted'],['rejected','رد شده','rejected']] as const).map(([key,title,countKey])=><button type="button" key={key} className="insurance-history-stat" data-tone={key} aria-pressed={bucket===key} onClick={()=>{setBucket(bucket===key?'':key);setPage(1)}}>{title}<strong>{toPersianDigits(reviewCounts[countKey])}</strong></button>)}
          </div>
          {batches.map(batch => {
            const expanded = openedBatch === batch.id;
            const referrals=byReferral(batch);
            return <article className="claim-history-card" key={batch.id}>
              <button type="button" className="claim-history-batch" aria-expanded={expanded} aria-controls={'claim-lines-'+batch.id} onClick={() => setOpenedBatch(expanded ? null : batch.id)}>
                <span className="claim-history-number"><small>شماره ارسال</small><strong>{toPersianDigits(batch.batch_number)}</strong></span>
                <span><small>شرکت بیمه</small><strong>{batch.insurer_name}</strong></span>
                <span><small><CalendarDays size={13} aria-hidden="true"/> تاریخ ارسال</small><strong>{toPersianDigits(jalaliDateLabel(batchSentDate(batch))) || '—'}</strong></span>
                <span><small>وضعیت ارسال</small><strong>{batchStatus[batch.status] || batch.status}</strong></span>
                <span><small>تعداد معرفی‌نامه</small><strong>{toPersianDigits(referrals.length)}</strong></span>
                <span className="claim-history-value"><small>مبلغ کل ارسال</small><strong>{money(batch.claimed_total_rial)}</strong></span>
                <ChevronDown size={18} aria-hidden="true"/>
              </button>
              {expanded && <div id={'claim-lines-'+batch.id} className="claim-history-body">
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2 text-sm">
                  <span>تاریخ تحویل مدارک به بیمه: <bdi>{toPersianDigits(jalaliDateLabel(batch.documents_delivered_on||'')) || 'ثبت نشده'}</bdi></span>
                  <button type="button" disabled={printLoading||!referrals.length} className="claim-history-cta" onClick={()=>void showPrint('batch',batch)}><Printer size={15}/> چاپ مدارک ارسال</button>
                  {canEditBatchDates&&!readOnly&&dates?.id!==batch.id&&<button type="button" className="rounded border px-3 py-1" onClick={()=>{setDatesError('');setDates({id:batch.id,sent:batchSentDate(batch),delivered:batch.documents_delivered_on||''});}}>ویرایش تاریخ‌های ارسال</button>}
                </div>
                {canEditBatchDates&&!readOnly&&dates?.id===batch.id&&<form className="mb-3 grid gap-3 rounded border p-3 sm:grid-cols-2" onSubmit={saveBatchDates}>
                  <JalaliDateControl label="تاریخ ارسال به بیمه" value={dates.sent} onChange={sent=>setDates({...dates,sent})} monthYearSelect/>
                  <JalaliDateControl label="تاریخ تحویل مدارک به بیمه" value={dates.delivered} onChange={delivered=>setDates({...dates,delivered})} optional monthYearSelect/>
                  {datesError&&<p role="alert" className="sm:col-span-2">{datesError}</p>}
                  <div className="flex gap-2 sm:col-span-2"><button type="submit" className="rounded border px-3 py-1" disabled={datesSaving||!dates.sent||(dates.sent===batchSentDate(batch)&&dates.delivered===(batch.documents_delivered_on||''))}>ذخیرهٔ تاریخ‌ها</button><button type="button" className="rounded border px-3 py-1" disabled={datesSaving} onClick={()=>setDates(null)}>انصراف</button></div>
                </form>}
                <div className="claim-history-table"><table>
                  <thead><tr>{['ردیف','شماره پرونده','نام بیمار','شماره معرفی‌نامه','تعداد خدمات','مبلغ کل (ریال)','سهم بیمه (ریال)','کسورات (ریال)','عملیات'].map(label => <th key={label} scope="col">{label}</th>)}</tr></thead>
                  <tbody>{referrals.map((lines,i)=>{
                    const line=lines[0],basis=totalBasis(lines);
                    return <tr key={line.referral_id}>
                      <td>{toPersianDigits(i+1)}</td><td>{toPersianDigits(line.file_number||'—')}</td><td>{line.patient_name||'—'}</td>
                      <td>{toPersianDigits(line.referral_number)}</td><td>{toPersianDigits(lines.length)}</td>
                      <td>{basis===null?'—':formatRial(basis)}</td>
                      <td>{formatRial(lines.reduce((sum,row)=>sum+row.claimed_amount_rial,0))}</td>
                      <td>{formatRial(lines.reduce((sum,row)=>sum+row.rejected_amount_rial,0))}</td>
                      <td><button type="button" disabled={printLoading} className="claim-history-cta" onClick={()=>void showPrint('patient',batch,line)} aria-label={'چاپ ریز خدمات معرفی‌نامه '+toPersianDigits(line.referral_number)}><Printer size={15}/> چاپ ریز خدمات</button></td>
                    </tr>;
                  })}</tbody>
                </table></div>
                <footer className="claim-history-totals"><strong>جمع این ارسال: {money(batch.claimed_total_rial)}</strong><span>تأیید: {money(batch.approved_total_rial)}</span><span>وصول: {money(batch.received_total_rial)}</span></footer>
                {batch.note && <p className="mt-2 text-xs">{batch.note}</p>}
              </div>}
            </article>;
          })}
          {!batches.length && <p className="claim-history-card p-5 text-center">ارسالی با فیلترهای انتخابی پیدا نشد.</p>}
          <footer className="claim-history-pagination"><span>{toPersianDigits(count)} ارسال · صفحه {toPersianDigits(page)} از {toPersianDigits(pageCount)}</span><div className="flex gap-2"><button type="button" disabled={page<=1||loading} onClick={()=>setPage(value=>value-1)}>قبلی</button><button type="button" disabled={!hasNext||loading} onClick={()=>setPage(value=>value+1)}>بعدی</button></div></footer>
        </section>}
      </div>}

      {!loading&&section==='deductions'&&claimsRead&&<>
        <ApiInsuranceDeductionsPanel batches={batches} canReview={claimsReview} readOnly={readOnly} onReview={openReview}/>
        <footer className="claim-history-pagination"><span>{toPersianDigits(count)} ارسال · صفحه {toPersianDigits(page)} از {toPersianDigits(pageCount)}</span><div className="flex gap-2"><button type="button" disabled={page<=1} onClick={()=>setPage(value=>value-1)}>قبلی</button><button type="button" disabled={!hasNext} onClick={()=>setPage(value=>value+1)}>بعدی</button></div></footer>
      </>}
      {!loading && section === 'receipts' && <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="text-sm font-bold text-[#F4F3F8]">رسیدهای دریافت‌شده از بیمه ({toPersianDigits(count)})</h3>{receiptsCreate && claimsRead && <button type="button" disabled={!selectedInsurerId || insurersLoading} onClick={() => void openReceiptModal()} className="inline-flex items-center gap-2 rounded-lg bg-[#59A7F5] px-3 py-2 text-xs font-bold text-white disabled:opacity-40"><Plus size={14}/> ثبت رسید و تخصیص</button>}</div>
        {receiptsRead ? <div className="insurance-results"><table className="insurance-data-table"><thead><tr>{['شماره رسید','شرکت بیمه','تاریخ وصول','شماره پیگیری','کل مبلغ','تخصیص‌یافته','ماندهٔ تخصیص','جزئیات'].map(title=><th key={title} scope="col">{title}</th>)}</tr></thead><tbody>
          {receipts.map(receipt=><tr key={receipt.id}><th scope="row">{toPersianDigits(receipt.receipt_number)}</th><td>{receipt.insurer_name}</td><td>{dateLabel(receipt.received_date)}</td><td>{receipt.reference || '—'}</td><td>{money(receipt.amount_rial)}</td><td>{money(receipt.allocated_amount_rial)}</td><td>{money(receipt.unallocated_amount_rial)}</td>
            <td>{receipt.allocations.length > 0 ? <details><summary>جزئیات ({toPersianDigits(receipt.allocations.length)})</summary><ul>{receipt.allocations.map(item=><li key={item.id}>{item.claim_batch_number} · {money(item.amount_rial)}</li>)}</ul></details> : '—'}</td></tr>)}
          {!receipts.length&&<tr><td colSpan={8}>رسیدی برای نمایش وجود ندارد.</td></tr>}
        </tbody></table></div> : <p className="rounded-lg border border-amber-400/30 bg-amber-400/10 p-3 text-xs text-amber-100">مجوز insurance.receipts.read برای مشاهده تاریخچه رسیدها فعال نیست.</p>}
        {receiptsRead && <div className="flex justify-center gap-2"><button type="button" disabled={page <= 1 || loading} onClick={() => setPage(value => value - 1)} className="rounded-lg border border-[#3D4050] px-3 py-2 text-xs disabled:opacity-40">قبلی</button><button type="button" disabled={!hasNext || loading} onClick={() => setPage(value => value + 1)} className="rounded-lg border border-[#3D4050] px-3 py-2 text-xs disabled:opacity-40">بعدی</button></div>}
      </div>}

      </>}
      {printState&&claimsRead&&<ApiInsurancePrintPanel batches={printState.batches} clinicName={clinicIdentity?.name} clinicLogo={clinicIdentity?.logoDataUrl} mode={printState.mode} batchId={printState.batchId} referralId={printState.referralId}
        patientsById={printState.patient?{[printState.patient.id]:printState.patient}:undefined} onClose={()=>setPrintState(null)}/>}
      {reviewLine && <div className="fixed inset-0 z-[90] flex items-center justify-center bg-black/75 p-4" role="dialog" aria-modal="true" aria-labelledby="insurance-claim-review-title"><form onSubmit={submitReview} className="w-full max-w-lg space-y-3 rounded-2xl border border-[#3D4050] bg-[#242631] p-5"><header className="flex items-center justify-between"><h3 id="insurance-claim-review-title" className="text-sm font-bold">بررسی مطالبه بیمه</h3><button type="button" disabled={reviewSaving} onClick={() => setReviewLine(null)} aria-label="بستن بررسی مطالبه" className="text-[#A6A7B8]"><X size={16}/></button></header><dl className="grid gap-3 rounded-xl border border-[#3D4050] bg-[#2B2D39] p-3 text-xs sm:grid-cols-2"><div><dt className="text-[#B9B8C8]">مبنای درج‌شده در سند بیمه</dt><dd className="mt-1 font-bold tabular-nums">{claimBasisLabel(reviewLine.line)}</dd></div><div><dt className="text-[#B9B8C8]">سقف تأیید سهم بیمه</dt><dd className="mt-1 font-bold tabular-nums text-[#8CC7FF]">{money(reviewLine.line.claimed_amount_rial)}</dd></div></dl><label className="block text-xs text-[#B9B8C8]">مبلغ تأییدشده (ریال)<CurrencyInput min={0} max={reviewLine.line.claimed_amount_rial} required value={approvedAmount} onValueChange={digits => setApprovedAmount(digits)} className={fieldClass}/></label><p className="text-xs text-[#A6A7B8]">مبلغ ردشده به‌صورت خودکار: {approvedAmount.trim() !== '' && Number.isFinite(Number(approvedAmount)) ? money(Math.max(0, reviewLine.line.claimed_amount_rial - Number(approvedAmount))) : '—'}</p><label className="block text-xs text-[#B9B8C8]">دلیل رد (در صورت رد بخشی از مبلغ)<input maxLength={500} value={rejectionReason} onChange={event => setRejectionReason(event.target.value)} className={fieldClass}/></label><label className="block text-xs text-[#B9B8C8]">یادداشت بررسی<input maxLength={500} value={reviewNote} onChange={event => setReviewNote(event.target.value)} className={fieldClass}/></label>{formError && <p role="alert" className="text-xs text-rose-200">{formError}</p>}<div className="flex justify-end gap-2"><button type="button" disabled={reviewSaving} onClick={() => setReviewLine(null)} className="rounded-lg border border-[#3D4050] px-4 py-2 text-xs">انصراف</button><button disabled={reviewSaving} className="rounded-lg bg-[#59A7F5] px-4 py-2 text-xs font-bold text-white">{reviewSaving ? 'در حال ثبت...' : 'ثبت بررسی'}</button></div></form></div>}

      {receiptModal && <div className="fixed inset-0 z-[90] flex items-center justify-center bg-black/75 p-4"><form onSubmit={submitReceipt} className="max-h-[92vh] w-full max-w-3xl space-y-3 overflow-y-auto rounded-2xl border border-[#3D4050] bg-[#242631] p-5"><header className="flex items-center justify-between"><h3 className="text-sm font-bold">ثبت رسید بیمه و تخصیص به مطالبات</h3><button type="button" disabled={receiptSaving} onClick={() => setReceiptModal(false)} className="text-[#A6A7B8]"><X size={16}/></button></header><div className="grid grid-cols-1 gap-3 sm:grid-cols-2"><label className="text-xs text-[#B9B8C8]">شماره رسید *<input required maxLength={64} value={receiptNumber} onChange={event => setReceiptNumber(event.target.value)} className={fieldClass}/></label><label className="text-xs text-[#B9B8C8]">تاریخ دریافت *<input required type="date" value={receiptDate} onChange={event => setReceiptDate(event.target.value)} className={fieldClass}/></label><label className="text-xs text-[#B9B8C8]">مبلغ رسید (ریال) *<CurrencyInput required min={1} value={receiptAmount} onValueChange={digits => setReceiptAmount(digits)} className={fieldClass}/></label><label className="text-xs text-[#B9B8C8]">شناسه پیگیری<input maxLength={128} value={receiptReference} onChange={event => setReceiptReference(event.target.value)} className={fieldClass}/></label><label className="text-xs text-[#B9B8C8] sm:col-span-2">یادداشت<input maxLength={500} value={receiptNote} onChange={event => setReceiptNote(event.target.value)} className={fieldClass}/></label></div><div className="space-y-2"><h4 className="text-xs font-bold text-[#F4F3F8]">ردیف‌های تأییدشده با مانده دریافت</h4>{allocationLoading && <p className="text-xs text-[#A6A7B8]">در حال دریافت مطالبات قابل تخصیص...</p>}{!allocationLoading && allocationLines.length === 0 && <p className="rounded-lg bg-[#1D1F29] p-3 text-xs text-[#A6A7B8]">ردیف تأییدشده با مانده قابل تخصیص پیدا نشد.</p>}{allocationLines.map(line => { const outstanding = line.approved_amount_rial - line.received_amount_rial; return <div key={line.id} className="grid grid-cols-1 gap-2 rounded-lg bg-[#1D1F29] p-3 sm:grid-cols-[1fr_180px] sm:items-center"><div><p className="text-xs font-bold">{line.service_snapshot.claim_service_name || line.service_snapshot.treatment_name || line.service_snapshot.treatment_code || 'خدمت درمانی'}</p><p className="mt-1 text-[10px] text-[#A6A7B8]">{line.batch_number} · {line.service_snapshot.claim_service_code || line.service_snapshot.treatment_code || '—'} · ارجاع {line.referral_number} · مانده {money(outstanding)}</p></div><CurrencyInput min={0} max={outstanding} placeholder="مبلغ تخصیص (ریال)" value={allocationValues[line.id] || ''} onValueChange={digits => setAllocationValues(previous => ({ ...previous, [line.id]: digits }))} className={fieldClass}/></div>; })}</div>{formError && <p role="alert" className="text-xs text-rose-200">{formError}</p>}<div className="flex justify-end gap-2"><button type="button" disabled={receiptSaving} onClick={() => setReceiptModal(false)} className="rounded-lg border border-[#3D4050] px-4 py-2 text-xs">انصراف</button><button disabled={receiptSaving || allocationLoading || allocationLines.length === 0} className="rounded-lg bg-[#59A7F5] px-4 py-2 text-xs font-bold text-white disabled:opacity-40">{receiptSaving ? 'در حال ثبت...' : 'ثبت رسید و تخصیص'}</button></div></form></div>}
    </section>
  );
};
