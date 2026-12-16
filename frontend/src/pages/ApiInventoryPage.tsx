import React, { useEffect, useState } from 'react';
import { ArrowDownToLine, ArrowUpFromLine, PackagePlus, Boxes, Search } from 'lucide-react';
import { inventoryApi, type InventoryBalance, type InventoryItem, type InventoryMovement, type InventoryUnit, type InventoryWarehouse } from '../api/inventory';
import { formatApiError } from '../api/client';
import { useClinic } from '../context/ClinicContext';
import { useApiLicenseStatus } from '../components/auth/ApiLicenseActivation';
import { ApiInventoryItemEditor } from './ApiInventoryItemEditor';
import { ApiInventoryCommandsPanel } from './ApiInventoryCommandsPanel';
import { toPersianDigits } from '../utils/jalali';

type Tab = 'items' | 'balances' | 'movements' | 'alerts' | 'units' | 'warehouses';
type StockFilter = 'all' | 'low' | 'depleted';
type QuickCommand = 'item' | 'inbound' | 'outbound' | 'advanced';
type Row = InventoryItem | InventoryBalance | InventoryMovement | InventoryUnit | InventoryWarehouse;
const button = 'rounded-lg bg-[#8B5CF6] px-4 py-2 text-sm text-white disabled:opacity-40';
const field = 'rounded-lg border border-[#3D4050] bg-[#171821] p-2 text-sm text-[#F4F3F8]';
const labels: Record<string, string> = {
  opening: 'موجودی آغازین',
  inbound: 'ورود',
  outbound: 'خروج',
  adjustment: 'اصلاح موجودی',
  transfer_in: 'انتقال ورودی',
  transfer_out: 'انتقال خروجی',
  consumption: 'مصرف درمان',
};

export function ApiInventoryPage({advancedOnly=false}:{advancedOnly?:boolean}={}) {
  const { currentUser } = useClinic();
  const grants = currentUser?.apiPermissionCodes ?? [];
  const readOnly = useApiLicenseStatus()?.read_only === true;
  const allowed: Array<{ key: Tab; title: string; permission: string }> = [
    { key: 'movements', title: 'گردش کالا', permission: 'inventory.stock.view' },
    { key: 'balances', title: 'موجودی فعلی', permission: 'inventory.stock.view' },
    { key: 'items', title: 'کالاها', permission: 'inventory.catalog.view' },
    { key: 'alerts', title: 'هشدار موجودی', permission: 'inventory.stock.view' },
    { key: 'units', title: 'واحدها', permission: 'inventory.unit.view' },
    { key: 'warehouses', title: 'انبارها', permission: 'inventory.warehouse.view' },
  ].filter(entry => grants.includes(entry.permission) && (['units','warehouses'].includes(entry.key)===advancedOnly)) as Array<{ key: Tab; title: string; permission: string }>;
  const [chosen, setChosen] = useState<Tab>(advancedOnly?'warehouses':'movements');
  const tab = allowed.some(entry => entry.key === chosen) ? chosen : allowed[0]?.key;
  const [editing,setEditing]=useState<InventoryItem|null>(null);
  const [includeInactive,setIncludeInactive]=useState(false);
  const canEdit=!readOnly&&grants.includes('inventory.item.manage');
  const [rows, setRows] = useState<Row[]>([]);
  const [loadedTab, setLoadedTab] = useState<Tab>();
  const [page, setPage] = useState(1);
  const [more, setMore] = useState(false);
  const [search, setSearch] = useState('');
  const [stockFilter, setStockFilter] = useState<StockFilter>('all');
  const [quickCommand, setQuickCommand] = useState<QuickCommand | null>(null);
  const [resultCount, setResultCount] = useState<number | null>(null);
  const [movementKind, setMovementKind] = useState('');
  const [movementScope, setMovementScope] = useState<InventoryBalance | null>(null);
  const [warehouseId, setWarehouseId] = useState<number>();
  const [movementItem, setMovementItem] = useState<Pick<InventoryItem, "id" | "name" | "code">>();
  const [lookupText, setLookupText] = useState('');
  const [lookupHits, setLookupHits] = useState<InventoryItem[]>([]);
  const [lookupLoading, setLookupLoading] = useState(false);
  const [lookupError, setLookupError] = useState('');
  const [movementWarehouses, setMovementWarehouses] = useState<InventoryWarehouse[]>([]);
  const [warehouseError, setWarehouseError] = useState('');
  const [selectedBalance, setSelectedBalance] = useState<InventoryBalance | null>(null);
  const canSearchMovementItems = grants.includes('inventory.catalog.view');
  const canListMovementWarehouses = grants.includes('inventory.warehouse.view');
  const movementItemId = movementScope?.item ?? movementItem?.id;
  const movementWarehouseId = movementScope?.warehouse ?? warehouseId;
  const [revision, setRevision] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => {
    const term = lookupText.trim();
    if (tab !== 'movements' || !canSearchMovementItems || !term || movementItem || movementScope) return;
    let active = true;
    setLookupHits([]);
    setLookupLoading(true);
    setLookupError('');
    const timer = setTimeout(() => {
      inventoryApi.items({ search: term, page: 1, page_size: 10, include_inactive: true })
        .then(result => { if (active) setLookupHits(result.results); })
        .catch(cause => { if (active) setLookupError(formatApiError(cause, 'جست‌وجوی کالا انجام نشد.')); })
        .finally(() => { if (active) setLookupLoading(false); });
    }, 250);
    return () => { active = false; clearTimeout(timer); };
  }, [tab, canSearchMovementItems, lookupText, movementItem, movementScope]);

  useEffect(() => {
    if (tab !== 'movements' || !canListMovementWarehouses) return;
    let active = true;
    inventoryApi.warehouses().then(result => { if (active) setMovementWarehouses(result); })
      .catch(cause => { if (active) setWarehouseError(formatApiError(cause, 'فهرست انبارها در دسترس نیست.')); });
    return () => { active = false; };
  }, [tab, canListMovementWarehouses, revision]);

  useEffect(() => {
    if (tab !== 'movements' || movementItemId === undefined || movementWarehouseId === undefined) return;
    let active = true;
    setSelectedBalance(null);
    inventoryApi.balances({ item_id: movementItemId, warehouse_id: movementWarehouseId, page: 1, page_size: 20 })
      .then(result => { if (active) setSelectedBalance(result.results.find(row => row.item === movementItemId && row.warehouse === movementWarehouseId) ?? null); })
      .catch(() => { if (active) setSelectedBalance(null); });
    return () => { active = false; };
  }, [tab, movementItemId, movementWarehouseId, revision]);

  useEffect(() => {
    if (!tab) return;
    let active = true;
    setLoading(true);
    setRows([]);
    setLoadedTab(undefined);
    setMore(false);
    setResultCount(null);
    setError('');
    const params = { page, page_size: 20 };
    void (async () => {
      try {
        if (tab === 'units' || tab === 'warehouses') {
          const result = await (tab === 'units' ? inventoryApi.units() : inventoryApi.warehouses());
          if (active) { setRows(result); setLoadedTab(tab); }
        } else {
          const result = await (tab === 'items' ? inventoryApi.items({ ...params, search: search.trim(),include_inactive:includeInactive })
            : tab === 'balances' || tab === 'alerts' ? inventoryApi.balances({ ...params, stock_state: stockFilter === 'all' ? (tab === 'alerts' ? 'low' : undefined) : stockFilter })
              : inventoryApi.movements({ ...params, kind: movementKind, item_id: movementItemId, warehouse_id: movementWarehouseId }));
          if (active) { setRows(result.results); setMore(Boolean(result.next)); setResultCount(result.count); setLoadedTab(tab); }
        }
      } catch (cause) {
        if (active) setError(formatApiError(cause, 'دریافت اطلاعات انبار ناموفق بود.'));
      } finally { if (active) setLoading(false); }
    })();
    return () => { active = false; };
  }, [tab, page, search, stockFilter, revision, includeInactive, movementKind, movementItemId, movementWarehouseId]);

  if (!tab) return <p role="alert">مجوز مشاهده اطلاعات انبار برای این حساب فعال نیست.</p>;
  const columns = tab === 'items' ? ['کد', 'نام کالا', 'گروه', 'واحد', 'حد سفارش', 'وضعیت', ...(canEdit?['عملیات']:[])]
    : tab === 'balances' || tab === 'alerts' ? ['کالا', 'انبار', 'موجودی', 'واحد', 'وضعیت', 'گردش']
      : tab === 'movements' ? ['تاریخ', 'کالا', 'انبار', 'نوع', 'تعداد', 'علت', 'ثبت‌کننده']
        : tab === 'units' ? ['کد', 'نام', 'دقت اعشاری', 'وضعیت'] : ['کد', 'نام', 'توضیحات', 'وضعیت'];
  function cells(row: Row): React.ReactNode[] {
    if (tab === 'items') {
      const item = row as InventoryItem;
      return [item.code, item.name, item.category_label || item.category_code, item.unit_name, toPersianDigits(item.reorder_threshold),item.is_active?'فعال':'غیرفعال',...(canEdit?[item.is_active?<button type="button" className="underline" onClick={()=>{setQuickCommand(null);setEditing(item);}}>ویرایش</button>:'—']:[])];
    }
    if (tab === 'balances' || tab === 'alerts') {
      const item = row as InventoryBalance;
      return [item.item_name + ' · ' + item.item_code, item.warehouse_code, toPersianDigits(item.current_quantity), item.unit_code,
        Number(item.current_quantity) === 0 ? <strong className="text-rose-500">ناموجود</strong>
          : item.below_reorder_threshold ? <strong className="text-amber-500">در حد هشدار</strong> : 'عادی',
        <button type="button" className="underline underline-offset-4"
          aria-label={'گردش ' + item.item_name + ' در ' + item.warehouse_code}
          onClick={() => { setMovementScope(item); setMovementKind(''); setPage(1); setChosen('movements'); }}>مشاهدهٔ گردش</button>];
    }
    if (tab === 'movements') {
      const item = row as InventoryMovement;
      const direction = Number(item.signed_quantity);
      const colour = direction > 0 ? 'is-inbound' : direction < 0 ? 'is-outbound' : '';
      return [new Intl.DateTimeFormat('fa-IR', { timeZone: 'UTC', dateStyle: 'short' }).format(new Date(item.movement_date + 'T12:00:00Z')),
        <div><strong>{item.item_name}</strong><small className="block text-[var(--text-muted)]"><bdi>{item.item_code}</bdi></small></div>,
        <bdi>{item.warehouse_code}</bdi>, <span className={'warehouse-movement-pill '+colour}>{labels[item.kind] ?? item.kind}</span>,
        <bdi className={'warehouse-movement-quantity '+colour}>{toPersianDigits((direction > 0 ? '+' : '') + item.signed_quantity)}</bdi>,
        item.reason || '—', item.actor_label_snapshot || item.actor_username || '—'];
    }
    if (tab === 'units') {
      const unit = row as InventoryUnit;
      return [unit.code, unit.name, toPersianDigits(unit.decimal_places), unit.is_active ? 'فعال' : 'غیرفعال'];
    }
    const warehouse = row as InventoryWarehouse;
    return [warehouse.code, warehouse.name, warehouse.description || '—', warehouse.is_active ? 'فعال' : 'غیرفعال'];
  }
  return <section dir="rtl" className={advancedOnly ? "space-y-4" : "warehouse-movement-workspace space-y-4"}>
    <header className="warehouse-movement-heading warehouse-module-header"><div className="flex items-center gap-3"><span className="warehouse-movement-icon"><Boxes size={21} aria-hidden="true"/></span><div><p className="warehouse-breadcrumb">خانه / انبار</p><h2 className="text-base font-bold">{advancedOnly?'واحد اندازه و انبارهای متعدد':'گردش کالا در انبار'}</h2><p className="mt-1 text-xs text-[var(--text-muted)]">ورود، خروج و وضعیت موجودی کالاها</p></div></div>
      <div className="flex flex-wrap gap-2">
        {!readOnly && !advancedOnly && canEdit && grants.includes('inventory.unit.view') && <button className={button+' inline-flex items-center gap-2'} type="button" onClick={()=>{setEditing(null);setQuickCommand('item');}}><PackagePlus size={16}/> تعریف کالای جدید</button>}
        {!readOnly && !advancedOnly && grants.includes('inventory.catalog.view') && grants.includes('inventory.warehouse.view') && <>
          {grants.includes('inventory.stock.receive') && <button className="inline-flex items-center gap-2 rounded-lg border px-4 py-2 text-sm" type="button" onClick={()=>{setEditing(null);setQuickCommand('inbound');}}><ArrowDownToLine size={16}/> ثبت ورود</button>}
          {grants.includes('inventory.stock.issue') && <button className="inline-flex items-center gap-2 rounded-lg border px-4 py-2 text-sm" type="button" onClick={()=>{setEditing(null);setQuickCommand('outbound');}}><ArrowUpFromLine size={16}/> ثبت خروج</button>}
        </>}
        {!readOnly && (advancedOnly ? ['inventory.unit.manage','inventory.warehouse.manage','inventory.stock.transfer'] : ['inventory.stock.adjust']).some(permission=>grants.includes(permission)) &&
          <button type="button" className="rounded-lg border px-4 py-2 text-sm" onClick={()=>{setEditing(null);setQuickCommand('advanced');}}>عملیات دیگر</button>}
        <button className="rounded-lg border px-4 py-2 text-sm" type="button" disabled={loading} onClick={() => setRevision(value => value + 1)}>تازه‌سازی</button>
      </div></header>
    <nav className="warehouse-movement-switch flex flex-wrap gap-2" aria-label="بخش‌های انبار">
      {allowed.map(entry => <button key={entry.key} type="button" aria-current={tab === entry.key ? 'page' : undefined}
        className={tab === entry.key ? button : 'rounded-lg border px-4 py-2 text-sm'}
        onClick={() => { setChosen(entry.key); setEditing(null); setPage(1); setSearch(''); setStockFilter('all'); setMovementKind(''); setMovementScope(null); setMovementItem(undefined); setLookupText(''); setWarehouseId(undefined); }}>{entry.title}</button>)}
    </nav>

    <div className={editing||quickCommand?"warehouse-workspace-body warehouse-workspace-split":"warehouse-workspace-body"}><div className="warehouse-main-column">
    {tab === 'items' && <div className="warehouse-item-filters"><label className="block text-sm">جستجوی کالا<input className={field + ' mx-2'} type="search" value={search}
      onChange={event => { setSearch(event.target.value); setPage(1); }}/></label>
    <label className="flex gap-2 text-sm"><input type="checkbox" checked={includeInactive} onChange={event=>{setIncludeInactive(event.target.checked);setPage(1);setEditing(null);}}/> نمایش کالاهای غیرفعال</label></div>}
    {(tab === 'balances' || tab === 'alerts') && <div role="group" aria-label="وضعیت موجودی" className="grid gap-3 sm:grid-cols-3">
      {([
        ['all','همهٔ موجودی‌ها','موجودی هر کالا در انبار'],
        ['low','رو به اتمام','موجودی مثبت در حد هشدار یا کمتر'],
        ['depleted','ناموجود','موجودی صفر'],
      ] as const).filter(([id]) => tab !== 'alerts' || id !== 'all').map(([id,title,help])=><button type="button" key={id} aria-pressed={(stockFilter === 'all' && tab === 'alerts' ? 'low' : stockFilter)===id}
        className={'rounded-xl border bg-[#242631] p-4 text-start '+((stockFilter === 'all' && tab === 'alerts' ? 'low' : stockFilter)===id?'border-violet-500 ring-1 ring-violet-500':'border-[#3D4050]')}
        onClick={()=>{setStockFilter(id);setPage(1);}}>
        <strong className={id==='low'?'text-amber-500':id==='depleted'?'text-rose-500':''}>{title}</strong>
        <span className="mt-1 block text-xs text-[#B9B8C8]">{help}</span>
      </button>)}
    </div>}
    {tab === 'movements' && <section className="warehouse-movement-controls" aria-label="فیلترهای گردش کالا">
      <div className="grid items-start gap-3 sm:grid-cols-3">
        {canSearchMovementItems && <div className="space-y-2">
          <label className="block text-sm">جست‌وجوی کالا
            <div className="relative mt-1"><Search size={16} aria-hidden="true" className="pointer-events-none absolute start-3 top-3 text-[var(--text-muted)]"/>
            <input className={field+' w-full ps-9'} type="search" maxLength={120} placeholder="نام یا کد کالا" value={lookupText}
              onChange={event => { setLookupText(event.target.value); setLookupLoading(Boolean(event.target.value.trim())); setLookupHits([]); setLookupError(''); setMovementItem(undefined); setMovementScope(null); setPage(1); }}/></div>
          </label>
          {lookupText.trim() && !movementItem && !movementScope && <>
            {lookupLoading && <p role="status" className="text-xs">در حال جست‌وجوی کالا…</p>}
            {lookupError && <p role="alert" className="text-xs text-rose-600">{lookupError}</p>}
            {!lookupLoading && !lookupError && lookupHits.length === 0 && <p className="text-xs text-[var(--text-muted)]">کالایی پیدا نشد.</p>}
            {lookupHits.length > 0 && <ul className="max-h-40 overflow-auto rounded-lg border border-[var(--border)] bg-[var(--surface-1)]">
              {lookupHits.map(item => <li key={item.id}><button type="button" className="w-full px-3 py-2 text-start text-sm hover:bg-[var(--surface-2)]"
                onClick={() => { setMovementItem(item); setLookupLoading(false); setLookupText(item.name); setLookupHits([]); setPage(1); }}>{item.name} · <bdi>{item.code}</bdi></button></li>)}
            </ul>}
          </>}
        </div>}
        {canListMovementWarehouses && <label className="block text-sm">انبار
          <select className={field+' mt-1 w-full'} value={movementWarehouseId ?? ''} onChange={event => {
            if (movementScope) setMovementItem({ id: movementScope.item, name: movementScope.item_name, code: movementScope.item_code });
            setMovementScope(null); setWarehouseId(event.target.value ? Number(event.target.value) : undefined); setPage(1);
          }}>
            <option value="">همه انبارها</option>
            {movementWarehouses.map(warehouse => <option value={warehouse.id} key={warehouse.id}>{warehouse.name} · {warehouse.code}</option>)}
          </select>
          {warehouseError && <span role="alert" className="block text-xs text-rose-600">{warehouseError}</span>}
        </label>}
        <label className="block text-sm">نوع گردش
          <select className={field+' mt-1 w-full'} value={movementKind} onChange={event => { setMovementKind(event.target.value); setPage(1); }}>
            <option value="">همه عملیات</option>
            {Object.entries(labels).map(([key, title]) => <option key={key} value={key}>{title}</option>)}
          </select>
        </label>
      </div>
      {(movementScope || movementItem) && <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2" role="group" aria-label="دامنه گردش انتخاب‌شده">
        <strong className="text-sm">{movementScope?.item_name ?? movementItem?.name}</strong>
        {selectedBalance?.item === movementItemId && selectedBalance?.warehouse === movementWarehouseId && selectedBalance &&
          <span className="text-xs text-[var(--text-muted)]">موجودی فعلی در {selectedBalance.warehouse_code}: <strong className="text-[var(--text-primary)]">{toPersianDigits(selectedBalance.current_quantity)} {selectedBalance.unit_code}</strong></span>}
        <button type="button" className="text-xs text-[var(--primary-text)] underline underline-offset-4" onClick={() => {
          setMovementScope(null); setMovementItem(undefined); setWarehouseId(undefined); setLookupText(''); setLookupLoading(false); setPage(1);
        }}>پاک کردن دامنه کالا</button>
      </div>}
    </section>}
    {error && <p role="alert" className="text-rose-500">{error}</p>}
    {loading && <p role="status">در حال دریافت اطلاعات…</p>}
    {!loading && !error && !rows.length && <p>اطلاعاتی برای نمایش وجود ندارد.</p>}
    {resultCount!==null && !loading && <p role="status" className="text-sm text-[#B9B8C8]">{toPersianDigits(resultCount)} ردیف</p>}
    <div className="warehouse-movement-table overflow-x-auto rounded-xl border border-[#3D4050] bg-[#242631]">
      <table className="w-full text-right text-sm"><caption className="sr-only">فهرست {allowed.find(item=>item.key===tab)?.title}</caption><thead><tr>{columns.map(label => <th className="bg-[#2B2D39] px-3 py-3" scope="col" key={label}>{label}</th>)}</tr></thead>
        <tbody>{loadedTab === tab && rows.map(row => <tr key={row.id} className="border-t border-[#3D4050] hover:bg-[#2B2D39]">{cells(row).map((cell, index) => <td className="p-2" key={index}>{cell}</td>)}</tr>)}</tbody>
      </table>
    </div>
    {['items', 'balances', 'movements', 'alerts'].includes(tab) && <footer className="flex items-center gap-3 text-sm" aria-label="صفحه‌بندی انبار">
      <button type="button" disabled={loading || page === 1} onClick={() => setPage(value => value - 1)}>قبلی</button>
      <span>صفحه {toPersianDigits(page)}</span>
      <button type="button" disabled={loading || !more} onClick={() => setPage(value => value + 1)}>بعدی</button>
    </footer>}
    </div>{(editing||quickCommand)&&<aside className="warehouse-editor-column">{tab==='items'&&canEdit&&editing&&<ApiInventoryItemEditor key={editing.id} item={editing} onCancel={()=>setEditing(null)} onRecorded={()=>{setEditing(null);setRevision(value=>value+1);}}/>}{!readOnly && quickCommand && <section className="space-y-2 rounded-2xl border border-[#3D4050] bg-[#242631] p-4" aria-label="فرم عملیات انبار">
      <div className="flex justify-end"><button type="button" className="rounded-lg border px-3 py-1 text-sm" onClick={()=>setQuickCommand(null)}>بستن فرم</button></div>
      <ApiInventoryCommandsPanel key={quickCommand} mode={advancedOnly?'advanced':'basic'} initialOperation={quickCommand==='advanced'?undefined:quickCommand} grants={grants} onRecorded={()=>{setPage(1);setRevision(value=>value+1);}}/>
    </section>}</aside>}</div>
  </section>;
}
