import { useEffect, useState } from 'react';
import { Banknote, CreditCard, Database, Landmark, Wallet } from 'lucide-react';
import { financeOperationsApi, financeReportsApi, type ApiCashboxBalance, type ApiPatientPaymentListEntry, type PaymentBreakdownReport } from '../api/finance';
import { formatRial, getCurrentJalaliDate, toPersianDigits } from '../utils/jalali';
import { jalaliDateIso, jalaliDateLabel } from '../utils/jalaliDateIso';
import { PatientPrint } from './PatientPrint';

type Data = { all?: PaymentBreakdownReport; today?: PaymentBreakdownReport; cash?: ApiCashboxBalance; rows?: ApiPatientPaymentListEntry[] };
const money = (value?: number) => value == null ? '—' : formatRial(value) + ' ریال';
const paid = (report?: PaymentBreakdownReport) => report ? report.patient_receipts.total_amount_rial + report.insurance_receipts.amount_rial : undefined;

export function AccountingOverview({ canReports, canCashbox, canRecent, canPrint }: { canReports:boolean; canCashbox:boolean; canRecent:boolean; canPrint:boolean }) {
  const [data, setData] = useState<Data>();
  const [failed, setFailed] = useState(false);
  const date = jalaliDateIso(getCurrentJalaliDate());
  useEffect(() => {
    let active = true;
    const fetches = [
      canReports ? financeReportsApi.paymentBreakdown() : Promise.resolve(undefined),
      canReports ? financeReportsApi.paymentBreakdown({ date_from: date, date_to: date }) : Promise.resolve(undefined),
      canCashbox ? financeOperationsApi.cashboxSummary() : Promise.resolve(undefined),
      canRecent ? financeOperationsApi.listPatientPayments({ limit: 6 }) : Promise.resolve(undefined),
    ] as const;
    void Promise.allSettled(fetches).then(([all,today,cash,recent]) => {
      if (!active) return;
      setFailed([all,today,cash,recent].some(result => result.status === 'rejected'));
      setData({ all: all.status === 'fulfilled' ? all.value : undefined, today: today.status === 'fulfilled' ? today.value : undefined, cash: cash.status === 'fulfilled' ? cash.value : undefined, rows: recent.status === 'fulfilled' ? recent.value?.results : undefined });
    });
    return () => { active = false; };
  }, [canReports, canCashbox, canRecent, date]);
  const cards = [
    { show: canReports, label: 'مجموع دریافتی ثبت‌شده مطب', value: paid(data?.all), icon: Database, tone: 'violet' },
    { show: canReports, label: 'دریافتی بیمه‌ها', value: data?.all?.insurance_receipts.amount_rial, icon: Landmark, tone: 'rose' },
    { show: canReports, label: 'مجموع دریافتی امروز مطب', value: paid(data?.today), icon: Banknote, tone: 'mint' },
    { show: canCashbox, label: 'مانده فعلی صندوق', value: data?.cash?.balance_rial, icon: Wallet, tone: 'violet' },
  ];
  return <>
    {!data && <p className="sr-only" role="status">در حال بارگیری خلاصه مالی…</p>}
    {failed && <p role="alert">بخشی از اطلاعات مالی بارگیری نشد. مقدار ناموجود با خط تیره نشان داده شده است.</p>}
    <div className="acct-kpis">{cards.filter(card => card.show).map(({ label,value,icon:Icon,tone }) => <article key={label} className="acct-card acct-kpi" data-tone={tone}><Icon size={20} aria-hidden="true"/><div><h3>{label}</h3><strong>{money(value)}</strong></div></article>)}</div>
    <div className={canRecent && (canCashbox || canReports) ? "acct-overview-grid acct-overview-split" : "acct-overview-grid"}>
    {(canCashbox || canReports) && <div className="acct-panels">
      {canCashbox && <article className="acct-card"><h3><Wallet size={19} aria-hidden="true"/>صندوق</h3><dl><div><dt>مانده فعلی</dt><dd>{money(data?.cash?.balance_rial)}</dd></div><div><dt>جمع ورودی ثبت‌شده</dt><dd>{money(data?.cash?.cash_in_rial)}</dd></div><div><dt>جمع خروجی ثبت‌شده</dt><dd>{money(data?.cash?.cash_out_rial)}</dd></div></dl></article>}
      {canReports && <article className="acct-card"><h3><CreditCard size={19} aria-hidden="true"/>خلاصه دریافتی بیماران (امروز)</h3><dl><div><dt>نقدی</dt><dd>{money(data?.today?.patient_receipts.cash_amount_rial)}</dd></div><div><dt>کارت‌خوان</dt><dd>{money(data?.today?.patient_receipts.card_amount_rial)}</dd></div><div><dt>واریز بانکی</dt><dd>{money(data?.today?.patient_receipts.bank_transfer_amount_rial)}</dd></div><div><dt>از حقوق</dt><dd>{money(data?.today?.patient_receipts.salary_amount_rial)}</dd></div><div><dt>جمع دریافتی بیماران</dt><dd>{money(data?.today?.patient_receipts.total_amount_rial)}</dd></div></dl></article>}
    </div>}
    {canRecent && <article className="acct-card acct-recent"><h3><Banknote size={19} aria-hidden="true"/>آخرین فیش‌های دریافتی</h3>
      {!data?.rows ? <p className="acct-recent-empty">{data ? 'فهرست دریافت‌ها در دسترس نیست.' : 'در حال دریافت فهرست…'}</p> : (data.rows.length ? <div className="acct-table"><table aria-label="تازه‌ترین دریافت‌های بیماران"><thead><tr>{['رسید','بیمار','تاریخ','روش و درگاه','مبلغ (ریال)','ثبت‌کننده',...(canPrint?['چاپ']:[])].map(label => <th scope="col" key={label}>{label}</th>)}</tr></thead><tbody>
      {data.rows.map(row => <tr key={row.ledger_entry_id}><td>{row.tracking_serial ? toPersianDigits(row.tracking_serial) : '—'}</td><td>{row.patient_name || toPersianDigits(row.patient_file_number)}{row.patient_name && <small className="acct-patient-file">پروندهٔ {toPersianDigits(row.patient_file_number)}</small>}</td><td>{toPersianDigits(jalaliDateLabel(row.created_at.slice(0,10)))}</td><td>{[row.cash_amount_rial>0?'نقدی':'',row.card_amount_rial>0?(row.payment_channel_name||'کارت‌خوان'):'',row.transfer_amount_rial>0?(row.bank_account_name||'واریز'):'',(row.salary_amount_rial??0)>0?'از حقوق':''].filter(Boolean).join('، ') || '—'}</td><td>{formatRial(row.amount_rial)}</td><td>{row.created_by}</td>{canPrint&&<td><PatientPrint patientId={row.patient_id} kind="payment" id={row.ledger_entry_id}/></td>}</tr>)}
      </tbody></table></div> : <p>فیشی برای نمایش وجود ندارد.</p>)}
    </article>}
    </div>
  </>;
}