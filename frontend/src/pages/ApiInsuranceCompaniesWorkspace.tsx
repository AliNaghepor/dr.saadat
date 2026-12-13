import { Building2, CalendarDays, CheckCircle2, ChevronLeft, ChevronRight, Download, Layers3, PauseCircle, PenLine, Plus, Search, X } from 'lucide-react';
import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import { apiRequest, formatApiError } from '../api/client';
import type { ApiInsurer, ApiInsurerTariffVersion } from '../api/insurance';
import type { ApiPage } from '../api/patients';
import { CurrencyInput } from '../components/common/CurrencyInput';
import { useApiLicenseStatus } from '../components/auth/ApiLicenseActivation';
import { useClinic } from '../context/ClinicContext';
import { useOperationNotice } from '../context/operationNotice';
import { formatRial, toEnglishDigits, toPersianDigits } from '../utils/jalali';
import { jalaliDateLabel } from '../utils/jalaliDateIso';

const base = 'api/v1/insurance/';
type Contract = {id:string;insurer_id:string;contract_number:string;name:string;valid_from:string;valid_to:string|null;status:string;is_valid_today:boolean;};
type Filter = 'active'|'expiring'|'suspended'|'versions';
type Company = ApiInsurer & {clinic_commitment_cap_rial?:number|null};
type Draft = Pick<ApiInsurer,'code'|'name'|'contact_person'|'phone'|'notes'|'is_active'> & {cap:string};
const maxCap=999_999_999_999_999;
const blank:Draft = {code:'',name:'',contact_person:'',phone:'',notes:'',is_active:true,cap:''};
const statusLabels:Record<string,string> = {draft:'پیش‌نویس',active:'فعال',suspended:'معلق',terminated:'پایان‌یافته'};
const display = (value:string|null|undefined) => value || '—';
const normalize = (value:string) => toEnglishDigits(value).replace(/[يك]/g,c=>c==='ي'?'ی':'ک').replace(/[\s\u200c\u200f]+/g,' ').toLocaleLowerCase().trim();
const tehranDay = () => {
  const values = Object.fromEntries(new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Tehran',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date()).map(({type,value})=>[type,value]));
  return `${values.year}-${values.month}-${values.day}`;
};
const plusDays = (iso:string, days:number) => new Date(Date.parse(iso+'T00:00:00Z')+days*86400000).toISOString().slice(0,10);
const dateLabel = (iso:string|null|undefined) => iso ? toPersianDigits(jalaliDateLabel(iso)||iso) : '—';

async function allPages<T>(path:string, signal:AbortSignal) {
  const rows:T[]=[];
  for(let page=1; page<=100; page++) {
    if(signal.aborted)throw new DOMException('Aborted','AbortError');
    const result = await apiRequest<ApiPage<T>>(base+path+`?page=${page}&page_size=100`,{signal});
    rows.push(...result.results);
    if(!result.next)return rows;
  }
  throw new Error('فهرست کامل دریافت نشد.');
}

function csvExport(rows: Array<Array<string|number>>) {
  const safe=(input:string|number)=>{
    const value=String(input);
    const first=[...value].find(char=>char.charCodeAt(0)>31&&!/\s/.test(char));
    const formulaRisk=(first!==undefined&&'=+@-'.includes(first))||/^[\t\r\n]/.test(value);
    return '"'+(formulaRisk?"'":'')+value.replaceAll('"','""')+'"';
  };
  const url=URL.createObjectURL(new Blob(['\ufeff'+rows.map(row=>row.map(safe).join(',')).join('\r\n')],{type:'text/csv;charset=utf-8'}));
  const link=document.createElement('a');
  link.href=url;link.download='insurance-companies.csv';link.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}
function Score({title,value,tone,pressed,note,onClick,Icon}:{title:string;value:number|null;tone:string;pressed:boolean;note:string;onClick:()=>void;Icon:typeof Building2}) {
  return <button type="button" className={'aic-score '+tone} aria-pressed={pressed} disabled={value===null} onClick={onClick}><Icon size={20} aria-hidden="true"/><span><strong>{title}</strong><b>{value===null?'—':toPersianDigits(value)}</b><small>{note}</small></span></button>;
}

export function ApiInsuranceCompaniesWorkspace() {
  const { currentUser }=useClinic();
  const grants=currentUser?.apiPermissionCodes??[];
  const readOnly=useApiLicenseStatus()?.read_only===true;
  const canList=grants.includes('insurance.insurers.read');
  const canCreate=!readOnly&&grants.includes('insurance.insurers.create');
  const canEdit=!readOnly&&grants.includes('insurance.insurers.update');
  const canReadContracts=canList&&grants.includes('insurance.contracts.read');
  const canReadVersions=canList&&grants.includes('insurance.tariff_versions.read');
  const notify=useOperationNotice();
  const [companies,setCompanies]=useState<Company[]|null>(null);
  const [contracts,setContracts]=useState<Contract[]|null>(null);
  const [versions,setVersions]=useState<Map<string,number>|null>(null);
  const [contractIssue,setContractIssue]=useState(false);
  const [versionIssue,setVersionIssue]=useState(false);
  const [failure,setFailure]=useState('');
  const [success,setSuccess]=useState('');
  const [refresh,setRefresh]=useState(0);
  const [query,setQuery]=useState('');
  const [filter,setFilter]=useState<Filter|null>(null);
  const [limit,setLimit]=useState(10);
  const [page,setPage]=useState(1);
  const [editor,setEditor]=useState<{id:string|null;draft:Draft}|null>(null);
  const [formError,setFormError]=useState('');
  const [saving,setSaving]=useState(false);
  const modal=useRef<HTMLDialogElement>(null);
  const first=useRef<HTMLInputElement>(null);
  const formOpen=Boolean(editor);
  const hasScope=Boolean(canList||canCreate);
  useEffect(()=>{
    if(!canList)return;
    const controller=new AbortController();
    const {signal}=controller;
    allPages<Company>('insurers/',signal).then(rows=>{if(!signal.aborted)setCompanies(rows);}, cause=>{
      if(!signal.aborted)setFailure(formatApiError(cause,'دریافت شرکت‌های بیمه ناموفق بود.'));
    });
    if(canReadContracts){
      allPages<Contract>('contracts/',signal).then(rows=>{if(!signal.aborted)setContracts(rows);},()=>{if(!signal.aborted)setContractIssue(true);});
    }
    return ()=>controller.abort();
  },[canList,canReadContracts,refresh]);
  useEffect(()=>{
    if(!canReadVersions||companies===null)return;
    const controller=new AbortController();
    const {signal}=controller;
    const insurers=companies;
    const counts=new Map<string,number>();
    let cursor=0;
    async function worker(){
      while(cursor<insurers.length&&!signal.aborted){
        const company=insurers[cursor++];
        const answer=await apiRequest<ApiPage<ApiInsurerTariffVersion>>(base+`insurers/${encodeURIComponent(company.id)}/tariff-versions/?page_size=1`,{signal});
        counts.set(company.id,answer.count);
      }
    }
    Promise.all(Array.from({length:Math.min(4,insurers.length)},worker)).then(()=>{
      if(!signal.aborted)setVersions(counts);
    },()=>{if(!signal.aborted){setVersionIssue(true);controller.abort();}});
    return ()=>controller.abort();
  },[canReadVersions,companies,refresh]);
  useEffect(()=>{
    const node=modal.current;
    if(!formOpen||!node)return;
    if(typeof node.showModal==='function')node.showModal();
    else node.setAttribute('open','');
    first.current?.focus();
    return ()=>{if(typeof node.close==='function')node.close();else node.removeAttribute('open');};
  },[formOpen]);

  const ownContracts=useMemo(()=>{
    const grouped=new Map<string,Contract[]>();
    for(const contract of canReadContracts?contracts??[]:[]){
      const previous=grouped.get(contract.insurer_id)??[];
      previous.push(contract);
      grouped.set(contract.insurer_id,previous);
    }
    return grouped;
  },[canReadContracts,contracts]);
  const today=tehranDay(), nextMonth=plusDays(today,30);
  const data = (canList ? companies??[] : []).map(company=>{
    const candidates=ownContracts.get(company.id)??[];
    const expiring=candidates.some(c=>company.is_active&&c.is_valid_today&&c.valid_to!==null&&c.valid_to>=today&&c.valid_to<=nextMonth);
    const sorted=[...candidates].sort((a,b)=>{
      const priority=(item:Contract)=>item.is_valid_today?3: item.status==='active'?2:item.status==='suspended'?1:0;
      return priority(b)-priority(a)||b.valid_from.localeCompare(a.valid_from);
    });
    return { company, candidates, featured:sorted[0], expiring, suspended:!company.is_active||candidates.some(c=>c.status==='suspended'), versionCount:canReadVersions?versions?.get(company.id):undefined };
  });
  const activeCount=companies===null?null:data.filter(r=>r.company.is_active).length;
  const includesContractStatus=canReadContracts&&contracts!==null;
  const suspendedCount=companies===null?null:data.filter(r=>r.suspended).length;
  const expiringCount=companies===null||contracts===null?null:data.filter(r=>r.expiring).length;
  const versionCount=versions===null?null:data.reduce((n,r)=>n+(r.versionCount??0),0);
  const selectedFilter=filter==='expiring'&&!canReadContracts||filter==='versions'&&!canReadVersions?null:filter;
  const search=normalize(query);
  const visible=data.filter(row=>{
    if(selectedFilter==='active'&&!row.company.is_active||selectedFilter==='suspended'&&!row.suspended||selectedFilter==='expiring'&&!row.expiring||selectedFilter==='versions'&&!row.versionCount)return false;
    return !search||normalize([row.company.name,row.company.code,row.company.contact_person,row.company.phone,...row.candidates.flatMap(c=>[c.contract_number,c.name])].join(' ')).includes(search);
  });
  const pages=Math.max(1,Math.ceil(visible.length/limit)),current=Math.min(page,pages);
  const shown=visible.slice((current-1)*limit,current*limit);
  const selectFilter=(value:Filter)=>{setFilter(v=>v===value?null:value);setPage(1);};
  function reload() {
    setFailure('');setContractIssue(false);setVersionIssue(false);setCompanies(null);setContracts(null);setVersions(null);
    setRefresh(n=>n+1);
  }
  function open(company?:Company) {
    if(company?!canEdit:!canCreate)return;
    setSuccess('');setFormError('');
    setEditor({id:company?.id??null,draft:company?{code:company.code,name:company.name,contact_person:company.contact_person||'',phone:company.phone||'',notes:company.notes||'',is_active:company.is_active,cap:company.clinic_commitment_cap_rial==null?'':String(company.clinic_commitment_cap_rial)}:blank});
  }
  function change<K extends keyof Draft>(key:K,value:Draft[K]) {
    setEditor(previous=>previous?{...previous,draft:{...previous.draft,[key]:value}}:null);
    setFormError('');
  }
  async function save(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if(!editor||saving||!(editor.id?canEdit:canCreate))return;
    const {cap,...raw}=editor.draft;
    const capValue=cap===''?null:Number(cap);
    if(capValue!==null&&(!Number.isSafeInteger(capValue)||capValue<1||capValue>maxCap)){
      setFormError('سقف تعهد باید یک مبلغ صحیح و مثبت به ریال باشد.');return;
    }
    const payload={...raw,clinic_commitment_cap_rial:capValue,code:toEnglishDigits(raw.code).trim(),name:raw.name.trim(),contact_person:raw.contact_person.trim(),phone:toEnglishDigits(raw.phone).trim(),notes:raw.notes.trim()};
    if(!/^[A-Za-z0-9][A-Za-z0-9_-]{0,31}$/.test(payload.code)||!payload.name){setFormError('نام شرکت و کد معتبر لاتین، عدد، خط تیره یا زیرخط را وارد کنید.');return;}
    setSaving(true);setFormError('');
    try {
      const result=await apiRequest<Company&{tracking_code?:string|null}>(base+'insurers/'+(editor.id?encodeURIComponent(editor.id)+'/':''),{method:editor.id?'PATCH':'POST',body:JSON.stringify(payload)});
      const title=editor.id?'ویرایش شرکت بیمه ذخیره شد.':'شرکت بیمه ثبت شد.';
      modal.current?.close?.();setEditor(null);setSuccess(title);
      if(result.tracking_code)notify({title,referenceLabel:'شمارهٔ پیگیری',reference:result.tracking_code});
      if(canList){setQuery('');setFilter(null);setPage(1);reload();}
    }catch(cause){setFormError(formatApiError(cause,'ذخیرهٔ شرکت بیمه انجام نشد.'));}
    finally{setSaving(false);}
  }
  if(!hasScope)return null;
  const cols=6+(canReadContracts?2:0)+(canReadVersions?1:0)+(canEdit?1:0);
  return <section className="aic-workspace" dir="rtl" aria-label="مدیریت شرکت‌های بیمه">
    <header className="aic-actions">
      {canList&&<label className="aic-search"><Search size={16} aria-hidden="true"/><input type="search" aria-label="جست‌وجوی شرکت‌های بیمه" placeholder="نام، کد، قرارداد، مسئول یا تلفن" value={query} onChange={event=>{setQuery(event.target.value);setPage(1);}}/></label>}
      <div>{canCreate&&<button type="button" className="aic-button primary" onClick={()=>open()}><Plus size={16} aria-hidden="true"/>افزودن شرکت بیمه</button>}
      {canList&&<button type="button" className="aic-button" disabled={!visible.length} onClick={()=>csvExport([['نام شرکت','کد','مسئول قرارداد','تلفن','سقف کل تعهد (ریال)','وضعیت',...(canReadContracts?['شمارهٔ قرارداد','پایان اعتبار']:[]),...(canReadVersions?['نسخه‌های تعرفه']:[])],...visible.map(({company,featured,versionCount:count})=>[company.name,company.code,company.contact_person||'',company.phone||'',company.clinic_commitment_cap_rial??'',company.is_active?'فعال':'غیرفعال',...(canReadContracts?[featured?.contract_number??'',featured?.valid_to??'']:[]),...(canReadVersions?[count??'']:[])])])}><Download size={16} aria-hidden="true"/>خروجی CSV</button>}</div>
    </header>
    {success&&<p role="status" className="aic-success">{success}</p>}
    {failure&&<div role="alert" className="aic-alert">{failure}<button type="button" className="aic-button" onClick={reload}>تلاش دوباره</button></div>}
    {canList&&<><div className="aic-scores">
      <Score title="شرکت‌های فعال" value={activeCount} tone="green" Icon={CheckCircle2} pressed={selectedFilter==='active'} note={companies===null?'در حال دریافت':`از مجموع ${toPersianDigits(data.length)} شرکت`} onClick={()=>selectFilter('active')}/>
      {canReadContracts&&<Score title="نزدیک انقضا" value={expiringCount} tone="gold" Icon={CalendarDays} pressed={selectedFilter==='expiring'} note={contractIssue?'اعتبار قابل دریافت نبود':'قراردادهای معتبر تا ۳۰ روز آینده'} onClick={()=>selectFilter('expiring')}/>}
      <Score title={includesContractStatus?'غیرفعال یا دارای قرارداد معلق':'شرکت‌های غیرفعال'} value={suspendedCount} tone="red" Icon={PauseCircle} pressed={selectedFilter==='suspended'} note={includesContractStatus?'بر اساس وضعیت شرکت و قرارداد':'بر اساس وضعیت شرکت'} onClick={()=>selectFilter('suspended')}/>
      {canReadVersions&&<Score title="نسخه‌های تعرفه" value={versionCount} tone="purple" Icon={Layers3} pressed={selectedFilter==='versions'} note={versionIssue?'شمار نسخه‌ها قابل دریافت نبود':versions===null?'در حال دریافت شمار نسخه‌ها':'شرکت‌هایی با تعرفهٔ نسخه‌بندی‌شده'} onClick={()=>selectFilter('versions')}/>}
    </div>
    <div className="aic-table-card">
      <div className="aic-scroll"><table aria-label="فهرست شرکت‌های بیمه"><thead><tr>
        <th scope="col">نام شرکت بیمه</th><th scope="col">کد</th>{canReadContracts&&<><th scope="col">شمارهٔ قرارداد</th><th scope="col">اعتبار قرارداد</th></>}
        <th scope="col">نام مسئول قرارداد</th><th scope="col">تلفن مسئول قرارداد</th><th scope="col">سقف کل تعهد (ریال)</th>{canReadVersions&&<th scope="col">تعداد نسخهٔ تعرفه</th>}<th scope="col">وضعیت شرکت</th>{canEdit&&<th scope="col">عملیات</th>}
      </tr></thead><tbody>
      {shown.map(({company,candidates,featured,expiring,versionCount:count})=><tr key={company.id}>
        <td><span className="aic-company-name"><Building2 size={15} aria-hidden="true"/><strong>{company.name}</strong></span></td><td><bdi>{company.code}</bdi></td>
        {canReadContracts&&<><td>{featured?<details><summary><bdi>{featured.contract_number}</bdi>{candidates.length>1&&<small> ({toPersianDigits(candidates.length)} قرارداد)</small>}</summary><ul>{candidates.map(c=><li key={c.id}><bdi>{c.contract_number}</bdi> · {c.name} · {statusLabels[c.status]??c.status}<div>{dateLabel(c.valid_from)} تا {c.valid_to?dateLabel(c.valid_to):'بدون پایان'}</div></li>)}</ul></details>:'—'}</td>
        <td>{featured?<><bdi>{dateLabel(featured.valid_from)}</bdi> تا {featured.valid_to?<bdi>{dateLabel(featured.valid_to)}</bdi>:'بدون پایان'}{expiring&&<small className="aic-expiring">نزدیک انقضا</small>}</>:'—'}</td></>}
        <td>{display(company.contact_person)}</td><td><bdi dir="ltr">{display(company.phone)}</bdi></td><td><bdi>{company.clinic_commitment_cap_rial==null?'—':formatRial(company.clinic_commitment_cap_rial)}</bdi></td>
        {canReadVersions&&<td>{count===undefined?'—':toPersianDigits(count)}</td>}
        <td><span className={'aic-pill '+(company.is_active?'is-active':'is-inactive')}>{company.is_active?'فعال':'غیرفعال'}</span></td>
        {canEdit&&<td><button type="button" className="aic-button aic-icon" onClick={()=>open(company)} aria-label={'ویرایش '+company.name}><PenLine size={15} aria-hidden="true"/></button></td>}
      </tr>)}
      {!shown.length&&<tr><td className="aic-empty" colSpan={cols}>{failure?'—':companies===null?'در حال دریافت اطلاعات…':'شرکت بیمه‌ای پیدا نشد.'}</td></tr>}
      </tbody></table></div>
      <footer className="aic-pagination"><span>{visible.length? `نمایش ${toPersianDigits((current-1)*limit+1)} تا ${toPersianDigits(Math.min(current*limit,visible.length))} از ${toPersianDigits(visible.length)} شرکت` : 'بدون نتیجه'}</span>
        <div><button type="button" className="aic-button aic-icon" aria-label="صفحهٔ قبلی شرکت‌ها" disabled={current===1} onClick={()=>setPage(current-1)}><ChevronRight size={16}/></button><span>{toPersianDigits(current)} از {toPersianDigits(pages)}</span><button type="button" className="aic-button aic-icon" aria-label="صفحهٔ بعدی شرکت‌ها" disabled={current===pages} onClick={()=>setPage(current+1)}><ChevronLeft size={16}/></button></div>
        <label>ردیف در صفحه <select value={limit} onChange={event=>{setLimit(Number(event.target.value));setPage(1);}}>{[10,20,50].map(n=><option key={n} value={n}>{toPersianDigits(n)}</option>)}</select></label>
      </footer>
    </div></>}
    {editor&&<dialog ref={modal} className="aic-dialog" aria-label={editor.id?'ویرایش شرکت بیمه':'افزودن شرکت بیمه'} onCancel={event=>{event.preventDefault();if(!saving)setEditor(null);}}>
      <form noValidate onSubmit={save}>
        <header><h3><Building2 size={20} aria-hidden="true"/>{editor.id?'ویرایش شرکت بیمه':'افزودن شرکت بیمه'}</h3><button type="button" className="aic-button aic-icon" aria-label="بستن فرم شرکت بیمه" disabled={saving} onClick={()=>setEditor(null)}><X size={18}/></button></header>
        <div className="aic-form-grid">
          <label>نام شرکت <span aria-hidden="true">*</span><input ref={first} required maxLength={200} value={editor.draft.name} onChange={e=>change('name',e.target.value)}/></label>
          <label>کد شرکت <span aria-hidden="true">*</span><input required dir="ltr" maxLength={32} placeholder="BIMEH-A" value={editor.draft.code} onChange={e=>change('code',e.target.value)}/></label>
          <label>نام مسئول قرارداد<input maxLength={150} value={editor.draft.contact_person} onChange={e=>change('contact_person',e.target.value)}/></label>
          <label>تلفن مسئول قرارداد<input dir="ltr" type="tel" maxLength={32} value={editor.draft.phone} onChange={e=>change('phone',e.target.value)}/></label>
          <label>سقف کل تعهد کلینیک (ریال)<CurrencyInput min={1} max={maxCap} value={editor.draft.cap} onValueChange={value=>change('cap',value)}/></label>
          <label>وضعیت شرکت<select value={editor.draft.is_active?'true':'false'} onChange={e=>change('is_active',e.target.value==='true')}><option value="true">فعال</option><option value="false">غیرفعال</option></select></label>
          <label className="aic-wide">توضیحات<textarea maxLength={4000} rows={3} value={editor.draft.notes} onChange={e=>change('notes',e.target.value)}/></label>
        </div>
        {formError&&<p className="aic-alert" role="alert">{formError}</p>}
        <footer><button type="submit" className="aic-button primary" disabled={saving}>{saving?'در حال ذخیره…':'ذخیرهٔ تغییرات'}</button><button type="button" className="aic-button" disabled={saving} onClick={()=>setEditor(null)}>انصراف</button></footer>
      </form>
    </dialog>}
  </section>;
}
export default ApiInsuranceCompaniesWorkspace;
