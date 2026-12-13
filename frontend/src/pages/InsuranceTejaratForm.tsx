import React from 'react';
import { toEnglishDigits, toPersianDigits } from '../utils/jalali';
import { tejaratLogo as logo } from './assets/insurance-tejarat-logo';

type Value = string | number | null | undefined;
type Values = Readonly<Record<string, Value>>;
type Props = { header: Values; lines: readonly Values[] };

const numberFormatter = new Intl.NumberFormat('fa-IR', { maximumFractionDigits: 0 });
const numerals = (value: Value) => value == null ? '' : toPersianDigits(String(value));
const numericText = (value: Value) => toEnglishDigits(String(value ?? '').trim())
  .replace(/[٠-٩]/g, c => String(c.charCodeAt(0) - 1632));
function rial(value: Value) {
  const clean = numericText(value).replace(/[,،٬\s]/g, '');
  if (!/^\d+(?:\.0+)?$/.test(clean)) return '';
  const n = Number(clean);
  return n >= 0 && Number.isSafeInteger(n) ? numberFormatter.format(n) : '';
}

function dateLabel(value: Value) {
  const raw = numericText(value);
  const match = /^(\d{4})[./-](\d{1,2})[./-](\d{1,2})$/.exec(raw);
  return match ? numerals([match[1], match[2].padStart(2, '0'), match[3].padStart(2, '0')].join('/')) : numerals(value);
}

const fields = [
  ['name', 'نام و نام خانوادگی بیمار:', 'rtl'],
  ['nationalId', 'کد ملی بیمار:', 'ltr'],
  ['landline', 'تلفن ثابت بیمار:', 'ltr'],
  ['mobile', 'شماره همراه بیمار:', 'ltr'],
  ['clinicName', 'نام مرکز درمانی:', 'rtl'],
  ['number', 'شماره معرفی نامه:', 'ltr'],
  ['franchise', 'فرانشیز قرارداد:', 'ltr'],
] as const;
const colWidths = [25, 52, 156, 104, 53, 87, 87, 76, 55];
const headers = ['ردیف', 'تاریخ', 'شرح خدمت', 'هزینه بر مبنای تعرفه قرارداد', 'سهم بیمه پایه',
  'سهم بیمه تکمیلی', 'مبلغ پرداختی بیمار', 'پزشک معالج (امضاء)', 'امضاء بیمار'];

export function InsuranceTejaratForm({header, lines}: Props) {
  return <section className="aip-paper aip-physical-page aip-tejarat-form" dir="rtl" aria-label="فرم ریز خدمات بیمه تجارت نو">
    <header className="ait-heading">
      <img src={logo} className="ait-logo" alt="بیمه تجارت نو"/>
      <h2>فرم ثبت خدمات انجام شده مرکز طرف قرارداد بیمه تجارت نو</h2>
    </header>
    <div className="ait-body">
      <aside className="ait-sidebar" aria-label="مشخصات بیمار">
        <dl>{fields.map(([key,label,dir])=><div key={key}>
          <dt>{label}</dt><dd><bdi dir={dir}>{numerals(header[key])}</bdi></dd>
        </div>)}</dl>
        <div className="ait-approval">محل امضا و تأیید پزشک<br/>معتمد بیمه گر:</div>
      </aside>
      <table className="ait-services" aria-label="خدمات انجام‌شده">
        <colgroup>{colWidths.map((width,i)=><col key={i} style={{width:width/695*100+'%'}}/>)}</colgroup>
        <thead><tr>{headers.map(title=><th scope="col" key={title}>{title}</th>)}</tr></thead>
        <tbody>{Array.from({length:15},(_,i)=>{
          const line=lines[i]??{};
          return <tr key={i}>
            <td>{numerals(i+1)}</td>
            <td className="ait-date"><bdi dir="ltr">{dateLabel(line.date)}</bdi></td>
            <td className="ait-description">{numerals(line.service)}</td>
            <td className="ait-rial"><bdi dir="ltr">{rial(line.contractPrice)}</bdi></td>
            <td className="ait-rial"><bdi dir="ltr">{rial(line.primaryShare)}</bdi></td>
            <td className="ait-rial"><bdi dir="ltr">{rial(line.insurance)}</bdi></td>
            <td className="ait-rial"><bdi dir="ltr">{rial(line.paidByPatient)}</bdi></td>
            <td/><td/>
          </tr>;
        })}</tbody>
        <tfoot><tr>
          <td colSpan={4}><div className="ait-paid"><strong>مجموع پرداختی:</strong><bdi dir="ltr">{rial(header.paidTotal)}</bdi></div></td>
          <td/><th scope="row">مجموع تأیید شده:</th><td className="ait-rial"><bdi dir="ltr">{rial(header.approved)}</bdi></td><td/><td/>
        </tr></tfoot>
      </table>
    </div>
    <footer className="ait-notes">
      <p>٭ این فرم صرفاً جهت اعلام خدمات صورت پذیرفته می باشد و تکمیل و تحویل آن به منزله تأیید نهایی اقدامات و تأیید مبالغ اعلامی نخواهد بود.</p>
      <p>٭ هرگونه خط خوردگی و لاک گرفتگی، فرم حاضر را از فرآیند ارزیابی خارج می نماید.</p>
    </footer>
  </section>;
}
