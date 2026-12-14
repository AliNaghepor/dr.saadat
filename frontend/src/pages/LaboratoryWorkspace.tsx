import {useEffect,useRef,useState, type FormEvent, type InputHTMLAttributes, type ReactNode} from 'react';
import {createPortal} from 'react-dom';
import {AlertTriangle,CalendarDays,Check,ChevronLeft,ChevronRight,ClipboardList,Eye,FlaskConical,History,Hourglass,Layers3,PenLine,Plus,Printer,RotateCcw,Search,UserRound,X} from 'lucide-react';
import {useOperationNotice} from '../context/operationNotice';
import {laboratoryApi, LABORATORY_CHANGED, type LaboratoryBoard, type LaboratoryBoardOrder} from '../api/laboratory';
import {patientsApi, type ApiPatient} from '../api/patients';
import {formatApiError} from '../api/client';
import {getCurrentJalaliDate,getDaysInJalaliMonth,jalaliToGregorian,toEnglishDigits,toPersianDigits} from '../utils/jalali';
import {jalaliDateLabel} from '../utils/jalaliDateIso';
import {ToothNumberDisplay} from '../components/dental/ToothNumberDisplay';

type Notation = 'fdi'|'palmer';
type FormKind = 'new'|'edit'|'receive'|'cancel';
type PrintKind = 'list'|'sendSlip'|'receipt';
type Filter = ''|'all'|'waiting'|'today'|'overdue'|'received'|'sent'|'cancelled';
type Person = { id?:string;name:string;file:string|number;national?:string;alternate?:string;phone?:string;landline?:string;doctor?:string;age?:number|null };
type Order = { id:string;reference:string;patient:Person;works:string[];teeth:number[];shade:string;lab:string;sent:string;due:string;returnDate:string|null;
 status:'sent'|'received'|'cancelled';overdue:boolean;version:string;note:string;reason?:string;events:Array<{label:string;date:string;reference:string|null}> };
type Draft = {lab:string;works:string[];workDraft:string;teeth:number[];shade:string;sent:string;due:string;returned:string;note:string;reason:string};
type Fields = Draft & {patient:Person|null;target:string;version?:string};
type Modal = {kind:FormKind|PrintKind;row?:Order;rows?:Order[]};
type Grants = {notation:Notation;canRead:boolean;canCreate:boolean;canUpdate:boolean;canCancel:boolean;readOnly:boolean};
const eventLabels={created:'ثبت ارسال',received:'ثبت برگشت کار',cancelled:'لغو سفارش',edited:'ویرایش سفارش'} as const;
const fa=toPersianDigits;
const plain=(v:unknown)=>toEnglishDigits(String(v??'')).replace(/[٠-٩]/g,d=>String(d.charCodeAt(0)-1632)).replace(/[يك]/g,d=>d==='ي'?'ی':'ک').replace(/\s+/g,' ').trim().toLowerCase();
const dateLabel=(v?:string|null)=>v?fa(jalaliDateLabel(v)):'';
function iso(v:unknown){
 const match=plain(v).match(/^(\d{4})[/-](\d{1,2})[/-](\d{1,2})$/);
 if(!match)return '';
 const [year,month,day]=match.slice(1).map(Number);
 if(year<1300||year>1600||month<1||month>12||day<1||day>getDaysInJalaliMonth(year,month))return '';
 try{return jalaliToGregorian(year,month,day).map((part,i)=>String(part).padStart(i?2:4,'0')).join('-')}catch{return ''}
}
const services=['روکش زیرکونیا','روکش PFM','اینله سرامیکی','ونیر سرامیکی','روکش فلزی','پروتز متحرک'];
const calendarDay = (value:Date) => new Intl.DateTimeFormat('sv-SE',{
 timeZone:'Asia/Tehran',year:'numeric',month:'2-digit',day:'2-digit',
}).format(value);
function patientAge(dob:string|null,today:string){
 if(!dob||dob>today)return null;
 return Number(today.slice(0,4))-Number(dob.slice(0,4))-Number(today.slice(5)<dob.slice(5));
}
function patientForPicker(patient:ApiPatient,today:string):Person{
 return {id:patient.id,name:[patient.first_name,patient.last_name].join(' ').trim(),
 file:patient.file_number,national:patient.national_id,alternate:patient.alternate_identifier,
 phone:patient.mobile,landline:patient.landline,doctor:patient.primary_doctor?.full_name,
 age:patientAge(patient.birth_date,today)};
}
function adapt(row:LaboratoryBoardOrder,today:string):Order{
 const p=row.patient;
 return {id:row.id,reference:row.order_reference||'LAB-'+row.id.slice(0,8).toUpperCase(),
  patient:p?{id:p.id,name:p.name,file:p.file_number,national:p.national_id,alternate:p.alternate_identifier,phone:p.mobile,landline:p.landline,doctor:p.doctor,age:patientAge(p.birth_date,today)}:{name:'پرونده در دسترس نیست',file:'—'},
  works:row.work_types?.length?row.work_types:row.work_description?[row.work_description]:[],teeth:row.tooth_numbers??[],shade:row.shade??'',
  lab:row.laboratory_name,sent:row.sent_on,due:row.expected_on,returnDate:row.received_on,
  status:row.status,overdue:row.is_overdue,version:row.updated_at,note:row.note,
  reason:row.history?.find(event=>event.kind==='cancelled')?.reason,
  events:row.history?.map(event=>({label:eventLabels[event.kind],
   date:calendarDay(new Date(event.occurred_at)),reference:event.tracking_code}))??[],
 };
}
const statuses={sent:'در انتظار تحویل',received:'تحویل‌شده',cancelled:'لغوشده',overdue:'دارای تأخیر',today:'موعد امروز'};
function keyFor(row:Order){return row.overdue?'overdue':row.status}
const allTeeth=[18,17,16,15,14,13,12,11,21,22,23,24,25,26,27,28,48,47,46,45,44,43,42,41,31,32,33,34,35,36,37,38];
const jaws: Array<[string, number[]]>=[['فک بالا',allTeeth.slice(0,16)],['فک پایین',allTeeth.slice(16)]];
const fixedWorks=['روکش فلزی','روکش PFM','روکش زیرکونیا','ایمپلنت زیرکونیا','E.max CAD','اینله سرامیکی','آنله / اورله','زیرکونیای چندلایه','اباتمنت سفارشی','پست و کور','ونیر سرامیکی'];
const removableWorks=['کامل','پارسیل','کروم کبالت','اوردنچر','پروتز متحرک'];
const workOptions=[...new Set([...services,...fixedWorks,...removableWorks])];
const workLabel=(row:Pick<Order,'works'>)=>row.works.join('، ');
function addUniqueWork(works:string[],value:string){
 const item=value.trim();
 return item&&!works.some(existing=>plain(existing)===plain(item))?[...works,item]:works;
}
const initialDateFilters={from:'',to:'',lab:'',work:''};
function DateText({value}:{value?:string|null}){return <bdi dir="ltr">{dateLabel(value)||'—'}</bdi>}
function Status({row}:{row:Order}){const key=keyFor(row);const Icon=key==='received'?Check:key==='overdue'?AlertTriangle:key==='sent'?Hourglass:X;return <span className={'lp-pill '+key}><Icon size={13} aria-hidden="true"/>{statuses[key]}</span>}
function LabDialog({title,close,children}:{title:string;close:()=>void;children:ReactNode}){
 const ref=useRef<HTMLDialogElement>(null);
 useEffect(()=>{const node=ref.current;node?.showModal();return()=>node?.close()},[]);
 return <dialog className="lp-dialog" ref={ref} dir="rtl" aria-label={title} onCancel={e=>{e.preventDefault();close()}}>
  <header><h3>{title}</h3><button type="button" className="lp-btn lp-icon" aria-label="بستن" onClick={close}><X size={18}/></button></header>{children}
 </dialog>
}
function LabTeeth({teeth,notation}:{teeth:number[];notation:Notation}){
 const selected=new Set(teeth);
 const parts=jaws.flatMap<{label?:string;n?:number}>(([label,numbers])=>{
  if(numbers.every(n=>selected.has(n))) return [{label}];
  return [numbers.slice(0,8),numbers.slice(8)].flatMap<{label?:string;n?:number}>((side,i)=>side.every(n=>selected.has(n))
   ?[{label:'نیم‌فک '+(i===0?'راست':'چپ')+' '+(label==='فک بالا'?'بالا':'پایین')}]
   :side.filter(n=>selected.has(n)).map(n=>({n})));
 });
 parts.push(...teeth.filter(n=>!allTeeth.includes(n)).map(n=>({n})));
 if(!parts.length)return <span>—</span>;
 return <span className={'lp-teeth-summary '+notation} data-notation={notation} dir={notation!=='palmer'&&parts.every(part=>part.n)?'ltr':'rtl'}>
  {parts.map(({n,label},i)=><span className="lp-teeth-fragment" key={n??label}><span className={label?'lp-jaw-label':'lp-tooth-value'}>
   {label??<ToothNumberDisplay toothNumber={n!} notation={notation} compact/>}</span>
   {notation!=='palmer'&&i<parts.length-1?<span className="lp-tooth-comma">، </span>:null}</span>)}
 </span>;
}

function ToothChart({teeth,notation,onToggle,print=false}:{teeth:number[];notation:Notation;onToggle?:(value:number)=>void;print?:boolean}){
 return <div className={'lp-chart'+(print?' lp-print-chart':'')} aria-label="موقعیت دندان‌ها">
  <div className="lp-chart-scroll" role="region" aria-label="شماره‌های دندان در دو ردیف" tabIndex={print?undefined:0}>
   <div className="lp-chart-side"><small>راست بیمار</small><small>چپ بیمار</small></div>
   {jaws.map(([label,numbers])=><div className="lp-jaw" key={label} role="group" aria-label={label} dir="ltr">
    {numbers.map((n,i)=>{
     const active=teeth.includes(n),classes='lp-tooth'+(i===8?' lp-midline':'')+(active?' active':'');
     const symbol=<ToothNumberDisplay toothNumber={n} notation={notation}/>;
     return onToggle?<button type="button" className={classes} key={n} aria-label={'دندان '+n} aria-pressed={active} onClick={()=>onToggle(n)}>{symbol}</button>:<span key={n} className={classes} data-fdi={n} data-selected={active}>{symbol}</span>;
    })}
   </div>)}
  </div>
  {!print&&<div className="lp-chart-number"><small>دندان‌های سفارش</small><LabTeeth teeth={teeth} notation={notation}/></div>}
 </div>
}

function SendSlip({row,notation}:{row:Order;notation:Notation}){
 const section=(title:string,choices:string[])=><div><h3>{title}</h3><ul>{choices.map(item=><li key={item}><span aria-hidden="true">{row.works.includes(item)?'☑':'□'}</span> {item}</li>)}</ul></div>;
 const line=(name:string,value:ReactNode)=><div className="lp-slip-line"><b>{name}</b><span>{value||'—'}</span></div>;
 return <div className="lp-slip">
  <section className="lp-slip-main">
   <header><h2>{row.lab}</h2><p>برگهٔ ارسال کار لابراتوار</p></header>
   <div className="lp-slip-body">
    <div className="lp-slip-fields">
     {line('شماره سفارش',<bdi>{row.reference}</bdi>)}{line('دندان‌پزشک',row.patient.doctor)}
     {line('نام بیمار',row.patient.name)}{line('نوع کار',workLabel(row))}
     {line('رنگ',row.shade)}{line('تاریخ ارسال',<DateText value={row.sent}/>)}
    </div>
    <div className="lp-slip-checks">{section('پروتز ثابت',fixedWorks)}{section('پروتز متحرک',removableWorks)}</div>
    <div className="lp-slip-teeth"><ToothChart teeth={row.teeth} notation={notation} print/></div>
    <div className="lp-slip-notes"><b>توضیحات</b><p>{row.note}</p></div>
   </div>
   <footer>مطب دندان‌پزشکی دکتر سعادت · نسخهٔ لابراتوار</footer>
  </section>
  <section className="lp-slip-stub"><header><h2>{row.lab}</h2><p>ته‌برگ مطب · {row.reference}</p></header><div>
   {line('دندان‌پزشک',row.patient.doctor)}{line('نوع کار',workLabel(row))}
   {line('تاریخ ورود سفارش',<DateText value={row.sent}/>)}{line('نام بیمار',row.patient.name)}
   {line('سن بیمار',row.patient.age!==null&&row.patient.age!==undefined?fa(row.patient.age):'')}{line('رنگ',row.shade)}
   {line('موعد تحویل',<DateText value={row.due}/>)}{line('شماره تماس',<bdi>{fa(row.patient.phone||row.patient.landline||'—')}</bdi>)}
  </div><footer>نسخهٔ مطب</footer></section>
 </div>;
}


function Paper({rows,kind,close,notation,today}:{rows:Order[];kind:PrintKind;close:()=>void;notation:Notation;today:string}){
 useEffect(()=>{document.body.classList.add('lp-printing');return()=>document.body.classList.remove('lp-printing')},[]);
 const row=rows[0];
 const title=kind==='list'?'فهرست سفارش‌های لابراتوار':kind==='receipt'?'رسید دریافت از لابراتوار':'برگه ارسال به لابراتوار';
 return <LabDialog title={title} close={close}>
  {kind==='sendSlip'&&<div className="lp-slip-preview"><SendSlip row={row} notation={notation}/></div>}<div className="lp-form-actions"><button type="button" className="lp-btn lp-main" onClick={()=>window.print()}><Printer size={16}/> چاپ برگه</button></div>
  {createPortal(<article className={'lp-print-paper'+(kind==='sendSlip'?' lp-print-send':'')} data-print-active="true" dir="rtl">{kind==='sendSlip'?<SendSlip row={row} notation={notation}/>:<><h1>{title}</h1><p>مطب دندان‌پزشکی دکتر سعادت · {fa(dateLabel(today))}</p>
   <table><thead><tr>{['شماره سفارش','بیمار / پرونده','نوع کار','دندان','لابراتوار','ارسال','موعد تحویل','برگشت','وضعیت'].map(x=><th key={x}>{x}</th>)}</tr></thead>
    <tbody>{rows.map(r=><tr key={r.id}><td><bdi>{r.reference}</bdi></td><td>{r.patient.name} / {fa(r.patient.file)}</td><td>{workLabel(r)}</td><td><LabTeeth teeth={r.teeth} notation={notation}/></td><td>{r.lab}</td><td><DateText value={r.sent}/></td><td><DateText value={r.due}/></td><td><DateText value={r.returnDate}/></td><td>{statuses[keyFor(r)]}</td></tr>)}</tbody>
   </table>{kind!=='list'&&row.note&&<p>یادداشت: {row.note}</p>}</>}</article>,document.body)}
 </LabDialog>
}
function LabForm({kind,row,save,close,notation,today,labs}:{kind:FormKind;row?:Order;save:(kind:FormKind,values:Fields)=>Promise<void>;close:()=>void;notation:Notation;today:string;labs:string[]}){
 const [patient,P]=useState<Person|null>(row?.patient??null),[search,Q]=useState(''),[target]=useState(row?.id??'');
 const [draft,D]=useState<Draft>({lab:row?.lab??'',works:row?.works??[],workDraft:'',teeth:row?.teeth??[],shade:row?.shade??'',sent:dateLabel(row?.sent||today),due:dateLabel(row?.due),returned:dateLabel(today),note:row?.note??'',reason:''});
 const [err,E]=useState(''),[busy,setBusy]=useState(false),[candidate,S]=useState<{term:string;value:Person|null}|null>(null),[searchState,Xs]=useState('');
 const locked=useRef(false);
 const update=<K extends keyof Draft>(key:K,v:Draft[K])=>{D(p=>({...p,[key]:v}));E('')};
 const addWork=(value:string)=>{D(p=>({...p,works:addUniqueWork(p.works,value),workDraft:''}));E('')};
 const chosen=row;
 const term=plain(search).replace(/[‌‍]/g,' ').trim();
 const canSearch=term.length>=2 || /^\d+$/.test(term);
 useEffect(()=>{
  if(kind!=='new'||patient||!canSearch)return;
  let live=true;
  const timer=setTimeout(()=>{patientsApi.list({q:term,page:1,page_size:1,ordering:'file_number'}).then(result=>{
   if(live){S({term,value:result.results[0]?patientForPicker(result.results[0],today):null});Xs('done');}
  },()=>{if(live){S({term,value:null});Xs('error');}});},230);
  return()=>{live=false;clearTimeout(timer)};
 },[kind,patient,term,today,canSearch]);
 const suggested=candidate?.term===term?candidate.value:null;
 const selectPatient=()=>{if(suggested){P(suggested);E('')}};
 const changeOrder=kind==='new'||kind==='edit';
 const toggleTooth=(n:number)=>update('teeth',draft.teeth.includes(n)?draft.teeth.filter(t=>t!==n):[...draft.teeth,n]);
 const label={new:'ثبت ارسال جدید',edit:'ویرایش سفارش لابراتوار',receive:'ثبت برگشت کار',cancel:'لغو سفارش لابراتوار'}[kind];
 async function submit(e:FormEvent<HTMLFormElement>){
  e.preventDefault();
  if(locked.current)return;
  const sent=iso(draft.sent),due=iso(draft.due),returned=iso(draft.returned);
  const works=addUniqueWork(draft.works,draft.workDraft);
  if(changeOrder&&works.length>20){E('حداکثر ۲۰ نوع کار برای هر سفارش ثبت می‌شود.');return}
  if(changeOrder&&(!patient||!draft.lab.trim()||!works.length)){E('بیمار، نام لابراتوار و حداقل یک نوع کار را مشخص کن.');return}
  if((kind==='new'||kind==='edit')&&(!sent||!due||sent>today||due<sent)){E('تاریخ‌ها را شمسی وارد کن. تاریخ ارسال نباید بعد از امروز و موعد نباید قبل از ارسال باشد.');return}
  if(kind==='receive'&&(!chosen||!returned||returned<chosen.sent||returned>today)){E('سفارش را انتخاب کن. تاریخ برگشت باید از تاریخ ارسال تا امروز باشد.');return}
  if(kind==='cancel'&&!draft.reason.trim()){E('دلیل لغو را وارد کن.');return}
  locked.current=true;setBusy(true);E('');
  try{await save(kind,{...draft,works,patient,target,sent,due,returned,version:row?.version});}
  catch(error){E(formatApiError(error,'ذخیرهٔ سفارش انجام نشد.'));}
  finally{locked.current=false;setBusy(false);}
 }
 const text=(key:Exclude<keyof Draft,'works'|'teeth'>,label:string,options:InputHTMLAttributes<HTMLInputElement>={})=><label>{label}<input type="text" value={draft[key]} onChange={e=>update(key,e.target.value)} {...options}/></label>;
 return <LabDialog title={label} close={()=>{if(!locked.current)close()}}><form className="lp-form" onSubmit={submit} noValidate>
  {changeOrder&&<div className="lp-patient-finder">{patient?<div className="lp-patient-chosen"><strong>{patient.name} · پروندهٔ {fa(patient.file)}</strong><span>{patient.national||!patient.alternate?'کد ملی':'شناسه اتباع'}: <bdi>{fa(patient.national||patient.alternate||'—')}</bdi></span><span>تماس: <bdi>{fa([patient.phone,patient.landline].filter(Boolean).join(' / ')||'—')}</bdi></span>{kind==='new'&&<button type="button" className="lp-btn" onClick={()=>{P(null);Q('')}}>تعویض پرونده</button>}</div>:<>
   <label>بیمار<input autoFocus type="search" value={search} placeholder="نام، شماره پرونده، کد ملی یا تلفن" onChange={e=>{Q(e.target.value);Xs('');S(null);E('')}} onKeyDown={e=>{if(e.key==='Enter'){e.preventDefault();selectPatient()}}}/></label>
   {suggested?<div className="lp-patient-results"><button type="button" className="lp-suggestion" onClick={selectPatient} aria-label={'انتخاب '+suggested.name}>
    <span className="lp-person-icon"><UserRound size={22} aria-hidden="true"/></span>
    <span className="lp-suggestion-copy"><small>پیشنهاد جست‌وجو</small><strong>{suggested.name}</strong><span className="lp-patient-meta"><span>پرونده <bdi>{fa(suggested.file)}</bdi></span><span>{suggested.national||!suggested.alternate?'کد ملی':'شناسه اتباع'} <bdi>{fa(suggested.national||suggested.alternate||'—')}</bdi></span><span>تماس <bdi>{fa([suggested.phone,suggested.landline].filter(Boolean).join(' / ')||'—')}</bdi></span></span></span>
    <span className="lp-suggest-cta">انتخاب بیمار <kbd>Enter</kbd></span>
   </button></div>:canSearch?<small role="status">{searchState==='error'?'ارتباط برای جست‌وجو برقرار نشد.':searchState==='done'?'بیماری پیدا نشد.':'در حال جست‌وجو…'}</small>:null}</>}</div>}
  {row&&<p className="lp-form-context">{row.patient.name} · <bdi>{row.reference}</bdi> · {workLabel(row)}</p>}
  <div className="lp-form-grid">
   {changeOrder&&<>{text('lab','نام لابراتوار',{list:'lp-labs',maxLength:200})}<datalist id="lp-labs">{labs.map(l=><option key={l}>{l}</option>)}</datalist><fieldset className="lp-full lp-work-field">
    <legend>نوع کار <small>می‌توانی چند مورد انتخاب کنی</small></legend>
    <div className="lp-work-inputs">
     <select aria-label="انتخاب نوع کار" value="" onChange={event=>addWork(event.target.value)}><option value="" disabled>انتخاب از فهرست خدمات</option>{workOptions.map(work=><option key={work} value={work} disabled={draft.works.some(existing=>plain(existing)===plain(work))}>{work}</option>)}</select>
     <div><input type="text" aria-label="نوع کار دیگر" value={draft.workDraft} placeholder="یا نام کار دیگری را بنویس" maxLength={100} onChange={e=>update('workDraft',e.target.value)} onKeyDown={e=>{if(e.key==='Enter'){e.preventDefault();if(!e.nativeEvent.isComposing)addWork(draft.workDraft)}}}/><button type="button" className="lp-btn" aria-label="افزودن نوع کار" disabled={!draft.workDraft.trim()} onClick={()=>addWork(draft.workDraft)}><Plus size={16}/> افزودن</button></div>
    </div>
    {!!draft.works.length&&<ul className="lp-work-chips" aria-label="کارهای انتخاب‌شده">{draft.works.map(work=><li key={work}>{work}<button type="button" aria-label={'برداشتن '+work} onClick={()=>update('works',draft.works.filter(existing=>existing!==work))}><X size={14}/></button></li>)}</ul>}
   </fieldset>
   {text('sent','تاریخ ارسال (شمسی)',{dir:'ltr',placeholder:'۱۴۰۵/۰۹/۲۲'})}{text('due','موعد تحویل (شمسی)',{dir:'ltr',placeholder:'۱۴۰۵/۰۹/۲۵'})}{text('shade','رنگ دندان',{placeholder:'مثلاً A2',maxLength:30})}
   <fieldset className="lp-full lp-tooth-field"><legend>دندان‌ها</legend><ToothChart teeth={draft.teeth} notation={notation} onToggle={toggleTooth}/></fieldset><label className="lp-full">توضیحات<textarea aria-label="توضیحات" value={draft.note} rows={3} placeholder={'مثال:\nدندان ۱۶ و ۱۷: روکش زیرکونیا\nدندان ۲۴: اینله سرامیکی'} aria-describedby="lp-work-note-hint" maxLength={2000} onChange={e=>update('note',e.target.value)}/><small id="lp-work-note-hint">بنویس هر دندان یا گروه دندان‌ها مربوط به کدام کار است. این متن روی برگهٔ ارسال هم چاپ می‌شود.</small></label></>}
   {kind==='receive'&&text('returned','تاریخ برگشت (شمسی)',{dir:'ltr',placeholder:'۱۴۰۵/۰۹/۲۲'})}
   {kind==='cancel'&&<label className="lp-full">دلیل لغو<textarea rows={3} maxLength={500} value={draft.reason} onChange={e=>update('reason',e.target.value)}/></label>}
  </div>
  {err&&<p role="alert" className="lp-error">{err}</p>}
  <div className="lp-form-actions"><button type="submit" disabled={busy} className={'lp-btn '+(kind==='cancel'?'lp-danger':'lp-main')}><Check size={16}/>{kind==='edit'?'ذخیرهٔ تغییرات':kind==='receive'?'ثبت دریافت':kind==='cancel'?'تأیید لغو':'ثبت ارسال'}</button><button type="button" className="lp-btn" disabled={busy} onClick={close}>انصراف</button></div>
 </form></LabDialog>
}
export default function LaboratoryWorkspace({notation,canRead,canCreate,canUpdate,canCancel,readOnly}:Grants){
 const [query,Q]=useState(''),[filter,F]=useState<Filter>(''),[p,P]=useState(1),[details,E]=useState<string|null>(null),[modal,M]=useState<Modal|null>(null),[extra,G]=useState(initialDateFilters);
 const [board,B]=useState<LaboratoryBoard|null>(null),[error,setError]=useState(''),[packet,setPacket]=useState(''),[version,V]=useState(0),[busy,setBusy]=useState(false);
 const printing=useRef(false);
 const notify=useOperationNotice();
 const today=board?.clinic_today||iso(getCurrentJalaliDate());
 const pageSize=7,current=p,pages=Math.max(1,Math.ceil((board?.count??0)/pageSize));
 const scopeKey=JSON.stringify({page:p,page_size:pageSize,q:query.trim(),laboratory:extra.lab,work:extra.work,from:iso(extra.from),to:iso(extra.to),view:filter});
 const shown=board?.results.map(row=>adapt(row,today))??[];
 const selected=shown.find(row=>row.id===details);
 const cards=[['all','کل سفارش‌ها',Layers3,'همهٔ سفارش‌های ثبت‌شده'],['waiting','در انتظار تحویل',Hourglass,'سفارش‌های باز بدون تأخیر'],['today','تحویل امروز',CalendarDays,'موعد تحویل در تاریخ امروز'],['overdue','دارای تأخیر',AlertTriangle,'گذشته از موعد تحویل']] as const;
 useEffect(()=>{
  if(!canRead)return;
  let live=true;
  const timer=setTimeout(()=>{laboratoryApi.board(JSON.parse(scopeKey)).then(response=>{
    if(live){B(response);setError('');setPacket(scopeKey+version);}
   },failure=>{if(live){B(null);setError(formatApiError(failure,'خواندن سفارش‌های لابراتوار ناموفق بود.'));setPacket(scopeKey+version);}});},180);
  return()=>{live=false;clearTimeout(timer)};
 },[canRead,scopeKey,version]);
 const fresh=packet===scopeKey+version;
 const changeFilter=(next:Filter)=>{F(next==='all'?'':next);P(1);E(null)};
 const updateExtra=(key:keyof typeof initialDateFilters,v:string)=>{G(old=>({...old,[key]:v}));P(1);E(null)};
 const open=(kind:FormKind|PrintKind,row?:Order)=>M({kind,row});
 const close=()=>M(null);
 const printable=modal?.rows??(modal?.row?[modal.row]:[]);
 async function printList(){
  if(printing.current)return;
  printing.current=true;setBusy(true);
  try{
   const criteria=JSON.parse(scopeKey);
   const printable:Order[]=[];
   for(let page=1;;page++){
    const response=await laboratoryApi.board({...criteria,page,page_size:50});
    printable.push(...response.results.map(row=>adapt(row,response.clinic_today)));
    if(!response.next)break;
   }
   if(printable.length)M({kind:'list',rows:printable});
  }catch(failure){setError(formatApiError(failure,'آماده‌سازی چاپ فهرست ناموفق بود.'));}
  finally{printing.current=false;setBusy(false);}
 }
 async function save(kind:FormKind,d:Fields){
  const fields={laboratory_name:d.lab.trim(),work_types:d.works,tooth_numbers:d.teeth,shade:d.shade.trim(),
   sent_on:d.sent,expected_on:d.due,note:d.note};
  const result=kind==='new'?await laboratoryApi.create({...fields,patient_id:d.patient!.id!}):
   await laboratoryApi.update(d.target,kind==='edit'?{...fields,updated_at:d.version!}:kind==='receive'?
    {updated_at:d.version!,status:'received',received_on:d.returned}:
    {updated_at:d.version!,status:'cancelled',reason:d.reason.trim()});
  if(kind==='new'){G(initialDateFilters);Q('');F('');P(1);}
  E(result.id);V(old=>old+1);M(null);
  window.dispatchEvent(new Event(LABORATORY_CHANGED));
  const reference=result.tracking_code||result.id;
  notify({title:{new:'ارسال ثبت شد',edit:'ویرایش ذخیره شد',receive:'برگشت ثبت شد',cancel:'سفارش لغو شد'}[kind],referenceLabel:'کد پیگیری',reference});
 }
 return <div className="lp" dir="rtl" aria-label="ارسال و برگشت کار لابراتوار">
  <header className="lp-head"><div><small>خانه / لابراتوار</small><h2><FlaskConical size={25}/> ارسال و برگشت کار لابراتوار</h2></div>
   <div className="lp-actions">{canCreate&&<button className="lp-btn lp-main" type="button" onClick={()=>open('new')}><Plus size={18}/> ثبت ارسال جدید</button>}{canUpdate&&canRead&&<button className="lp-btn" type="button" disabled={selected?.status!=='sent'||!fresh} onClick={()=>open('receive',selected)}><RotateCcw size={16}/> ثبت برگشت</button>}{canRead&&<button className="lp-btn" type="button" disabled={!board?.count||!fresh||busy} onClick={()=>void printList()}><Printer size={16}/> چاپ لیست</button>}</div>
  </header>
  {readOnly&&<p role="status">حالت فقط مشاهده؛ ثبت و تغییر سفارش در دسترس نیست.</p>}
  {error&&<p role="alert" className="lp-error">{error} <button type="button" className="lp-btn" onClick={()=>{P(1);V(x=>x+1)}}>بارگیری دوباره</button></p>}
  {canRead&&<section className="lp-board" aria-busy={!fresh}>
   <div className="lp-kpis" role="group" aria-label="فیلترهای وضعیت سفارش">{cards.map(([id,label,Icon,detail])=><button type="button" className={'lp-score '+id} key={id} aria-pressed={(filter||'all')===id} onClick={()=>changeFilter(filter===id?'':id)}><Icon size={20} aria-hidden="true"/><span><strong>{label}</strong><b>{board?fa(board.counts[id==='all'?'total':id]):'—'} <small>سفارش</small></b><small>{detail}</small></span></button>)}</div>
   <div className="lp-filters"><label className="lp-search"><Search size={16}/><input aria-label="جست‌وجوی سفارش لابراتوار" type="search" value={query} placeholder="نام بیمار، شماره پرونده، سفارش یا نوع کار" onChange={e=>{Q(e.target.value);P(1);E(null)}}/></label>
    <label className="lp-date"><input aria-label="از تاریخ ارسال" dir="ltr" placeholder="از تاریخ" value={extra.from} onChange={e=>updateExtra('from',e.target.value)}/><CalendarDays size={15}/></label><label className="lp-date"><input aria-label="تا تاریخ ارسال" dir="ltr" placeholder="تا تاریخ" value={extra.to} onChange={e=>updateExtra('to',e.target.value)}/><CalendarDays size={15}/></label>
    <select aria-label="نوع کار" value={extra.work} onChange={e=>updateExtra('work',e.target.value)}><option value="">همه نوع کارها</option>{(board?.work_types??[]).map(w=><option key={w}>{w}</option>)}</select>
    <select aria-label="وضعیت سفارش" value={filter} onChange={e=>changeFilter(e.target.value as Filter)}><option value="">همه وضعیت‌ها</option><option value="sent">همه ارسال‌شده‌ها</option>{cards.slice(1).map(([id,label])=><option key={id} value={id}>{label}</option>)}<option value="received">تحویل‌شده این ماه</option><option value="cancelled">لغوشده</option></select>
    <select aria-label="لابراتوار" value={extra.lab} onChange={e=>updateExtra('lab',e.target.value)}><option value="">همه لابراتوارها</option>{(board?.laboratories??[]).map(l=><option key={l}>{l}</option>)}</select>
    <button className="lp-btn" type="button" onClick={()=>{G(initialDateFilters);Q('');changeFilter('all')}}>پاک‌سازی</button>
   </div>
   {(extra.from&&!iso(extra.from)||extra.to&&!iso(extra.to))&&<p className="lp-filter-hint">برای فیلتر تاریخ، سال/ماه/روز کامل وارد کن.</p>}
   <div className="lp-table-wrap"><table aria-label="فهرست سفارش‌های لابراتوار"><thead><tr>{['ردیف','شماره سفارش','نام بیمار','شماره پرونده','نوع کار','شماره دندان','لابراتوار','تاریخ ارسال','موعد تحویل','تاریخ برگشت','وضعیت','عملیات'].map(h=><th scope="col" key={h}>{h}</th>)}</tr></thead>
    <tbody>{shown.map((r,i)=><tr key={r.id} data-selected={details===r.id} onClick={()=>E(details===r.id?null:r.id)}>
     <td>{fa((current-1)*pageSize+i+1)}</td><td><bdi>{r.reference}</bdi></td><td><strong>{r.patient.name}</strong></td><td>{fa(r.patient.file)}</td>
     <td className="lp-work-cell">{workLabel(r)}</td><td><LabTeeth notation={notation} teeth={r.teeth}/></td><td>{r.lab}</td>
     <td><DateText value={r.sent}/></td><td><DateText value={r.due}/></td><td><DateText value={r.returnDate}/></td><td><Status row={r}/></td>
     <td><div className="lp-row-actions"><button type="button" className="lp-btn lp-icon" aria-label={'جزئیات سفارش '+r.reference} title="جزئیات سفارش" aria-pressed={details===r.id} onClick={e=>{e.stopPropagation();E(details===r.id?null:r.id)}}><Eye size={14}/></button><button type="button" className="lp-btn lp-icon" aria-label={'چاپ سفارش '+r.reference} title="چاپ سفارش" onClick={e=>{e.stopPropagation();open(r.status==='received'?'receipt':'sendSlip',r)}}><Printer size={14}/></button></div></td>
    </tr>)}{!shown.length&&<tr><td className="lp-empty" colSpan={12}>{fresh?'سفارشی برای نمایش وجود ندارد.':'در حال بارگیری سفارش‌ها…'}</td></tr>}</tbody>
   </table></div>
   <footer className="lp-footer"><span>{fa(board?.count??0)} سفارش</span><div><button className="lp-btn lp-icon" type="button" aria-label="صفحهٔ قبلی" disabled={current===1} onClick={()=>{P(current-1);E(null)}}><ChevronRight size={16}/></button><span>صفحهٔ {fa(current)} از {fa(pages)}</span><button className="lp-btn lp-icon" type="button" aria-label="صفحهٔ بعدی" disabled={current===pages} onClick={()=>{P(current+1);E(null)}}><ChevronLeft size={16}/></button></div></footer>
  </section>}
  {canRead&&(selected&&fresh?<div className="lp-details lp-detail-v5" role="region" aria-label="جزئیات سفارش انتخاب‌شده">
   <div className="lp-detail-hero">
    <div className="lp-detail-person"><span className="lp-person-icon"><UserRound size={22} aria-hidden="true"/></span><div><h3>{selected.patient.name}</h3><div className="lp-patient-meta"><span>پرونده <bdi>{fa(selected.patient.file)}</bdi></span><span>{selected.patient.national||!selected.patient.alternate?'کد ملی':'شناسه اتباع'} <bdi>{fa(selected.patient.national||selected.patient.alternate||'—')}</bdi></span><span>تماس <bdi>{fa([selected.patient.phone,selected.patient.landline].filter(Boolean).join(' / ')||'—')}</bdi></span></div></div></div>
    <div className="lp-detail-order-id"><small>شماره سفارش</small><bdi>{selected.reference}</bdi><Status row={selected}/></div>
   </div>
   <div className="lp-detail-grid">
    <section className="lp-detail-box"><h3><ClipboardList size={17}/> سفارش و تحویل</h3>
     <p className="lp-work-name">{workLabel(selected)}</p><p className="lp-detail-lab">{selected.lab}</p>
     <dl className="lp-keyfacts">{[['تاریخ ارسال',<DateText key="sent" value={selected.sent}/>],['موعد تحویل',<DateText key="due" value={selected.due}/>],['تاریخ برگشت',<DateText key="returned" value={selected.returnDate}/>],['رنگ دندان',selected.shade||'—']].map(([k,v])=><div key={String(k)}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
    </section>
    <section className="lp-detail-box lp-detail-dental"><h3>موقعیت دندان‌ها</h3><ToothChart teeth={selected.teeth} notation={notation}/><div className="lp-detail-note"><strong><PenLine size={14}/> توضیحات سفارش</strong><p>{selected.note||'یادداشتی ثبت نشده.'}</p>{selected.reason&&<p>دلیل لغو: {selected.reason}</p>}</div></section>
    <section className="lp-detail-box lp-detail-history"><h3><History size={17}/> تاریخچهٔ سفارش</h3><ol>{selected.events.map((e,i)=><li key={i}><strong>{e.label}</strong><DateText value={e.date}/>{e.reference&&<bdi>{e.reference}</bdi>}</li>)}</ol></section>
   </div>
   <section className="lp-order-actions">{canUpdate&&selected.status==='sent'&&<><button className="lp-btn lp-main" onClick={()=>open('receive',selected)}><Check size={16}/> ثبت برگشت کار</button><button className="lp-btn" onClick={()=>open('edit',selected)}><PenLine size={16}/> ویرایش سفارش</button></>}
    <button className="lp-btn" onClick={()=>open('sendSlip',selected)}><Printer size={16}/> چاپ برگه ارسال</button>
    {selected.status==='received'&&<button className="lp-btn" onClick={()=>open('receipt',selected)}><Printer size={16}/> چاپ رسید تحویل</button>}
    {canCancel&&selected.status==='sent'&&<button className="lp-btn lp-danger" onClick={()=>open('cancel',selected)}><X size={16}/> لغو سفارش</button>}</section>
  </div>:<p className="lp-hint">برای دیدن اطلاعات بیمار و عملیات، یک سفارش را از جدول انتخاب کن.</p>)}
  {modal&&(['list','sendSlip','receipt'].includes(modal.kind)?<Paper rows={printable} kind={modal.kind as PrintKind} notation={notation} close={close} today={today}/>:<LabForm kind={modal.kind as FormKind} row={modal.row} notation={notation} today={today} labs={board?.laboratories??[]} save={save} close={close}/>)}
 </div>;
}
