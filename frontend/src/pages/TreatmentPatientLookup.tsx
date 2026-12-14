import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { Search } from 'lucide-react';
import { patientsApi, type ApiPage, type ApiPatient } from '../api/patients';
import { formatPatientPhones } from '../utils/patientDisplay';
import { toEnglishDigits, toPersianDigits } from '../utils/jalali';

const pageSize = 10;
const normalize = (value: string) => toEnglishDigits(value.trim()).replace(/[يك]/g, c => c === 'ي' ? 'ی' : 'ک').replace(/\s+/g,' ');
const unpad = (value: string | number) => String(value).replace(/^0+(?=\d)/,'');
const compactPhone = (value?: string | null) => normalize(value ?? '').replace(/[\s().-]/g,'')
  .replace(/^(?:\+98|0098)(?=\d{10}$)/, '0');
function isExact(patient: ApiPatient, query: string) {
  return [patient.national_id,patient.alternate_identifier,patient.first_name+' '+patient.last_name]
    .some(value=>normalize(value ?? '').toLowerCase()===query.toLowerCase())
    || /^\d+$/.test(query) && unpad(patient.file_number)===unpad(query)
    || /^\+?[\d ()-]+$/.test(query) && [patient.mobile,patient.landline].some(phone=>phone && compactPhone(phone)===compactPhone(query));
}

type Props = { onSelect:(patient:ApiPatient)=>void; disabled?:boolean; title?:string; submitText?:string; autoSelectExact?:boolean; inline?:boolean; firstMatchOnly?:boolean };
type State = { status:'idle'|'loading'|'ready'|'error'; result?:ApiPage<ApiPatient>; page:number };
export function TreatmentPatientLookup({onSelect,disabled=false,title="انتخاب بیمار برای ثبت درمان",submitText="جست‌وجو",autoSelectExact=true,inline=false,firstMatchOnly=false}:Props) {
  const inputId=useId();
  const [query,setQuery]=useState('');
  const [state,setState]=useState<State>({status:'idle',page:1});
  const generation=useRef(0);
  const timer=useRef<ReturnType<typeof setTimeout>|undefined>(undefined);
  const invalidate = useCallback(() => {
    if(timer.current!==undefined)clearTimeout(timer.current);
    timer.current=undefined;
    return ++generation.current;
  }, []);
  useEffect(() => () => { invalidate(); }, [invalidate]);
  const search=async (raw:string,page:number,selectExact=false) => {
    const normalized=normalize(raw);
    const term=/^\+?[\d ().-]+$/.test(normalized) ? compactPhone(normalized) : normalized;
    const current=invalidate();
    if(!term||disabled){setState({status:'idle',page:1});return;}
    setState({status:'loading',page});
    try{
      const data=await patientsApi.list({q:term,page,page_size:firstMatchOnly?1:pageSize,ordering:'file_number',...(firstMatchOnly?{match:'first' as const}:{})});
      if(generation.current!==current)return;
      const first=data.results[0];
      if(selectExact && first && (firstMatchOnly || data.count===1 && data.results.length===1 && isExact(first,term))){
        onSelect(first);return;
      }
      setState({status:'ready',page,result:firstMatchOnly?{...data,results:data.results.slice(0,1)}:data});
    }catch{
      if(generation.current===current)setState({status:'error',page});
    }
  };
  return <section aria-label={title} className={inline ? "payment-patient-lookup min-w-0 w-full space-y-3" : "space-y-3 rounded-xl border border-[var(--border)] bg-[var(--surface-1)] p-4"}>
    <form className="space-y-2" onSubmit={event=>{event.preventDefault();void search(query,1,firstMatchOnly||autoSelectExact);}}>
      <label htmlFor={inputId} className={inline ? "sr-only" : "block font-bold"}>جست‌وجو و انتخاب بیمار</label>
      <div className="flex flex-wrap gap-2">
        <input id={inputId} value={query} disabled={disabled}
          type="search" autoComplete="off" placeholder="نام، شماره پرونده، کد ملی، شناسه اتباع یا تلفن"
          className={`min-w-[155px] flex-1 rounded-lg border border-[var(--border)] bg-[var(--surface-2)] px-3 py-2 ${firstMatchOnly?"min-h-12 text-base":""}`}
          onChange={event=>{
            const value=event.target.value;setQuery(value);
            invalidate();
            if((normalize(value).length>=2||/^\d$/.test(normalize(value)))&&!disabled){setState({status:'loading',page:1});timer.current=setTimeout(()=>void search(value,1),280);}
            else setState({status:'idle',page:1});
          }} />
        <button type="submit" disabled={disabled||!normalize(query)} className="treatment-secondary inline-flex items-center gap-2"><Search size={16}/>{submitText}</button>
      </div>
    </form>
    {!inline&&state.status==='idle'&&<p className="text-sm text-[var(--text-muted)]">نام، شماره پرونده، کد ملی یا شماره تلفن بیمار را وارد کنید.</p>}
    {state.status==='loading'&&<p role="status">در حال جست‌وجو…</p>}
    {state.status==='error'&&<p role="alert">جست‌وجوی بیمار ناموفق بود. <button type="button" className="underline" onClick={()=>void search(query,state.page)}>تلاش دوباره</button></p>}
    {state.status==='ready'&&state.result&&<>
      <p role="status" className="text-sm text-[var(--text-muted)]">{state.result.results.length ? (firstMatchOnly ? 'اولین بیمار مشابه' : toPersianDigits(state.result.count)+' نتیجه؛ برای انتخاب، روی ردیف بیمار بزنید.') : 'بیماری با این مشخصات پیدا نشد.'}</p>
      {!!state.result.results.length&&<ul aria-label="نتایج جست‌وجوی بیمار" className="divide-y divide-[var(--border)] rounded-lg border border-[var(--border)]">
        {state.result.results.map(patient=>{
          const phone=formatPatientPhones(patient.mobile,patient.landline);
          if(firstMatchOnly||inline){
            const identity=patient.national_id?.trim()||patient.alternate_identifier?.trim();
            const identityLabel=patient.national_id?.trim()||!identity?'کد ملی':'شناسه اتباع';
            return <li key={patient.id}><button type="button" disabled={disabled} onClick={()=>{invalidate();onSelect(patient);}}
              className="grid min-h-16 w-full grid-cols-2 items-center gap-x-4 gap-y-3 rounded-lg px-4 py-3 text-right hover:bg-[var(--surface-2)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-[-2px] lg:grid-cols-[minmax(0,1.4fr)_repeat(3,minmax(0,1fr))_auto]">
              <span className="col-span-2 min-w-0 text-sm lg:col-span-1"><small className="block text-xs text-[var(--text-muted)]">نام و نام خانوادگی</small><strong>{patient.first_name} {patient.last_name}</strong></span>
              <span><small className="block text-xs text-[var(--text-muted)]">شماره پرونده</small>{toPersianDigits(unpad(patient.file_number))}</span>
              <span><small className="block text-xs text-[var(--text-muted)]">{identityLabel}</small><bdi dir="ltr">{identity?toPersianDigits(identity):'ثبت نشده'}</bdi></span>
              <span><small className="block text-xs text-[var(--text-muted)]">شماره تماس</small>{phone?<bdi dir="ltr" className="inline-block break-all text-sm">{phone}</bdi>:'—'}</span>
              <span className="text-sm font-bold text-[var(--primary-text)]">انتخاب پرونده</span>
            </button></li>;
          }
          return <li key={patient.id}><button type="button" disabled={disabled} onClick={()=>{invalidate();onSelect(patient);}}
            className="flex min-h-11 w-full flex-wrap items-center justify-between gap-2 px-3 py-2 text-right hover:bg-[var(--surface-2)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-[-2px]">
            <span className="font-semibold">{patient.first_name} {patient.last_name}</span>
            <span className="text-sm">پروندهٔ {toPersianDigits(unpad(patient.file_number))}</span>
            {phone&&<bdi dir="ltr" className="text-sm text-[var(--text-muted)]">{phone}</bdi>}
            <span className="text-sm font-bold text-[var(--primary-text)]">انتخاب بیمار</span>
          </button></li>;
        })}
      </ul>}
      {!firstMatchOnly&&(state.page>1||state.result.next)&&<nav aria-label="صفحه‌های نتیجهٔ جست‌وجوی بیمار" className="flex items-center gap-3 text-sm">
        <button type="button" className="treatment-secondary" disabled={disabled||state.page<=1} onClick={()=>void search(query,state.page-1)}>قبلی</button>
        <span>صفحهٔ {toPersianDigits(state.page)}</span>
        <button type="button" className="treatment-secondary" disabled={disabled||!state.result.next} onClick={()=>void search(query,state.page+1)}>بعدی</button>
      </nav>}
    </>}
  </section>;
}
