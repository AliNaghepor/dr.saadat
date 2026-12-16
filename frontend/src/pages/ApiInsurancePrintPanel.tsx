import React, { useEffect, useId, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Printer, X } from 'lucide-react';
import type { ApiInsuranceClaimBatch, ApiInsuranceClaimLine } from '../api/insurance';
import type { ApiPatient } from '../api/patients';
import { toEnglishDigits, toPersianDigits } from '../utils/jalali';
import { jalaliDateLabel } from '../utils/jalaliDateIso';
import { InsuranceKeshavarziForm } from './InsuranceKeshavarziForm';
import { InsuranceTejaratForm } from './InsuranceTejaratForm';

export type ApiInsurancePrintReferral = {
  referral_number?: string; number?: string; issued_on?: string | null;
  admission_on?: string | null; discharge_on?: string | null; doctor_name?: string | null;
  franchise_percent?: string | number | null; insurance_card_number?: string | null;
  primary_insured_name?: string | null; policyholder_name?: string | null;
  coverage_limit_rial?: string | number | null;
};
type PrintPatient = Pick<ApiPatient,'id'|'first_name'|'last_name'|'file_number'|'national_id'|'mobile'|'landline'>;
export type ApiInsurancePrintPanelProps = {
  batches: readonly ApiInsuranceClaimBatch[];
  referralId?: string;
  batchId?: string;
  mode?: 'history' | 'batch' | 'patient';
  patientsById?: Readonly<Record<string, PrintPatient>>;
  referralsById?: Readonly<Record<string, ApiInsurancePrintReferral>>;
  clinicName?: string;
  clinicLogo?: string;
  onClose: () => void;
};
type PrintableValue = string | number | null | undefined;
type Values = Record<string, PrintableValue>;
type SourceForm = 'bank' | 'tejarat';
type PrintLine = {
  id: string; date: string; service: string; tooth: string; treatmentPrice?: number;
  contractPrice?: number; insurance?: number; patientShare?: number;
  primaryShare?: number; paidByPatient?: number;
};
type Group = {
  key: string; batch: ApiInsuranceClaimBatch; referralId: string; number: string; patientId: string;
  patientName: string; fileNumber: string; doctor: string; admission: string; discharge: string;
  franchise: string; nationalId: string; mobile: string; telephone: string; medicalLicense: string;
  primaryInsured: string; policyholder: string; card: string; coverageCap?: number;
  lines: PrintLine[];
};
const blank = (v: PrintableValue) => v == null || String(v).trim() === '';
const string = (v: unknown) => typeof v === 'string' || typeof v === 'number' ? String(v).trim() : '';
const first = (...values: unknown[]): string => values.map(string).find(Boolean) ?? '';
const persian = (v: PrintableValue) => blank(v) ? '' : toPersianDigits(String(v));
const money = new Intl.NumberFormat('fa-IR', { maximumFractionDigits: 0 });
const pageTitles = {
  history: 'گزارش تاریخچهٔ ارسال‌ها', batch: 'فرم این ارسال', patient: 'ریز خدمات معرفی‌نامه',
};
const statusTitle: Record<string, string> = {
  submitted: 'ارسال‌شده', partially_reviewed: 'بررسی ناقص', reviewed: 'بررسی‌شده',
  partially_paid: 'پرداخت ناقص', paid: 'تسویه‌شده',
};
const filled = (actual: PrintableValue, manual: PrintableValue) => blank(actual) ? manual : actual;
const stripped = (v: string) => toEnglishDigits(v).replace(/[٠-٩]/g, c => String(c.charCodeAt(0)-1632));
function rial(v: unknown): number | undefined {
  const cleaned = stripped(string(v)).replace(/[,٬،\s]/g, '');
  if (!/^\d+(?:\.0+)?$/.test(cleaned)) return undefined;
  const n = Number(cleaned);
  return Number.isSafeInteger(n) && n >= 0 ? n : undefined;
}
function total<T>(rows: readonly T[], get: (r: T) => number | undefined): number | undefined {
  const results = rows.map(get);
  if (!results.length || results.some(n => n === undefined)) return undefined;
  const n = results.reduce<number>((sum, v) => sum + (v ?? 0), 0);
  return Number.isSafeInteger(n) ? n : undefined;
}
const fmt = (v: unknown) => { const n = rial(v); return n == null ? '' : money.format(n); };
function jalali(value: unknown): string {
  const date = stripped(string(value));
  if (/^\d{4}-\d{2}-\d{2}$/.test(date)) {
    const checked = new Date(date + 'T00:00:00Z');
    if (!Number.isNaN(checked.getTime()) && checked.toISOString().slice(0, 10) === date) {
      return persian(jalaliDateLabel(date));
    }
  }
  const m = /^(\d{4})[./](\d{1,2})[./](\d{1,2})$/.exec(date);
  if (m && Number(m[2]) >= 1 && Number(m[2]) <= 12 && Number(m[3]) >= 1 && Number(m[3]) <= 31) {
    return persian([m[1], m[2].padStart(2, '0'), m[3].padStart(2, '0')].join('/'));
  }
  return '';
}
function localIso(value: string) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '';
  const parts = new Intl.DateTimeFormat('en-CA', {timeZone:'Asia/Tehran', year:'numeric', month:'2-digit', day:'2-digit'}).formatToParts(date);
  return ['year', 'month', 'day'].map(k => parts.find(x => x.type === k)?.value ?? '').join('-');
}
const sentDate = (b: ApiInsuranceClaimBatch) => jalali(b.sent_on || localIso(b.submitted_at));
function franchise(v: unknown) {
  const s = stripped(string(v)).replace('٫', '.').replace(/[٪%]$/, '');
  return /^\d{1,3}(?:\.\d{1,2})?$/.test(s) && Number(s) <= 100 ? persian(s.replace('.', '٫')) + '٪' : '';
}
const chunks = <T,>(rows: readonly T[], count: number) => Array.from({length: Math.ceil(rows.length/count)}, (_, i) => rows.slice(i*count, (i+1)*count));
const unique = (values: string[]) => {const options = [...new Set(values.filter(Boolean))]; return options.length > 1 ? 'متغیر' : options[0] ?? ''; };
const record = (v: unknown): Record<string, unknown> => v && typeof v === 'object' && !Array.isArray(v) ? v as Record<string, unknown> : {};
function normalizeInsurer(name: string): SourceForm | null {
  const normalized = name.normalize('NFKC').replaceAll('ك','ک').replaceAll('ي','ی')
    .replace(/[\s\u200c\u200e\u200f]+/g,'').replace(/^(شرکتبیمه|بیمه)/,'');
  if (normalized === 'بانککشاورزی') return 'bank';
  if (normalized === 'تجارتنو') return 'tejarat';
  return null;
}
function groupClaims(batches: readonly ApiInsuranceClaimBatch[], p: ApiInsurancePrintPanelProps['patientsById'], refs: ApiInsurancePrintPanelProps['referralsById'], referralId?: string, onlyBatch?: string): Group[] {
  const groups = new Map<string, {batch: ApiInsuranceClaimBatch; lines: ApiInsuranceClaimLine[]}>();
  for (const batch of batches) {
    if (onlyBatch && batch.id !== onlyBatch) continue;
    for (const line of batch.lines) {
      if (referralId && line.referral_id !== referralId) continue;
      const key = JSON.stringify([batch.id, line.patient_id, line.referral_id || line.id]);
      if (!groups.has(key)) groups.set(key, {batch, lines: []});
      groups.get(key)!.lines.push(line);
    }
  }
  return [...groups.entries()].map(([key,{batch,lines}]) => {
    const l = lines[0];
    const raw = record(l);
    const snap = record(l.service_snapshot);
    const embedded = record(raw.patient ?? snap.patient ?? raw.patient_print);
    const patient = p?.[l.patient_id];
    const ref = refs?.[l.referral_id];
    const embeddedRef = record(raw.referral ?? snap.referral ?? raw.referral_print);
    const name = patient && [patient.first_name, patient.last_name].filter(Boolean).join(' ');
    const embeddedName = [string(embedded.first_name),string(embedded.last_name)].filter(Boolean).join(' ');
    return {
      key, batch, referralId:l.referral_id, number:first(l.referral_number,ref?.referral_number,ref?.number), patientId:l.patient_id,
      patientName:first(name,raw.patient_name,embedded.full_name,embeddedName,snap.patient_name),
      fileNumber:first(patient?.file_number,raw.file_number,raw.patient_file_number,embedded.file_number,snap.file_number),
      doctor:unique(lines.map(line=>first(record(line).doctor_name,record(line.service_snapshot).doctor_name,
        record(line.service_snapshot).treating_doctor_name,ref?.doctor_name,embeddedRef.doctor_name))),
      admission:jalali(first(ref?.admission_on,ref?.issued_on,raw.referral_issued_on,embeddedRef.admission_on,embeddedRef.issued_on,snap.referral_issued_on)),
      discharge:jalali(first(ref?.discharge_on,raw.discharge_on,embeddedRef.discharge_on,snap.discharge_on)),
      franchise:unique(lines.map(line=>franchise(first(record(line.service_snapshot).franchise_percent,record(line).franchise_percent,ref?.franchise_percent,embeddedRef.franchise_percent)))),
      nationalId:first(patient?.national_id,embedded.national_id,raw.patient_national_id),
      mobile:first(patient?.mobile,embedded.mobile,raw.patient_mobile),
      telephone:first(patient?.landline,embedded.landline,raw.patient_landline),
      medicalLicense:first(raw.medical_license,snap.medical_license),
      primaryInsured:first(ref?.primary_insured_name,embeddedRef.primary_insured_name),
      policyholder:first(ref?.policyholder_name,embeddedRef.policyholder_name),
      card:first(ref?.insurance_card_number,embeddedRef.insurance_card_number),
      coverageCap:rial(first(ref?.coverage_limit_rial,embeddedRef.coverage_limit_rial)),
      lines:lines.map(line=>{
        const ss = line.service_snapshot;
        const values = record(ss);
        return {
          id:line.id, date:jalali(line.treatment_date), service:first(ss.treatment_name, ss.claim_service_name, ss.treatment_code, ss.claim_service_code),
          tooth:unique((ss.teeth ?? []).map(tooth=>persian(tooth.fdi_code))),
          treatmentPrice:rial(ss.treatment_price_rial), contractPrice:rial(ss.claim_service_price_rial),
          insurance:rial(line.claimed_amount_rial), patientShare:rial(values.patient_share_rial),
          primaryShare:rial(values.primary_insurance_share_rial), paidByPatient:rial(values.paid_by_patient_rial),
        };
      }),
    };
  });
}
const titles = ['ردیف','نام پزشک','نام و نام خانوادگی','شماره معرفی‌نامه','تاریخ پذیرش','تاریخ ترخیص','مبلغ کل','درصد / فرانشیز','سهم بیمه'];
function BatchSheet({batch,groups,clinicName,manual}: {batch:ApiInsuranceClaimBatch;groups:Group[];clinicName:string;manual:Record<string, Values>}) {
  const pages = chunks(groups, 10);
  return <>{pages.map((page, index)=><section className="aip-paper aip-physical-page" key={index}>
    <h2>آمار صورتحساب‌های ارسال‌شدهٔ بیمه‌ها ـ {clinicName}</h2><p>صفحهٔ {persian(index+1)} از {persian(pages.length)} · {batch.insurer_name} · <bdi>{batch.batch_number}</bdi></p>
    <table aria-label="فرم آمار صورتحساب‌های ارسال‌شده">
      <colgroup>{[4,11,15,12,12,12,12,10,12].map((w,i)=><col key={i} style={{width:w+'%'}}/>)}</colgroup>
      <thead><tr>{titles.map(title=><th key={title} scope="col">{title}</th>)}</tr></thead>
      <tbody>{Array.from({length:10},(_,i)=>{
        const g=page[i];
        const values=g?[persian(index*10+i+1),g.doctor,g.patientName,persian(g.number),
          g.admission||jalali(manual[g.key]?.admission),g.discharge||jalali(manual[g.key]?.discharge),
          fmt(total(g.lines,x=>x.treatmentPrice)),g.franchise,fmt(total(g.lines,x=>x.insurance))]:Array<string>(9).fill('');
        return <tr key={g?.key ?? i}>{values.map((v,j)=><td key={j} className={j===4||j===5?'aip-date':undefined}><bdi dir={j===4||j===5?'ltr':undefined}>{v}</bdi></td>)}</tr>;
      })}</tbody>
    </table>
  </section>)}</>;
}
function HistorySheet({batches,groups,clinicName}: {batches:readonly ApiInsuranceClaimBatch[];groups:Group[];clinicName:string}) {
  return <section className="aip-paper"><h2>گزارش تفصیلی تاریخچهٔ ارسال‌های بیمه</h2><p>{clinicName}</p>
   <p>{persian(batches.length)} بسته · {persian(new Set(groups.map(g=>g.patientId).filter(Boolean)).size)} بیمار · {persian(groups.length)} معرفی‌نامه · {persian(groups.reduce((sum,g)=>sum+g.lines.length,0))} خدمت</p>
   <p>جمع کل خدمات: {fmt(total(groups.flatMap(g=>g.lines),x=>x.treatmentPrice))||'—'} ریال · جمع سهم بیمهٔ ارسالی: {fmt(total(batches,b=>rial(b.claimed_total_rial)))||'—'} ریال</p>
   {batches.map(b=><div key={b.id} className="aip-history-section">
    <h3><bdi>{b.batch_number}</bdi> · {b.insurer_name}</h3>
    <p>ارسال: <bdi dir="ltr">{sentDate(b)||'—'}</bdi> · تحویل مدارک: <bdi dir="ltr">{jalali(b.documents_delivered_on)||'—'}</bdi> · {statusTitle[b.status]||'—'} · کسورات: {fmt(total(b.lines,x=>rial(x.rejected_amount_rial)))||'—'} ریال</p>
    {b.submitted_by_name&&<p>ثبت‌کنندهٔ ارسال: {b.submitted_by_name}</p>}
    {b.note&&<p>توضیحات: {b.note}</p>}
    <table aria-label={'معرفی‌نامه‌های '+b.batch_number}>
      <thead><tr>{['پرونده','نام بیمار','معرفی‌نامه','پزشک','تعداد خدمات','مبلغ کل (ریال)','سهم بیمه (ریال)'].map(t=><th key={t} scope="col">{t}</th>)}</tr></thead>
      <tbody>{groups.filter(g=>g.batch.id===b.id).map(g=><tr key={g.key}>
       <td>{persian(g.fileNumber)}</td><td>{g.patientName}</td><td><bdi>{persian(g.number)}</bdi></td><td>{g.doctor}</td><td>{persian(g.lines.length)}</td>
       <td>{fmt(total(g.lines,x=>x.treatmentPrice))}</td><td>{fmt(total(g.lines,x=>x.insurance))}</td>
      </tr>)}</tbody>
    </table>
   </div>)}
  </section>;
}
const units=['','یک','دو','سه','چهار','پنج','شش','هفت','هشت','نه'];
const teens=['ده','یازده','دوازده','سیزده','چهارده','پانزده','شانزده','هفده','هجده','نوزده'];
const dozens=['','','بیست','سی','چهل','پنجاه','شصت','هفتاد','هشتاد','نود'];
const hundreds=['','صد','دویست','سیصد','چهارصد','پانصد','ششصد','هفتصد','هشتصد','نهصد'];
function amountInWords(value: unknown) {
  let n=rial(value);
  if(n===undefined)return '';
  if(n===0)return 'صفر ریال';
  const suffix=['','هزار','میلیون','میلیارد','تریلیون','کوادریلیون'];
  const pieces=[];
  for(let i=0;n>0;i++,n=Math.floor(n/1000)){
    const group=n%1000;if(!group)continue;
    const rest=group%100;
    const phrase=[hundreds[Math.floor(group/100)],rest>=10&&rest<=19?teens[rest-10]:
      [dozens[Math.floor(rest/10)],units[rest%10]].filter(Boolean).join(' و ')].filter(Boolean).join(' و ');
    pieces.unshift([phrase,suffix[i]].filter(Boolean).join(' '));
  }
  return pieces.join(' و ')+' ریال';
}
type Field = {key:string; label:string; amount?:boolean; date?:boolean};
const field = (key: string, label: string, options: Omit<Field,'key'|'label'> = {}): Field => ({key,label,...options});
const headFields = {
  default: [field('name','نام و نام خانوادگی'),field('insured','نام بیمه‌شدهٔ اصلی'),field('nationalId','کد ملی بیمار'),
    field('policyholder','نام بیمه‌گذار'),field('cap','سقف پوشش',{amount:true}),field('tariffKind','نوع تعرفه'),field('telephone','شماره تماس بیمار'),
    field('franchise','فرانشیز'),field('number','شمارهٔ معرفی‌نامه'),field('clinicName','نام مرکز'),field('notes','توضیحات')],
  bank: [field('name','نام مراجعه‌کننده'),field('doctor','پزشک معالج'),field('license','شمارهٔ نظام پزشکی'),
    field('card','شمارهٔ کارت درمانی'),field('reportDate','تاریخ برگه',{date:true}),field('total','جمع هزینه',{amount:true}),field('totalWords','جمع مبلغ به حروف')],
  tejarat: [field('name','نام و نام خانوادگی بیمار'),field('nationalId','کد ملی بیمار'),
    field('landline','تلفن ثابت بیمار'),field('mobile','شماره همراه بیمار'),field('clinicName','نام مرکز درمانی'),
    field('number','شمارهٔ معرفی‌نامه'),field('franchise','فرانشیز قرارداد'),field('paidTotal','مجموع پرداختی',{amount:true}),field('approved','مجموع تأییدشده',{amount:true})],
};
const serviceBase = [field('date','تاریخ انجام خدمت',{date:true}),field('service','شرح خدمت')];
const serviceFields = {
  default:[...serviceBase,field('tooth','شمارهٔ دندان'),field('treatmentPrice','تعرفهٔ آزاد',{amount:true}),
    field('patientShare','سهم بیمار',{amount:true}),field('insurance','سهم بیمه‌گر',{amount:true})],
  bank:[...serviceBase,field('treatmentPrice','هزینهٔ درمان',{amount:true})],
  tejarat:[...serviceBase,field('contractPrice','هزینه بر مبنای تعرفهٔ قرارداد',{amount:true}),
    field('primaryShare','سهم بیمهٔ پایه',{amount:true}),field('insurance','سهم بیمهٔ تکمیلی',{amount:true}),
    field('paidByPatient','مبلغ پرداختی بیمار',{amount:true})],
};
function headerValues(g: Group, clinicName: string): Values {
  const hasReview=g.batch.lines.filter(line=>g.lines.some(l=>l.id===line.id))
    .every(line=>line.reviews.length>0 || ['approved','partially_approved','rejected','partially_paid','paid'].includes(line.status));
  return {name:g.patientName,nationalId:g.nationalId,cap:g.coverageCap,
    telephone:first(g.mobile,g.telephone),landline:g.telephone,mobile:g.mobile,franchise:g.franchise,number:g.number,clinicName,
    doctor:g.doctor==='متغیر'?'':g.doctor,license:g.medicalLicense,card:g.card,total:total(g.lines,l=>l.treatmentPrice),
    totalWords:amountInWords(total(g.lines,l=>l.treatmentPrice)),approved:hasReview?total(g.batch.lines.filter(line=>g.lines.some(l=>l.id===line.id)),l=>rial(l.approved_amount_rial)):undefined};
}
function overlayValues(actual: Values, manual?: Values): Values {
  return Object.fromEntries([...new Set([...Object.keys(actual), ...Object.keys(manual??{})])].map(k=>[k,filled(actual[k],manual?.[k])]));
}
const patientFields = (g:Group,clinicName:string,manual?:Values)=>overlayValues(headerValues(g,clinicName),manual);
function lineValues(l:PrintLine,manual?:Values):Values {
  return overlayValues({...l},manual);
}
function DefaultSheet({g,lines,header,clinicLogo}: {g:Group;lines:Values[];header:Values;clinicLogo:string}) {
  const sumPage=(key:string)=>fmt(total(lines,l=>rial(l[key])));
  return <section className="aip-paper aip-physical-page aip-default">
    <header className="aip-default-heading"><h2>فرم گزارش خدمات دندان‌پزشکی</h2>{clinicLogo&&<img src={clinicLogo} alt="لوگوی مطب"/>}</header>
    <div className="aip-default-meta">{headFields.default.filter(f=>f.key!=='notes').map(f=><div key={f.key}><strong>{f.label}: </strong><bdi>{f.amount?fmt(header[f.key]):persian(header[f.key])}</bdi></div>)}</div>
    <p>پس از تطبیق مشخصات با مدارک شناسایی معتبر، نسبت به پذیرش بیمار اقدام فرمایید.</p>
    <p>خدمات ارائه‌شده در جدول زیر درج شود و مدارک لازم همراه اسناد ارسال شود.</p>
    <table aria-label="ریز خدمات قابل چاپ"><thead><tr>{['ردیف','تاریخ انجام خدمات','شرح خدمات ارائه‌شده','شماره دندان','جمع تعرفه آزاد','سهم بیمار (فرانشیز)','سهم بیمه‌گر','امضای بیمار'].map(label=><th key={label} scope="col">{label}</th>)}</tr></thead>
      <tbody>{Array.from({length:8},(_,i)=>{const l=lines[i];return <tr key={i}>{(l?[persian(i+1),jalali(l.date),l.service,persian(l.tooth),fmt(l.treatmentPrice),fmt(l.patientShare),fmt(l.insurance),'']:Array(8).fill('')).map((v,j)=><td key={j} className={j===1?'aip-date':undefined}><bdi dir={j===1?'ltr':undefined}>{v}</bdi></td>)}</tr>})}</tbody>
      <tfoot><tr><th colSpan={4}>جمع کل (ریال)</th><td>{sumPage('treatmentPrice')}</td><td>{sumPage('patientShare')}</td><td>{sumPage('insurance')}</td><td/></tr></tfoot>
    </table>
    <div className="aip-default-notes"><strong>توضیحات: {header.notes}</strong><p>مبلغ مورد تأیید کارشناس بیمه‌گر: ……………</p><p>مهر و امضای کارشناس</p></div>
    <p>{g.batch.insurer_name}</p>
  </section>;
}
function PatientSheet({groups,clinicName,clinicLogo,manual,serviceManual,kind}: {groups:Group[];clinicName:string;clinicLogo:string;manual:Record<string,Values>;serviceManual:Record<string,Values>;kind:SourceForm|null}) {
  return <>{groups.flatMap(g=>{
    const header=patientFields(g,clinicName,manual[g.key]);
    const pages=chunks(g.lines,kind==='tejarat'?15:8);
    return pages.map((page,i)=>{
      const key=g.key+':'+i;
      const lines=page.map(l=>lineValues(l,serviceManual[l.id]));
      if(kind==='tejarat')return <InsuranceTejaratForm key={key} header={{...header,
        franchise:header.franchise==='متغیر'?'متغیر':franchise(header.franchise),
      }} lines={lines.map(line=>({...line,date:jalali(line.date)}))}/>;
      if(kind==='bank'){
        const pageTotal=total(lines,line=>rial(line.treatmentPrice))??(pages.length===1?rial(header.total):undefined);
        return <InsuranceKeshavarziForm key={key} header={{...header,reportDate:jalali(header.reportDate),
          total:pageTotal,totalWords:amountInWords(pageTotal)||(pages.length===1?header.totalWords:undefined),
        }} lines={lines.map(line=>({...line,date:jalali(line.date)}))}/>;
      }
      return <DefaultSheet key={key} g={g} header={header} lines={lines} clinicLogo={clinicLogo}/>;
    });
  })}</>;
}
function MissingFields({list,actual,manual,onChange}: {list:Field[];actual:Values;manual?:Values;onChange:(k:string,v:string)=>void}) {
  return <>{list.filter(f=>blank(actual[f.key])).map(f=><label key={f.key}>{f.label}<input
    type="text" inputMode={f.amount||f.date?'numeric':undefined} maxLength={f.amount?21:f.date?10:180}
    placeholder={f.date?'۱۴۰۵/۰۱/۰۱':undefined} value={string(manual?.[f.key])}
    aria-invalid={Boolean(f.date&&manual?.[f.key]&&!jalali(manual[f.key]))}
    onChange={event=>{
      const v=event.target.value;
      if(f.amount&&v&&rial(v)===undefined)return;
      onChange(f.key,v);
    }}/></label>)}</>;
}
export function ApiInsurancePrintPanel(props: ApiInsurancePrintPanelProps) {
  const {batches,referralId,batchId,patientsById,referralsById,onClose}=props;
  const clinicName=props.clinicName?.trim()||'مطب دندان‌پزشکی دکتر سعادت';
  const candidate=props.clinicLogo??'';
  const clinicLogo=candidate.length<=2_000_000&&/^data:image\/(?:png|jpeg|webp);base64,[A-Za-z0-9+/]+={0,2}$/.test(candidate)?candidate:'';
  const baseMode=referralId?'patient':props.mode??(batches.length===1?'batch':'history');
  const [mode,setMode]=useState(baseMode);
  const [chosenBatch,selectBatch]=useState(batchId??batches[0]?.id??'');
  const [chosenKey,selectKey]=useState('');
  const [manual,setManual]=useState<Record<string,Values>>({});
  const [lineManual,setLineManual]=useState<Record<string,Values>>({});
  const [generic,setGeneric]=useState(false);
  const dialog=useRef<HTMLDialogElement>(null);
  const heading=useId();
  useEffect(()=>{
    const elt=dialog.current;
    if(elt&&!elt.open){
      if(typeof elt.showModal==='function')elt.showModal();else elt.setAttribute('open','');
    }
  },[]);
  const groups=useMemo(()=>groupClaims(batches,patientsById,referralsById,referralId,batchId),[batches,patientsById,referralsById,referralId,batchId]);
  const activeBatches=batchId?batches.filter(b=>b.id===batchId):batches;
  const activeBatch=activeBatches.find(b=>b.id===chosenBatch);
  const batchGroups=groups.filter(g=>g.batch.id===activeBatch?.id);
  const selectedGroups=referralId?groups:groups.filter(g=>g.key===chosenKey);
  const insurerKind=mode==='patient'?normalizeInsurer(selectedGroups[0]?.batch.insurer_name??''):null;
  const artworkKind=generic?null:insurerKind;
  const groupValue=(g:Group)=>headerValues(g,clinicName);
  const batchDateFields=[field('admission','تاریخ پذیرش',{date:true}),field('discharge','تاریخ ترخیص',{date:true})];
  const patientModeFields=headFields[artworkKind??'default'];
  const lineModeFields=serviceFields[artworkKind??'default'];
  const editGroup=(id:string,k:string,v:string)=>setManual(prev=>({...prev,[id]:{...prev[id],[k]:v}}));
  const editLine=(id:string,k:string,v:string)=>setLineManual(prev=>({...prev,[id]:{...prev[id],[k]:v}}));
  const hasInvalidDate=mode==='history'?false:(mode==='batch'?batchGroups:selectedGroups).some(g=>{
    const f=mode==='batch'?batchDateFields:patientModeFields;
    if(f.some(x=>x.date&&manual[g.key]?.[x.key]&&!jalali(manual[g.key][x.key])))return true;
    return mode==='patient'&&g.lines.some(l=>lineModeFields.some(x=>x.date&&lineManual[l.id]?.[x.key]&&!jalali(lineManual[l.id][x.key])));
  });
  const canRender=mode==='history'?Boolean(activeBatches.length):mode==='batch'?Boolean(activeBatch&&batchGroups.length):Boolean(selectedGroups.length);
  const landscape=mode!=='patient'||artworkKind==='tejarat';
  const margin=mode==='patient'&&artworkKind==='bank'?'7mm':landscape?'9mm 14mm':'12mm';
  const sheet=(printing=false)=>{
    if(!canRender)return null;
    const contents=mode==='history'?<HistorySheet batches={activeBatches} groups={groups} clinicName={clinicName}/>
      :mode==='batch'&&activeBatch?<BatchSheet batch={activeBatch} groups={batchGroups} clinicName={clinicName} manual={manual}/>
      :<PatientSheet groups={selectedGroups} clinicName={clinicName} clinicLogo={clinicLogo} manual={manual} serviceManual={lineManual} kind={artworkKind}/>;
    return <article className={printing?'aip-print-portal':'aip-sheet-screen'} dir="rtl" data-mode={mode}>
      {printing&&<style media="print">{'@page {size:A4 '+(landscape?'landscape':'portrait')+'; margin:'+margin+'}'}</style>}
      {contents}
    </article>;
  };
  return <><dialog ref={dialog} className="aip-dialog" aria-labelledby={heading} onCancel={event=>{event.preventDefault();onClose();}} dir="rtl">
    <header className="aip-dialog-header"><h2 id={heading}>{pageTitles[mode]}</h2><button type="button" onClick={onClose} aria-label="بستن"><X size={18}/></button></header>
    <div className="aip-tools">
      {!referralId&&<label>نوع برگه<select value={mode} onChange={event=>setMode(event.target.value as typeof mode)}>
        <option value="history">گزارش تاریخچهٔ ارسال‌ها</option><option value="batch">فرم یک ارسال</option><option value="patient">ریز خدمات معرفی‌نامه</option>
      </select></label>}
      {!referralId&&mode==='batch'&&<label>ارسال<select value={chosenBatch} onChange={event=>selectBatch(event.target.value)}>
        <option value="">انتخاب بسته</option>{activeBatches.map(b=><option key={b.id} value={b.id}>{b.batch_number} · {b.insurer_name}</option>)}
      </select></label>}
      {!referralId&&mode==='patient'&&<label>معرفی‌نامه<select value={chosenKey} onChange={event=>{selectKey(event.target.value);setGeneric(false);}}>
        <option value="">انتخاب معرفی‌نامه</option>{groups.map(g=><option key={g.key} value={g.key}>{persian(g.number)||'—'} · {g.patientName} · {g.batch.insurer_name} · {g.batch.batch_number}</option>)}
      </select></label>}
      {mode==='patient'&&insurerKind&&<label>قالب<select value={generic?'generic':'specific'} onChange={event=>setGeneric(event.target.value==='generic')}>
        <option value="specific">فرم اختصاصی بیمه</option><option value="generic">فرم پیش‌فرض</option>
      </select></label>}
      <button type="button" className="aip-main-action" disabled={!canRender||hasInvalidDate} onClick={()=>window.print()}><Printer size={16}/> چاپ برگه</button>
    </div>
    {mode!=='history'&&(mode==='batch'?batchGroups:selectedGroups).length>0&&<details className="aip-manual" key={mode}>
      <summary>تکمیل خانه‌های خالی فرم</summary><p>برای همین چاپ است؛ پرونده و اطلاعات بیمه را تغییر نمی‌دهد.</p>
      {(mode==='batch'?batchGroups:selectedGroups).map(g=>{
        const values=mode==='batch'?{admission:g.admission,discharge:g.discharge}:groupValue(g);
        const descriptors=mode==='batch'?batchDateFields:patientModeFields;
        const serviceLines=mode==='patient'?g.lines.filter(l=>lineModeFields.some(f=>blank((l as Values)[f.key]))):[];
        return <section key={g.key}><h3>{g.patientName} · معرفی‌نامه {persian(g.number)}</h3>
          <div className="aip-editor-grid"><MissingFields list={descriptors} actual={values} manual={manual[g.key]} onChange={(k,v)=>editGroup(g.key,k,v)}/></div>
          {serviceLines.map((l,i)=><div key={l.id}><h4>{l.service||'خدمت '+persian(i+1)}</h4><div className="aip-editor-grid">
            <MissingFields list={lineModeFields} actual={{...l}} manual={lineManual[l.id]} onChange={(k,v)=>editLine(l.id,k,v)}/>
          </div></div>)}
        </section>;
      })}</details>}
    {hasInvalidDate&&<p role="alert">تاریخ‌های واردشده را با ساختار سال/ماه/روز بررسی کنید.</p>}
    <div className="aip-scroll">{sheet()??<p role="status">برگهٔ قابل چاپ پیدا نشد.</p>}</div>
  </dialog>{canRender&&!hasInvalidDate?createPortal(sheet(true),document.body):null}</>;
}
