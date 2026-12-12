import { useEffect,useRef,useState,type FormEvent } from 'react';
import { inventoryApi,type InventoryItem,type InventoryWarehouse,type StockMovementInput } from '../api/inventory';
import { formatApiError } from '../api/client';
import { getCurrentJalaliDate,getDaysInJalaliMonth,jalaliToGregorian,toEnglishDigits,toPersianDigits } from '../utils/jalali';

const field='mt-1 w-full rounded-lg border p-2 text-sm bg-[#171821] text-[#F4F3F8]';
type Input=StockMovementInput & {treatment_item_id:string};
export function ApiTreatmentConsumptionForm({treatmentId,treatmentName,onClose}:{treatmentId:string;treatmentName:string;onClose:()=>void}){
  const [items,setItems]=useState<InventoryItem[]>([]);
  const [warehouses,setWarehouses]=useState<InventoryWarehouse[]>([]);
  const [query,setQuery]=useState('');
  const [page,setPage]=useState(1);
  const [more,setMore]=useState(false);
  const [item,setItem]=useState('');
  const [warehouse,setWarehouse]=useState('');
  const [quantity,setQuantity]=useState('');
  const [day,setDay]=useState(getCurrentJalaliDate);
  const [reason,setReason]=useState('');
  const [loading,setLoading]=useState(false);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [loadError,setLoadError]=useState('');
  const [retry,setRetry]=useState<Input|null>(null);
  const [notice,setNotice]=useState('');
  const pending=useRef(false);
  useEffect(()=>{
    let active=true;
    setLoading(true);setLoadError('');setItems([]);
    Promise.all([inventoryApi.items({search:query.trim(),page,page_size:20}),inventoryApi.warehouses()]).then(([catalog,locations])=>{
      if(active){setItems(catalog.results.filter(row=>row.is_active));setWarehouses(locations.filter(row=>row.is_active));setMore(Boolean(catalog.next));}
    }).catch(cause=>{if(active)setLoadError(formatApiError(cause,'دریافت اطلاعات انبار ناموفق بود.'));})
      .finally(()=>{if(active)setLoading(false);});
    return()=>{active=false;};
  },[query,page]);
  async function submit(event:FormEvent){
    event.preventDefault();
    if(pending.current||loading)return;
    pending.current=true;setBusy(true);setError('');setNotice('');
    try{
      let input=retry;
      if(!input){
        if(!items.some(row=>String(row.id)===item)||!warehouses.some(row=>String(row.id)===warehouse))throw new RangeError('کالا و انبار فعال را انتخاب کنید.');
        const value=toEnglishDigits(quantity.trim()).replace('٫','.');
        if(!/^\d{1,15}(\.\d{1,3})?$/.test(value)||Number(value)<=0)throw new RangeError('تعداد مثبت و معتبر وارد کنید.');
        const match=/^(\d{4})\/(\d{1,2})\/(\d{1,2})$/.exec(toEnglishDigits(day.trim()));
        if(!match)throw new RangeError('تاریخ شمسی معتبر وارد کنید.');
        const [y,m,d]=match.slice(1).map(Number);
        if(y<1300||y>=1600||m<1||m>12||d<1||d>getDaysInJalaliMonth(y,m))throw new RangeError('تاریخ معتبر نیست.');
        const [gy,gm,gd]=jalaliToGregorian(y,m,d);
        if(reason.trim().length<3)throw new RangeError('علت مصرف الزامی است.');
        input={treatment_item_id:treatmentId,item_id:Number(item),warehouse_id:Number(warehouse),quantity:value,movement_date:[gy,String(gm).padStart(2,'0'),String(gd).padStart(2,'0')].join('-'),reason:reason.trim(),idempotency_key:globalThis.crypto.randomUUID()};
        setRetry(input);
      }
      await inventoryApi.consumeForTreatment(input);
      setRetry(null);setQuantity('');setReason('');setNotice('مصرف مواد و خروج موجودی در سرور ثبت شد.');
    }catch(cause){setError(cause instanceof RangeError?cause.message:formatApiError(cause,'ثبت مصرف ناموفق بود؛ قبل از انصراف سوابق انبار را بررسی کنید.'));}
    finally{pending.current=false;setBusy(false);}
  }
  return <form className="space-y-3 rounded-xl border p-4" onSubmit={submit}>
    <h3 className="font-bold">مصرف مواد · {treatmentName}</h3>
    <p className="text-sm">مصرف فقط برای خدمت تکمیل‌شده ثبت می‌شود. مانده و دقت واحد در سرور کنترل می‌شوند.</p>
    <fieldset disabled={busy||Boolean(retry)} className="grid gap-3 md:grid-cols-2">
      <label>جستجوی کالا<input className={field} type="search" value={query} onChange={event=>{setQuery(event.target.value);setPage(1);setItem('');}}/></label>
      <div className="flex items-end gap-2"><button type="button" disabled={loading||page===1} onClick={()=>{setPage(value=>value-1);setItem('');}}>قبلی</button><span>صفحه {toPersianDigits(page)}</span><button type="button" disabled={loading||!more} onClick={()=>{setPage(value=>value+1);setItem('');}}>بعدی</button></div>
      <label>کالا<select required className={field} value={item} onChange={event=>setItem(event.target.value)}><option value="">انتخاب کالا</option>{items.map(row=><option key={row.id} value={row.id}>{row.name} · {row.unit_name}</option>)}</select></label>
      <label>انبار<select required className={field} value={warehouse} onChange={event=>setWarehouse(event.target.value)}><option value="">انتخاب انبار</option>{warehouses.map(row=><option key={row.id} value={row.id}>{row.name}</option>)}</select></label>
      <label>تعداد<input required inputMode="decimal" className={field} value={quantity} onChange={event=>setQuantity(event.target.value)}/></label>
      <label>تاریخ شمسی<input required dir="ltr" className={field} value={day} onChange={event=>setDay(event.target.value)}/></label>
      <label>علت مصرف<textarea required minLength={3} maxLength={1000} className={field} value={reason} onChange={event=>setReason(event.target.value)}/></label>
    </fieldset>
    {loadError&&<p role="alert">{loadError}</p>}
    {error&&<p role="alert" className="text-rose-500">{error}</p>}
    {notice&&<p role="status" className="text-emerald-500">{notice}</p>}
    {retry&&!busy&&<p>تلاش مجدد با همان شناسه و اطلاعات انجام می‌شود.</p>}
    <button className="rounded-lg bg-[#8B5CF6] px-4 py-2 text-white" disabled={busy||loading||Boolean(loadError)&&!retry}>{busy?'در حال ثبت…':retry?'تلاش مجدد':'ثبت مصرف مواد'}</button>
    <button type="button" className="mx-3 underline" disabled={busy} onClick={()=>{if(!retry||window.confirm('نتیجه درخواست قبلی را در گردش انبار بررسی کرده‌اید؟'))onClose();}}>بستن</button>
  </form>;
}
