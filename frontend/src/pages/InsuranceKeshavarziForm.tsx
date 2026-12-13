import { toEnglishDigits, toPersianDigits } from '../utils/jalali';
import { bankLogo } from './InsuranceKeshavarziLogo';

type Fields = Readonly<Record<string, string|number|null|undefined>>;
type Props = { header:Fields; lines:ReadonlyArray<Fields> };
const money = new Intl.NumberFormat('fa-IR', { maximumFractionDigits:0 });
const text = (value:Fields[string]) => String(value??'').trim();
const fa = (value:Fields[string]) => toPersianDigits(text(value));
function moneyLabel(value:Fields[string]):string {
  const cleaned=toEnglishDigits(text(value)).replace(/[٠-٩]/g,d=>String(d.charCodeAt(0)-1632)).replace(/[,،٬\s]/g,'');
  if(!/^\d+(?:\.0+)?$/.test(cleaned))return '';
  const amount=Number(cleaned);
  return Number.isSafeInteger(amount)?money.format(amount):'';
}
function Dotted({label,value,dir}:{label:string;value:string;dir?:'rtl'|'ltr'}){
  return <div className="aik-field"><span>{label}</span><bdi dir={dir} className="aik-value">{value}</bdi></div>;
}
export function InsuranceKeshavarziForm({header,lines}:Props){
  const doctor=text(header.doctor).replace(/^دکتر\s+/u,'');
  return <section className="aip-paper aip-physical-page aik-sheet" dir="rtl" aria-label="ریز خدمات بانک کشاورزی">
    <div className="aik-body">
      <div className="aik-logo"><img src={bankLogo} alt="بانک کشاورزی"/></div>
      <div className="aik-header aik-header-doctor">
        <Dotted label="پزشک معالج: دکتر" value={doctor}/>
        <Dotted label="شماره نظام پزشکی" value={fa(header.license)} dir="ltr"/>
      </div>
      <div className="aik-header aik-header-patient">
        <Dotted label="نام مراجعه‌کننده:" value={text(header.name)}/>
        <Dotted label="شماره کارت درمانی" value={fa(header.card)} dir="ltr"/>
        <Dotted label="تاریخ" value={fa(header.reportDate)} dir="ltr"/>
      </div>
      <div className="aik-services" role="table" aria-label="ریز درمان‌های بانک کشاورزی" aria-rowcount={10}>
        <div className="aik-row aik-head" role="row">
          <div className="aik-unboxed" role="columnheader" aria-label="تاریخ و شرح درمان"/>
          <div className="aik-box aik-cost-head" role="columnheader">هزینه درمان‌های انجام‌شده</div>
          <div className="aik-box aik-sign-head" role="columnheader">امضاء مراجعه‌کننده</div>
        </div>
        {Array.from({length:8},(_, index)=>{
          const line=lines[index];
          return <div className="aik-row" role="row" key={index}>
            <div className="aik-service" role="cell">
              <Dotted label="تاریخ" value={fa(line?.date)} dir="ltr"/>
              <Dotted label={toPersianDigits(index+1)+' ـ'} value={text(line?.service)}/>
            </div>
            <div className="aik-box aik-cost" role="cell"><span aria-hidden="true">/</span><bdi dir="ltr">{moneyLabel(line?.treatmentPrice)}</bdi><span>{index===0?'ریال':'»'}</span></div>
            <div className="aik-box aik-sign" role="cell" aria-label="جای امضای مراجعه‌کننده"/>
          </div>;
        })}
        <div className="aik-row aik-total" role="row">
          <div role="cell" className="aik-sum-label">جمع:</div>
          <div className="aik-box aik-cost" role="cell"><span aria-hidden="true">/</span><bdi dir="ltr">{moneyLabel(header.total)}</bdi><span>ریال</span></div>
          <div className="aik-box aik-sign" role="cell"/>
        </div>
      </div>
      <div className="aik-words"><Dotted label="جمع مبلغ به حروف" value={text(header.totalWords)}/></div>
      <div className="aik-doctor-sign">محل امضاء پزشک</div>
      <div className="aik-imprint">۱۰۰ د ۵۰۰ ب ۸۲/۸ چاپ بانک کشاورزی بهای هر دسته ۲۷۵۰ ریال</div>
    </div>
  </section>;
}
