import { useEffect, useState } from 'react';
import { Activity, ArrowLeft, CalendarDays, ClipboardList, CreditCard, FlaskConical, Plus, Search, ShieldCheck, Users, Wallet } from 'lucide-react';
import { AppointmentMonthCalendar } from '../components/common/AppointmentMonthCalendar';
import { appointmentsApi, type ApiAppointment } from '../api/appointments';
import { financeReportsApi, type ClinicReport, type ClinicReportSection } from '../api/finance';
import { laboratoryApi, type LaboratoryOrder } from '../api/laboratory';
import { insuranceClaimsApi } from '../api/insurance';
import { useApiLicenseStatus } from '../components/auth/ApiLicenseStatusContext';
import { patientsApi, type ApiPatient } from '../api/patients';
import { useClinic } from '../context/ClinicContext';
import { useClinicNavigationOptional } from '../context/ClinicNavigationContext';
import { canAccessClinicModule } from '../utils/authorization';
import { formatRial, getCurrentJalaliDate, toPersianDigits } from '../utils/jalali';
import { jalaliDateIso, jalaliDateLabel } from '../utils/jalaliDateIso';

const labels: Record<string,string> = {scheduled:'رزروشده',confirmed:'تأییدشده',attended:'مراجعه کرده',no_show:'عدم مراجعه',cancelled:'لغوشده',rescheduled:'جابجا شده'};
const treatmentLabels: Record<string,string> = {planned:'برنامه‌ریزی‌شده',in_progress:'در حال انجام',completed:'انجام‌شده',cancelled:'لغوشده',needs_correction:'نیازمند اصلاح',stopped:'متوقف‌شده'};
const dateLabel = (iso?: string | null) => iso ? toPersianDigits(jalaliDateLabel(iso.slice(0,10))) : '—';
const money = (n?: number | null) => n == null ? '—' : formatRial(n) + ' ریال';

export function ApiDashboardOverview({refresh,periodReceipts,periodLabel,periods,chartPeriod="weekly",onChartPeriodChange}:{
  refresh:number;periodReceipts:number|null;periodLabel:string;periods:{label:string;amount:number|null}[];
  chartPeriod?:"weekly"|"daily";onChartPeriodChange?:(value:"weekly"|"daily")=>void
}){
  const { currentUser } = useClinic();
  const navigation = useClinicNavigationOptional();
  const grants = currentUser?.apiPermissionCodes ?? [];
  const readOnly=useApiLicenseStatus()?.read_only===true;
  const canLab=grants.includes('treatments.lab.read');
  const canInsurance=grants.includes('insurance.claims.read')&&grants.includes('patients.read');
  const [lab,setLab]=useState<LaboratoryOrder[]|null>(null);
  const [insurance,setInsurance]=useState<{total:number;paid:number;submitted:number}|null>(null);
  const canAp = grants.includes('appointments.read');
  const canNewAppointment=!readOnly&&grants.includes('appointments.create')&&(grants.includes('doctors.read')||grants.includes('workforce.manage'));
  const canPatients = grants.includes('patients.read') && canAccessClinicModule(currentUser,'patients');
  const canTreat = grants.includes('patients.read') && grants.includes('treatments.read');
  const today = jalaliDateIso(getCurrentJalaliDate());
  const [day,setDay] = useState(today);
  const [summary,setSummary] = useState<ClinicReport|null>(null);
  const [patients,setPatients] = useState<{count:number;results:ApiPatient[]}|null>(null);
  const [query,setQuery] = useState('');
  const [calendar,setCalendar] = useState(false);
  const [rows,setRows] = useState<ApiAppointment[]>([]);
  const [dailyStatus,setDailyStatus] = useState<'loading'|'ready'|'error'>('loading');
  useEffect(()=>{
    let current=true;
    const sections:ClinicReportSection[]=['finance',...(canAp?['appointments' as const]:[]),...(canTreat?['treatments' as const]:[])];
    void financeReportsApi.clinic({sections,date_from:today,date_to:today}).then(result=>{if(current)setSummary(result);}).catch(()=>{if(current)setSummary(null);});
    if(canPatients)void patientsApi.list({page:1,page_size:5,ordering:'-created_at'}).then(result=>{if(current)setPatients(result);}).catch(()=>{if(current)setPatients(null);});
    if(canLab)void laboratoryApi.list({page:1,page_size:5}).then(result=>{if(current)setLab(result.results);}).catch(()=>{if(current)setLab(null);});
    if(canInsurance)void Promise.all([undefined,'paid','submitted'].map(status=>insuranceClaimsApi.listClaimBatches({status,page:1,page_size:1})))
      .then(([all,paid,submitted])=>{if(current)setInsurance({total:all.count,paid:paid.count,submitted:submitted.count});})
      .catch(()=>{if(current)setInsurance(null);});
    return()=>{current=false;};
  },[today,refresh,canAp,canPatients,canTreat,canLab,canInsurance]);
  useEffect(()=>{
    if(!canAp)return;
    let current=true;
    setDailyStatus('loading');setRows([]);
    void appointmentsApi.list({date:day,page:1,page_size:5}).then(result=>{if(current){setRows(result.results);setDailyStatus('ready');}}).catch(()=>{if(current)setDailyStatus('error');});
    return()=>{current=false;};
  },[day,canAp,refresh]);
  if(!navigation)return null;
  const breakdown=summary?.sections.finance?.payment_breakdown;
  const treatment=summary?.sections.treatments;
  const received=breakdown ? breakdown.patient_receipts.total_amount_rial+breakdown.insurance_receipts.amount_rial : null;
  const counts=[
    {label:'پرونده‌های بیماران',value:patients?.count,unit:'پرونده',icon:Users,tone:'plum',allow:canPatients},
    {label:'نوبت‌های امروز',value:summary?.sections.appointments?.total_count,unit:'نوبت',icon:CalendarDays,tone:'violet',allow:canAp},
    {label:'درمان‌های انجام‌شده امروز',value:treatment?.completed_item_count,unit:'مورد',icon:ClipboardList,tone:'indigo',allow:canTreat},
    {label:'دریافتی امروز',value:received,unit:'ریال',icon:Wallet,tone:'mint',allow:true},
  ];
  const patientNames=new Map((patients?.results??[]).map(row=>[row.id,row.first_name+' '+row.last_name]));
  const peak=Math.max(1,...periods.map(p=>p.amount??0));
  const openPatients=(q:string)=>navigation.setActiveModule('patients','search:'+q.trim().slice(0,120));
  return <section className="studio-dashboard royal-desk reference-dashboard" aria-label="نمای کلی مطب">
    <div className="desk-top">
      {counts.filter(m=>m.allow).map(({label,value,unit,icon:Icon,tone})=><article key={label} className="desk-card desk-kpi" data-tone={tone}>
        <span className="desk-icon" aria-hidden="true"><Icon size={20}/></span>
        <div><p>{label}</p><strong>{value==null?'—':(unit==='ریال'?formatRial(value):toPersianDigits(value))}<small>{value!=null?' '+unit:''}</small></strong></div>
      </article>)}
      <header className="desk-card desk-welcome">
        <div><span>مدیریت هوشمند مطب</span><h2>به dr.saadat خوش آمدید</h2><p>سامانهٔ مدیریت مطب دندان‌پزشکی</p></div>
        <span className="desk-emblem desk-reference-tooth" aria-hidden="true"/>
      </header>
    </div>

    <div className="desk-grid">
      {(canPatients||grants.includes('finance.patient_payment.record'))&&<section className="desk-card desk-tools">
        {canPatients&&<form onSubmit={e=>{e.preventDefault();if(query.trim())openPatients(query);}}>
          <label htmlFor="desk-patient-search"><Search size={16}/> جست‌وجوی سریع بیمار</label>
          <div className="desk-search"><input type="search" id="desk-patient-search" value={query} maxLength={120} onChange={e=>setQuery(e.target.value)} placeholder="نام، شماره پرونده، کد ملی یا تلفن"/><button className="desk-button" type="submit" disabled={!query.trim()} aria-label="جست‌وجوی بیمار"><Search size={17}/></button></div>
        </form>}
        {canPatients&&!readOnly&&grants.includes('patients.create')&&<button type="button" className="desk-button desk-primary" onClick={()=>navigation.setActiveModule('patients','new-patient')}><Plus size={18}/> افزودن بیمار</button>}
        {!readOnly&&grants.includes('finance.patient_payment.record')&&canAccessClinicModule(currentUser,'payments')&&<button type="button" className="desk-button" onClick={()=>navigation.setActiveModule('payments')}><CreditCard size={16}/> ثبت پرداخت</button>}
      </section>}

      <div className="desk-stack desk-side">      {canTreat&&<section className="desk-card desk-treatments">
        <header><h3><ClipboardList size={17}/> خلاصهٔ درمان‌ها</h3></header>
        {treatment&&Object.keys(treatment.items_by_status).length>0?<div className="desk-donut-row"><div className="desk-donut" style={{'--done':Math.min(100,treatment.item_count?100*treatment.completed_item_count/treatment.item_count:0)+'%'} as React.CSSProperties}><span><b>{toPersianDigits(treatment.item_count)}</b><small>درمان امروز</small></span></div><dl>{Object.entries(treatment.items_by_status).map(([status,count])=><div key={status}><dt>{treatmentLabels[status]??'سایر'}</dt><dd>{toPersianDigits(count)}</dd></div>)}</dl></div>:<p className="desk-empty">{treatment?'درمانی برای امروز ثبت نشده.':'دادهٔ درمان در دسترس نیست.'}</p>}
      </section>}

      <section className="desk-card desk-finance">
        <header><h3><Wallet size={17}/> خلاصهٔ مالی امروز</h3></header>
        <dl><div><dt>دریافتی بیماران</dt><dd>{money(breakdown?.patient_receipts.total_amount_rial)}</dd></div>
          <div><dt>دریافتی بیمه</dt><dd>{money(breakdown?.insurance_receipts.amount_rial)}</dd></div>
          <div><dt>تخفیف‌های ثبت‌شده</dt><dd>{money(breakdown?.discounts.total_amount_rial)}</dd></div></dl>
      </section>

      </div>
      <div className="desk-stack desk-main">      {canPatients&&<section className="desk-card desk-patients">
        <header><h3><Users size={17}/> تازه‌ترین پرونده‌ها</h3><button type="button" className="desk-text" onClick={()=>navigation.setActiveModule('patients')}>فهرست بیماران <ArrowLeft size={14}/></button></header>
        <div className="desk-table"><table><thead><tr><th>نام بیمار</th><th>پرونده</th><th>پزشک معالج</th><th>آخرین مراجعه</th></tr></thead>
          <tbody>{(patients?.results??[]).map(row=><tr key={row.id}>
            <td><button className="desk-text" type="button" onClick={()=>openPatients(String(row.file_number))}>{row.first_name} {row.last_name}</button></td>
            <td>{toPersianDigits(String(row.file_number))}</td><td>{row.primary_doctor?.full_name??'—'}</td><td>{dateLabel(row.last_visit)}</td>
          </tr>)}
          {!patients?.results.length&&<tr><td className="desk-empty" colSpan={4}>{patients?'هنوز پرونده‌ای ثبت نشده.':'فهرست پرونده‌ها در دسترس نیست.'}</td></tr>}
          </tbody></table></div>
      </section>}

      <section className="desk-card desk-performance">
        <header><h3><Activity size={17}/> عملکرد کلینیک</h3>{onChartPeriodChange&&<label className="desk-text">نمای نمودار <select aria-label="نمای نمودار" value={chartPeriod} onChange={event=>onChartPeriodChange(event.target.value==="daily"?"daily":"weekly")}><option value="daily">روزانه</option><option value="weekly">هفتگی</option></select></label>}<a className="desk-text" href="#dashboard-interval-report">جزئیات گزارش <ArrowLeft size={14}/></a></header>
        <p className="desk-period">{periodLabel} <strong>{money(periodReceipts)}</strong></p>
        {periods.length>0&&<div className="desk-chart-line" aria-label="دریافتی به تفکیک چهار بازه ماه">
          <svg viewBox="0 0 360 70" preserveAspectRatio="none" aria-hidden="true">
            <path d="M0 17H360 M0 37H360 M0 57H360" stroke="currentColor" opacity=".14" fill="none"/>
            {periods.every(v=>v.amount!==null)&&<><polygon points={['360,68',...periods.map((v,i)=>[315-i*(270/Math.max(1,periods.length-1)), 63-Math.min(1,Math.max(0,(v.amount??0)/peak))*56].join(',')),'0,68'].join(' ')} fill="currentColor" opacity=".20"/>
              <polyline points={periods.map((v,i)=>[315-i*(270/Math.max(1,periods.length-1)), 63-Math.min(1,Math.max(0,(v.amount??0)/peak))*56].join(',')).join(' ')} stroke="currentColor" strokeWidth="2.6" fill="none" vectorEffect="non-scaling-stroke"/></>}
          </svg>
          {chartPeriod==="daily" ? <>
          <div className="desk-chart-labels" aria-hidden="true" style={{gridTemplateColumns:"repeat("+periods.filter((_,i)=>i===0||(i+1)%5===0||i===periods.length-1).length+",minmax(0,1fr))"}}>
            {periods.filter((_,i)=>i===0||(i+1)%5===0||i===periods.length-1).map(p=><div key={p.label}><span>{p.label}</span></div>)}
          </div>
          <details><summary>مبلغ هر روز (ریال)</summary><div style={{maxHeight:"12rem",overflow:"auto"}}><table><thead><tr><th>روز</th><th>مبلغ</th></tr></thead><tbody>
            {periods.map(p=><tr key={p.label}><td>{p.label}</td><td>{p.amount===null?"دریافت ناموفق":money(p.amount)}</td></tr>)}
          </tbody></table></div></details>
        </> : <div className="desk-chart-labels">{periods.map(p=><div key={p.label}><span>{p.label}</span><b>{money(p.amount)}</b></div>)}</div>}
        </div>}
      </section>

      </div>
      <div className="desk-stack desk-left">      {canAp&&<section className="desk-card desk-agenda">
        <header><h3><CalendarDays size={17}/> {day===today?'نوبت‌های امروز':'نوبت‌های روز انتخابی'}</h3></header>
        <button type="button" className="desk-date" aria-expanded={calendar} onClick={()=>setCalendar(v=>!v)}><CalendarDays size={15}/><bdi>{dateLabel(day)}</bdi><span>تقویم</span></button>
        {calendar&&<AppointmentMonthCalendar value={day} onChange={d=>{setDay(d);setCalendar(false);}}/>}
        {dailyStatus==='loading'&&<p role="status" className="desk-empty">در حال دریافت نوبت‌ها…</p>}
        {dailyStatus==='error'&&<p role="alert" className="desk-empty">دریافت نوبت‌ها انجام نشد.</p>}
        {dailyStatus==='ready'&&(!rows.length?<p className="desk-empty">برای این روز نوبتی ثبت نشده.</p>:<ul className="desk-agenda-list">
          {rows.map(row=><li key={row.id}><bdi>{toPersianDigits(row.start_time.slice(0,5))}</bdi>
            <div><strong>{row.patient_id ? patientNames.get(row.patient_id) ?? 'بیمار دارای پرونده' : [row.temporary_patient_info.first_name,row.temporary_patient_info.last_name].filter(Boolean).join(' ')||'مراجع جدید'}</strong>
            <small>{row.doctor?.full_name || labels[row.status]}</small></div></li>)}
        </ul>)}
        <button type="button" className="desk-button desk-primary" onClick={()=>navigation.setActiveModule('appointments',(canNewAppointment?'new-day:':'day:')+day)}>{canNewAppointment?'ثبت نوبت جدید':'مشاهدهٔ برنامهٔ نوبت‌ها'}{canNewAppointment?<Plus size={16}/>:<ArrowLeft size={16}/>}</button>
      </section>}


      </div>
    </div>
    <div className="desk-bottom">
      {canInsurance&&<section className="desk-card desk-insurance"><header><h3><ShieldCheck size={17}/> وضعیت بیمه و ارجاع</h3></header>
        {insurance?<div className="desk-donut-row"><div className="desk-donut" style={{'--done':(insurance.total?100*insurance.paid/insurance.total:0)+'%'} as React.CSSProperties}><span><b>{insurance.total?toPersianDigits(Math.round(100*insurance.paid/insurance.total))+'٪':'—'}</b><small>تسویه‌شده</small></span></div>
          <dl><div><dt>کل دسته‌ها</dt><dd>{toPersianDigits(insurance.total)}</dd></div><div><dt>تسویه‌شده</dt><dd>{toPersianDigits(insurance.paid)}</dd></div><div><dt>ارسال‌شده</dt><dd>{toPersianDigits(insurance.submitted)}</dd></div></dl></div>:<p className="desk-empty">خلاصهٔ بیمه در دسترس نیست.</p>}
      </section>}
      {canLab&&<section className="desk-card desk-lab"><header><h3><FlaskConical size={17}/> لابراتوار (آخرین سفارش‌ها)</h3><button type="button" className="desk-text" onClick={()=>navigation.setActiveModule('laboratory')}>مشاهدهٔ بخش <ArrowLeft size={14}/></button></header>
        <div className="desk-table"><table><thead><tr><th>کار</th><th>وضعیت</th><th>زمان تحویل</th></tr></thead><tbody>
          {(lab??[]).map(order=><tr key={order.id}><td>{order.work_description}</td><td>{order.status==='received'?'دریافت‌شده':order.status==='cancelled'?'لغوشده':order.is_overdue?'دیرکرد':'ارسال‌شده'}</td><td>{dateLabel(order.expected_on)}</td></tr>)}
          {!lab?.length&&<tr><td className="desk-empty" colSpan={3}>{lab?'سفارشی ثبت نشده.':'فهرست سفارش‌ها در دسترس نیست.'}</td></tr>}
        </tbody></table></div>
      </section>}
      {canPatients&&<section className="desk-card desk-activity"><header><h3><Activity size={17}/> ثبت‌های اخیر پرونده</h3></header>
        <ul className="desk-agenda-list">{(patients?.results??[]).slice(0,3).map(row=><li key={row.id}><bdi>{dateLabel(row.created_at)}</bdi><div><strong>{row.first_name} {row.last_name}</strong><small>پروندهٔ {toPersianDigits(String(row.file_number))}</small></div></li>)}</ul>
        {!patients?.results.length&&<p className="desk-empty">ثبت تازه‌ای برای نمایش نیست.</p>}
      </section>}
    </div>
  </section>;
}
