import { Layers, Plus, Search } from 'lucide-react';
import { useEffect, useId, useState, type FormEvent } from 'react';
import { apiRequest, formatApiError } from '../api/client';
import { changeInsuranceTariffVersionStatus } from '../api/insuranceTariffVersions';
import { useOperationNotice } from '../context/operationNotice';
import type { ApiPage } from '../api/patients';
import { formatRial, toEnglishDigits, toPersianDigits } from '../utils/jalali';
import { CurrencyInput } from '../components/common/CurrencyInput';
import { JalaliDateControl } from '../components/common/JalaliDateControl';

type CurrentVersion = {id:string;version_number:number;price_rial:number;valid_from:string;valid_to:string|null;notes?:string};
type Row = {id:string;current_version?:CurrentVersion|null;description?:string;code?:string;name?:string;is_active?:boolean;status?:string;category_name?:string;category_id?:string;contract_number?:string;valid_from?:string;valid_to?:string;franchise_percent?:string;phone?:string;price_rial?:number;notes?:string;version_number?:number;items?:Array<{id:string;code:string;description:string;price_rial:number}>};
type Kind = 'insurers'|'contracts'|'tariffs'|'versions'|'insuredVersions';
const root = 'api/v1/insurance/';
const styles = {
  panel:'space-y-4 rounded-2xl border border-[var(--border)] bg-[var(--surface-1)] p-4',
  secondary:'min-h-9 rounded-lg border border-[var(--border)] bg-[var(--surface-2)] px-3 text-xs font-semibold disabled:opacity-50',
  primary:'min-h-9 rounded-lg insurance-catalog-primary bg-[var(--primary-action)] px-4 text-xs font-bold text-white disabled:opacity-50',
  field:'mt-1 min-h-9 w-full rounded-lg border border-[var(--border)] bg-[var(--surface-2)] px-3 text-sm',
};
const date = (v?:string) => v ? toPersianDigits(new Date(v+'T12:00:00').toLocaleDateString('fa-IR')) : '—';
const statuses:Record<string,string> = {draft:'پیش‌نویس',active:'فعال',suspended:'معلق',terminated:'پایان‌یافته'};
const names:Record<Kind,string>={insurers:'شرکت‌های بیمه طرف قرارداد',contracts:'قراردادهای بیمه',tariffs:'تعرفه خدمات دندان‌پزشکی',versions:'نسخه‌های قیمت تعرفه آزاد',insuredVersions:'نسخه‌های قرارداد بیمه'};
const types:Record<Kind,string>={insurers:'بیمه‌گر',contracts:'قرارداد',tariffs:'تعرفه',versions:'نسخه قیمت',insuredVersions:'نسخه تعرفه بیمه'};
const keys:Record<Kind,string>={insurers:'insurers',contracts:'contracts',tariffs:'tariffs',versions:'tariff_versions',insuredVersions:'tariff_versions'};
const version = (row:Row) => row.version_number==null ? '—' : toPersianDigits(row.version_number);
function CatalogList({ kind,parent,grants,readOnly,onChanged }: {kind:Kind;parent?:Row;grants:readonly string[];readOnly:boolean;onChanged?:()=>void}) {
  const has=(key:string)=>grants.includes('insurance.'+key);
  const allowRead=has(keys[kind]+'.read');
  const allowCreate=!readOnly && has(keys[kind]+'.create') && (kind!=='tariffs'||has('tariff_categories.read'));
  const allowEdit=!readOnly && ['insurers','tariffs','contracts'].includes(kind) && has(keys[kind]+'.update');
  const path = kind==='contracts' ? 'contracts/' : kind==='versions' ? 'tariffs/'+parent?.id+'/versions/' : kind==='insuredVersions' ? 'insurers/'+parent?.id+'/tariff-versions/' : kind+'/';
  const notify=useOperationNotice();
  const dialogTitle=useId();
  const [versionStatus,setVersionStatus]=useState<Row|null>(null);
  const [statusError,setStatusError]=useState('');
  const [book,setBook]=useState<ApiPage<Row>|null>(null);
  const [page,setPage]=useState(1);
  const [reload,setReload]=useState(0);
  const [q,setQ]=useState('');
  const [query,setQuery]=useState('');
  const [statusFilter,setStatusFilter]=useState('');
  const [error,setError]=useState('');
  const [formError,setFormError]=useState('');
  const [saving,setSaving]=useState(false);
  const [edit,setEdit]=useState<Row|null>(null);
  const [focus,setFocus]=useState<Row|null>(null);
  const [categories,setCategories]=useState<Row[]>([]);
  const [categoryFailed,setCategoryFailed]=useState(false);
  const [from,setFrom]=useState('');
  const [to,setTo]=useState('');
  const [price,setPrice]=useState('');
  const contracts=kind==='contracts', tariffs=kind==='tariffs', insurers=kind==='insurers';
  const freeVersions=kind==='versions', versions=freeVersions || kind==='insuredVersions';
  const dates=contracts||freeVersions;
  const canChangeVersionStatus=kind==='insuredVersions'&&Boolean(parent)&&!readOnly&&allowRead&&has('tariff_versions.change_status');
  const detailPath=contracts?'contracts/':path;
  const canListCategories=grants.includes('insurance.tariff_categories.read');
  const canReadPrices=has('tariff_versions.read');
  useEffect(()=>{
    if(!allowRead)return;
    let live=true;
    const params=new URLSearchParams({page:String(page),page_size:'15'});
    if(contracts&&parent)params.set('insurer_id',parent.id);
    if(query&&(tariffs||insurers))params.set('q',query);
    if(tariffs&&statusFilter)params.set('is_active',statusFilter);
    if(tariffs&&canReadPrices)params.set('include_current_version','true');
    apiRequest<ApiPage<Row>>(root+path+'?'+params).then(
      result=>{if(live)setBook(result);},
      cause=>{if(live)setError(formatApiError(cause,'دریافت اطلاعات ناموفق بود.'));},
    );
    return ()=>{live=false;};
  },[allowRead,path,page,parent,contracts,tariffs,insurers,query,statusFilter,canReadPrices,reload]);
  useEffect(()=>{
    if(!tariffs||!canListCategories)return;
    let live=true;
    async function readCategories() {
      const rows: Row[]=[];
      let n=1;
      while(n<=20){
        const result=await apiRequest<ApiPage<Row>>(root+'tariff-categories/?is_active=true&page_size=100&page='+n);
        if(!live)return;
        rows.push(...result.results);
        if(!result.next){setCategories(rows);return;}
        n++;
      }
      setCategories(rows);
    }
    void readCategories().catch(()=>{if(live)setCategoryFailed(true);});
    return ()=>{live=false;};
  },[tariffs,canListCategories]);
  function refresh(){setError('');setBook(null);setReload(x=>x+1);}
  function open(row:Row){setFrom(row.valid_from??'');setTo(row.valid_to??'');setPrice('');setFormError('');setCategoryFailed(false);setEdit(row);}
  async function save(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if(!edit||saving||readOnly||!(edit.id ? allowEdit : allowCreate))return;
    const data=new FormData(event.currentTarget);
    const text=(key:string)=>String(data.get(key)??'').trim();
    let payload:Record<string,unknown>={};
    if(insurers)payload={code:toEnglishDigits(text('code')),name:text('name'),phone:toEnglishDigits(text('phone')),is_active:data.has('is_active')};
    if(tariffs){
      payload={name:text('name'),is_active:data.has('is_active')};
      if(!edit.id)payload.code=toEnglishDigits(text('code'));
      if(data.has('category_id'))payload.category_id=text('category_id');
      if(data.has('description'))payload.description=text('description');
    }
    if(contracts)payload={...(!edit.id?{insurer_id:parent?.id,contract_number:toEnglishDigits(text('contract_number'))}:{}),name:text('name'),valid_from:from,valid_to:to||null,franchise_percent:toEnglishDigits(text('franchise_percent'))||'0'};
    if(freeVersions){
      const amount=Number(price);
      if(!price||!Number.isSafeInteger(amount)||amount<0){setFormError('مبلغ ریالی معتبر وارد کنید.');return;}
      payload={price_rial:amount,valid_from:from,valid_to:to||null,notes:text('notes')};
    }
    if(kind==='insuredVersions'){
      const items=text('items').split(/\r?\n/).filter(line=>line.trim()).map(line=>{
        const [code,description,priceRial,...extra]=line.split('|').map(part=>part.trim());
        const raw=toEnglishDigits(priceRial??'').replace(/[,،٬\s]/g,'');
        return {code,description,price_rial:/^\d+$/.test(raw)&&!extra.length?Number(raw):NaN};
      });
      if(!items.length||items.some(item=>!item.code||!item.description||!Number.isSafeInteger(item.price_rial)||item.price_rial>999_999_999_999)){setFormError('هر سطر باید شامل کد، شرح و مبلغ معتبر (ریال) باشد.');return;}
      payload={items,notes:text('notes')};
    }
    if(dates&&(!from||(to&&to<from))){setFormError('بازه اعتبار را درست وارد کنید.');return;}
    setSaving(true);setFormError('');
    try{
      const response=await apiRequest<{tracking_code?:string}>(root+detailPath+(edit.id?encodeURIComponent(edit.id)+'/':''),{method:edit.id?'PATCH':'POST',body:JSON.stringify(payload)});
      setEdit(null);refresh();onChanged?.();
      if(kind==='insuredVersions'&&response.tracking_code)notify({title:'نسخه تعرفه بیمه ثبت و فعال شد',referenceLabel:'کد پیگیری',reference:response.tracking_code});
    }catch(cause){setFormError(formatApiError(cause,'ذخیره اطلاعات ناموفق بود.'));}
    finally{setSaving(false);}
  }
  async function activate(row:Row){
    if(readOnly||!has('contracts.activate')||saving||row.status!=='draft')return;
    setSaving(true);setError('');
    try{await apiRequest(root+'contracts/'+encodeURIComponent(row.id)+'/activate/',{method:'POST',body:'{}'});refresh();}
    catch(cause){setError(formatApiError(cause,'فعال‌سازی قرارداد ناموفق بود.'));}
    finally{setSaving(false);}
  }
  async function changeVersionStatus(){
    if(!canChangeVersionStatus||!parent||!versionStatus||saving)return;
    const target=versionStatus;
    const itemCount=target.items?.length??0;
    setSaving(true);setStatusError('');
    try{
      const changed=await changeInsuranceTariffVersionStatus(parent.id,target.id,!target.is_active,itemCount);
      setVersionStatus(null);refresh();
      if(changed.tracking_code){
        notify({title:(changed.version.is_active?'فعال‌سازی':'غیرفعال‌سازی')+' نسخه انجام شد؛ '+toPersianDigits(changed.affected_count)+' خدمت',referenceLabel:'کد پیگیری',reference:changed.tracking_code});
      }
    }catch(cause){setStatusError(formatApiError(cause,'تغییر وضعیت نسخه ناموفق بود.')); }
    finally{setSaving(false);}
  }
  const headers=insurers ? ['نام شرکت / صندوق بیمه','کد','تلفن','وضعیت','عملیات'] :
    contracts ? ['عنوان قرارداد','شماره قرارداد','اعتبار قرارداد','فرانشیز قرارداد','سهم اسمی بیمه','وضعیت','عملیات'] :
    tariffs ? ['کد خدمت','عنوان خدمت دندان‌پزشکی',...(canReadPrices?['قیمت آزاد (ریال)','نسخه معتبر','شروع اعتبار','پایان اعتبار']:[]),'وضعیت','عملیات'] :
    freeVersions ? ['شماره نسخه','تعرفه آزاد (ریال)','شروع اعتبار','پایان اعتبار','یادداشت'] : ['شماره نسخه','وضعیت','خدمات و قیمت قرارداد',...(canChangeVersionStatus?['عملیات']:[])];
  const canContract=has('contracts.read')||(!readOnly&&has('contracts.create'));
  const canInsuredVersion=has('tariff_versions.read')||(!readOnly&&has('tariff_versions.create'));
  const canVersion=has('tariff_versions.read')||(!readOnly&&has('tariff_versions.create'));
  return <section className={styles.panel+(tariffs?" tariff-workspace":" insurance-register")} aria-label={names[kind]}>
    <header className="flex flex-wrap items-center justify-between gap-2">
      <div><h3 className="font-bold">{tariffs&&<Layers size={19} aria-hidden="true"/>}{names[kind]}{parent&&' · '+parent.name}</h3>
        {(insurers||tariffs)&&<p className="mt-1 text-xs text-[var(--text-muted)]">{insurers?'فهرست بیمه‌گران و قراردادهای ثبت‌شده':'قیمت و نسخه معتبر خدمات آزاد؛ تعرفه‌های بیمه در بخش جداگانه'}</p>}</div>
      {allowCreate && <button type="button" className={styles.primary} onClick={()=>open({id:''})}>{freeVersions?'ثبت نسخه قیمت جدید':'افزودن '+types[kind]}</button>}
    </header>
    {(insurers||tariffs)&&allowRead&&<form className={tariffs?"tariff-filters":"flex max-w-lg flex-wrap gap-2"} onSubmit={event=>{event.preventDefault();setPage(1);setQuery(q.trim());refresh();}}>
      <input type="search" aria-label="جست‌وجو با کد یا نام" placeholder="جست‌وجو با کد یا نام" value={q} onChange={event=>setQ(event.target.value)} className={styles.field+' flex-1'}/>
      {tariffs&&<label>وضعیت<select aria-label="فیلتر وضعیت" value={statusFilter} className={styles.field} onChange={event=>{setStatusFilter(event.target.value);setPage(1);refresh();}}><option value="">همه وضعیت‌ها</option><option value="true">فعال</option><option value="false">غیرفعال</option></select></label>}
      <button className={styles.secondary} type="submit">{tariffs&&<Search size={14} aria-hidden="true"/>} جست‌وجو</button></form>}
    {versionStatus&&<dialog
      className="fixed inset-0 m-auto max-h-[90vh] w-[min(42rem,calc(100vw-2rem))] overflow-auto rounded-2xl border border-[var(--border)] bg-[var(--surface-1)] p-5 text-inherit backdrop:bg-black/50"
      dir="rtl" aria-labelledby={dialogTitle}
      ref={node=>{if(node&&!node.open&&typeof node.showModal==='function')node.showModal();}}
      onCancel={event=>{event.preventDefault();if(!saving)setVersionStatus(null);}}>
      <h4 id={dialogTitle} className="text-lg font-bold">{versionStatus.is_active?'غیرفعال‌سازی':'فعال‌سازی'} نسخهٔ تعرفهٔ بیمه</h4>
      <p className="my-3">{parent?.name} · نسخهٔ {version(versionStatus)} · {toPersianDigits(versionStatus.items?.length??0)} خدمت</p>
      <p className="text-sm text-[var(--text-muted)]">عملیات فقط روی همین نسخه و همهٔ خدمات آن انجام می‌شود. قیمت‌ها و نسخه‌های دیگر تغییر نمی‌کنند.</p>
      {!versionStatus.is_active&&<p className="mt-2 text-sm text-[var(--text-muted)]">اگر این بیمه نسخهٔ فعال دیگری دارد، ابتدا همان نسخه را جداگانه غیرفعال کنید.</p>}
      {statusError&&<p role="alert" className="mt-3 text-[var(--danger-text)]">{statusError}</p>}
      <div className="mt-4 flex gap-2"><button type="button" className={styles.primary} disabled={saving} onClick={()=>void changeVersionStatus()}>{saving?'در حال ثبت…':'تأیید تغییر وضعیت'}</button>
        <button type="button" className={styles.secondary} disabled={saving} onClick={()=>{setVersionStatus(null);if(statusError)refresh();}}>انصراف</button></div>
    </dialog>}
    <div className={tariffs?(edit?'tariff-split tariff-split-editor':'tariff-split'):(edit&&kind!=='insuredVersions'?'insurance-catalog-split insurance-catalog-editing':'insurance-catalog-split')}>
    {edit&&(()=>{const form=<form aria-label={'ویرایش '+types[kind]} onSubmit={save} className={(tariffs?"tariff-editor ":"insurance-catalog-editor ")+"space-y-3 rounded-xl border border-[var(--border)] p-3"} key={edit.id}>
      {tariffs&&<h4><Plus size={16} aria-hidden="true"/>{edit.id ? 'ویرایش تعرفه' : 'افزودن تعرفه جدید'}</h4>}
      {tariffs&&edit.id&&canReadPrices&&<div className="rounded-lg border border-[var(--border)] bg-[var(--surface-2)] p-3 text-sm">
        {(()=>{const current=book?.results.find(row=>row.id===edit.id)?.current_version??null;return current?<dl className="grid grid-cols-2 gap-2"><div><dt>قیمت معتبر (ریال)</dt><dd className="font-bold tabular-nums">{formatRial(current.price_rial)}</dd></div><div><dt>شماره نسخه</dt><dd className="font-bold">{toPersianDigits(current.version_number)}</dd></div><div><dt>شروع اعتبار</dt><dd>{date(current.valid_from)}</dd></div><div><dt>پایان اعتبار</dt><dd>{current.valid_to?date(current.valid_to):'بدون پایان'}</dd></div></dl>:<p>{book?'نسخه معتبر برای امروز ثبت نشده است.':'در حال دریافت قیمت معتبر…'}</p>;})()}
        <p className="mt-2 text-xs text-[var(--text-muted)]">برای تغییر قیمت، نسخه جدید با بازه اعتبار غیرهم‌پوشان ثبت کنید؛ سوابق قبلی حفظ می‌شوند.</p>
      </div>}
      <fieldset disabled={saving} className={tariffs?"grid gap-3":"grid gap-3 md:grid-cols-3"}>
        {(insurers||tariffs)&&<label>کد<input className={styles.field} name="code" dir="ltr" defaultValue={edit.code} maxLength={insurers?32:64} required readOnly={tariffs&&Boolean(edit.id)}/></label>}
        {!versions&&<label>عنوان<input className={styles.field} name="name" defaultValue={edit.name} required maxLength={tariffs?250:200}/></label>}
        {insurers&&<label>تلفن<input className={styles.field} name="phone" type="tel" dir="ltr" defaultValue={edit.phone} maxLength={32}/></label>}
        {(insurers||tariffs)&&<label className="flex items-center gap-2"><input name="is_active" type="checkbox" defaultChecked={edit.is_active??true}/>فعال</label>}
        {tariffs&&!edit.id&&canListCategories&&<label>گروه درمان (الزامی برای ثبت خدمت)<select className={styles.field} name="category_id" defaultValue={edit.category_id??''} required={!edit.id}>
          <option value="" disabled>انتخاب گروه</option>
          {edit.category_id&&!categories.some(x=>x.id===edit.category_id)&&<option value={edit.category_id}>{edit.category_name||'گروه فعلی'}</option>}
          {categories.map(x=><option key={x.id} value={x.id}>{x.name}</option>)}</select>{categoryFailed&&<span role="alert">دریافت گروه‌ها ناموفق بود.</span>}</label>}
        {tariffs&&<label>شرح خدمت<textarea className={styles.field+' py-2'} name="description" defaultValue={edit.description??''} rows={2} maxLength={4000}/></label>}
        {contracts&&<><label>شماره قرارداد<input className={styles.field} name="contract_number" readOnly={Boolean(edit.id)} defaultValue={edit.contract_number} required maxLength={64}/></label><label>فرانشیز (%)<input className={styles.field} name="franchise_percent" inputMode="decimal" defaultValue={edit.franchise_percent} placeholder="۰"/></label></>}
        {dates&&<><JalaliDateControl label="شروع اعتبار" value={from} max={to||undefined} onChange={setFrom}/><JalaliDateControl label="پایان اعتبار" value={to} min={from||undefined} optional onChange={setTo}/></>}
        {freeVersions&&<><label>مبلغ (ریال)<CurrencyInput className={styles.field} value={price} onValueChange={setPrice} required/></label><label>یادداشت<input className={styles.field} name="notes" maxLength={4000}/></label></>}
        {kind==='insuredVersions'&&<><label className="md:col-span-3">خدمات نسخه (کد | شرح | مبلغ ریال)
          <textarea className={styles.field} rows={5} name="items" placeholder="A100 | عنوان خدمت | ۱۰۰٬۰۰۰" required/>
          <small className="block text-[var(--text-muted)]">هر خدمت در یک سطر. ثبت نسخهٔ جدید آن را فعال می‌کند؛ سوابق نسخه‌های قبلی حفظ می‌شوند.</small></label>
          <label>یادداشت<input className={styles.field} name="notes" maxLength={4000}/></label></>}
      </fieldset>
      {formError&&<p role="alert" className="text-[var(--danger-text)]">{formError}</p>}
      <div className="flex gap-2"><button type="submit" className={styles.primary} disabled={saving}>{saving?'در حال ذخیره…':'ذخیره'}</button><button type="button" className={styles.secondary} disabled={saving} onClick={()=>setEdit(null)}>انصراف</button></div>
    </form>;
      if(tariffs&&edit.id&&canVersion)return <div className="min-w-0 space-y-3">{form}<CatalogList key={'edit-price-'+edit.id} kind="versions" parent={edit} grants={grants} readOnly={readOnly} onChanged={refresh}/></div>;
      if(kind!=='insuredVersions')return form;
      return <dialog className="fixed inset-0 m-auto max-h-[90vh] w-[min(52rem,calc(100vw-2rem))] overflow-auto rounded-2xl border border-[var(--border)] bg-[var(--surface-1)] p-5 text-inherit backdrop:bg-black/50"
        dir="rtl" aria-labelledby={dialogTitle}
        ref={node=>{if(node&&!node.open&&typeof node.showModal==='function')node.showModal();}}
        onCancel={event=>{event.preventDefault();if(!saving)setEdit(null);}}>
        <h4 id={dialogTitle} className="mb-3 text-lg font-bold">افزودن نسخه تعرفه بیمه · {parent?.name}</h4>
        {form}
      </dialog>;
    })()}
    <div className="min-w-0 space-y-3">
    {error&&<p role="alert">{error} <button type="button" className={styles.secondary} onClick={refresh}>تلاش دوباره</button></p>}
    {allowRead&&!book&&!error&&<p role="status">در حال دریافت اطلاعات…</p>}
    {book&&<div className="overflow-auto rounded-lg border border-[var(--border)]"><table className="w-full text-right text-sm">
      <thead className="bg-[var(--surface-2)]">{<tr>{headers.map(x=><th key={x} scope="col" className="whitespace-nowrap px-3 py-2">{x}</th>)}</tr>}</thead>
      <tbody>{book.results.map(row=>{
        const values=insurers ? [row.name,row.code,row.phone,row.is_active?'فعال':'غیرفعال'] :
          contracts ? [row.name,row.contract_number,date(row.valid_from)+' تا '+date(row.valid_to),row.franchise_percent!=null?toPersianDigits(row.franchise_percent)+'٪':'—',row.franchise_percent!=null&&Number.isFinite(Number(row.franchise_percent))?toPersianDigits(Number((100-Number(row.franchise_percent)).toFixed(2)))+'٪':'—',statuses[row.status??'']??'—'] :
          tariffs ? [row.code,row.name,...(canReadPrices?[row.current_version?formatRial(row.current_version.price_rial):'بدون نسخه معتبر',row.current_version?toPersianDigits(row.current_version.version_number):'—',date(row.current_version?.valid_from),row.current_version?(row.current_version.valid_to?date(row.current_version.valid_to):'بدون پایان'):'—']:[]),row.is_active?'فعال':'غیرفعال'] :
          freeVersions ? [version(row),row.price_rial==null?'—':formatRial(row.price_rial),date(row.valid_from),date(row.valid_to),row.notes] :
          [version(row),row.is_active?'فعال':'غیرفعال'];
        return <tr key={row.id} className="border-t border-[var(--border)]">
          {values.map((v,i)=><td key={i} className="px-3 py-2">{v||'—'}</td>)}
          {kind==='insuredVersions'&&<td className="px-3 py-2"><details><summary>{toPersianDigits(row.items?.length??0)} خدمت</summary><ul className="mt-2 space-y-1">{row.items?.map(item=><li key={item.id}><bdi>{item.code}</bdi> · {item.description} · {formatRial(item.price_rial)} ریال</li>)}</ul></details></td>}
          {canChangeVersionStatus&&<td className="px-3 py-2"><button type="button" className={styles.secondary} disabled={saving}
            onClick={()=>{setStatusError('');setVersionStatus(row);}}>{row.is_active?'غیرفعال‌سازی نسخه':'فعال‌سازی نسخه'}</button></td>}
          {!versions&&<td className="flex flex-wrap gap-1 px-3 py-2">
            {allowEdit&&(!contracts||row.status==="draft")&&<button type="button" className={styles.secondary} onClick={()=>{setFocus(null);open(row);}}>ویرایش</button>}
            {insurers&&(canContract||canInsuredVersion)&&<button type="button" className={styles.secondary} aria-expanded={focus?.id===row.id} onClick={()=>setFocus(focus?.id===row.id?null:row)}>قراردادها و تعرفه‌ها</button>}
            {tariffs&&canVersion&&<button type="button" className={styles.secondary} aria-expanded={focus?.id===row.id} onClick={()=>{setEdit(null);setFocus(focus?.id===row.id?null:row);}}>نسخه‌های قیمت</button>}
            {contracts&&row.status==='draft'&&!readOnly&&has('contracts.activate')&&<button type="button" className={styles.secondary} disabled={saving} onClick={()=>void activate(row)}>فعال‌سازی</button>}
          </td>}
        </tr>;})}
        {!book.results.length&&<tr><td className="p-5 text-center" colSpan={headers.length}>موردی پیدا نشد.</td></tr>}
      </tbody>
    </table></div>}
    {(book?.next||book?.previous)&&<nav aria-label={'صفحه‌بندی '+names[kind]} className="flex items-center gap-2"><button type="button" className={styles.secondary} disabled={!book.previous} onClick={()=>{setBook(null);setPage(x=>x-1);}}>قبلی</button><span>{toPersianDigits(page)}</span><button type="button" className={styles.secondary} disabled={!book.next} onClick={()=>{setBook(null);setPage(x=>x+1);}}>بعدی</button></nav>}
    </div></div>
    {focus&&<div className="space-y-3">
      {(!insurers||canContract)&&<CatalogList key={focus.id} kind={insurers?'contracts':'versions'} parent={focus} grants={grants} readOnly={readOnly} onChanged={tariffs?refresh:undefined}/>}
      {insurers&&canInsuredVersion&&<CatalogList key={'tariffs-'+focus.id} kind="insuredVersions" parent={focus} grants={grants} readOnly={readOnly}/>}
    </div>}
  </section>;
}
function InsuredTariffChooser({grants,readOnly}:{grants:readonly string[];readOnly:boolean}){
  const [insurer,setInsurer]=useState<Row|null>(null);
  const [available,setAvailable]=useState<Row[]>([]);
  const [q,setQ]=useState('');
  const [query,setQuery]=useState('');
  const [page,setPage]=useState(1);
  const [next,setNext]=useState(false);
  const [pending,setPending]=useState(false);
  const [error,setError]=useState('');
  useEffect(()=>{
    let live=true;setPending(true);setError('');setAvailable([]);
    const queryParams=new URLSearchParams({page:String(page),page_size:'30'});
    if(query)queryParams.set('q',query);
    apiRequest<ApiPage<Row>>(root+'insurers/?'+queryParams).then(value=>{
      if(live){setAvailable(value.results);setNext(Boolean(value.next));setPending(false);}
    },cause=>{if(live){setError(formatApiError(cause,'دریافت بیمه‌گران ناموفق بود.'));setPending(false);}});
    return ()=>{live=false;};
  },[page,query]);
  return <section className={styles.panel} aria-label="تعرفه‌های طرف قرارداد بیمه">
    <h3 className="font-bold">تعرفه‌های طرف قرارداد بیمه</h3>
    <form className="flex flex-wrap items-end gap-2" onSubmit={event=>{event.preventDefault();setPage(1);setQuery(q.trim());}}>
      <label>جست‌وجوی شرکت بیمه<input type="search" className={styles.field} value={q} onChange={event=>setQ(event.target.value)}/></label>
      <button type="submit" className={styles.secondary}>جست‌وجو</button>
    </form>
    <div className="flex flex-wrap items-end gap-2">
      <label>شرکت بیمه<select className={styles.field} value={insurer?.id??''} onChange={event=>setInsurer(available.find(item=>item.id===event.target.value)??null)}>
        <option value="">انتخاب شرکت بیمه</option>
        {insurer&&!available.some(item=>item.id===insurer.id)&&<option value={insurer.id}>{insurer.name}</option>}
        {available.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}
      </select></label>
      {page>1&&<button type="button" className={styles.secondary} disabled={pending} onClick={()=>setPage(value=>value-1)}>بیمه‌گران قبلی</button>}
      {next&&<button type="button" className={styles.secondary} disabled={pending} onClick={()=>setPage(value=>value+1)}>بیمه‌گران بعدی</button>}
      {pending&&<span role="status">در حال دریافت بیمه‌گران…</span>}
    </div>
    {error&&<p role="alert">{error}</p>}
    {insurer&&grants.includes('insurance.contracts.read')&&<div className="space-y-2"><p className="text-sm text-[var(--text-muted)]">درصدهای زیر مربوط به قراردادند؛ سهم واقعی بیمار و بیمه از معرفی‌نامه و شرایط درمان تعیین می‌شود.</p><CatalogList key={'contract-'+insurer.id} kind="contracts" parent={insurer} grants={grants} readOnly={readOnly}/></div>}
    {insurer&&<CatalogList key={insurer.id} kind="insuredVersions" parent={insurer} grants={grants} readOnly={readOnly}/>}
  </section>;
}
export function ApiInsuranceCatalog({view,grants,readOnly}:{view:'insurers'|'tariffs';grants:readonly string[];readOnly:boolean}) {
  const [choosing,setChoosing]=useState(false);
  const canReadInsurers=grants.includes('insurance.insurers.read');
  const canAccessVersions=grants.includes('insurance.tariff_versions.read')
    ||(!readOnly&&grants.includes('insurance.tariff_versions.create'));
  return <div className="space-y-4">
    {view==='tariffs'&&canReadInsurers&&canAccessVersions&&<>
      <button type="button" className={styles.secondary} aria-expanded={choosing} onClick={()=>setChoosing(value=>!value)}>مدیریت نسخه‌های تعرفه بیمه</button>
      {choosing&&<InsuredTariffChooser grants={grants} readOnly={readOnly}/>}
    </>}
    <CatalogList key={view} kind={view} grants={grants} readOnly={readOnly}/>
  </div>;
}
