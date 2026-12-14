import React, { useMemo, useState } from 'react';
import { CheckCircle2, Coins, FileText, Hourglass, Search } from 'lucide-react';
import type { ApiInsuranceClaimBatch, ApiInsuranceClaimLine } from '../api/insurance';
import { formatRial, toEnglishDigits, toPersianDigits } from '../utils/jalali';
import { jalaliDateLabel } from '../utils/jalaliDateIso';

type Scope = 'all' | 'pending' | 'reviewed' | 'deducted';
type DeductionRow = { batch: ApiInsuranceClaimBatch; line: ApiInsuranceClaimLine };

const reviewedStatuses = new Set(['approved', 'partially_approved', 'rejected', 'partially_paid', 'paid']);
const statusLabels: Record<string, string> = {
  submitted: 'در انتظار بررسی',
  approved: 'تأییدشده',
  partially_approved: 'تأیید جزئی',
  rejected: 'ردشده',
  partially_paid: 'پرداخت جزئی',
  paid: 'پرداخت‌شده',
};
const pending = (line: ApiInsuranceClaimLine) => line.status === 'submitted';
const reviewed = (line: ApiInsuranceClaimLine) => reviewedStatuses.has(line.status) || line.reviews.length > 0;
const amount = (line: ApiInsuranceClaimLine) => pending(line) ? 0 : line.rejected_amount_rial;
const canReviewRow = ({batch,line}: DeductionRow) =>
  pending(line) && line.approved_amount_rial === 0 && line.rejected_amount_rial === 0 && line.reviews.length === 0 &&
  batch.status !== 'partially_paid' && batch.status !== 'paid';
const service = (line: ApiInsuranceClaimLine) => line.service_snapshot.claim_service_name || line.service_snapshot.treatment_name || '';
const reasons = (line: ApiInsuranceClaimLine) => [...new Set(line.reviews.map(item => item.rejection_reason.trim()).filter(Boolean))];
const normalize = (value: string) => toEnglishDigits(value).replace(/[يى]/g,'ی').replace(/ك/g,'ک').replace(/[\s\u200c]+/g,' ').toLowerCase().trim();

export type ApiInsuranceDeductionsPanelProps = {
  batches: ApiInsuranceClaimBatch[];
  onReview: (batchId: string,line: ApiInsuranceClaimLine) => void;
  canReview?: boolean;
  readOnly?: boolean;
};

export function ApiInsuranceDeductionsPanel({
  batches,
  onReview,
  canReview = false,
  readOnly = false,
}: ApiInsuranceDeductionsPanelProps) {
  const [scope,setScope] = useState<Scope>('all');
  const [search,setSearch] = useState('');
  const [selectedInsurer,setSelectedInsurer] = useState('');
  const [selectedReason,setSelectedReason] = useState('');
  const rows = useMemo(() => batches.flatMap(batch => batch.lines.map(line => ({batch,line}))),[batches]);
  const insurers = useMemo(() => [...new Map(batches.map(batch => [batch.insurer_id,batch.insurer_name])).entries()],[batches]);
  const reasonOptions = useMemo(() => [...new Set(rows.flatMap(({line}) => reasons(line)))],[rows]);
  const matches = rows.filter(({batch,line}) => (
    (!selectedInsurer || selectedInsurer === batch.insurer_id) &&
    (!selectedReason || reasons(line).includes(selectedReason)) &&
    normalize([batch.batch_number,line.referral_number,service(line),line.service_snapshot.claim_service_code ?? '',batch.insurer_name].join(' ')).includes(normalize(search))
  ));
  const shown = matches.filter(({line}) => scope === 'all' ||
    (scope === 'pending' && pending(line)) || (scope === 'reviewed' && reviewed(line)) ||
    (scope === 'deducted' && amount(line) > 0));
  const stats = [
    {key:'all', label:'همهٔ ردیف‌های مطالبه', value:toPersianDigits(matches.length),Icon:FileText,tone:'violet'},
    {key:'pending', label:'در انتظار بررسی', value:toPersianDigits(matches.filter(({line})=>pending(line)).length),Icon:Hourglass,tone:'amber'},
    {key:'reviewed', label:'بررسی‌شده', value:toPersianDigits(matches.filter(({line})=>reviewed(line)).length),Icon:CheckCircle2,tone:'green'},
    {key:'deducted',label:'جمع کسورات ثبت‌شده',value:formatRial(matches.reduce((sum,{line})=>sum+amount(line),0))+' ریال',Icon:Coins,tone:'rose'},
  ] as const;
  const showActions = canReview && !readOnly;

  return <section className="idw" dir="rtl" aria-label="رسیدگی به کسورات">
    <header className="idw-heading">
      <h3>رسیدگی به کسورات</h3>
      <p>آمار و فیلترها فقط برای ارسال‌های بارگذاری‌شده در همین صفحه هستند.</p>
    </header>
    <div className="idw-kpis">
      {stats.map(({key,label,value,Icon,tone})=><button
        key={key} type="button" className={'idw-kpi idw-'+tone} aria-pressed={scope===key}
        onClick={()=>setScope(current=>current===key?'all':key)}>
        <Icon size={20} aria-hidden="true"/><span><span>{label}</span><strong><bdi>{value}</bdi></strong></span>
      </button>)}
    </div>
    <div className="idw-filters">
      <label className="idw-query"><span>جست‌وجو در کسورات</span><Search size={16} aria-hidden="true"/>
        <input type="search" value={search} placeholder="شماره ارسال، معرفی‌نامه، بیمه یا خدمت" onChange={event=>setSearch(event.target.value)}/>
      </label>
      <label><span>بیمه‌گر در کسورات</span><select value={selectedInsurer} onChange={event=>setSelectedInsurer(event.target.value)}>
        <option value="">همه بیمه‌گران</option>{insurers.map(([id,name])=><option key={id} value={id}>{name}</option>)}
      </select></label>
      <label><span>دلیل کسورات</span><select value={selectedReason} onChange={event=>setSelectedReason(event.target.value)}>
        <option value="">همه دلایل</option>{reasonOptions.map(reason=><option key={reason}>{reason}</option>)}
      </select></label>
      {(search||selectedInsurer||selectedReason||scope!=='all')&&<button type="button" className="idw-review"
        onClick={()=>{setSearch('');setSelectedInsurer('');setSelectedReason('');setScope('all');}}>پاک‌کردن فیلترها</button>}
    </div>
    <div className="idw-table-wrap">
      <table aria-label="ردیف‌های کسورات بیمه">
        <thead><tr>{['شماره ارسال','شرکت بیمه','شماره معرفی‌نامه','خدمت بیمه‌ای','تاریخ درمان','مبلغ مطالبه (ریال)','مبلغ تأییدشده (ریال)','کسورات (ریال)','دلیل کسورات','وضعیت',...(showActions?['عملیات']:[])].map(label=><th key={label} scope="col">{label}</th>)}</tr></thead>
        <tbody>
          {shown.map(row=>{const {batch,line}=row;const open = canReviewRow(row);
            return <tr key={line.id}>
              <td><bdi>{toPersianDigits(batch.batch_number)}</bdi></td><td>{batch.insurer_name}</td>
              <td><bdi>{toPersianDigits(line.referral_number)||'—'}</bdi></td><td>{service(line)||'—'}</td>
              <td><bdi>{jalaliDateLabel(line.treatment_date)}</bdi></td>
              <td><bdi>{formatRial(line.claimed_amount_rial)}</bdi></td>
              <td>{reviewed(line)?<bdi>{formatRial(line.approved_amount_rial)}</bdi>:'—'}</td>
              <td>{reviewed(line)?<bdi>{formatRial(amount(line))}</bdi>:'—'}</td>
              <td>{reasons(line).join('، ')||'—'}</td><td><span className={'idw-state '+(pending(line)?'idw-amber':amount(line)>0?'idw-rose':'idw-green')}>{statusLabels[line.status]??'نامشخص'}</span></td>
              {showActions&&<td>{open?<button type="button" className="idw-review" onClick={()=>onReview(batch.id,line)}>بررسی مبلغ</button>:'—'}</td>}
            </tr>;
          })}
          {!shown.length&&<tr><td className="idw-empty" colSpan={showActions?11:10}>ردیفی با این فیلترها در ارسال‌های این صفحه یافت نشد.</td></tr>}
        </tbody>
      </table>
    </div>
    <footer role="status">{toPersianDigits(shown.length)} ردیف از {toPersianDigits(rows.length)} ردیف بارگذاری‌شده</footer>
  </section>;
}
export default ApiInsuranceDeductionsPanel;
