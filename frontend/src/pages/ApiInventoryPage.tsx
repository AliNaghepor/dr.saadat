import React, { useEffect, useState } from 'react';
import { inventoryApi, type InventoryBalance, type InventoryItem, type InventoryMovement, type InventoryUnit, type InventoryWarehouse } from '../api/inventory';
import { formatApiError } from '../api/client';
import { useClinic } from '../context/ClinicContext';
import { useApiLicenseStatus } from '../components/auth/ApiLicenseActivation';
import { ApiInventoryItemEditor } from './ApiInventoryItemEditor';
import { ApiInventoryCommandsPanel } from './ApiInventoryCommandsPanel';
import { toPersianDigits } from '../utils/jalali';

type Tab = 'items' | 'balances' | 'movements' | 'units' | 'warehouses';
type Row = InventoryItem | InventoryBalance | InventoryMovement | InventoryUnit | InventoryWarehouse;
const button = 'rounded-lg bg-[#8B5CF6] px-4 py-2 text-sm text-white disabled:opacity-40';
const field = 'rounded-lg border border-[#3D4050] bg-[#171821] p-2 text-sm text-[#F4F3F8]';
const labels: Record<string, string> = { inbound: 'ورود', outbound: 'خروج', adjustment_increase: 'افزایش اصلاحی', adjustment_decrease: 'کاهش اصلاحی', transfer_in: 'ورود انتقالی', transfer_out: 'خروج انتقالی', treatment_consumption: 'مصرف درمان' };

export function ApiInventoryPage() {
  const { currentUser } = useClinic();
  const grants = currentUser?.apiPermissionCodes ?? [];
  const readOnly = useApiLicenseStatus()?.read_only === true;
  const allowed: Array<{ key: Tab; title: string; permission: string }> = [
    { key: 'items', title: 'کالاها', permission: 'inventory.catalog.view' },
    { key: 'balances', title: 'موجودی', permission: 'inventory.stock.view' },
    { key: 'movements', title: 'گردش کالا', permission: 'inventory.stock.view' },
    { key: 'units', title: 'واحدها', permission: 'inventory.unit.view' },
    { key: 'warehouses', title: 'انبارها', permission: 'inventory.warehouse.view' },
  ].filter(entry => grants.includes(entry.permission)) as Array<{ key: Tab; title: string; permission: string }>;
  const [chosen, setChosen] = useState<Tab>('balances');
  const tab = allowed.some(entry => entry.key === chosen) ? chosen : allowed[0]?.key;
  const [editing,setEditing]=useState<InventoryItem|null>(null);
  const [includeInactive,setIncludeInactive]=useState(false);
  const canEdit=!readOnly&&grants.includes('inventory.item.manage');
  const [rows, setRows] = useState<Row[]>([]);
  const [loadedTab, setLoadedTab] = useState<Tab>();
  const [page, setPage] = useState(1);
  const [more, setMore] = useState(false);
  const [search, setSearch] = useState('');
  const [lowStock, setLowStock] = useState(false);
  const [revision, setRevision] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => {
    if (!tab) return;
    let active = true;
    setLoading(true);
    setRows([]);
    setLoadedTab(undefined);
    setMore(false);
    setError('');
    const params = { page, page_size: 20 };
    void (async () => {
      try {
        if (tab === 'units' || tab === 'warehouses') {
          const result = await (tab === 'units' ? inventoryApi.units() : inventoryApi.warehouses());
          if (active) { setRows(result); setLoadedTab(tab); }
        } else {
          const result = await (tab === 'items' ? inventoryApi.items({ ...params, search: search.trim(),include_inactive:includeInactive })
            : tab === 'balances' ? inventoryApi.balances({ ...params, low_stock_only: lowStock })
              : inventoryApi.movements(params));
          if (active) { setRows(result.results); setMore(Boolean(result.next)); setLoadedTab(tab); }
        }
      } catch (cause) {
        if (active) setError(formatApiError(cause, 'دریافت اطلاعات انبار ناموفق بود.'));
      } finally { if (active) setLoading(false); }
    })();
    return () => { active = false; };
  }, [tab, page, search, lowStock, revision, includeInactive]);

  if (!tab) return <p role="alert">مجوز مشاهده اطلاعات انبار برای این حساب فعال نیست.</p>;
  const columns = tab === 'items' ? ['کد', 'نام کالا', 'گروه', 'واحد', 'حد سفارش', 'وضعیت', ...(canEdit?['عملیات']:[])]
    : tab === 'balances' ? ['کالا', 'انبار', 'موجودی', 'واحد', 'وضعیت']
      : tab === 'movements' ? ['تاریخ', 'کالا', 'انبار', 'نوع', 'تعداد', 'علت', 'ثبت‌کننده']
        : tab === 'units' ? ['کد', 'نام', 'دقت اعشاری', 'وضعیت'] : ['کد', 'نام', 'توضیحات', 'وضعیت'];
  function cells(row: Row): React.ReactNode[] {
    if (tab === 'items') {
      const item = row as InventoryItem;
      return [item.code, item.name, item.category_label || item.category_code, item.unit_name, toPersianDigits(item.reorder_threshold),item.is_active?'فعال':'غیرفعال',...(canEdit?[item.is_active?<button type="button" className="underline" onClick={()=>setEditing(item)}>ویرایش</button>:'—']:[])];
    }
    if (tab === 'balances') {
      const item = row as InventoryBalance;
      return [item.item_name + ' · ' + item.item_code, item.warehouse_code, toPersianDigits(item.current_quantity), item.unit_code,
        item.below_reorder_threshold ? <strong className="text-rose-500">نیاز به تأمین</strong> : 'عادی'];
    }
    if (tab === 'movements') {
      const item = row as InventoryMovement;
      return [new Intl.DateTimeFormat('fa-IR', { timeZone: 'UTC', dateStyle: 'short' }).format(new Date(item.movement_date + 'T12:00:00Z')),
        item.item_name, item.warehouse_code, labels[item.kind] ?? item.kind, toPersianDigits(item.signed_quantity), item.reason, item.actor_label_snapshot || item.actor_username];
    }
    if (tab === 'units') {
      const unit = row as InventoryUnit;
      return [unit.code, unit.name, toPersianDigits(unit.decimal_places), unit.is_active ? 'فعال' : 'غیرفعال'];
    }
    const warehouse = row as InventoryWarehouse;
    return [warehouse.code, warehouse.name, warehouse.description || '—', warehouse.is_active ? 'فعال' : 'غیرفعال'];
  }
  return <section dir="rtl" className="space-y-4">
    <header className="flex items-center justify-between gap-3"><h2 className="text-lg font-bold">انبارداری</h2>
      <button className={button} type="button" disabled={loading} onClick={() => setRevision(value => value + 1)}>تازه‌سازی</button></header>
    {!readOnly && <ApiInventoryCommandsPanel grants={grants} onRecorded={() => {setPage(1);setRevision(value => value + 1);}}/>}
    {tab==='items'&&canEdit&&editing&&<ApiInventoryItemEditor key={editing.id} item={editing} onCancel={()=>setEditing(null)} onRecorded={()=>{setEditing(null);setRevision(value=>value+1);}}/>}
    <nav className="flex flex-wrap gap-2" aria-label="بخش‌های انبار">
      {allowed.map(entry => <button key={entry.key} type="button" aria-current={tab === entry.key ? 'page' : undefined}
        className={tab === entry.key ? button : 'rounded-lg border px-4 py-2 text-sm'}
        onClick={() => { setChosen(entry.key); setEditing(null); setPage(1); setSearch(''); setLowStock(false); }}>{entry.title}</button>)}
    </nav>
    {tab === 'items' && <label className="block text-sm">جستجوی کالا<input className={field + ' mx-2'} type="search" value={search}
      onChange={event => { setSearch(event.target.value); setPage(1); }}/></label>}
    {tab==='items'&&<label className="flex gap-2 text-sm"><input type="checkbox" checked={includeInactive} onChange={event=>{setIncludeInactive(event.target.checked);setPage(1);setEditing(null);}}/> نمایش کالاهای غیرفعال</label>}
    {tab === 'balances' && <label className="flex gap-2 text-sm"><input type="checkbox" checked={lowStock}
      onChange={event => { setLowStock(event.target.checked); setPage(1); }}/> فقط موجودی‌های نیازمند تأمین</label>}
    {error && <p role="alert" className="text-rose-500">{error}</p>}
    {loading && <p role="status">در حال دریافت اطلاعات…</p>}
    {!loading && !error && !rows.length && <p>اطلاعاتی برای نمایش وجود ندارد.</p>}
    <div className="overflow-x-auto rounded-xl border border-[#3D4050] bg-[#242631] p-3">
      <table className="w-full text-right text-sm"><thead><tr>{columns.map(label => <th className="p-2" key={label}>{label}</th>)}</tr></thead>
        <tbody>{loadedTab === tab && rows.map(row => <tr key={row.id} className="border-t border-[#3D4050]">{cells(row).map((cell, index) => <td className="p-2" key={index}>{cell}</td>)}</tr>)}</tbody>
      </table>
    </div>
    {['items', 'balances', 'movements'].includes(tab) && <footer className="flex gap-3 text-sm">
      <button type="button" disabled={loading || page === 1} onClick={() => setPage(value => value - 1)}>قبلی</button>
      <span>صفحه {toPersianDigits(page)}</span>
      <button type="button" disabled={loading || !more} onClick={() => setPage(value => value + 1)}>بعدی</button>
    </footer>}
  </section>;
}
