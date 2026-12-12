import { useEffect, useRef, useState, type FormEvent } from 'react';
import { inventoryApi, type InventoryItem, type InventoryUnit, type InventoryWarehouse } from '../api/inventory';
import { ApiError, formatApiError } from '../api/client';
import { getCurrentJalaliDate, getDaysInJalaliMonth, jalaliToGregorian, toEnglishDigits, toPersianDigits } from '../utils/jalali';

type Operation = 'unit' | 'warehouse' | 'item' | 'inbound' | 'outbound' | 'increase' | 'decrease' | 'transfer';
type Props = { grants: string[]; onRecorded: () => void; initialOperation?: Operation; mode?: 'all'|'basic'|'advanced' };
const operations: Array<{ key: Operation; label: string; permission: string; needs: string[] }> = [
  { key: 'unit', label: 'تعریف واحد', permission: 'inventory.unit.manage', needs: [] },
  { key: 'warehouse', label: 'تعریف انبار', permission: 'inventory.warehouse.manage', needs: [] },
  { key: 'item', label: 'تعریف کالا', permission: 'inventory.item.manage', needs: ['inventory.unit.view'] },
  { key: 'inbound', label: 'ورود کالا', permission: 'inventory.stock.receive', needs: ['inventory.catalog.view', 'inventory.warehouse.view'] },
  { key: 'outbound', label: 'خروج کالا', permission: 'inventory.stock.issue', needs: ['inventory.catalog.view', 'inventory.warehouse.view'] },
  { key: 'increase', label: 'اصلاح افزایشی', permission: 'inventory.stock.adjust', needs: ['inventory.catalog.view', 'inventory.warehouse.view'] },
  { key: 'decrease', label: 'اصلاح کاهشی', permission: 'inventory.stock.adjust', needs: ['inventory.catalog.view', 'inventory.warehouse.view'] },
  { key: 'transfer', label: 'انتقال بین انبارها', permission: 'inventory.stock.transfer', needs: ['inventory.catalog.view', 'inventory.warehouse.view'] },
];
const field = 'mt-1 w-full rounded-lg border border-[#3D4050] bg-[#171821] p-2 text-sm text-[#F4F3F8]';
const button = 'rounded-lg bg-[#8B5CF6] px-4 py-2 text-sm font-bold text-white disabled:opacity-40';
function isoDate(input: string): string {
  const match = /^(\d{4})\/(\d{1,2})\/(\d{1,2})$/.exec(toEnglishDigits(input.trim()));
  if (!match) throw new RangeError('تاریخ شمسی را به صورت سال/ماه/روز وارد کنید.');
  const [y, m, d] = match.slice(1).map(Number);
  if (y < 1300 || y > 1600 || m < 1 || m > 12 || d < 1 || d > getDaysInJalaliMonth(y, m)) throw new RangeError('تاریخ معتبر نیست.');
  const [gy, gm, gd] = jalaliToGregorian(y, m, d);
  return [gy, String(gm).padStart(2, '0'), String(gd).padStart(2, '0')].join('-');
}
function quantityValue(input: string, positive: boolean): string {
  const value = toEnglishDigits(input.trim()).replace('٫', '.');
  if (!/^\d{1,15}(\.\d{1,3})?$/.test(value) || (positive && Number(value) <= 0)) throw new RangeError('تعداد معتبر با حداکثر سه رقم اعشار وارد کنید.');
  return value;
}
export function ApiInventoryCommandsPanel({ grants, onRecorded, mode: commandMode='all', initialOperation }: Props) {
  const allowed = operations.filter(entry => {
    const advanced = ['unit','warehouse','transfer'].includes(entry.key);
    return (commandMode==='all'||(commandMode==='advanced')===advanced) && grants.includes(entry.permission) && entry.needs.every(code => grants.includes(code));
  });
  const [chosen, setChosen] = useState<Operation | ''>(initialOperation ?? '');
  const mode = allowed.some(entry => entry.key === chosen) ? chosen : '';
  const stock = Boolean(mode && !['unit', 'warehouse', 'item'].includes(mode));
  const [code, setCode] = useState('');
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [category, setCategory] = useState('');
  const [categoryLabel, setCategoryLabel] = useState('');
  const [unitId, setUnitId] = useState('');
  const [precision, setPrecision] = useState('0');
  const [threshold, setThreshold] = useState('0');
  const [itemId, setItemId] = useState('');
  const [warehouseId, setWarehouseId] = useState('');
  const [destinationId, setDestinationId] = useState('');
  const [quantity, setQuantity] = useState('');
  const [date, setDate] = useState(getCurrentJalaliDate);
  const [reason, setReason] = useState('');
  const [units, setUnits] = useState<InventoryUnit[]>([]);
  const [warehouses, setWarehouses] = useState<InventoryWarehouse[]>([]);
  const [items, setItems] = useState<InventoryItem[]>([]);
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  const [more, setMore] = useState(false);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const pending = useRef(false);
  const [retryKey, setRetryKey] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  useEffect(() => {
    if (!stock && mode !== 'item') return;
    let active = true;
    setLoading(true);
    setError('');
    void (async () => {
      try {
        if (mode === 'item') {
          const result = await inventoryApi.units();
          if (active) setUnits(result.filter(row => row.is_active));
        } else {
          const [catalog, locations] = await Promise.all([inventoryApi.items({ search: search.trim(), page, page_size: 20 }), inventoryApi.warehouses()]);
          if (active) {
            setItems(catalog.results.filter(row => row.is_active));
            setWarehouses(locations.filter(row => row.is_active));
            setMore(Boolean(catalog.next));
          }
        }
      } catch (cause) {
        if (active) setError(formatApiError(cause, 'دریافت اطلاعات پایه انبار ناموفق بود.'));
      } finally { if (active) setLoading(false); }
    })();
    return () => { active = false; };
  }, [mode, stock, search, page]);

  function reset() {
    setCode(''); setName(''); setDescription(''); setCategory(''); setCategoryLabel('');
    setUnitId(''); setPrecision('0'); setThreshold('0'); setItemId(''); setWarehouseId('');
    setDestinationId(''); setQuantity(''); setReason(''); setSearch(''); setPage(1); setRetryKey('');
    setDate(getCurrentJalaliDate()); setError('');
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!mode || pending.current || loading) return;
    setError(''); setNotice('');
    pending.current = true;
    setBusy(true);
    try {
      if (mode === 'unit') await inventoryApi.createUnit({ code: code.trim(), name: name.trim(), decimal_places: Number(precision) });
      else if (mode === 'warehouse') await inventoryApi.createWarehouse({ code: code.trim(), name: name.trim(), description: description.trim() });
      else if (mode === 'item') {
        if (!units.some(row => String(row.id) === unitId)) throw new RangeError('واحد فعال را انتخاب کنید.');
        await inventoryApi.createItem({ code: code.trim(), name: name.trim(), category_code: category.trim(), category_label: categoryLabel.trim(), unit_id: Number(unitId), reorder_threshold: quantityValue(threshold, false) });
      } else {
        if (!items.some(row => String(row.id) === itemId) || !warehouses.some(row => String(row.id) === warehouseId)) throw new RangeError('کالا و انبار فعال را انتخاب کنید.');
        if (reason.trim().length < 3) throw new RangeError('علت عملیات حداقل سه نویسه باشد.');
        const value = quantityValue(quantity, true);
        const movementDate = isoDate(date);
        if (mode === 'transfer' && (destinationId === warehouseId || !warehouses.some(row => String(row.id) === destinationId))) throw new RangeError('انبار مقصد معتبر و متفاوت از مبدأ را انتخاب کنید.');
        const key = retryKey || globalThis.crypto.randomUUID();
        setRetryKey(key);
        const base = { item_id: Number(itemId), quantity: value, reason: reason.trim(), idempotency_key: key };
        if (mode === 'transfer') await inventoryApi.transferStock({ ...base, from_warehouse_id: Number(warehouseId), to_warehouse_id: Number(destinationId), transfer_date: movementDate });
        else {
          const movement = { ...base, warehouse_id: Number(warehouseId), movement_date: movementDate };
          if (mode === 'inbound' || mode === 'outbound') await inventoryApi.recordMovement({ ...movement, kind: mode });
          else await inventoryApi.adjustStock({ ...movement, direction: mode });
        }
      }
      reset();
      setChosen('');
      setNotice('عملیات در سرور ثبت شد.');
      onRecorded();
    } catch (cause) {
      if (!retryKey && cause instanceof ApiError && cause.status === 400 && cause.code === 'VALIDATION_ERROR') setRetryKey('');
      setError(cause instanceof RangeError ? cause.message : formatApiError(cause, 'ثبت عملیات انبار ناموفق بود. پیش از ثبت مجدد، سوابق را بررسی کنید.'));
    } finally { pending.current = false; setBusy(false); }
  }
  if (!allowed.length) return null;
  return <section className="space-y-3 rounded-xl border border-[#3D4050] p-4">
    <h3 className="font-bold">عملیات انبار</h3>
    <div className="flex flex-wrap gap-2">{allowed.map(entry => <button key={entry.key} type="button" className={button} disabled={busy || Boolean(retryKey)} onClick={() => { reset(); setChosen(entry.key); setNotice(''); }}>{entry.label}</button>)}</div>
    {notice && <p role="status" className="text-emerald-500">{notice}</p>}
    {mode && <form onSubmit={submit} className="space-y-3">
      <fieldset disabled={busy || Boolean(retryKey)} className="grid gap-3 md:grid-cols-2">
        {!stock && <>
          <label>کد<input className={field} required maxLength={mode === 'item' ? 80 : 32} value={code} onChange={event => setCode(event.target.value)}/></label>
          <label>نام<input className={field} required maxLength={200} value={name} onChange={event => setName(event.target.value)}/></label>
        </>}
        {mode === 'unit' && <label>دقت اعشاری<select className={field} value={precision} onChange={event => setPrecision(event.target.value)}>{[0,1,2,3].map(n => <option key={n} value={n}>{toPersianDigits(n)}</option>)}</select></label>}
        {mode === 'warehouse' && <label>توضیحات<input className={field} value={description} onChange={event => setDescription(event.target.value)}/></label>}
        {mode === 'item' && <>
          <label>کد گروه<input className={field} required maxLength={80} value={category} onChange={event => setCategory(event.target.value)}/></label>
          <label>عنوان گروه<input className={field} maxLength={120} value={categoryLabel} onChange={event => setCategoryLabel(event.target.value)}/></label>
          <label>واحد<select className={field} required value={unitId} onChange={event => setUnitId(event.target.value)}><option value="">انتخاب واحد</option>{units.map(row => <option key={row.id} value={row.id}>{row.name}</option>)}</select></label>
          <label>حد سفارش<input className={field} required inputMode="decimal" value={threshold} onChange={event => setThreshold(event.target.value)}/></label>
        </>}
        {stock && <>
          <label>جستجوی کالا<input className={field} type="search" value={search} onChange={event => { setSearch(event.target.value); setPage(1); setItemId(''); }}/></label>
          <div className="flex gap-2 items-end"><button type="button" disabled={page === 1 || loading} onClick={() => {setItemId('');setPage(value => value - 1);}}>قبلی</button><span>صفحه {toPersianDigits(page)}</span><button type="button" disabled={!more || loading} onClick={() => {setItemId('');setPage(value => value + 1);}}>بعدی</button></div>
          <label>کالا<select className={field} required value={itemId} onChange={event => setItemId(event.target.value)}><option value="">انتخاب کالا</option>{items.map(row => <option key={row.id} value={row.id}>{row.name} · {row.code}</option>)}</select></label>
          <label>{mode === 'transfer' ? 'انبار مبدأ' : 'انبار'}<select className={field} required value={warehouseId} onChange={event => setWarehouseId(event.target.value)}><option value="">انتخاب انبار</option>{warehouses.map(row => <option key={row.id} value={row.id}>{row.name}</option>)}</select></label>
          {mode === 'transfer' && <label>انبار مقصد<select className={field} required value={destinationId} onChange={event => setDestinationId(event.target.value)}><option value="">انتخاب مقصد</option>{warehouses.filter(row => String(row.id) !== warehouseId).map(row => <option key={row.id} value={row.id}>{row.name}</option>)}</select></label>}
          <label>تعداد<input required inputMode="decimal" className={field} value={quantity} onChange={event => setQuantity(event.target.value)}/></label>
          <label>تاریخ شمسی<input required dir="ltr" className={field} value={date} onChange={event => setDate(event.target.value)}/></label>
          <label>علت<textarea required minLength={3} maxLength={1000} className={field} value={reason} onChange={event => setReason(event.target.value)}/></label>
        </>}
      </fieldset>
      {loading && <p role="status">در حال دریافت اطلاعات پایه…</p>}
      {error && <p role="alert" className="text-rose-500">{error}</p>}
      {retryKey && !busy && <p className="text-amber-500">برای جلوگیری از گردش تکراری، تلاش مجدد با همان شناسه و اطلاعات انجام می‌شود.</p>}
      <button className={button} disabled={busy || loading}>{busy ? 'در حال ثبت…' : retryKey ? 'تلاش مجدد' : 'ثبت عملیات انبار'}</button>
      <button className="mx-3 underline" type="button" disabled={busy} onClick={() => {
        if (!retryKey || window.confirm('آیا وضعیت ثبت قبلی را در سوابق بررسی کرده‌اید؟')) { reset(); setChosen(''); }
      }}>انصراف</button>
    </form>}
  </section>;
}
