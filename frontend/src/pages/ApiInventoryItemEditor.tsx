import { useState, useRef, type FormEvent } from 'react';
import { inventoryApi, type InventoryItem } from '../api/inventory';
import { formatApiError } from '../api/client';
import { toEnglishDigits } from '../utils/jalali';

const field='mt-1 w-full rounded-lg border p-2 text-sm bg-[#171821] text-[#F4F3F8]';
export function ApiInventoryItemEditor({item,onRecorded,onCancel}:{item:InventoryItem;onRecorded:()=>void;onCancel:()=>void}){
  const [code,setCode]=useState(item.code);
  const [name,setName]=useState(item.name);
  const [category,setCategory]=useState(item.category_code);
  const [label,setLabel]=useState(item.category_label);
  const [threshold,setThreshold]=useState(item.reorder_threshold);
  const [error,setError]=useState('');
  const [busy,setBusy]=useState(false);
  const pending=useRef(false);
  async function submit(event:FormEvent){
    event.preventDefault();
    if(pending.current||!item.is_active)return;
    const value=toEnglishDigits(threshold.trim()).replace('٫','.');
    if(!/^\d{1,15}(\.\d{1,3})?$/.test(value)){setError('حد سفارش باید عدد غیرمنفی با حداکثر سه رقم اعشار باشد.');return;}
    pending.current=true;setBusy(true);setError('');
    try{
      await inventoryApi.updateItem(item.id,{code:code.trim(),name:name.trim(),category_code:category.trim(),category_label:label.trim(),reorder_threshold:value});
      onRecorded();
    }catch(cause){setError(formatApiError(cause,'ویرایش کالا ناموفق بود.'));}
    finally{pending.current=false;setBusy(false);}
  }
  async function deactivate(){
    if(pending.current||!item.is_active||!window.confirm('کالا غیرفعال شود؟ کالا باید در همه انبارها موجودی صفر داشته باشد. سوابق گردش حفظ می‌شوند.'))return;
    pending.current=true;setBusy(true);setError('');
    try{await inventoryApi.deactivateItem(item.id);onRecorded();}
    catch(cause){setError(formatApiError(cause,'غیرفعال‌کردن کالا ناموفق بود.'));}
    finally{pending.current=false;setBusy(false);}
  }
  return <form onSubmit={submit} className="space-y-3 rounded-xl border p-4">
    <h3 className="font-bold">ویرایش کالا · {item.name}</h3>
    <fieldset disabled={busy} className="grid gap-3 md:grid-cols-2">
      <label>کد کالا<input required maxLength={80} className={field} value={code} onChange={event=>setCode(event.target.value)}/></label>
      <label>نام کالا<input required minLength={2} maxLength={200} className={field} value={name} onChange={event=>setName(event.target.value)}/></label>
      <label>کد گروه<input required maxLength={80} className={field} value={category} onChange={event=>setCategory(event.target.value)}/></label>
      <label>عنوان گروه<input maxLength={120} className={field} value={label} onChange={event=>setLabel(event.target.value)}/></label>
      <label>حد سفارش<input required inputMode="decimal" className={field} value={threshold} onChange={event=>setThreshold(event.target.value)}/></label>
      <p>واحد: {item.unit_name} (برای حفظ سازگاری سوابق، واحد از این فرم تغییر نمی‌کند.)</p>
    </fieldset>
    {error&&<p role="alert" className="text-rose-500">{error}</p>}
    <button className="rounded-lg bg-[#8B5CF6] px-4 py-2 text-sm text-white" disabled={busy}>ذخیره مشخصات</button>
    <button type="button" className="mx-3 text-rose-500" disabled={busy} onClick={()=>void deactivate()}>غیرفعال کردن کالا</button>
    <button type="button" disabled={busy} onClick={onCancel}>انصراف</button>
  </form>;
}
