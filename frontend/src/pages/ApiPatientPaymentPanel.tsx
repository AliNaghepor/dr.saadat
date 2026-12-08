import React, { useEffect, useMemo, useState } from 'react';
import { AlertCircle, CheckCircle2, Loader2, Printer, X } from 'lucide-react';
import { financeApi, type ApiPaymentChannel, type PatientPaymentReceipt } from '../api/finance';
import { ApiError } from '../api/client';
import { createRecordId } from '../utils/ids';
import { formatRial, toPersianDigits } from '../utils/jalali';
import { printElement } from '../utils/printing';

type Props = {
  patientId: string;
  patientName: string;
  canReadChannels: boolean;
  onClose: () => void;
};

const rial = (value: number) => toPersianDigits(new Intl.NumberFormat('fa-IR').format(value));
const parseAmount = (value: string) => value.trim() === '' ? 0 : Number(value);

export const ApiPatientPaymentPanel: React.FC<Props> = ({ patientId, patientName, canReadChannels, onClose }) => {
  const [channels, setChannels] = useState<ApiPaymentChannel[]>([]);
  const [channelsLoading, setChannelsLoading] = useState(false);
  const [channelsError, setChannelsError] = useState('');
  const [cashAmount, setCashAmount] = useState('0');
  const [cardAmount, setCardAmount] = useState('0');
  const [transferAmount, setTransferAmount] = useState('0');
  const [paymentChannelId, setPaymentChannelId] = useState('');
  const [trackingNumber, setTrackingNumber] = useState('');
  const [bankAccountChannelId, setBankAccountChannelId] = useState('');
  const [paymentReference, setPaymentReference] = useState('');
  const [description, setDescription] = useState('');
  const [sourceKey, setSourceKey] = useState('');
  const [saving, setSaving] = useState(false);
  const [uncertain, setUncertain] = useState(false);
  const [error, setError] = useState('');
  const [receipt, setReceipt] = useState<PatientPaymentReceipt | null>(null);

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
  const total = cash + card + transfer;
  const canUseCard = canReadChannels && cardChannels.length > 0;
  const canUseTransfer = canReadChannels && bankChannels.length > 0;
  const validTotal = [cash, card, transfer].every(value => Number.isSafeInteger(value) && value >= 0) && Number.isSafeInteger(total);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setError('');
    if (![cash, card, transfer].every(value => Number.isSafeInteger(value) && value >= 0)) {
      setError('همه مبالغ باید عدد صحیح و غیرمنفی بر حسب ریال باشند.');
      return;
    }
    if (!Number.isSafeInteger(total) || total <= 0) {
      setError('مبلغ دریافت باید بیشتر از صفر باشد.');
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

    setSaving(true);
    try {
      const result = await financeApi.recordPatientPayment({
        patient_id: patientId,
        cash_amount_rial: cash,
        card_amount_rial: card,
        transfer_amount_rial: transfer,
        payment_channel_id: card > 0 ? paymentChannelId : null,
        tracking_number: card > 0 ? trackingNumber.trim() : '',
        bank_account_channel_id: transfer > 0 ? bankAccountChannelId : null,
        payment_reference: transfer > 0 ? paymentReference.trim() : '',
        source_key: sourceKey,
        description: description.trim() || 'دریافت وجه بیمار',
      });
      setReceipt(result);
    } catch (reason) {
      const definitiveClientRejection =
        reason instanceof ApiError &&
        reason.status >= 400 &&
        reason.status < 500 &&
        reason.status !== 408 &&
        reason.status !== 409;
      if (definitiveClientRejection) {
        try { setSourceKey(createRecordId('patient-payment')); }
        catch { setUncertain(true); }
        setError(reason.message || 'سرور درخواست را نپذیرفت. اطلاعات را اصلاح و دوباره ثبت کنید.');
      } else {
        setUncertain(true);
        setError(
          'نتیجه ثبت از سرور مشخص نیست. برای جلوگیری از ثبت تکراری، اطلاعات قفل شده‌اند؛ فقط با همان درخواست دوباره تلاش کنید. شناسه درخواست ثابت می‌ماند.',
        );
      }
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-[85] flex items-center justify-center bg-black/75 p-4" dir="rtl">
      <section className="max-h-[92vh] w-full max-w-2xl space-y-4 overflow-y-auto rounded-2xl border border-[#3D4050] bg-[#242631] p-5">
        <header className="flex items-center justify-between"><div><h3 className="text-sm font-bold text-[#F4F3F8]">ثبت دریافت وجه</h3><p className="mt-1 text-[11px] text-[#A6A7B8]">{patientName}</p></div><button type="button" onClick={onClose} disabled={saving} className="p-2 text-[#A6A7B8] disabled:opacity-40"><X size={17}/></button></header>

        {error && <div role="alert" className="flex items-start gap-2 rounded-lg border border-rose-400/30 bg-rose-400/10 p-3 text-xs text-rose-200"><AlertCircle size={15} className="mt-0.5 shrink-0"/>{error}</div>}
        {channelsError && <p role="alert" className="text-[11px] text-amber-200">فهرست کارت‌خوان‌ها و حساب‌ها دریافت نشد؛ فقط دریافت نقدی قابل ثبت است. {channelsError}</p>}
        {!canReadChannels && <p className="text-[11px] text-[#A6A7B8]">برای ثبت کارت یا واریز، مجوز مشاهده کانال‌های پرداخت لازم است؛ در این نشست فقط دریافت نقدی فعال است.</p>}
        {canReadChannels && !channelsLoading && !canUseCard && !canUseTransfer && <p className="text-[11px] text-amber-200">هیچ کارت‌خوان یا حساب بانکی فعالی ثبت نشده است؛ فقط دریافت نقدی در دسترس است.</p>}

        {receipt ? <div className="space-y-3">
          <div className="print-surface patient-payment-receipt-print rounded-xl border border-emerald-400/30 bg-white p-5 text-slate-900" dir="rtl">
            <div className="border-b border-dashed border-slate-300 pb-3 text-center">
              <h3 className="text-base font-bold">مطب دندان‌پزشکی دکتر سعادت</h3>
              <p className="mt-1 text-xs text-slate-600">رسید دریافت وجه بیمار</p>
            </div>
            <div className="mt-3 space-y-2 text-xs">
              <div className="flex justify-between gap-3"><span>نام بیمار</span><strong>{patientName}</strong></div>
              <div className="flex justify-between gap-3"><span>تاریخ و ساعت ثبت</span><strong>{toPersianDigits(new Date(receipt.created_at).toLocaleString('fa-IR'))}</strong></div>
              <div className="flex justify-between gap-3"><span>شناسه سند مالی</span><strong className="break-all font-mono">{receipt.ledger_entry_id}</strong></div>
              <div className="flex justify-between gap-3"><span>نقدی</span><strong>{rial(receipt.cash_amount_rial)} ریال</strong></div>
              <div className="flex justify-between gap-3"><span>کارت‌خوان</span><strong>{rial(receipt.card_amount_rial)} ریال</strong></div>
              <div className="flex justify-between gap-3"><span>انتقال بانکی</span><strong>{rial(receipt.transfer_amount_rial)} ریال</strong></div>
              {receipt.tracking_number && <div className="flex justify-between gap-3"><span>شماره پیگیری کارت‌خوان</span><strong>{receipt.tracking_number}</strong></div>}
              {receipt.payment_reference && <div className="flex justify-between gap-3"><span>شناسه واریز</span><strong>{receipt.payment_reference}</strong></div>}
              <div className="flex justify-between gap-3 border-t border-slate-300 pt-3 text-sm font-bold"><span>جمع دریافت</span><strong>{formatRial(receipt.amount_rial)} ریال</strong></div>
            </div>
            <p className="mt-4 border-t border-dashed border-slate-300 pt-2 text-center text-[10px] text-slate-500">این رسید بر اساس سند ثبت‌شده در سرور صادر شده است.</p>
          </div>
          <div className="flex flex-wrap items-center justify-end gap-2">
            <button type="button" onClick={() => printElement('.patient-payment-receipt-print')} className="inline-flex items-center gap-2 rounded-lg border border-[#3D4050] px-4 py-2 text-xs text-[#B9B8C8]"><Printer size={14}/> چاپ رسید</button>
            <button type="button" onClick={onClose} className="rounded-lg bg-[#59A7F5] px-4 py-2 text-xs font-bold text-white">بستن</button>
          </div>
        </div> : <form onSubmit={submit} className="space-y-4">
          <div className="flex items-center gap-2 text-emerald-200"><CheckCircle2 size={18}/><strong className="text-sm">دریافت وجه با موفقیت در سرور ثبت شد.</strong></div>
          <div className="grid grid-cols-2 gap-3 text-xs text-[#D4D3DF]"><span>مبلغ کل: {rial(receipt.amount_rial)} ریال</span><span>نقدی: {rial(receipt.cash_amount_rial)} ریال</span><span>کارت: {rial(receipt.card_amount_rial)} ریال</span><span>واریز: {rial(receipt.transfer_amount_rial)} ریال</span></div>
          <p className="break-all text-[10px] text-[#A6A7B8]">شناسه سند: {receipt.ledger_entry_id}</p>
          <div className="flex justify-end"><button type="button" onClick={onClose} className="rounded-lg bg-[#59A7F5] px-4 py-2 text-xs font-bold text-white">بستن</button></div>
        </div> : <form onSubmit={submit} className="space-y-4">
          <div className="rounded-lg bg-[#1D1F29] p-3 text-[11px] text-[#A6A7B8]">مبالغ را به ریال و به‌صورت عدد صحیح وارد کنید. اگر فقط نقدی دریافت می‌شود، مبلغ کارت و واریز را صفر بگذارید. این فرم فقط دریافت وجه را ثبت می‌کند و مانده بدهی بیمار را محاسبه یا نمایش نمی‌دهد.</div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <label className="block text-xs text-[#B9B8C8]">نقدی (ریال)<input type="number" min="0" step="1" value={cashAmount} disabled={uncertain || saving} onChange={event => setCashAmount(event.target.value)} className="mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-white"/></label>
            {canUseCard && <label className="block text-xs text-[#B9B8C8]">کارت‌خوان (ریال)<input type="number" min="0" step="1" value={cardAmount} disabled={uncertain || saving} onChange={event => setCardAmount(event.target.value)} className="mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-white"/></label>}
            {canUseTransfer && <label className="block text-xs text-[#B9B8C8]">واریز بانکی (ریال)<input type="number" min="0" step="1" value={transferAmount} disabled={uncertain || saving} onChange={event => setTransferAmount(event.target.value)} className="mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-white"/></label>}
          </div>

          {card > 0 && <div className="space-y-2 rounded-lg border border-[#3D4050] bg-[#1D1F29] p-3">
            <label className="block text-xs text-[#B9B8C8]">کارت‌خوان *<select required value={paymentChannelId} onChange={event => setPaymentChannelId(event.target.value)} disabled={uncertain || saving || channelsLoading || cardChannels.length === 0} className="mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-white"><option value="">انتخاب کارت‌خوان</option>{cardChannels.map(channel => <option key={channel.id} value={channel.id}>{channel.name}{channel.terminal_identifier ? ' · ' + channel.terminal_identifier : ''}</option>)}</select></label>
            <label className="block text-xs text-[#B9B8C8]">شماره پیگیری کارت‌خوان *<input required maxLength={120} value={trackingNumber} disabled={uncertain || saving} onChange={event => setTrackingNumber(event.target.value)} className="mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-white"/></label>
            {!channelsLoading && cardChannels.length === 0 && <p className="text-[10px] text-rose-200">کارت‌خوان فعال در دسترس نیست.</p>}
          </div>}

          {transfer > 0 && <div className="space-y-2 rounded-lg border border-[#3D4050] bg-[#1D1F29] p-3">
            <label className="block text-xs text-[#B9B8C8]">حساب بانکی مقصد *<select required value={bankAccountChannelId} onChange={event => setBankAccountChannelId(event.target.value)} disabled={uncertain || saving || channelsLoading || bankChannels.length === 0} className="mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-white"><option value="">انتخاب حساب بانکی</option>{bankChannels.map(channel => <option key={channel.id} value={channel.id}>{channel.name} · {channel.bank_name}</option>)}</select></label>
            <label className="block text-xs text-[#B9B8C8]">شناسه پرداخت / پیگیری واریز *<input required maxLength={120} value={paymentReference} disabled={uncertain || saving} onChange={event => setPaymentReference(event.target.value)} className="mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-white"/></label>
            {!channelsLoading && bankChannels.length === 0 && <p className="text-[10px] text-rose-200">حساب بانکی فعال در دسترس نیست.</p>}
          </div>}

          <label className="block text-xs text-[#B9B8C8]">شرح دریافت (اختیاری)<input maxLength={250} value={description} disabled={uncertain || saving} onChange={event => setDescription(event.target.value)} className="mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-white"/></label>
          {!validTotal && <p role="alert" className="text-[11px] text-rose-200">مبالغ باید عدد صحیح، غیرمنفی و در محدوده امن باشند.</p>}
          <div className="flex items-center justify-between rounded-lg bg-[#1D1F29] p-3"><span className="text-xs text-[#A6A7B8]">جمع دریافتی</span><strong className="text-sm text-[#F4F3F8]">{validTotal ? rial(total) : '—'} ریال</strong></div>
          <div className="flex justify-end gap-2"><button type="button" onClick={onClose} disabled={saving} className="rounded-lg border border-[#3D4050] px-4 py-2 text-xs text-[#B9B8C8] disabled:opacity-40">انصراف</button><button disabled={saving || !sourceKey || !validTotal} className="inline-flex items-center gap-2 rounded-lg bg-[#59A7F5] px-4 py-2 text-xs font-bold text-white disabled:opacity-40">{saving && <Loader2 size={14} className="animate-spin"/>}{saving ? 'در حال ثبت...' : uncertain ? 'ارسال مجدد همان درخواست' : 'ثبت دریافت وجه'}</button></div>
        </form>}
      </section>
    </div>
  );
};
