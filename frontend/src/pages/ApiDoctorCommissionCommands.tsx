import { CurrencyInput } from '../components/common/CurrencyInput';
import { useEffect, useRef, useState, type FormEvent } from 'react';
import { doctorReportsApi, type CommissionAccrual, type CommissionCadence, type CommissionPayment, type CommissionRateInput } from '../api/doctorReports';
import { financeApi, type ApiPaymentChannel } from '../api/finance';
import { ApiError, formatApiError } from '../api/client';
import { formatRial, getCurrentJalaliDate, getDaysInJalaliMonth, jalaliToGregorian, toEnglishDigits, toPersianDigits } from '../utils/jalali';

type Mode = 'rates' | 'accruals' | 'payments';
type Method = 'cash' | 'card' | 'transfer' | 'other';
type Props = {
  doctorId: string;
  grants: string[];
  mode: Mode;
  accruals: CommissionAccrual[];
  payments: CommissionPayment[];
  onRecorded: (period?: string) => void;
};
const button = 'rounded-lg bg-[#8B5CF6] px-4 py-2 text-sm font-bold text-white disabled:opacity-40';
const field = 'mt-1 w-full rounded-lg border border-[#3D4050] bg-[#171821] p-2 text-sm text-[#F4F3F8]';
const bucket = { free:'آزاد', franchise:'فرانشیز', insurance:'سهم بیمه' };
function isoDate(input: string): string {
  const match = /^(\d{4})\/(\d{1,2})\/(\d{1,2})$/.exec(toEnglishDigits(input.trim()));
  if (!match) throw new RangeError('تاریخ شمسی را به صورت سال/ماه/روز وارد کنید.');
  const [y,m,d] = match.slice(1).map(Number);
  if (y<1300||y>=1600||m<1||m>12||d<1||d>getDaysInJalaliMonth(y,m)) throw new RangeError('تاریخ معتبر نیست.');
  const [gy,gm,gd] = jalaliToGregorian(y,m,d);
  return [gy,String(gm).padStart(2,'0'),String(gd).padStart(2,'0')].join('-');
}
function percentage(input:string):string {
  const value=toEnglishDigits(input.trim()).replace('٫','.');
  if(!/^\d{1,3}(\.\d{1,2})?$/.test(value)||Number(value)>100)throw new RangeError('درصد باید بین صفر و صد و حداکثر دو رقم اعشار باشد.');
  return value;
}
function amountValue(input:string,limit:number):number {
  const value=Number(toEnglishDigits(input.trim()));
  if(!/^\d+$/.test(toEnglishDigits(input.trim()))||!Number.isSafeInteger(value)||value<1||value>limit)throw new RangeError('مبلغ ریالی باید عدد صحیح مثبت و حداکثر برابر مانده مجاز باشد.');
  return value;
}
function paymentPeriod(row:CommissionAccrual):string {
  if(row.payout_cadence!=='quarterly')return row.period_key;
  const month=Number(row.period_key.slice(6));
  return row.period_key.slice(0,6)+String(Math.floor((month-1)/3)*3+1).padStart(2,'0');
}
export function ApiDoctorCommissionCommands({doctorId,grants,mode,accruals,payments,onRecorded}:Props){
  const canManage=grants.includes('payroll.doctor.commission.manage');
  const canPay=grants.includes('payroll.doctor.commission.pay');
  const canReverse=grants.includes('payroll.doctor.commission.reverse')&&grants.includes('finance.expense.reverse');
  const canChannels=grants.includes('finance.payment_channel.view');
  const [operation,setOperation]=useState<'rate'|'generate'|'pay'|'reverse'|''>('');
  const [from,setFrom]=useState(getCurrentJalaliDate);
  const [to,setTo]=useState('');
  const [free,setFree]=useState('');
  const [franchise,setFranchise]=useState('');
  const [insurance,setInsurance]=useState('');
  const [basis,setBasis]=useState<CommissionRateInput['insurance_basis']>('insurer_received');
  const [insuranceCadence,setInsuranceCadence]=useState<CommissionCadence>('quarterly');
  const [period,setPeriod]=useState(()=>toEnglishDigits(getCurrentJalaliDate()).slice(0,7).replace('/','-'));
  const [target,setTarget]=useState('');
  const [extraIds,setExtraIds]=useState<string[]>([]);
  const [amount,setAmount]=useState('');
  const [date,setDate]=useState(getCurrentJalaliDate);
  const [method,setMethod]=useState<Method>('cash');
  const [channel,setChannel]=useState('');
  const [reference,setReference]=useState('');
  const [reason,setReason]=useState('');
  const [channels,setChannels]=useState<ApiPaymentChannel[]>([]);
  const [channelsError,setChannelsError]=useState('');
  const [busy,setBusy]=useState(false);
  const [requestId,setRequestId]=useState('');
  const [error,setError]=useState('');
  const [notice,setNotice]=useState('');
  const pending=useRef(false);
  const eligible=accruals.filter(row=>row.doctor_id===doctorId&&row.period_key.startsWith('J')&&row.outstanding_amount_rial>0);
  const reversible=payments.filter(row=>row.doctor_id===doctorId&&!row.reverses_payment_id).flatMap(payment=>payment.allocations.filter(row=>row.remaining_reversible_amount_rial>0).map(row=>({payment,row})));
  const accrual=eligible.find(row=>row.id===target);
  const reversal=reversible.find(entry=>entry.row.id===target);
  const compatible=accrual?eligible.filter(row=>row.id!==accrual.id&&row.bucket===accrual.bucket&&row.payout_cadence===accrual.payout_cadence&&paymentPeriod(row)===paymentPeriod(accrual)):[];
  const selected=accrual?[accrual,...compatible.filter(row=>extraIds.includes(row.id))]:[];
  const totalOutstanding=selected.reduce((sum,row)=>sum+row.outstanding_amount_rial,0);
  const limit=operation==='pay'?(accrual?totalOutstanding:undefined):reversal?.row.remaining_reversible_amount_rial;
  const availableChannels=channels.filter(row=>row.channel_type===(method==='card'?'card_terminal':'bank_account'));
  useEffect(()=>{
    if(operation!=='pay'||!canChannels)return;
    let active=true;
    setChannelsError('');
    financeApi.listPaymentChannels().then(result=>{
      if(active)setChannels(result.results.filter(row=>row.is_active));
    }).catch(cause=>{if(active)setChannelsError(formatApiError(cause,'دریافت کانال‌های پرداخت ناموفق بود.'));});
    return()=>{active=false;};
  },[operation,canChannels]);
  function begin(next:typeof operation){
    if(busy||requestId)return;
    setOperation(next);setTarget('');setExtraIds([]);setAmount('');setMethod('cash');setChannel('');setReference('');setReason('');setError('');setNotice('');
    setDate(getCurrentJalaliDate());
  }
  async function submit(event:FormEvent){
    event.preventDefault();
    if(pending.current||!doctorId||!operation)return;
    if((operation==='rate'||operation==='generate')&&!canManage||operation==='pay'&&!canPay||operation==='reverse'&&!canReverse)return;
    setError('');setNotice('');
    pending.current=true;setBusy(true);
    let reloadPeriod:string|undefined;
    try{
      if(operation==='rate'){
        const start=isoDate(from),end=to.trim()?isoDate(to):null;
        if(end&&end<start)throw new RangeError('تاریخ پایان قبل از شروع است.');
        const input:CommissionRateInput={doctor_id:doctorId,effective_from:start,effective_to:end,free_rate:percentage(free),franchise_rate:percentage(franchise),insurance_rate:percentage(insurance),insurance_basis:basis,free_payout_cadence:'monthly',franchise_payout_cadence:'monthly',insurance_payout_cadence:insuranceCadence};
        if(!window.confirm('نرخ جدید با تاریخ اثر مشخص ثبت می‌شود. سوابق قبلی تغییر نمی‌کنند. ادامه می‌دهید؟'))return;
        await doctorReportsApi.createRate(input);
        setNotice('نرخ کمیسیون ثبت شد.');
      }else if(operation==='generate'){
        const normalized=toEnglishDigits(period.trim());
        if(!/^\d{4}-(0[1-9]|1[0-2])$/.test(normalized))throw new RangeError('دوره شمسی را به صورت سال-ماه وارد کنید.');
        const key='J'+normalized;
        if(!window.confirm('محاسبه کمیسیون این پزشک در دوره انتخابی انجام شود؟'))return;
        const result=await doctorReportsApi.generate({doctor_id:doctorId,period_key:key});
        reloadPeriod=key;
        setNotice('ثبت جدید: '+toPersianDigits(result.inserted_count)+'؛ قبلاً محاسبه‌شده: '+toPersianDigits(result.already_generated_count)+'؛ خدمات فاقد نرخ: '+toPersianDigits(result.missing_rate_count)+'.'+(result.missing_rate_count?' قبل از تسویه، نرخ‌های ناقص را بررسی کنید.':''));
      }else{
        if(limit===undefined)throw new RangeError('سند دارای مانده را انتخاب کنید.');
        const value=amountValue(amount,limit),day=isoDate(date);
        if(operation==='pay'){
          if(!accrual||selected.length!==extraIds.length+1||selected.length>100||!Number.isSafeInteger(totalOutstanding))throw new RangeError('ردیف‌های کمیسیون را مجدداً بررسی کنید.');
          let remaining=value;
          const allocations=selected.flatMap(row=>{
            const part=Math.min(remaining,row.outstanding_amount_rial);
            remaining-=part;
            return part>0?[{accrual_id:row.id,amount_rial:part}]:[];
          });
          if(remaining!==0)throw new RangeError('مبلغ پرداخت با مانده ردیف‌ها سازگار نیست.');
          if((method==='card'||method==='transfer')&&(!canChannels||!availableChannels.some(row=>row.id===channel)||!reference.trim()))throw new RangeError('کانال فعال و شماره پیگیری را وارد کنید.');
          if(!requestId&&!window.confirm('پرداخت '+formatRial(value)+' ریال ثبت شود؟'))return;
          const id=requestId||globalThis.crypto.randomUUID();
          setRequestId(id);
          await doctorReportsApi.recordPayment({request_id:id,doctor_id:doctorId,period_key:paymentPeriod(accrual),payment_date:day,amount_rial:value,payment_method:method,tracking_reference:reference.trim(),payment_channel_id:method==='card'||method==='transfer'?channel:null,allocation_items:allocations});
          setNotice('پرداخت کمیسیون ثبت شد.');
        }else{
          if(!reversal||reason.trim().length<3)throw new RangeError('سند و علت برگشت معتبر لازم است.');
          if(!requestId&&!window.confirm('برگشت '+formatRial(value)+' ریال ثبت شود؟'))return;
          const id=requestId||globalThis.crypto.randomUUID();
          setRequestId(id);
          await doctorReportsApi.reversePayment(reversal.payment.id,{request_id:id,reversal_date:day,amount_rial:value,reason:reason.trim(),allocation_items:[{allocation_id:reversal.row.id,amount_rial:value}]});
          setNotice('برگشت پرداخت ثبت شد.');
        }
      }
      setOperation('');setRequestId('');onRecorded(reloadPeriod);
    }catch(cause){
      if(!requestId&&cause instanceof ApiError&&cause.status===400)setRequestId('');
      setError(cause instanceof RangeError?cause.message:formatApiError(cause,'ثبت عملیات ناموفق بود؛ قبل از ثبت دوباره سوابق را بررسی کنید.'));
    }finally{pending.current=false;setBusy(false);}
  }
  if(!doctorId)return null;
  const allowed=operation==='rate'||operation==='generate'?canManage:operation==='pay'?canPay:operation==='reverse'?canReverse:false;
  return <section className="space-y-3 rounded-xl border border-[#3D4050] p-4">
    <div className="flex flex-wrap gap-2">
      {mode==='rates'&&canManage&&<button type="button" className={button} disabled={busy||Boolean(requestId)} onClick={()=>begin('rate')}>تعریف نرخ جدید</button>}
      {mode==='accruals'&&canManage&&<button type="button" className={button} disabled={busy||Boolean(requestId)} onClick={()=>begin('generate')}>محاسبه دوره شمسی</button>}
      {mode==='accruals'&&canPay&&eligible.length>0&&<button type="button" className={button} disabled={busy||Boolean(requestId)} onClick={()=>begin('pay')}>ثبت پرداخت کمیسیون</button>}
      {mode==='payments'&&canReverse&&reversible.length>0&&<button type="button" className={button} disabled={busy||Boolean(requestId)} onClick={()=>begin('reverse')}>برگشت پرداخت</button>}
    </div>
    {notice&&<p role="status" className="text-emerald-500">{notice}</p>}
    {operation&&allowed&&<form onSubmit={submit} className="space-y-3">
      <fieldset disabled={busy||Boolean(requestId)} className="grid gap-3 md:grid-cols-2">
        {operation==='rate'&&<>
          <label>تاریخ شروع اثر (شمسی)<input required dir="ltr" className={field} value={from} onChange={event=>setFrom(event.target.value)}/></label>
          <label>تاریخ پایان اثر (اختیاری)<input dir="ltr" className={field} value={to} onChange={event=>setTo(event.target.value)}/></label>
          <label>درصد آزاد<input required inputMode="decimal" className={field} value={free} onChange={event=>setFree(event.target.value)}/></label>
          <label>درصد فرانشیز<input required inputMode="decimal" className={field} value={franchise} onChange={event=>setFranchise(event.target.value)}/></label>
          <label>درصد سهم بیمه<input required inputMode="decimal" className={field} value={insurance} onChange={event=>setInsurance(event.target.value)}/></label>
          <label>مبنای بیمه<select className={field} value={basis} onChange={event=>setBasis(event.target.value==='performed_value'?'performed_value':'insurer_received')}><option value="insurer_received">فقط مبلغ وصول‌شده</option><option value="performed_value">ارزش سهم بیمه خدمات</option></select></label>
          <label>دوره پرداخت بیمه<select className={field} value={insuranceCadence} onChange={event=>setInsuranceCadence(event.target.value==='monthly'?'monthly':'quarterly')}><option value="monthly">ماهانه</option><option value="quarterly">سه‌ماهه</option></select></label>
          <p>پرداخت آزاد و فرانشیز: ماهانه</p>
        </>}
        {operation==='generate'&&<label>سال-ماه شمسی<input required dir="ltr" className={field} placeholder="1405-09" value={period} onChange={event=>setPeriod(event.target.value)}/></label>}
        {(operation==='pay'||operation==='reverse')&&<>
          <label>ردیف دارای مانده<select required className={field} value={target} onChange={event=>{
            setTarget(event.target.value);setExtraIds([]);
            const remaining=operation==='pay'?eligible.find(row=>row.id===event.target.value)?.outstanding_amount_rial:reversible.find(entry=>entry.row.id===event.target.value)?.row.remaining_reversible_amount_rial;
            setAmount(remaining===undefined?'':String(remaining));
          }}><option value="">انتخاب ردیف</option>{operation==='pay'?eligible.map(row=><option key={row.id} value={row.id}>{toPersianDigits(row.period_key.slice(1))} · {bucket[row.bucket]} · {row.source_snapshot.treatment_name??'خدمت'} · {formatRial(row.outstanding_amount_rial)} ریال</option>):reversible.map(({payment,row})=><option key={row.id} value={row.id}>{payment.id.slice(0,8)} · {bucket[row.bucket]} · {formatRial(row.remaining_reversible_amount_rial)} ریال</option>)}</select></label>
          {operation==='pay'&&accrual&&compatible.length>0&&<div className="space-y-2 md:col-span-2">
            <p className="text-sm">ردیف‌های دیگر همین گروه و دوره تسویه (از صفحه فعلی)</p>
            {compatible.map(row=><label key={row.id} className="flex items-center gap-2"><input type="checkbox" checked={extraIds.includes(row.id)} disabled={!extraIds.includes(row.id)&&selected.length>=100} onChange={event=>{
              const next=event.target.checked?[...extraIds,row.id]:extraIds.filter(id=>id!==row.id);
              setExtraIds(next);
              setAmount(String(accrual.outstanding_amount_rial+compatible.filter(item=>next.includes(item.id)).reduce((sum,item)=>sum+item.outstanding_amount_rial,0)));
            }}/>{row.source_snapshot.treatment_name??'خدمت'} · {toPersianDigits(row.period_key.slice(1))} · {formatRial(row.outstanding_amount_rial)} ریال</label>)}
            <p>مانده ردیف‌های انتخابی: {formatRial(totalOutstanding)} ریال</p>
            <p className="text-xs">در پرداخت جزئی، ابتدا ردیف اصلی و سپس ردیف‌های دیگر به ترتیب نمایش تسویه می‌شوند.</p>
          </div>}
          <label>مبلغ (ریال)<CurrencyInput required className={field} value={amount} onValueChange={digits =>setAmount(digits)}/></label>
          <label>تاریخ عملیات (شمسی)<input required dir="ltr" className={field} value={date} onChange={event=>setDate(event.target.value)}/></label>
          {operation==='pay'?<>
            <label>روش پرداخت<select className={field} value={method} onChange={event=>{setMethod(event.target.value as Method);setChannel('');}}><option value="cash">نقدی</option><option value="other">سایر</option>{canChannels&&<><option value="card">کارت‌خوان</option><option value="transfer">واریز بانکی</option></>}</select></label>
            {(method==='card'||method==='transfer')&&<label>کانال پرداخت<select required className={field} value={channel} onChange={event=>setChannel(event.target.value)}><option value="">انتخاب کانال</option>{availableChannels.map(row=><option key={row.id} value={row.id}>{row.name}</option>)}</select></label>}
            <label>شماره پیگیری<input required={method==='card'||method==='transfer'} maxLength={120} className={field} value={reference} onChange={event=>setReference(event.target.value)}/></label>
            {channelsError&&<p role="alert">{channelsError}</p>}
          </>:<label>علت برگشت<textarea required minLength={3} maxLength={500} className={field} value={reason} onChange={event=>setReason(event.target.value)}/></label>}
        </>}
      </fieldset>
      {error&&<p role="alert" className="text-rose-500">{error}</p>}
      {requestId&&!busy&&<p className="text-amber-400">شناسه عملیات {requestId} است. تلاش مجدد فقط با همان اطلاعات انجام می‌شود؛ پیش از خروج سوابق را بررسی کنید.</p>}
      <button className={button} disabled={busy}>{busy?'در حال ثبت…':requestId?'تلاش مجدد':'تأیید و ثبت'}</button>
      <button type="button" disabled={busy} className="mx-3 underline" onClick={()=>{if(!requestId||window.confirm('نتیجه درخواست قبلی را در سوابق بررسی کرده‌اید؟')){setOperation('');setRequestId('');setError('');onRecorded();}}}>انصراف</button>
    </form>}
  </section>;
}
