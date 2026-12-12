import { useEffect, useState } from 'react';
import DashboardLayout, { type DashboardCard, type DashboardPeriod, type DashboardReport } from '../../shared/DashboardLayout.jsx';
import { apiRequest } from '../api/client';
import { useClinic } from '../context/ClinicContext';
import { useClinicNavigationOptional } from '../context/ClinicNavigationContext';
import { canAccessClinicModule } from '../utils/authorization';
import { getCurrentJalaliDate, JALALI_MONTH_NAMES, toEnglishDigits, toPersianDigits } from '../utils/jalali';
import { jalaliDateIso, jalaliDateLabel } from '../utils/jalaliDateIso';
import './management-dashboard-live.css';

type PeriodKey = 'week' | 'month' | 'quarter';
type DashboardResponse = {
  patient:number; insurance:number|null;
  series:{patient:Record<string,number>;insurance:Record<string,number>};
  doctors:DashboardReport['doctors']; treatments:{count:number;rows:DashboardReport['treatments']}|null;
  cards:Record<string,Record<string,number>>; snapshots:Record<string,number>;
};
const options = {week:'۷ روز',month:'این ماه',quarter:'این فصل'} as const;
function range(key:PeriodKey, mode:'daily'|'weekly', today:string) {
  const end = jalaliDateIso(today);
  const [year,month] = toEnglishDigits(today).split('/').map(Number);
  const startOfQuarter = Math.floor((month-1)/3)*3+1;
  const cursor = new Date(end+'T00:00:00Z');
  cursor.setUTCDate(cursor.getUTCDate()-6);
  const start = key==='week' ? cursor.toISOString().slice(0,10) :
    jalaliDateIso([year,key==='month'?month:startOfQuarter,1].join('/'));
  const days:string[] = [];
  for (const date=new Date(start+'T00:00:00Z');date.toISOString().slice(0,10)<=end;date.setUTCDate(date.getUTCDate()+1)) {
    days.push(date.toISOString().slice(0,10));
  }
  const buckets = new Map<string,string[]>();
  days.forEach((day,index)=>{
    const jalali = jalaliDateLabel(day);
    const label = key==='quarter' ? JALALI_MONTH_NAMES[Number(jalali.split('/')[1])-1] :
      key==='month'&&mode==='weekly' ? 'هفتهٔ '+toPersianDigits(Math.min(4,Math.floor(index/7)+1)) :
        key==='week' ? toPersianDigits(jalali.slice(5)) : toPersianDigits(Number(jalali.slice(-2)));
    buckets.set(label,[...(buckets.get(label)??[]),day]);
  });
  return {start,end,buckets, caption:toPersianDigits(jalaliDateLabel(start)+' تا '+jalaliDateLabel(end))};
}
const cardMeta: {id:string;name:string;group:string;route:[number,number];metrics:[string,string][];snapshot?:[string,string]}[] = [
  {id:'patients',name:'پرونده بیماران',group:'clinical',route:[1,0],metrics:[['new','پروندهٔ جدید'],['treated','بیمار دارای درمان']]},
  {id:'appointments',name:'نوبت‌دهی',group:'clinical',route:[2,0],metrics:[['total','کل نوبت‌ها'],['attended','مراجعه‌کرده'],['cancelled','لغوشده'],['no_show','عدم مراجعه']]},
  {id:'payments',name:'پرداخت و اقساط',group:'finance',route:[5,4],metrics:[['receipts','دریافتی بیمار (ریال)'],['count','اقساط دارای پرداخت'],['amount','مبلغ تخصیص‌یافته به اقساط (ریال)']],snapshot:['installments_today','اقساط سررسید امروز']},
  {id:'insurance',name:'بیمه و تعرفه',group:'finance',route:[6,1],metrics:[['batches','دستهٔ ارسالی'],['claimed','مبلغ ارسالی (ریال)'],['rejected','کسورات دسته‌های ارسالی (ریال)'],['received','وصول بیمه (ریال)']]},
  {id:'accounting',name:'حسابداری',group:'finance',route:[7,1],metrics:[['gross','هزینه‌های ثبت‌شده پیش از برگشت (ریال)'],['count','تعداد اسناد هزینه']],snapshot:['receivables','مطالبات بیمار (ریال)']},
  {id:'payment_mix',name:'تفکیک دریافتی‌ها',group:'finance',route:[10,6],metrics:[['card','کارت‌خوان (ریال)'],['bank','واریز بانکی (ریال)'],['cash','نقدی (ریال)'],['salary','از حقوق (ریال)'],['unclassified','دریافتی بدون روش ثبت‌شده (ریال)'],['discounts','تخفیف‌ها (ریال)']]},
  {id:'organization',name:'اقساط سازمان‌ها',group:'finance',route:[7,6],metrics:[['count','اقساط تسویه‌نشده با سررسید در بازه'],['amount','ماندهٔ اقساط (ریال)']]},
  {id:'staff',name:'پرسنل و شیفت‌ها',group:'operations',route:[8,0],metrics:[['count','شیفت ثبت‌شده'],['absent','غیبت ثبت‌شده']],snapshot:['payroll_open','فیش تسویه‌نشده']},
  {id:'inventory',name:'انبار',group:'operations',route:[9,1],metrics:[['incoming','گردش ثبت‌شدهٔ ورود'],['outgoing','گردش ثبت‌شدهٔ خروج']],snapshot:['low_stock','اقلام زیر حداقل موجودی']},
  {id:'lab',name:'لابراتوار',group:'operations',route:[4,0],metrics:[['sent','کار ارسال‌شده'],['received','کار دریافت‌شده']],snapshot:['lab_overdue','کار دارای دیرکرد']},
  {id:'documents',name:'اسناد و پیوست‌ها',group:'operations',route:[11,0],metrics:[['uploads','پیوست‌های بارگذاری‌شده']]},
  {id:'audit',name:'ممیزی',group:'operations',route:[12,9],metrics:[['events','رویدادهای ثبت‌شده']]},
];
function reports(data:DashboardResponse):DashboardReport {
  const cards = cardMeta.flatMap((card,icon):DashboardCard[]=>{
    const values = data.cards[card.id];
    if (!values) return [];
    const key = card.snapshot?.[0];
    const value = key ? data.snapshots[key] : undefined;
    return [{ name:card.name,group:card.group,route:card.route,icon,
      metrics:card.metrics.flatMap(([id,label])=>values[id]==null?[]:[{label,value:values[id]}]),
      snapshot:card.snapshot && value!=null ? [card.snapshot[1],value] : undefined }];
  });
  return {cards,doctors:data.doctors,treatments:data.treatments?.rows??null,count:data.treatments?.count??0};
}

const modules = ['dashboard','patients','appointments','treatments','laboratory','payments','insurance','accounting','staff','inventory','reports','documents','settings'];
export function ApiManagementDashboard(){
  const { currentUser } = useClinic();
  const navigation = useClinicNavigationOptional();
  const [periodKey,setPeriod] = useState<PeriodKey>('week');
  const [chartMode,setChartMode] = useState<'daily'|'weekly'>('weekly');
  const [theme,setTheme] = useState<'royal'|'midnight'>('royal');
  const [refresh,setRefresh] = useState(0);
  const [resolved,setResolved] = useState<{key:string;data:DashboardResponse|null}|null>(null);
  const today = getCurrentJalaliDate();
  const {start,end,buckets,caption} = range(periodKey,chartMode,today);
  const enabled = currentUser?.role !== 'receptionist' && !!currentUser?.apiPermissionCodes?.includes('finance.reports');
  const actor = currentUser?.id;
  const requestKey = [actor,start,end,periodKey,refresh].join(':');
  useEffect(()=>{
    if (!enabled) return;
    let active = true;
    const params = new URLSearchParams({date_from:start,date_to:end});
    void apiRequest<DashboardResponse>('api/v1/finance/reports/dashboard/?'+params).then(
      data=>{if(active)setResolved({key:requestKey,data});},
      ()=>{if(active)setResolved({key:requestKey,data:null});},
    );
    return ()=>{active=false;};
  },[enabled,start,end,requestKey]);
  if(!enabled)return <p role="alert">مجوز مشاهدهٔ داشبورد مدیریتی برای این حساب فعال نیست.</p>;
  const current = resolved?.key===requestKey ? resolved : null;
  const data = current?.data;
  const values = (source?:Record<string,number>)=>[...buckets.values()].map(days=>days.reduce((sum,day)=>sum+(source?.[day]??0),0));
  const period:DashboardPeriod = {id:periodKey+':'+chartMode,caption,labels:[...buckets.keys()],
    patient:values(data?.series.patient),insurance:values(data?.series.insurance),hasInsurance:data?.insurance!=null};
  function go(route:number, tab=0){
    let module=modules[route];
    let panel:string|undefined;
    if(route===10)panel=tab===1?'doctor':tab===6?'payments':undefined;
    if(route===5&&tab===4){module='accounting';panel='installments';}
    if(route===7&&tab===0)panel='debtors';
    if(route===7&&tab===6){module='reports';panel='organizations';}
    if(module && canAccessClinicModule(currentUser,module))navigation?.setActiveModule(module,panel);
  }
  return <section className="md-live" data-dashboard-theme={theme} dir="rtl" aria-label="داشبورد مدیریتی">
    <div className="md-live-head">
      <h2>داشبورد مدیریتی</h2>
      <div className="md-theme-switch">
        <button type="button" aria-pressed={theme==='royal'} onClick={()=>setTheme('royal')}>بنفش سلطنتی</button>
        <button type="button" aria-pressed={theme==='midnight'} onClick={()=>setTheme('midnight')}>تیره</button>
        <button type="button" onClick={()=>setRefresh(r=>r+1)}>تازه‌سازی</button>
      </div>
    </div>
    <DashboardLayout go={go} period={period} patient={data?.patient??null} insurance={data?.insurance??null}
      report={data?reports(data):null} snapshots={data?.snapshots??{}}
      status={!current?'در حال دریافت آمار از سرور…':!data?'دریافت گزارش از سرور ناموفق بود. دوباره تازه‌سازی کنید.':undefined} error={!!current&&!data}
      controls={<>{Object.entries(options).map(([id,label])=><button type="button" key={id} aria-pressed={id===periodKey} onClick={()=>setPeriod(id as PeriodKey)}>{label}</button>)}
        {periodKey==='month'&&<select aria-label="نمای نمودار ماهانه" value={chartMode} onChange={event=>setChartMode(event.target.value==='daily'?'daily':'weekly')}><option value="weekly">هفتگی</option><option value="daily">روزانه</option></select>}</>} />
  </section>;
}
