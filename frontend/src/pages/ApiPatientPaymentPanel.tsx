import { useOperationNotice } from '../context/operationNotice';
import { CurrencyInput } from '../components/common/CurrencyInput';
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { AlertCircle, CheckCircle2, Loader2, Plus, Trash2, X } from 'lucide-react';
import { financeApi, patientFinanceApi, type ApiPaymentChannel, type PatientPaymentCreateInput, type PatientPaymentReceipt } from '../api/finance';
import { ApiError, formatApiError } from '../api/client';
import { PatientPrint } from './PatientPrint';
import { createRecordId } from '../utils/ids';
import { toEnglishDigits, toPersianDigits } from '../utils/jalali';

export type InstallmentPaymentTarget = {
  planId: string;
  revisionId: string;
  installmentId?: string;
  amountRial: number;
};

type Props = {
  patientId: string;
  patientName: string;
  canReadChannels: boolean;
  onRecorded?: () => void;
  onClose: () => void;
  embedded?: boolean;
  installment?: InstallmentPaymentTarget;
  canPrint?: boolean;
  grants?: readonly string[];
  canRecordPayment?: boolean;
  ordinaryDebtRial?: number;
  receiptWorkspace?: boolean;
  accountBalanceRial?: number;
  reservedDebtRial?: number;
};

const rial = (value: number) => toPersianDigits(new Intl.NumberFormat('fa-IR').format(value));
const tenderLabels = {cash:'نقدی',card:'کارت‌خوان',transfer:'واریز بانکی',salary:'از حقوق'} as const;
type Tender = keyof typeof tenderLabels;
const parseAmount = (value: string) => value.trim() === '' ? 0 : Number(toEnglishDigits(value));

export const ApiPatientPaymentPanel: React.FC<Props> = ({ patientId, patientName, canReadChannels, onClose, onRecorded, embedded = false, installment, canPrint = false, grants = [], canRecordPayment = true, ordinaryDebtRial, receiptWorkspace = false, accountBalanceRial, reservedDebtRial }) => {
  const notify=useOperationNotice();
  const [channels, setChannels] = useState<ApiPaymentChannel[]>([]);
  const [channelsLoading, setChannelsLoading] = useState(false);
  const [channelsError, setChannelsError] = useState('');
  const [tenders,setTenders]=useState<Tender[]>(['cash']);
  const [cashAmount, setCashAmount] = useState(String(installment?.amountRial ?? 0));
  const [cardAmount, setCardAmount] = useState('0');
  const [transferAmount, setTransferAmount] = useState('0');
  const [salaryAmount, setSalaryAmount] = useState('0');
  const [paymentChannelId, setPaymentChannelId] = useState('');
  const [trackingNumber, setTrackingNumber] = useState('');
  const [bankAccountChannelId, setBankAccountChannelId] = useState('');
  const [paymentReference, setPaymentReference] = useState('');
  const canDiscount = canRecordPayment && !installment && grants.includes('finance.apply_patient_discount');
  const [discountAmount, setDiscountAmount] = useState('');
  const [discountReason, setDiscountReason] = useState('');
  const [description, setDescription] = useState('');
  const [sourceKey, setSourceKey] = useState('');
  const [saving, setSaving] = useState(false);
  const pending = useRef(false);
  const [attempted, setAttempted] = useState(false);
  const [error, setError] = useState('');
  const [receipt, setReceipt] = useState<Pick<PatientPaymentReceipt, 'ledger_entry_id' | 'amount_rial' | 'cash_amount_rial' | 'card_amount_rial' | 'transfer_amount_rial' | 'salary_amount_rial' | 'discount_amount_rial' | 'tracking_serial'> | null>(null);

  useEffect(() => {
    try {
      setSourceKey(createRecordId('patient-payment'));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'ساخت شناسه امن پرداخت ممکن نیست.');
    }
  }, []);

  useEffect(() => {
    if (!canReadChannels) return;
    let active = true;
    setChannelsLoading(true);
    financeApi.listPaymentChannels()
      .then(result => { if (active) setChannels(result.results.filter(channel => channel.is_active)); })
      .catch(reason => {
        if (active) setChannelsError(reason instanceof Error ? reason.message : 'دریافت کانال‌های پرداخت ناموفق بود.');
      })
      .finally(() => { if (active) setChannelsLoading(false); });
    return () => { active = false; };
  }, [canReadChannels]);

  const cardChannels = useMemo(() => channels.filter(channel => channel.channel_type === 'card_terminal'), [channels]);
  const bankChannels = useMemo(() => channels.filter(channel => channel.channel_type === 'bank_account'), [channels]);
  const cash = parseAmount(cashAmount);
  const card = parseAmount(cardAmount);
  const transfer = parseAmount(transferAmount);
  const salary = installment ? parseAmount(salaryAmount) : 0;
  const total = cash + card + transfer + salary;
  const discount = canDiscount ? parseAmount(discountAmount) : 0;
  const validDiscount = Number.isSafeInteger(discount) && discount >= 0 && (discount === 0 || Boolean(discountReason.trim()));
  const reservedPaymentExceeded=Boolean(!installment&&(reservedDebtRial??0)>0&&ordinaryDebtRial!==undefined&&total>ordinaryDebtRial);
  const exceedsDebt = discount > 0 && ordinaryDebtRial !== undefined && total + discount > ordinaryDebtRial;
  const discountOnly = total === 0 && discount > 0 && ordinaryDebtRial !== undefined && discount <= ordinaryDebtRial;
  const canSubmitTotal = canRecordPayment && (total > 0 || discountOnly);
  const canUseCard = canReadChannels && cardChannels.length > 0;
  const canUseTransfer = canReadChannels && bankChannels.length > 0;
  const tenderValues={cash:cashAmount,card:cardAmount,transfer:transferAmount,salary:salaryAmount};
  const tenderSetters={cash:setCashAmount,card:setCardAmount,transfer:setTransferAmount,salary:setSalaryAmount};
  const choices:Tender[]=['cash','salary',...(canUseCard?['card' as const]:[]),...(canUseTransfer?['transfer' as const]:[])];
  const unused=choices.filter(t=>!tenders.includes(t));
  function resetTender(t:Tender){tenderSetters[t]('0');if(t==='card'){setPaymentChannelId('');setTrackingNumber('');}if(t==='transfer'){setBankAccountChannelId('');setPaymentReference('');}}
  const outOfInstallmentRange=Boolean(installment&&(total>installment.amountRial||(!installment.installmentId&&total!==installment.amountRial)));
  const validTotal = [cash, card, transfer, salary].every(value => Number.isSafeInteger(value) && value >= 0) && Number.isSafeInteger(total);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (pending.current || receipt) return;
    setError('');
    if (![cash, card, transfer, salary].every(value => Number.isSafeInteger(value) && value >= 0)) {
      setError('همه مبالغ باید عدد صحیح و غیرمنفی بر حسب ریال باشند.');
      return;
    }
    if (!Number.isSafeInteger(total) || !canSubmitTotal || !validDiscount || exceedsDebt || reservedPaymentExceeded) {
      setError('مبلغ دریافتی یا تخفیف را بررسی کنید.');
      return;
    }
    if (outOfInstallmentRange) {
      setError(installment?.installmentId ? 'جمع دریافتی نباید از ماندهٔ قسط بیشتر باشد.' : 'جمع دریافتی باید دقیقاً برابر ماندهٔ برنامه باشد.');
      return;
    }
    if (card > 0 && (!paymentChannelId || !trackingNumber.trim())) {
      setError('برای پرداخت کارت‌خوان، انتخاب کارت‌خوان و وارد کردن شماره پیگیری الزامی است.');
      return;
    }
    if (card > 0 && !cardChannels.some(channel => channel.id === paymentChannelId)) {
      setError('کارت‌خوان انتخاب‌شده معتبر یا فعال نیست.');
      return;
    }
    if (transfer > 0 && (!bankAccountChannelId || !paymentReference.trim())) {
      setError('برای واریز بانکی، انتخاب حساب بانکی و وارد کردن شناسه پرداخت الزامی است.');
      return;
    }
    if (transfer > 0 && !bankChannels.some(channel => channel.id === bankAccountChannelId)) {
      setError('حساب بانکی انتخاب‌شده معتبر یا فعال نیست.');
      return;
    }
    if (!sourceKey) {
      setError('شناسه امن پرداخت آماده نیست؛ پنجره را ببندید و دوباره باز کنید.');
      return;
    }

    pending.current = true;
    setSaving(true);
    setAttempted(true);
    try {
      const input: PatientPaymentCreateInput = {
        patient_id: patientId,
        cash_amount_rial: cash,
        card_amount_rial: card,
        transfer_amount_rial: transfer,
        ...(salary > 0 ? { salary_amount_rial: salary } : {}),
        payment_channel_id: card > 0 ? paymentChannelId : null,
        tracking_number: card > 0 ? trackingNumber.trim() : '',
        bank_account_channel_id: transfer > 0 ? bankAccountChannelId : null,
        payment_reference: transfer > 0 ? paymentReference.trim() : '',
        source_key: sourceKey,
        description: description.trim() || (installment ? 'پرداخت اقساط بیمار' : 'دریافت وجه بیمار'),
      };
      if (installment) {
        const { patient_id: scopedPatientId, ...payment } = input;
        const result = await patientFinanceApi.payInstallment(scopedPatientId, installment.planId, {
          ...payment, revision_id: installment.revisionId, installment_id: installment.installmentId ?? null,
        });
        setReceipt({ ...result, cash_amount_rial: cash, card_amount_rial: card, transfer_amount_rial: transfer, salary_amount_rial: salary });
        notify({title:'پرداخت قسط ثبت شد',referenceLabel:'شمارهٔ پیگیری',reference:'PAY-'+result.tracking_serial});
      } else if (discountOnly) {
        const saved = await patientFinanceApi.createDiscount(patientId, {
          source_key: sourceKey, amount_rial: discount, reason: discountReason.trim(),
        });
        if(saved.tracking_code)notify({title:'تخفیف ثبت شد',referenceLabel:'شمارهٔ پیگیری',reference:saved.tracking_code});
        setReceipt({
          ledger_entry_id: null, amount_rial: 0, cash_amount_rial: 0, card_amount_rial: 0,
          transfer_amount_rial: 0, discount_amount_rial: saved.amount_rial, tracking_serial: null,
        });
      } else {
        const result=await financeApi.recordPatientPayment({ ...input, ...(discount > 0 ? { discount_amount_rial: discount, discount_reason: discountReason.trim() } : {}) });
        setReceipt(result);
        if(result.tracking_serial!=null)notify({title:'پرداخت ثبت شد',referenceLabel:'شمارهٔ پیگیری',reference:'PAY-'+result.tracking_serial});
      }
      onRecorded?.();
    } catch (reason) {
      // Only an explicit validation rejection on the first attempt is safe to edit.
      if (!attempted && reason instanceof ApiError && reason.status === 400 && reason.code === 'VALIDATION_ERROR') setAttempted(false);
      setError(formatApiError(reason, 'ثبت دریافت وجه ناموفق بود. برای جلوگیری از ثبت تکراری، در صورت خطای شبکه با همین فرم دوباره تلاش کنید.'));
    } finally {
      pending.current = false;
      setSaving(false);
    }
  };

  const projectedBalance = accountBalanceRial === undefined || !validTotal || !Number.isSafeInteger(discount) || exceedsDebt || reservedPaymentExceeded
    ? undefined : accountBalanceRial - total - discount;
  const submitDisabled = saving || !sourceKey || !validTotal || !validDiscount || exceedsDebt || reservedPaymentExceeded || !canSubmitTotal || outOfInstallmentRange;
  const actions = <div className="payment-receipt-actions flex flex-wrap items-center gap-2">
    <button type="button" onClick={onClose} disabled={saving} className="rounded-lg border border-[#3D4050] px-4 py-2 text-xs text-[#B9B8C8] disabled:opacity-40">انصراف</button>
    <button type="submit" disabled={submitDisabled} className="payment-receipt-submit inline-flex items-center gap-2 rounded-lg px-4 py-2 text-xs font-bold focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--primary)] disabled:opacity-40">{saving && <Loader2 size={14} className="animate-spin"/>}{saving ? 'در حال ثبت...' : discountOnly ? 'ثبت تخفیف' : 'ثبت دریافت وجه'}</button>
  </div>;
  const liveSummary = <aside className="payment-receipt-summary" aria-label="خلاصه دریافت" aria-live="polite">
    <h4>خلاصه دریافت</h4>
    <dl>
      <div><dt>مانده فعلی حساب</dt><dd>{accountBalanceRial === undefined ? '—' : rial(Math.abs(accountBalanceRial)) + ' ریال' + (accountBalanceRial < 0 ? ' بستانکار' : '')}</dd></div>
      <div><dt>جمع دریافتی</dt><dd>{validTotal ? rial(total) + ' ریال' : '—'}</dd></div>
      <div><dt>تخفیف</dt><dd>{Number.isSafeInteger(discount) ? rial(discount) + ' ریال' : '—'}</dd></div>
      <div className="payment-receipt-projected"><dt>مانده پس از ثبت</dt><dd>{projectedBalance === undefined ? '—' : rial(Math.abs(projectedBalance)) + ' ریال' + (projectedBalance < 0 ? ' بستانکار' : '')}</dd></div>
    </dl>
    {actions}
  </aside>;

  const cardFields = <div className="grid gap-3 rounded-lg border border-[#3D4050] bg-[var(--surface-2)] p-3 sm:grid-cols-2">
            <label className="block text-xs text-[#B9B8C8]">کارت‌خوان *<select required value={paymentChannelId} onChange={event => setPaymentChannelId(event.target.value)} disabled={channelsLoading || cardChannels.length === 0} className="mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-white outline-none focus-visible:ring-2 focus-visible:ring-[#59A7F5]"><option value="">انتخاب کارت‌خوان</option>{cardChannels.map(channel => <option key={channel.id} value={channel.id}>{channel.name}{channel.terminal_identifier ? ' · ' + channel.terminal_identifier : ''}</option>)}</select></label>
            <label className="block text-xs text-[#B9B8C8]">شماره پیگیری کارت‌خوان *<input required maxLength={120} value={trackingNumber} onChange={event => setTrackingNumber(event.target.value)} className="mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-white outline-none focus-visible:ring-2 focus-visible:ring-[#59A7F5]"/></label>
            {!channelsLoading && cardChannels.length === 0 && <p className="text-[10px] text-rose-200">کارت‌خوان فعال در دسترس نیست.</p>}
          </div>;
  const bankFields = <div className="grid gap-3 rounded-lg border border-[#3D4050] bg-[var(--surface-2)] p-3 sm:grid-cols-2">
            <label className="block text-xs text-[#B9B8C8]">حساب بانکی مقصد *<select required value={bankAccountChannelId} onChange={event => setBankAccountChannelId(event.target.value)} disabled={channelsLoading || bankChannels.length === 0} className="mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-white outline-none focus-visible:ring-2 focus-visible:ring-[#59A7F5]"><option value="">انتخاب حساب بانکی</option>{bankChannels.map(channel => <option key={channel.id} value={channel.id}>{channel.name} · {channel.bank_name}</option>)}</select></label>
            <label className="block text-xs text-[#B9B8C8]">شناسه پرداخت / پیگیری واریز *<input required maxLength={120} value={paymentReference} onChange={event => setPaymentReference(event.target.value)} className="mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-white outline-none focus-visible:ring-2 focus-visible:ring-[#59A7F5]"/></label>
            {!channelsLoading && bankChannels.length === 0 && <p className="text-[10px] text-rose-200">حساب بانکی فعال در دسترس نیست.</p>}
          </div>;

  return (
    <div className={embedded ? "w-full" : "fixed inset-0 z-[85] flex items-center justify-center bg-black/75 p-4"} dir="rtl">
      <section className={(receiptWorkspace || installment) && embedded ? "payment-receipt-card" : embedded ? "w-full space-y-4 rounded-2xl border border-[#3D4050] bg-[#242631] p-5" : "max-h-[92vh] w-full max-w-3xl space-y-4 overflow-y-auto rounded-2xl border border-[#3D4050] bg-[#242631] p-5"}>
        <header className="payment-receipt-form-heading flex items-center justify-between gap-3 border-b border-[#3D4050] pb-3"><div><h3 className="text-sm font-bold text-[#F4F3F8]">{installment ? 'پرداخت اقساط' : 'ثبت دریافت وجه'}</h3>{!receiptWorkspace && <p className="mt-1 text-[11px] text-[#A6A7B8]">{patientName}</p>}</div><button type="button" aria-label="بستن فرم پرداخت" onClick={onClose} disabled={saving} className="p-2 text-[#A6A7B8] disabled:opacity-40"><X size={17}/></button></header>

        {error && <div role="alert" className="flex items-start gap-2 rounded-lg border border-rose-400/30 bg-rose-400/10 p-3 text-xs text-rose-200"><AlertCircle size={15} className="mt-0.5 shrink-0"/>{error}</div>}
        {channelsError && <p role="alert" className="text-[11px] text-amber-200">فهرست کارت‌خوان‌ها و حساب‌ها دریافت نشد؛ دریافت {installment ? 'نقدی یا از حقوق' : 'نقدی'} قابل ثبت است. {channelsError}</p>}
        {!canReadChannels && <p className="text-[11px] text-[#A6A7B8]">برای ثبت کارت یا واریز، مجوز مشاهده کانال‌های پرداخت لازم است؛ در این نشست دریافت {installment ? 'نقدی یا از حقوق' : 'نقدی'} فعال است.</p>}
        {canReadChannels && !channelsLoading && !canUseCard && !canUseTransfer && <p className="text-[11px] text-amber-200">هیچ کارت‌خوان یا حساب بانکی فعالی ثبت نشده است؛ دریافت {installment ? 'نقدی یا از حقوق' : 'نقدی'} در دسترس است.</p>}

        {receipt ? <div className="space-y-3 rounded-xl border border-emerald-400/30 bg-emerald-400/10 p-4">
          <div className="flex items-center gap-2 text-emerald-200"><CheckCircle2 size={18}/><strong className="text-sm">{receipt.amount_rial === 0 ? 'تخفیف با موفقیت ثبت شد.' : 'دریافت وجه با موفقیت در سرور ثبت شد.'}</strong></div>
          <div className="grid grid-cols-2 gap-3 text-sm text-inherit"><span>مبلغ کل: {rial(receipt.amount_rial)} ریال</span><span>نقدی: {rial(receipt.cash_amount_rial)} ریال</span><span>کارت: {rial(receipt.card_amount_rial)} ریال</span><span>واریز: {rial(receipt.transfer_amount_rial)} ریال</span>{(receipt.salary_amount_rial ?? 0)>0 && <span>از حقوق: {rial(receipt.salary_amount_rial ?? 0)} ریال</span>}</div>
          {receipt.tracking_serial != null && <p className="text-sm">شماره رسید: <bdi>{toPersianDigits(receipt.tracking_serial)}</bdi></p>}
          {receipt.card_amount_rial>0 && trackingNumber.trim() && <p className="text-sm">پیگیری کارت‌خوان: <bdi dir="ltr">{trackingNumber.trim()}</bdi></p>}
          {receipt.transfer_amount_rial>0 && paymentReference.trim() && <p className="text-sm">پیگیری واریز: <bdi dir="ltr">{paymentReference.trim()}</bdi></p>}

          {Boolean(receipt.discount_amount_rial) && <div className="text-sm">تخفیف: {rial(receipt.discount_amount_rial ?? 0)} ریال</div> }
          {canPrint && receipt.ledger_entry_id && <PatientPrint patientId={patientId} kind="payment" id={receipt.ledger_entry_id}/>}
          <div className="flex justify-end"><button type="button" onClick={onClose} className="rounded-lg bg-[#59A7F5] px-4 py-2 text-xs font-bold text-white">بستن</button></div>
        </div> : <form onSubmit={submit} className={receiptWorkspace ? "payment-receipt-layout" : "space-y-4"}>
          <div className="payment-receipt-fields space-y-3">
          {installment && <p className="text-sm font-bold">مانده انتخاب‌شده: {rial(installment.amountRial)} ریال</p>}
          {attempted && !saving && <p role="status" className="text-sm text-amber-500">نتیجه پرداخت هنوز تأیید نشده است؛ فقط با همان اطلاعات تلاش مجدد کنید. قبل از خروج و ثبت دوباره، سوابق را بررسی کنید.</p>}
          <fieldset disabled={saving || attempted} className="space-y-4">
          <div className="rounded-lg border border-[#59A7F5]/30 bg-[#59A7F5]/10 px-3 py-2 text-xs leading-6 text-[#B9B8C8]">{installment ? (installment.installmentId ? 'می‌توانید بخشی از ماندهٔ قسط را پرداخت کنید یا مبلغ را بین چند روش تقسیم کنید.' : 'برای تسویهٔ کل برنامه، جمع پرداخت باید برابر مانده باشد.') : 'تخفیف از بدهی عادی کسر می‌شود. بدهی قسط‌بندی‌شده را از بخش اقساط پرداخت کنید.'}</div>
          {installment ? <div className="installment-tenders space-y-2">
           {tenders.map((t,i)=><fieldset key={t} className="installment-tender-row" aria-label={'روش '+toPersianDigits(i+1)}>
             <label>روش پرداخت<select value={t} onChange={event=>{const next=event.target.value as Tender;resetTender(t);setTenders(value=>value.map(item=>item===t?next:item));}}>
               {[t,...unused].map(item=><option key={item} value={item}>{tenderLabels[item]}</option>)}
             </select></label>
             <label>مبلغ پرداخت (ریال)<CurrencyInput min={0} value={tenderValues[t]} onValueChange={tenderSetters[t]}/></label>
             {tenders.length>1&&<button type="button" className="installment-tender-remove" aria-label={'حذف روش '+toPersianDigits(i+1)} onClick={()=>{resetTender(t);setTenders(value=>value.filter(item=>item!==t));}}><Trash2 size={15}/> حذف روش</button>}
             <div className="installment-tender-channel">{t==='card'?cardFields:t==='transfer'?bankFields:null}</div>
           </fieldset>)}
           {unused.length>0&&<button type="button" className="payment-receipt-submit inline-flex gap-2 rounded-lg px-3 py-2 text-sm" onClick={()=>setTenders(value=>[...value,unused[0]])}><Plus size={16}/> افزودن روش پرداخت</button>}
           <p className="text-sm">ماندهٔ قسط پس از پرداخت: {outOfInstallmentRange?'مبلغ را بررسی کنید':rial(installment.amountRial-total)+' ریال'}</p>
          </div>:<>
          <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,11rem),1fr))] gap-3">
            {canUseCard && <label className="block text-xs text-[#B9B8C8]">کارت‌خوان (ریال)<CurrencyInput min={0} value={cardAmount} onValueChange={digits => setCardAmount(digits)} className="mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-white outline-none focus-visible:ring-2 focus-visible:ring-[#59A7F5]"/></label>}
            <label className="block text-xs text-[#B9B8C8]">نقدی (ریال)<CurrencyInput min={0} value={cashAmount} onValueChange={digits => setCashAmount(digits)} className="mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-white outline-none focus-visible:ring-2 focus-visible:ring-[#59A7F5]"/></label>
            {canUseTransfer && <label className="block text-xs text-[#B9B8C8]">واریز بانکی (ریال)<CurrencyInput min={0} value={transferAmount} onValueChange={digits => setTransferAmount(digits)} className="mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-white outline-none focus-visible:ring-2 focus-visible:ring-[#59A7F5]"/></label>}
          </div>

{card > 0 && cardFields}
          {transfer > 0 && bankFields}
          </>}

          {canDiscount && <div className="grid gap-3 sm:grid-cols-2">
            <label className="block text-xs">تخفیف (ریال، اختیاری)
              <CurrencyInput min={0} value={discountAmount} onValueChange={setDiscountAmount} className="mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-white focus-visible:ring-2 focus-visible:ring-[#59A7F5]"/>
            </label>
            {discount > 0 && <label className="block text-xs">دلیل تخفیف *
              <input required maxLength={500} value={discountReason} onChange={event => setDiscountReason(event.target.value)} className="mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-white focus-visible:ring-2 focus-visible:ring-[#59A7F5]"/>
            </label>}
          </div>}
          <label className="block text-xs text-[#B9B8C8]">شرح دریافت (اختیاری)<input maxLength={250} value={description} onChange={event => setDescription(event.target.value)} className="mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-white outline-none focus-visible:ring-2 focus-visible:ring-[#59A7F5]"/></label>
          </fieldset>
          {reservedPaymentExceeded&&<p role="alert" className="text-rose-500">برای مبلغ بیشتر از بدهی عادی، از پرداخت اقساط استفاده کنید.</p>}
          {exceedsDebt && <p role="alert" className="text-[11px] text-rose-200">جمع مبلغ دریافتی و تخفیف نباید بیشتر از ماندهٔ بدهی عادی باشد.</p>}
          {!validTotal && <p role="alert" className="text-[11px] text-rose-200">مبالغ باید عدد صحیح، غیرمنفی و در محدوده امن باشند.</p>}
          </div>
          {receiptWorkspace ? liveSummary : <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#3D4050] bg-[var(--surface-2)] p-3"><div className="flex items-baseline gap-2"><span className="text-xs text-[#A6A7B8]">جمع دریافتی</span><strong className="text-base tabular-nums text-[#2EC4A6]">{validTotal ? rial(total) : '—'} ریال</strong></div>{actions}</div>}
        </form>}
      </section>
    </div>
  );
};
