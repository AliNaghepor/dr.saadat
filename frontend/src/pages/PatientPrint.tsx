import React, {useRef,useState} from 'react';
import {createPortal, flushSync} from 'react-dom';
import {apiRequest, formatApiError} from '../api/client';
import type {ClinicProfile} from '../api/settings';
import {toPersianDigits} from '../utils/jalali';

const titles={patient:'مشخصات بیمار',payment:'رسید پرداخت',zero_receipt:'رسید صفر',appointment:'برگه نوبت',referral:'معرفی‌نامه بیمه'};
type Sheet={clinic:ClinicProfile;rows:Record<string,string>};

export function PatientPrint({patientId,kind,id}:{patientId:string;kind:keyof typeof titles;id?:string}){
  const [sheet,setSheet]=useState<Sheet|null>(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const printing=useRef(false);
  async function print(){
    if(printing.current)return;
    printing.current=true;
    setBusy(true);setError('');
    try{
      const params=new URLSearchParams({kind,...(id?{id}:{})});
      let data=await apiRequest<Sheet>('api/v1/patients/'+encodeURIComponent(patientId)+'/print/?'+params);
      if(data.clinic.logo){
        const logo=new Image();logo.src=data.clinic.logo;
        try{await logo.decode();}catch{data={...data,clinic:{...data.clinic,logo:''}};}
      }
      await document.fonts.ready;
      flushSync(()=>setSheet(data));
      window.print();
    }catch(cause){setError(formatApiError(cause,'آماده‌سازی چاپ ناموفق بود.'));}
    finally{printing.current=false;setSheet(null);setBusy(false);}
  }
  return <><button className="rounded-lg border px-3 py-2 text-sm" disabled={busy} onClick={()=>void print()}>{busy?'در حال آماده‌سازی…':kind==='patient'?'چاپ پرونده':'چاپ'}</button>
    {error&&<span className="block text-sm" role="alert">{error}</span>}
    {sheet&&createPortal(<article className={kind==='payment'?'patient-print patient-payment-print':'patient-print'} data-print-active="true" dir="rtl">
      <header className="flex items-center gap-4 border-b pb-4">
        {sheet.clinic.logo?<img alt="لوگوی مطب" className="size-20 object-contain" src={sheet.clinic.logo}/>:<svg width="56" height="56" viewBox="0 0 24 24" fill="none" stroke="currentColor"><path d="M12 2C7.5 2 4 4.5 4 8c0 3 1.5 6 2.5 9 1 3 2 5 3.5 5 1.5 0 1.5-3 2-5 .5 2 .5 5 2 5 1.5 0 2.5-2 3.5-5 1-3 2.5-6 2.5-9 0-3.5-3.5-6-8-6z"/></svg>}
        <div><h1 className="text-xl font-bold">{sheet.clinic.name}</h1>{sheet.clinic.responsible_doctor_name}</div>
      </header>
      <h2 className="my-6 text-lg font-bold">{titles[kind]}</h2>
      <dl>{Object.entries(sheet.rows).map(([label,value])=><div key={label} className="flex gap-4 py-3 border-b"><dt className="w-40">{label}</dt><dd dir="auto">{toPersianDigits(value||'—')}</dd></div>)}</dl>
      <footer className="mt-8">{sheet.clinic.address} <bdi>{sheet.clinic.phone_number}</bdi></footer>
    </article>,document.body)}
  </>;
}
