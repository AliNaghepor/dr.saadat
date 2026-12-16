import { ApiOrganizationInstallmentDues } from './ApiOrganizationInstallmentDues';
import { ApiRecentPaymentsTable } from './ApiRecentPaymentsTable';
import { CurrencyInput } from '../components/common/CurrencyInput';
import { formatApiError } from '../api/client';
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AlertCircle, CheckCircle2, Loader2, Plus, Printer, RefreshCw } from 'lucide-react';
import {
  financeApi,
  financeOperationsApi,
  patientFinanceApi,
  type ApiCashboxBalance,
  type ApiCashboxMovement,
  type ApiClinicExpense,
  type ApiClinicExpensePage,
  type ApiPaymentChannel,
  type ApiPatientPaymentListEntry,
} from '../api/finance';
import { createRecordId } from '../utils/ids';
import { printElement } from '../utils/printing';
import { formatRial, getCurrentJalaliDate, toPersianDigits } from '../utils/jalali';
import { useClinic } from '../context/ClinicContext';
import { useClinicNavigationOptional } from '../context/ClinicNavigationContext';
import { TreatmentPatientLookup } from './TreatmentPatientLookup';
import { InstallmentPaymentLinks, type InstallmentLinkTarget } from './InstallmentPaymentLinks';
import { patientsApi, type ApiPatient } from '../api/patients';
import { useApiLicenseStatus } from '../components/auth/ApiLicenseActivation';
import { ApiPatientPaymentPanel } from './ApiPatientPaymentPanel';
import { ApiPatientInstallmentsPanel } from './ApiPatientInstallmentsPanel';
import { JalaliDateControl } from '../components/common/JalaliDateControl';
import { jalaliDateIso, jalaliDateLabel } from '../utils/jalaliDateIso';

type Section = 'cashbox' | 'receipts' | 'expenses';
type Props = { initialSection?: Section; allowedSections?: Section[]; embeddedAccounting?: boolean };

const todayIso = () => jalaliDateIso(getCurrentJalaliDate());
const dateLabel = (value: string) => {
  const local = jalaliDateLabel(value);
  return local ? toPersianDigits(local) : '—';
};
const dateTimeLabel = (value: string) => {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : toPersianDigits(date.toLocaleString('fa-IR', { hourCycle: 'h23' }));
};
const paymentMethodLabel: Record<string, string> = {
  cash: 'نقدی', card: 'کارت‌خوان', transfer: 'انتقال بانکی', other: 'سایر',
};
const movementLabel: Record<string, string> = {
  patient_receipt: 'دریافت از بیمار',
  clinic_expense: 'هزینه مطب',
  expense_reversal: 'برگشت هزینه',
  adjustment: 'اصلاح صندوق',
  opening_balance: 'موجودی افتتاحیه',
};

export const ApiFinanceOperationsPage: React.FC<Props> = ({ initialSection = 'cashbox', allowedSections = ['cashbox', 'receipts', 'expenses'], embeddedAccounting = false }) => {
  const { currentUser } = useClinic();
  const navigation = useClinicNavigationOptional();
  const readOnly = useApiLicenseStatus()?.read_only === true;
  const grants = currentUser?.apiPermissionCodes ?? [];
  const canViewCashbox = grants.includes('finance.cashbox.view');
  const canAdjustCashbox = grants.includes('finance.cashbox.adjust');
  const canViewPayments = grants.includes('finance.patient_payment.view');
  const canRoutePatient = initialSection === 'receipts' && grants.includes('patients.read');
  const canReadAccount = !embeddedAccounting && initialSection !== 'receipts' && grants.includes('patients.read') &&
    (grants.includes('finance.patient_summary.read') || grants.includes('finance.reports'));
  const [accountOpen,setAccountOpen] = useState(false);
  const [account,setAccount] = useState<ApiPatient | null>(null);
  const [accountError,setAccountError] = useState('');
  const accountRequest = useRef(0);
  const [accountLoading,setAccountLoading] = useState(false);
  async function loadAccount(patient: ApiPatient) {
    const request = ++accountRequest.current;
    setAccount(null); setAccountError(''); setAccountLoading(true);
    try {
      const result = await patientsApi.get(patient.id);
      if (request === accountRequest.current) setAccount(result);
    } catch (cause) {
      if (request === accountRequest.current) setAccountError(formatApiError(cause, 'دریافت حساب بیمار ناموفق بود.'));
    } finally { if (request === accountRequest.current) setAccountLoading(false); }
  }
  const canRecord = canRoutePatient && !readOnly && grants.includes('finance.patient_payment.record');
  const canUseInstallments = canRoutePatient && (grants.includes('finance.view_installment_plan') || (!readOnly && grants.includes('finance.create_installment_plan')));
  const canUsePatientWorkflow = canRecord || canUseInstallments;
  const [receiptFormRevision,setReceiptFormRevision]=useState(0);
  const [patientPaymentTab,setPatientPaymentTab]=useState<'history'|'installments'>('history');
  const [createPlanSignal,setCreatePlanSignal]=useState(0);
  const [jumpToPlan,setJumpToPlan]=useState<InstallmentLinkTarget>();
  const [receiptLink,setReceiptLink]=useState<ApiPatientPaymentListEntry|null>(null);
  const jumpRequest=useRef(0);
  const [paymentPatient, setPaymentPatient] = useState<ApiPatient | null>(null);
  const [organizationDuesRevision, setOrganizationDuesRevision] = useState(0);
  const [receiptView, setReceiptView] = useState<'payments'|'due'>('payments');
  const [duesVisited, setDuesVisited] = useState(false);
  const canSeeOrganizationDues = initialSection === 'receipts' &&
    ['finance.reports','finance.view_installment_plan','patients.read'].every(code=>grants.includes(code));
  const showOrganizationDues = canSeeOrganizationDues && receiptView === 'due';
  const paymentWorkspace = useRef<HTMLElement>(null);
  const canReadPaymentAccount = canRoutePatient && (grants.includes('finance.patient_summary.read') || grants.includes('finance.reports'));
  const canViewExpenses = grants.includes('finance.expense.view');
  const canPrintExpenses = canViewExpenses && grants.includes('finance.reports');
  const canCreateExpenses = grants.includes('finance.expense.create');
  const canReverseExpenses = grants.includes('finance.expense.reverse');
  const canViewChannels = grants.includes('finance.payment_channel.view');
  const canSeeAny = (canUsePatientWorkflow || canReadAccount) || (allowedSections.includes('cashbox') && (canViewCashbox || canAdjustCashbox)) || (allowedSections.includes('receipts') && canViewPayments) || (allowedSections.includes('expenses') && (canViewExpenses || canCreateExpenses));

  const sections = useMemo(() => ([
    ...(allowedSections.includes('cashbox') && (canViewCashbox || canAdjustCashbox) ? [{ id: 'cashbox' as const, label: 'صندوق' }] : []),
    ...(allowedSections.includes('receipts') && canViewPayments ? [{ id: 'receipts' as const, label: 'دریافت‌های بیماران' }] : []),
    ...(allowedSections.includes('expenses') && (canViewExpenses || canCreateExpenses) ? [{ id: 'expenses' as const, label: 'هزینه‌های مطب' }] : []),
  ]), [allowedSections, canViewCashbox, canAdjustCashbox, canViewPayments, canViewExpenses, canCreateExpenses]);
  const [section, setSection] = useState<Section>(() => sections.find(item=>item.id===navigation?.activePanel)?.id ?? sections.find(item=>item.id===initialSection)?.id ?? sections[0]?.id ?? initialSection);
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState(todayIso());
  const [balance, setBalance] = useState<ApiCashboxBalance | null>(null);
  const [movements, setMovements] = useState<ApiCashboxMovement[]>([]);
  const [payments, setPayments] = useState<ApiPatientPaymentListEntry[]>([]);
  const [expenses, setExpenses] = useState<ApiClinicExpense[]>([]);
  const expenseTotals = useMemo(() => expenses.reduce((totals, item) => ({
    gross: totals.gross + item.amount_rial,
    reversed: totals.reversed + item.reversed_amount_rial,
    net: totals.net + item.net_amount_rial,
  }), { gross: 0, reversed: 0, net: 0 }), [expenses]);
  const [channels, setChannels] = useState<ApiPaymentChannel[]>([]);
  const [channelsLoading, setChannelsLoading] = useState(false);
  const [loading, setLoading] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [nextOffset, setNextOffset] = useState<number | null>(null);
  const nextOffsetRef = useRef(0);
  const [count, setCount] = useState(0);
  const loadRequest = useRef(0);
  const [expenseLoadKey, setExpenseLoadKey] = useState('');
  const expenseQueryKey = JSON.stringify([dateFrom, dateTo]);
  const expensePrintReady = expenseLoadKey === expenseQueryKey && !loading && !loadingMore &&
    nextOffset === null && count > 0 && expenses.length === count &&
    new Set(expenses.map(item => item.expense_id)).size === count;
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [expenseModal, setExpenseModal] = useState(false);
  const [adjustmentModal, setAdjustmentModal] = useState(false);
  const [reversalTarget, setReversalTarget] = useState<ApiClinicExpense | null>(null);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState('');
  const [sourceKey, setSourceKey] = useState('');
  const [expenseDate, setExpenseDate] = useState(todayIso());
  const [expenseCategory, setExpenseCategory] = useState('');
  const [expensePayee, setExpensePayee] = useState('');
  const [expenseDescription, setExpenseDescription] = useState('');
  const [expenseAmount, setExpenseAmount] = useState('');
  const [expenseMethod, setExpenseMethod] = useState<'cash' | 'card' | 'transfer' | 'other'>('cash');
  const [expenseChannelId, setExpenseChannelId] = useState('');
  const [expenseReference, setExpenseReference] = useState('');
  const [adjustmentDirection, setAdjustmentDirection] = useState<'in' | 'out'>('in');
  const [adjustmentAmount, setAdjustmentAmount] = useState('');
  const [adjustmentReason, setAdjustmentReason] = useState('');
  const [openingBalance, setOpeningBalance] = useState(false);
  const [reversalDate, setReversalDate] = useState(todayIso());
  const [reversalAmount, setReversalAmount] = useState('');
  const [reversalReason, setReversalReason] = useState('');

  const loadChannels = useCallback(async () => {
    if (!canViewChannels) return;
    setChannelsLoading(true);
    try {
      const result = await financeApi.listPaymentChannels();
      setChannels(result.results.filter(item => item.is_active));
    } catch (reason) {
      setError(formatApiError(reason, 'دریافت کانال‌های پرداخت ناموفق بود.'));
    } finally { setChannelsLoading(false); }
  }, [canViewChannels]);

  const paymentScopeId=initialSection==='receipts'?paymentPatient?.id:undefined;
  const load = useCallback(async (append = false) => {
    const request = ++loadRequest.current;
    if (!append) setExpenseLoadKey('');
    if (!append) { nextOffsetRef.current = 0; setNextOffset(null); }
    setLoading(!append);
    setLoadingMore(append);
    setError('');
    try {
      if (section === 'cashbox') {
        const [summary, page] = await Promise.all([
          canViewCashbox ? financeOperationsApi.cashboxSummary() : Promise.resolve(null),
          canViewCashbox ? financeOperationsApi.listCashboxMovements({ date_from: dateFrom || undefined, date_to: dateTo || undefined, limit: 50, offset: append ? nextOffsetRef.current : 0 }) : Promise.resolve(null),
        ]);
        if (request !== loadRequest.current) return;
        if (summary) setBalance(summary);
        if (page) {
          setMovements(previous => append ? [...previous, ...page.results] : page.results);
          setCount(page.count);
          setNextOffset(page.next_offset);
          nextOffsetRef.current = page.next_offset ?? 0;
        }
      } else if (section === 'receipts' && canViewPayments) {
        const page = await financeOperationsApi.listPatientPayments({ ...(paymentScopeId?{patient_id:paymentScopeId}:{}), date_from: dateFrom || undefined, date_to: dateTo || undefined, limit: 50, offset: append ? nextOffsetRef.current : 0 });
        if (request !== loadRequest.current) return;
        setPayments(previous => append ? [...previous, ...page.results] : page.results);
        setCount(page.count);
        setNextOffset(page.next_offset);
        nextOffsetRef.current = page.next_offset ?? 0;
      } else if (section === 'expenses' && canViewExpenses) {
        const page: ApiClinicExpensePage = await financeOperationsApi.listExpenses({ date_from: dateFrom || undefined, date_to: dateTo || undefined, limit: 50, offset: append ? nextOffsetRef.current : 0 });
        if (request !== loadRequest.current) return;
        setExpenseLoadKey(expenseQueryKey);
        setExpenses(previous => append ? [...previous, ...page.results] : page.results);
        setCount(page.count);
        setNextOffset(page.next_offset);
        nextOffsetRef.current = page.next_offset ?? 0;
      }
    } catch (reason) {
      if (request !== loadRequest.current) return;
      setError(formatApiError(reason, 'دریافت اطلاعات مالی ناموفق بود.'));
      if (!append) {
        if (section === 'cashbox') { setBalance(null); setMovements([]); }
        if (section === 'receipts') setPayments([]);
        if (section === 'expenses') setExpenses([]);
      }
    } finally {
      if (request === loadRequest.current) { setLoading(false); setLoadingMore(false); }
    }
  }, [section, canViewCashbox, canViewPayments, canViewExpenses, dateFrom, dateTo, expenseQueryKey, paymentScopeId]);

  useEffect(() => { void loadChannels(); }, [loadChannels]);
  useEffect(() => { void load(false); }, [load]);

  function showInstallment(link:InstallmentLinkTarget){
    setJumpToPlan(link);setPatientPaymentTab('installments');
  }
  async function inspectReceipt(item:ApiPatientPaymentListEntry){
    if(!paymentPatient||paymentPatient.id!==item.patient_id){setReceiptLink(item);return;}
    const request=++jumpRequest.current;
    try{
      const data=await patientFinanceApi.listInstallmentPaymentLinks(item.patient_id,{receipt_id:item.ledger_entry_id});
      if(request!==jumpRequest.current)return;
      if(data.count===1&&data.results[0])showInstallment(data.results[0]);
      else setReceiptLink(item);
    }catch{if(request===jumpRequest.current)setReceiptLink(item);}
  }

  const cardChannels = channels.filter(channel => channel.channel_type === 'card_terminal');
  const bankChannels = channels.filter(channel => channel.channel_type === 'bank_account');
  const availableExpenseChannels = expenseMethod === 'card' ? cardChannels : bankChannels;
  const startForm = (kind: 'expense' | 'adjustment' | 'reversal') => {
    setFormError('');
    setSourceKey('');
    try { setSourceKey(createRecordId(kind)); }
    catch (reason) { setFormError(formatApiError(reason, 'ساخت شناسه امن ممکن نیست.')); }
  };

  const submitExpense = async (event: React.FormEvent) => {
    event.preventDefault();
    setFormError('');
    if (!jalaliDateLabel(expenseDate)) { setFormError('تاریخ هزینه را انتخاب کنید.'); return; }
    const amount = Number(expenseAmount);
    if (!Number.isSafeInteger(amount) || amount <= 0) { setFormError('مبلغ باید عدد صحیح مثبت بر حسب ریال باشد.'); return; }
    if (expenseCategory.trim().length < 2 || expenseDescription.trim().length < 2) { setFormError('دسته‌بندی و شرح هزینه الزامی است.'); return; }
    if (!sourceKey) { setFormError('شناسه امن ثبت هزینه آماده نیست.'); return; }
    if ((expenseMethod === 'card' || expenseMethod === 'transfer') && !availableExpenseChannels.some(item => item.id === expenseChannelId)) {
      setFormError('کانال پرداخت فعال و معتبر را انتخاب کنید.'); return;
    }
    if (expenseMethod === 'transfer' && !expenseReference.trim()) { setFormError('برای انتقال بانکی، شناسه پرداخت الزامی است.'); return; }
    setSaving(true);
    try {
      await financeOperationsApi.createExpense({
        expense_date: expenseDate,
        category: expenseCategory.trim(),
        payee: expensePayee.trim(),
        description: expenseDescription.trim(),
        amount_rial: amount,
        payment_method: expenseMethod,
        ...(expenseMethod === 'card' || expenseMethod === 'transfer' ? { payment_channel_id: expenseChannelId } : {}),
        ...(expenseMethod === 'transfer' ? { payment_reference: expenseReference.trim() } : {}),
        source_key: sourceKey,
      });
      setExpenseModal(false);
      setNotice('هزینه در دفتر مالی سرور ثبت شد.');
      setExpenseCategory(''); setExpensePayee(''); setExpenseDescription(''); setExpenseAmount('');
      setExpenseMethod('cash'); setExpenseChannelId(''); setExpenseReference('');
      await load(false);
    } catch (reason) {
      setFormError(formatApiError(reason, 'ثبت هزینه ناموفق بود. در صورت خطای شبکه با همین شناسه دوباره تلاش کنید.'));
    } finally { setSaving(false); }
  };

  const submitAdjustment = async (event: React.FormEvent) => {
    event.preventDefault();
    setFormError('');
    const amount = Number(adjustmentAmount);
    if (!Number.isSafeInteger(amount) || amount <= 0 || adjustmentReason.trim().length < 3 || !sourceKey) {
      setFormError('مبلغ مثبت، دلیل حداقل سه‌حرفی و شناسه امن الزامی است.'); return;
    }
    if (openingBalance && adjustmentDirection !== 'in') { setFormError('موجودی افتتاحیه فقط باید ورودی باشد.'); return; }
    setSaving(true);
    try {
      await financeOperationsApi.createCashboxAdjustment({
        direction: adjustmentDirection, amount_rial: amount, reason: adjustmentReason.trim(),
        source_key: sourceKey, ...(openingBalance ? { opening_balance: true } : {}),
      });
      setAdjustmentModal(false);
      setNotice('تعدیل صندوق در سرور ثبت شد.');
      setAdjustmentAmount(''); setAdjustmentReason(''); setOpeningBalance(false);
      await load(false);
    } catch (reason) {
      setFormError(formatApiError(reason, 'ثبت تعدیل صندوق ناموفق بود. در صورت خطای شبکه با همان شناسه دوباره تلاش کنید.'));
    } finally { setSaving(false); }
  };

  const submitReversal = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!reversalTarget) return;
    setFormError('');
    if (!jalaliDateLabel(reversalDate) || reversalDate < reversalTarget.expense_date) {
      setFormError('تاریخ برگشت نباید قبل از تاریخ هزینه باشد.'); return;
    }
    const amount = Number(reversalAmount);
    if (!Number.isSafeInteger(amount) || amount <= 0 || amount > reversalTarget.net_amount_rial || reversalReason.trim().length < 3 || !sourceKey) {
      setFormError('مبلغ برگشت باید مثبت و حداکثر برابر مانده برگشت‌نخورده باشد؛ دلیل و شناسه امن نیز الزامی است.'); return;
    }
    setSaving(true);
    try {
      await financeOperationsApi.reverseExpense(reversalTarget.expense_id, {
        reversal_date: reversalDate, amount_rial: amount, reason: reversalReason.trim(), source_key: sourceKey,
      });
      setReversalTarget(null);
      setNotice('برگشت هزینه در سرور ثبت شد.');
      setReversalAmount(''); setReversalReason('');
      await load(false);
    } catch (reason) {
      setFormError(formatApiError(reason, 'ثبت برگشت هزینه ناموفق بود. در صورت خطای شبکه با همان شناسه دوباره تلاش کنید.'));
    } finally { setSaving(false); }
  };

  const tabClass = (active: boolean) => `rounded-lg px-4 py-2 text-xs font-bold transition ${active ? 'bg-[#59A7F5] text-white' : 'border border-[#3D4050] text-[#B9B8C8] hover:bg-[#2B2D39]'}`;
  const fieldClass = 'mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-[#F4F3F8]';
  const money = (value: number) => `${formatRial(value)} ریال`;

  if (!canSeeAny) return <div role="alert" className="rounded-2xl border border-amber-400/30 bg-amber-400/10 p-6 text-sm text-amber-100">هیچ‌یک از مجوزهای مشاهده صندوق، دریافت‌های بیماران یا هزینه‌های مطب برای این حساب فعال نیست.</div>;

  return (
    <section className={initialSection === 'receipts' ? "payment-receipt-workspace space-y-4" : "space-y-5"} dir="rtl">
      {initialSection === 'receipts' && <header className="payment-module-heading">
        <div><p>خانه / امور مالی بیمار</p><h2>{showOrganizationDues ? 'سررسید و پرداخت اقساط' : 'دریافت‌ها و پرداخت‌ها'}</h2></div>
        {canSeeOrganizationDues && <nav aria-label="صفحات پرداخت و اقساط" className="payment-module-switch">
          <button type="button" aria-pressed={!showOrganizationDues} onClick={()=>setReceiptView('payments')}>دریافت وجه و سوابق</button>
          <button type="button" aria-pressed={showOrganizationDues} onClick={()=>{setDuesVisited(true);setReceiptView('due');}}>سررسیدهای سازمانی</button>
        </nav>}
      </header>}
      <div hidden={showOrganizationDues} className="space-y-4">
      {!embeddedAccounting && (initialSection !== 'receipts' || !paymentPatient) && <header className="payment-receipt-route-heading flex flex-col justify-between gap-4 rounded-2xl border border-[#3D4050] bg-[#242631] p-5 shadow-sm md:flex-row md:items-center">
        <div><h2 className="text-base font-bold text-[#F4F3F8]">{initialSection === 'receipts' ? 'انتخاب بیمار' : 'حسابداری و مدیریت مالی مطب'}</h2><p className="mt-1 text-xs text-[#B9B8C8]">{initialSection === 'receipts' ? 'دریافت وجه، تخفیف و اقساط بیمار' : 'گردش صندوق، هزینه‌های مطب و حساب بیمار را بررسی کنید.'} همهٔ مبالغ به ریال‌اند.</p></div>
        {canUsePatientWorkflow&&!paymentPatient&&<TreatmentPatientLookup inline firstMatchOnly submitText="بارگذاری مالی" title="انتخاب بیمار برای پرداخت و اقساط" onSelect={patient=>{
          ++jumpRequest.current;setJumpToPlan(undefined);setPatientPaymentTab('history');setCreatePlanSignal(0);setPaymentPatient(patient);
          if(canReadPaymentAccount) void loadAccount(patient);
        }}/>}
        {canReadAccount && <button type="button" aria-expanded={accountOpen} onClick={()=>setAccountOpen(value=>!value)} className="rounded-xl bg-[#59A7F5] px-4 py-2.5 text-xs font-bold text-white">جستجوی حساب بیمار</button>}
      </header>}

      {canReadAccount && accountOpen && <div className="space-y-3">
        <TreatmentPatientLookup firstMatchOnly title="جستجوی حساب بیمار" submitText="جستجوی حساب" onSelect={patient=>void loadAccount(patient)}/>
        {accountLoading && <p role="status" className="text-sm">در حال دریافت حساب بیمار…</p>}
        {accountError && <p role="alert" className="text-sm text-[#EF8B96]">{accountError}</p>}
        {account && <section className="space-y-2 rounded-xl border border-[#3D4050] bg-[#242631] p-4">
          <h3 className="font-bold">{account.first_name} {account.last_name} · پروندهٔ {toPersianDigits(account.file_number)}</h3><p className="text-sm">{account.national_id?.trim()||!account.alternate_identifier?.trim()?'کد ملی':'شناسه اتباع'}: <bdi dir="ltr">{toPersianDigits(account.national_id?.trim()||account.alternate_identifier?.trim()||'ثبت نشده')}</bdi></p>
          {account.financial_summary ? <dl className="grid gap-3 sm:grid-cols-2">
            <div className="rounded-lg border border-[#3D4050] p-3"><dt>ماندهٔ حساب</dt><dd className="font-bold">{money(account.financial_summary.balance_rial)}</dd></div>
            <div className="rounded-lg border border-[#3D4050] p-3"><dt>ماندهٔ اقساط</dt><dd className="font-bold">{money(account.financial_summary.installment_remaining_rial)}</dd></div>
          </dl> : <p className="text-sm">خلاصهٔ مالی این پرونده از سرور دریافت نشد.</p>}
        </section>}
      </div>}

      {paymentPatient && canUsePatientWorkflow && <section ref={paymentWorkspace} key={paymentPatient.id} tabIndex={-1} aria-label="پرداخت بیمار انتخاب‌شده" className="space-y-3">
        <header className="payment-receipt-patient flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#3D4050] bg-[#242631] p-4">
          <div className="payment-patient-identity">
            <h3 className="font-bold">{paymentPatient.first_name} {paymentPatient.last_name}</h3>
            <div className="payment-patient-fields payment-main-details text-xs">
              <div><small>شماره پرونده</small><bdi>{toPersianDigits(String(paymentPatient.file_number).replace(/^0+(?=\d)/, ''))}</bdi></div>
              <div className="min-w-0"><small>{paymentPatient.national_id?.trim()||!paymentPatient.alternate_identifier?.trim()?'کد ملی':'شناسه اتباع'}</small><bdi dir="ltr" className="whitespace-nowrap tabular-nums font-semibold">{toPersianDigits(paymentPatient.national_id?.trim()||paymentPatient.alternate_identifier?.trim()||'ثبت نشده')}</bdi></div>
              <div><small>تلفن بیمار</small>{[paymentPatient.mobile,paymentPatient.landline].filter(Boolean).map((value,index)=><bdi key={index} dir="ltr">{value}</bdi>)}{!paymentPatient.mobile&&!paymentPatient.landline&&<span>—</span>}</div>
              <div><small>پزشک معالج</small><strong>{paymentPatient.primary_doctor?.full_name || '—'}</strong></div>
              {canReadPaymentAccount && account?.id===paymentPatient.id && account.financial_summary && <>
                <div className="payment-balance-detail"><small>{account.financial_summary.balance_rial<0?'اعتبار بیمار':'بدهی عادی'}</small><strong>{money(account.financial_summary.balance_rial<0?-account.financial_summary.balance_rial:account.financial_summary.non_installment_debt_rial??account.financial_summary.balance_rial)}</strong></div>
                <div className="payment-balance-detail"><small>مانده اقساط</small><strong>{money(account.financial_summary.installment_remaining_rial)}</strong></div>
              </>}
              {canReadPaymentAccount && accountLoading && <span role="status">در حال دریافت مانده حساب…</span>}
              {canReadPaymentAccount && accountError && <span role="alert">{accountError}</span>}
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
           <button className="patient-installment-row-action" type="button" onClick={()=>{++jumpRequest.current;setPaymentPatient(null);setJumpToPlan(undefined);setCreatePlanSignal(0);setPatientPaymentTab('history');}}>تعویض پرونده</button>
           {initialSection==='receipts'&&!readOnly&&grants.includes('finance.create_installment_plan')&&<button type="button" className="payment-receipt-submit rounded-lg px-3 py-2 text-sm" onClick={()=>{setPatientPaymentTab('installments');setCreatePlanSignal(x=>x+1);}}>ایجاد طرح اقساط</button>}
          </div>
        </header>
        {canRecord && <ApiPatientPaymentPanel key={receiptFormRevision} embedded receiptWorkspace={initialSection === 'receipts'}
          accountBalanceRial={account?.id===paymentPatient.id ? ((account.financial_summary?.balance_rial??0)<0?account.financial_summary?.balance_rial:account.financial_summary?.non_installment_debt_rial??account.financial_summary?.balance_rial) : undefined} patientId={paymentPatient.id} grants={grants} canRecordPayment={canRecord}
          reservedDebtRial={account?.id===paymentPatient.id ? account.financial_summary?.installment_remaining_rial : undefined}
          ordinaryDebtRial={account?.id===paymentPatient.id ? account.financial_summary?.non_installment_debt_rial : undefined}
          patientName={paymentPatient.first_name+' '+paymentPatient.last_name} canReadChannels={canViewChannels}
          canPrint={canViewPayments && grants.includes('finance.patient_payment.print')} onRecorded={()=>{if(canViewPayments)void load(false);if(canReadPaymentAccount)void loadAccount(paymentPatient);}} onClose={()=>setReceiptFormRevision(v=>v+1)}/>}
        {initialSection==='receipts'&&canUseInstallments&&<nav aria-label="پرداخت‌ها و اقساط بیمار" className="payment-module-switch payment-patient-tabs">
          <button type="button" aria-pressed={patientPaymentTab==='history'} onClick={()=>{setPatientPaymentTab('history');setJumpToPlan(undefined);setCreatePlanSignal(0);}}>سوابق پرداخت‌ها</button>
          <button type="button" aria-pressed={patientPaymentTab==='installments'} onClick={()=>setPatientPaymentTab('installments')}>اقساط بیمار</button>
        </nav>}
        {canUseInstallments && (initialSection!=='receipts'||patientPaymentTab==='installments') && <ApiPatientInstallmentsPanel key={jumpToPlan?.installment_id??'list'} jump={jumpToPlan} createSignal={createPlanSignal} patientId={paymentPatient.id}
          patientName={paymentPatient.first_name+' '+paymentPatient.last_name} grants={readOnly?grants.filter(code=>code==='finance.view_installment_plan'):grants}
          onRecorded={()=>{setOrganizationDuesRevision(n=>n+1);if(canViewPayments)void load(false);if(canReadPaymentAccount)void loadAccount(paymentPatient);}}/>}
      </section>}
      {sections.length>0 && <>
      {sections.length>1 && <nav aria-label="بخش‌های مالی" className="flex flex-wrap items-center gap-2 border-b border-[#30323E] pb-2 text-xs font-medium">{sections.map(item => <button key={item.id} aria-pressed={section===item.id} type="button" onClick={() => setSection(item.id)} className={tabClass(section === item.id)}>{item.label}</button>)}</nav>}

      {section !== 'receipts' && (<div className="flex flex-wrap items-end gap-3 rounded-xl border border-[#3D4050] bg-[#242631] p-3">
        <div className="min-w-[180px] flex-1"><JalaliDateControl label="از تاریخ" value={dateFrom} max={dateTo || undefined} optional onChange={setDateFrom}/></div>
        <div className="min-w-[180px] flex-1"><JalaliDateControl label="تا تاریخ" value={dateTo} min={dateFrom || undefined} optional onChange={setDateTo}/></div>
        <button type="button" onClick={() => void load(false)} disabled={loading} className="inline-flex h-10 items-center gap-2 rounded-lg bg-[#343644] px-4 text-xs font-bold text-white disabled:opacity-50"><RefreshCw size={14} className={loading ? 'animate-spin' : ''}/> به‌روزرسانی</button>
      </div>)}

      {notice && <div role="status" className="flex items-center gap-2 rounded-lg border border-emerald-400/30 bg-emerald-400/10 p-3 text-xs text-emerald-200"><CheckCircle2 size={15}/>{notice}</div>}
      {error && <div role="alert" className="flex items-start gap-2 rounded-lg border border-rose-400/30 bg-rose-400/10 p-3 text-xs text-rose-200"><AlertCircle size={15}/>{error}</div>}
      {loading && <div role="status" className="flex items-center gap-2 rounded-xl border border-[#3D4050] bg-[#242631] p-5 text-sm text-[#B9B8C8]"><Loader2 size={16} className="animate-spin"/>در حال دریافت اطلاعات از سرور...</div>}

      {!loading && section === 'cashbox' && <div className="space-y-4">
        {canViewCashbox && balance && <><p className="text-[11px] text-[#85869A]">مانده و جمع‌های صندوق تجمعی هستند؛ فهرست گردش بر اساس بازه انتخاب‌شده فیلتر می‌شود.</p><div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <div className="rounded-xl border border-[#3D4050] bg-[#242631] p-4"><p className="text-xs text-[#A6A7B8]">مجموع ورودی صندوق</p><p className="mt-2 text-xl font-bold text-emerald-200">{money(balance.cash_in_rial)}</p></div>
          <div className="rounded-xl border border-[#3D4050] bg-[#242631] p-4"><p className="text-xs text-[#A6A7B8]">مجموع خروجی صندوق</p><p className="mt-2 text-xl font-bold text-rose-200">{money(balance.cash_out_rial)}</p></div>
          <div className="rounded-xl border border-[#3D4050] bg-[#242631] p-4"><p className="text-xs text-[#A6A7B8]">مانده صندوق</p><p className="mt-2 text-xl font-bold text-[#F4F3F8]">{money(balance.balance_rial)}</p></div>
        </div></>}
        <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="text-sm font-bold text-[#F4F3F8]">گردش صندوق ({toPersianDigits(count)} مورد)</h3>{canAdjustCashbox && <button type="button" onClick={() => { startForm('adjustment'); setAdjustmentModal(true); }} className="inline-flex items-center gap-2 rounded-lg bg-[#59A7F5] px-3 py-2 text-xs font-bold text-white"><Plus size={14}/> تعدیل صندوق</button>}</div>
        {!canViewCashbox && <p className="rounded-lg border border-amber-400/30 bg-amber-400/10 p-3 text-xs text-amber-100">مجوز مشاهده گردش و مانده صندوق برای این حساب فعال نیست؛ فقط عملیات تعدیل مجاز نمایش داده می‌شود.</p>}
        {canViewCashbox && <div className="overflow-x-auto rounded-xl border border-[#3D4050] bg-[#242631]"><table className="w-full min-w-[720px] text-right text-xs"><thead className="bg-[#1D1F29] text-[#85869A]"><tr><th className="p-3">تاریخ</th><th className="p-3">نوع</th><th className="p-3">جهت</th><th className="p-3">مبلغ</th><th className="p-3">شرح</th><th className="p-3">شناسه</th></tr></thead><tbody className="divide-y divide-[#3D4050]">{movements.map(item => <tr key={item.id}><td className="p-3 text-[#B9B8C8]">{dateTimeLabel(item.created_at)}</td><td className="p-3 text-[#F4F3F8]">{movementLabel[item.movement_type] || item.movement_type}</td><td className="p-3"><span className={item.direction === 'in' ? 'text-emerald-200' : 'text-rose-200'}>{item.direction === 'in' ? 'ورودی' : 'خروجی'}</span></td><td className="p-3 font-bold">{money(item.amount_rial)}</td><td className="p-3 text-[#B9B8C8]">{item.reason || '—'}</td><td className="p-3 font-mono text-[10px] text-[#85869A]">{item.id.slice(0, 8)}</td></tr>)}{movements.length === 0 && <tr><td colSpan={6} className="p-8 text-center text-[#85869A]">گردشی در این بازه ثبت نشده است.</td></tr>}</tbody></table></div>}
        {canViewCashbox && nextOffset !== null && <div className="text-center"><button type="button" disabled={loadingMore} onClick={() => void load(true)} className="rounded-lg border border-[#3D4050] px-4 py-2 text-xs text-[#B9B8C8] disabled:opacity-40">{loadingMore ? 'در حال دریافت...' : 'دریافت موارد بیشتر'}</button></div>}
      </div>}

      {section === 'receipts' && canViewPayments && !(paymentPatient&&initialSection==='receipts'&&patientPaymentTab==='installments') && <div className="payment-receipt-history space-y-3">
        <h3 className="text-sm font-bold text-[#F4F3F8]">{paymentScopeId?'سوابق پرداخت‌های بیمار':'تاریخچه پرداخت‌های مطب'} ({toPersianDigits(count)} سند)</h3>
        <div className="flex flex-wrap items-end gap-3 payment-receipt-history-filters rounded-xl p-3">
        <div className="min-w-[180px] flex-1"><JalaliDateControl label="از تاریخ" value={dateFrom} max={dateTo || undefined} optional onChange={setDateFrom}/></div>
        <div className="min-w-[180px] flex-1"><JalaliDateControl label="تا تاریخ" value={dateTo} min={dateFrom || undefined} optional onChange={setDateTo}/></div>
        <button type="button" onClick={() => void load(false)} disabled={loading} className="inline-flex h-10 items-center gap-2 rounded-lg payment-history-refresh px-4 text-xs font-bold disabled:opacity-50"><RefreshCw size={14} className={loading ? 'animate-spin' : ''}/> به‌روزرسانی</button>
      </div>
        {!loading && <ApiRecentPaymentsTable entries={payments} onInstallmentReceipt={grants.includes('patients.read')&&grants.includes('finance.view_installment_plan')?inspectReceipt:undefined} canPrint={canRoutePatient && canViewPayments && grants.includes('finance.patient_payment.print')}/>}
        {!loading && nextOffset !== null && <div className="text-center"><button type="button" disabled={loadingMore} onClick={() => void load(true)} className="rounded-lg border border-[#3D4050] px-4 py-2 text-xs text-[#B9B8C8] disabled:opacity-40">{loadingMore ? 'در حال دریافت...' : 'دریافت موارد بیشتر'}</button></div>}
      </div>}

      {receiptLink&&<InstallmentPaymentLinks patientId={receiptLink.patient_id} receiptId={receiptLink.ledger_entry_id} close={()=>setReceiptLink(null)}
        onJump={paymentPatient?.id===receiptLink.patient_id?showInstallment:!paymentPatient&&canRoutePatient?(link)=>{
          const request=++jumpRequest.current;
          void patientsApi.get(receiptLink.patient_id).then(patient=>{
            if(request!==jumpRequest.current)return;
            setPaymentPatient(patient);if(canReadPaymentAccount)void loadAccount(patient);showInstallment(link);
          }).catch(cause=>{if(request===jumpRequest.current)setError(formatApiError(cause,'باز کردن پروندهٔ قسط ناموفق بود.'));});
        }:undefined}/>}
      {!loading && section === 'expenses' && <div className="space-y-3">
        {!canViewExpenses && <p className="rounded-lg border border-amber-400/30 bg-amber-400/10 p-3 text-xs text-amber-100">مجوز مشاهده سوابق هزینه فعال نیست؛ فقط امکان ثبت هزینه جدید فراهم است.</p>}
        <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="text-sm font-bold text-[#F4F3F8]">هزینه‌های مطب {canViewExpenses ? `(${toPersianDigits(count)} مورد)` : '(فقط ثبت هزینه)'}</h3><div className="flex flex-wrap gap-2">{canPrintExpenses && <button type="button" disabled={!expensePrintReady} aria-describedby={nextOffset !== null ? 'expense-print-help' : undefined} onClick={() => { if (expensePrintReady) printElement('.api-expense-print'); }} className="inline-flex items-center gap-2 rounded-lg border border-[#3D4050] px-3 py-2 text-xs font-bold disabled:opacity-40"><Printer size={14}/> چاپ هزینه‌ها</button>}{canCreateExpenses && <button type="button" onClick={() => { setExpenseDate(todayIso()); startForm('expense'); setExpenseModal(true); }} className="inline-flex items-center gap-2 rounded-lg bg-[#59A7F5] px-3 py-2 text-xs font-bold text-white"><Plus size={14}/> ثبت هزینه</button>}</div></div>
        {canPrintExpenses && nextOffset !== null && <p id="expense-print-help" className="text-xs text-[#A6A7B8]">برای چاپ کامل، همهٔ ردیف‌های این بازه را بارگیری کنید یا بازه را کوتاه‌تر کنید.</p>}
        {canPrintExpenses && expensePrintReady && <section dir="rtl" className="print-surface api-expense-print hidden text-sm">
          <header className="mb-4"><h2 className="text-lg font-bold">گزارش هزینه‌های مطب</h2><p>از {dateFrom ? dateLabel(dateFrom) : 'ابتدا'} تا {dateTo ? dateLabel(dateTo) : 'آخرین ثبت'} · {toPersianDigits(count)} مورد</p><p>ناخالص: {money(expenseTotals.gross)} · برگشت: {money(expenseTotals.reversed)} · خالص: {money(expenseTotals.net)}</p></header>
          <table><thead><tr>{['تاریخ', 'سرفصل و شرح', 'روش پرداخت', 'ناخالص', 'برگشت', 'خالص', 'ثبت‌کننده'].map(label => <th key={label}>{label}</th>)}</tr></thead>
          <tbody>{expenses.map(item => <tr key={item.expense_id}><td>{dateLabel(item.expense_date)}</td><td>{item.category} · {item.description}</td><td>{paymentMethodLabel[item.payment_method] || item.payment_method}</td><td>{money(item.amount_rial)}</td><td>{money(item.reversed_amount_rial)}</td><td>{money(item.net_amount_rial)}</td><td>{item.created_by}</td></tr>)}</tbody></table>
        </section>}
        {canViewExpenses && <div className="grid grid-cols-1 gap-3 sm:grid-cols-3"><div className="rounded-lg border border-[#3D4050] bg-[#242631] p-3 text-xs"><span className="text-[#A6A7B8]">ناخالص موارد بارگذاری‌شده</span><strong className="mt-1 block">{money(expenseTotals.gross)}</strong></div><div className="rounded-lg border border-[#3D4050] bg-[#242631] p-3 text-xs"><span className="text-[#A6A7B8]">برگشت موارد بارگذاری‌شده</span><strong className="mt-1 block">{money(expenseTotals.reversed)}</strong></div><div className="rounded-lg border border-[#3D4050] bg-[#242631] p-3 text-xs"><span className="text-[#A6A7B8]">خالص موارد بارگذاری‌شده</span><strong className="mt-1 block">{money(expenseTotals.net)}</strong></div></div>}
        {canViewExpenses && <div className="space-y-3">{expenses.map(item => <article key={item.expense_id} className="rounded-xl border border-[#3D4050] bg-[#242631] p-4"><div className="flex flex-wrap items-start justify-between gap-3"><div><h4 className="text-sm font-bold text-[#F4F3F8]">{item.category} · {item.description}</h4><p className="mt-1 text-[11px] text-[#A6A7B8]">{dateLabel(item.expense_date)} · {item.payee || 'بدون پرداخت‌گیرنده'} · {paymentMethodLabel[item.payment_method] || item.payment_method}</p></div><div className="text-left"><strong className="text-sm">{money(item.net_amount_rial)}</strong><p className="text-[10px] text-[#85869A]">خالص از {money(item.amount_rial)}</p></div></div><div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#A6A7B8]"><span>{item.payment_channel || 'بدون کانال پرداخت'}{item.payment_reference ? ' · '+item.payment_reference : ''}</span>{canReverseExpenses && item.net_amount_rial > 0 && <button type="button" onClick={() => { setReversalTarget(item); setReversalAmount(''); setReversalDate(item.expense_date > todayIso() ? item.expense_date : todayIso()); startForm('reversal'); }} className="rounded-lg border border-amber-400/30 px-3 py-1.5 text-amber-200">ثبت برگشت</button>}</div>{item.reversals.length > 0 && <details className="mt-3 rounded-lg bg-[#1D1F29] p-3"><summary className="cursor-pointer text-xs text-[#B9B8C8]">سوابق برگشت ({toPersianDigits(item.reversals.length)})</summary><ul className="mt-2 space-y-2">{item.reversals.map(reversal => <li key={reversal.id} className="text-[11px] text-[#A6A7B8]">{dateLabel(reversal.reversal_date)} · {money(reversal.amount_rial)} · {reversal.reason} · {reversal.created_by}</li>)}</ul></details>}</article>)}{expenses.length === 0 && <div className="rounded-xl border border-[#3D4050] bg-[#242631] p-8 text-center text-sm text-[#85869A]">هزینه‌ای در این بازه ثبت نشده است.</div>}</div>}
        {canViewExpenses && nextOffset !== null && <div className="text-center"><button type="button" disabled={loadingMore} onClick={() => void load(true)} className="rounded-lg border border-[#3D4050] px-4 py-2 text-xs text-[#B9B8C8] disabled:opacity-40">{loadingMore ? 'در حال دریافت...' : 'دریافت موارد بیشتر'}</button></div>}
      </div>}

      </>}

      {expenseModal && <div className="fixed inset-0 z-[90] flex items-center justify-center bg-black/75 p-4" role="dialog" aria-modal="true" aria-labelledby="create-expense-title"><form onSubmit={submitExpense} className="max-h-[90vh] w-full max-w-xl space-y-3 overflow-y-auto rounded-2xl border border-[#3D4050] bg-[#242631] p-5"><h3 id="create-expense-title" className="text-sm font-bold">ثبت هزینه جدید</h3><div className="grid grid-cols-1 gap-3 sm:grid-cols-2"><JalaliDateControl label="تاریخ هزینه" value={expenseDate} onChange={setExpenseDate}/><label className="text-xs text-[#B9B8C8]">مبلغ (ریال)<CurrencyInput min={1} required value={expenseAmount} onValueChange={digits => setExpenseAmount(digits)} className={fieldClass}/></label><label className="text-xs text-[#B9B8C8]">دسته‌بندی<input required minLength={2} maxLength={100} value={expenseCategory} onChange={e => setExpenseCategory(e.target.value)} className={fieldClass}/></label><label className="text-xs text-[#B9B8C8]">پرداخت‌گیرنده<input maxLength={160} value={expensePayee} onChange={e => setExpensePayee(e.target.value)} className={fieldClass}/></label><label className="text-xs text-[#B9B8C8] sm:col-span-2">شرح<input required minLength={2} maxLength={500} value={expenseDescription} onChange={e => setExpenseDescription(e.target.value)} className={fieldClass}/></label><label className="text-xs text-[#B9B8C8]">روش پرداخت<select value={expenseMethod} onChange={e => { setExpenseMethod(e.target.value as typeof expenseMethod); setExpenseChannelId(''); }} className={fieldClass}><option value="cash">نقدی</option>{canViewChannels && cardChannels.length > 0 && <option value="card">کارت‌خوان</option>}{canViewChannels && bankChannels.length > 0 && <option value="transfer">انتقال بانکی</option>}<option value="other">سایر</option></select></label>{(expenseMethod === 'card' || expenseMethod === 'transfer') && <label className="text-xs text-[#B9B8C8]">کانال پرداخت<select required value={expenseChannelId} onChange={e => setExpenseChannelId(e.target.value)} className={fieldClass}><option value="">انتخاب کنید</option>{availableExpenseChannels.map(channel => <option key={channel.id} value={channel.id}>{channel.name}{channel.bank_name ? ' · '+channel.bank_name : ''}</option>)}</select></label>}{expenseMethod === 'transfer' && <label className="text-xs text-[#B9B8C8] sm:col-span-2">شناسه پرداخت<input required maxLength={120} value={expenseReference} onChange={e => setExpenseReference(e.target.value)} className={fieldClass}/></label>}</div>{(expenseMethod === 'card' || expenseMethod === 'transfer') && (channelsLoading || !canViewChannels || availableExpenseChannels.length === 0) && <p className="text-xs text-amber-200">برای انتخاب این روش، مجوز مشاهده و کانال پرداخت فعال متناظر لازم است.</p>}{formError && <p role="alert" className="text-xs text-rose-200">{formError}</p>}<div className="flex justify-end gap-2"><button type="button" disabled={saving} onClick={() => setExpenseModal(false)} className="rounded-lg border border-[#3D4050] px-4 py-2 text-xs">انصراف</button><button disabled={saving || !sourceKey} className="rounded-lg bg-[#59A7F5] px-4 py-2 text-xs font-bold text-white disabled:opacity-40">{saving ? 'در حال ثبت...' : 'ثبت هزینه'}</button></div></form></div>}

      {adjustmentModal && <div className="fixed inset-0 z-[90] flex items-center justify-center bg-black/75 p-4"><form onSubmit={submitAdjustment} className="w-full max-w-md space-y-3 rounded-2xl border border-[#3D4050] bg-[#242631] p-5"><h3 className="text-sm font-bold">تعدیل صندوق</h3><label className="block text-xs text-[#B9B8C8]">جهت<select value={adjustmentDirection} onChange={e => setAdjustmentDirection(e.target.value as 'in' | 'out')} className={fieldClass}><option value="in">ورودی</option><option value="out">خروجی</option></select></label><label className="block text-xs text-[#B9B8C8]">مبلغ (ریال)<CurrencyInput min={1} required value={adjustmentAmount} onValueChange={digits => setAdjustmentAmount(digits)} className={fieldClass}/></label><label className="block text-xs text-[#B9B8C8]">دلیل<input required minLength={3} maxLength={500} value={adjustmentReason} onChange={e => setAdjustmentReason(e.target.value)} className={fieldClass}/></label><label className="flex items-center gap-2 text-xs text-[#B9B8C8]"><input type="checkbox" checked={openingBalance} onChange={e => { setOpeningBalance(e.target.checked); if (e.target.checked) setAdjustmentDirection('in'); }}/> ثبت به‌عنوان موجودی افتتاحیه</label>{formError && <p role="alert" className="text-xs text-rose-200">{formError}</p>}<div className="flex justify-end gap-2"><button type="button" disabled={saving} onClick={() => setAdjustmentModal(false)} className="rounded-lg border border-[#3D4050] px-4 py-2 text-xs">انصراف</button><button disabled={saving || !sourceKey} className="rounded-lg bg-[#59A7F5] px-4 py-2 text-xs font-bold text-white disabled:opacity-40">{saving ? 'در حال ثبت...' : 'ثبت تعدیل'}</button></div></form></div>}

      {reversalTarget && <div className="fixed inset-0 z-[90] flex items-center justify-center bg-black/75 p-4" role="dialog" aria-modal="true" aria-labelledby="reverse-expense-title"><form onSubmit={submitReversal} className="w-full max-w-md space-y-3 rounded-2xl border border-[#3D4050] bg-[#242631] p-5"><h3 id="reverse-expense-title" className="text-sm font-bold">برگشت هزینه</h3><p className="text-xs text-[#A6A7B8]">مبلغ برگشت‌نخورده: {money(reversalTarget.net_amount_rial)}</p><JalaliDateControl label="تاریخ برگشت" value={reversalDate} min={reversalTarget.expense_date} onChange={setReversalDate}/><label className="block text-xs text-[#B9B8C8]">مبلغ (ریال)<CurrencyInput min={1} max={reversalTarget.net_amount_rial} required value={reversalAmount} onValueChange={digits => setReversalAmount(digits)} className={fieldClass}/></label><label className="block text-xs text-[#B9B8C8]">دلیل<input required minLength={3} maxLength={500} value={reversalReason} onChange={e => setReversalReason(e.target.value)} className={fieldClass}/></label>{formError && <p role="alert" className="text-xs text-rose-200">{formError}</p>}<div className="flex justify-end gap-2"><button type="button" disabled={saving} onClick={() => setReversalTarget(null)} className="rounded-lg border border-[#3D4050] px-4 py-2 text-xs">انصراف</button><button disabled={saving || !sourceKey} className="rounded-lg bg-[#59A7F5] px-4 py-2 text-xs font-bold text-white disabled:opacity-40">{saving ? 'در حال ثبت...' : 'ثبت برگشت'}</button></div></form></div>}
      </div>
      {canSeeOrganizationDues && duesVisited && <div hidden={!showOrganizationDues}>
        <ApiOrganizationInstallmentDues initiallyOpen refreshKey={organizationDuesRevision} onOpenPatient={canUseInstallments ? async patientId => {
          if (paymentPatient && paymentPatient.id !== patientId) {
            throw new Error('ابتدا در صفحهٔ دریافت وجه، کار بیمار فعلی را تمام کنید یا انصراف بزنید.');
          }
          if (!paymentPatient) {
            const selected = await patientsApi.get(patientId);
            setPaymentPatient(selected);
            if (canReadPaymentAccount) void loadAccount(selected);
          }
          setReceiptView('payments');
          window.setTimeout(() => {
            paymentWorkspace.current?.focus({preventScroll:true});
            paymentWorkspace.current?.scrollIntoView?.({behavior:'smooth',block:'start'});
          },0);
        } : undefined}/>
      </div>}
    </section>
  );
};
