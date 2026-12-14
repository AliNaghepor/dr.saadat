import type { ApiPatientPaymentListEntry } from '../api/finance';
import { toPersianDigits } from '../utils/jalali';
import { PatientPrint } from './PatientPrint';

const rial = new Intl.NumberFormat('fa-IR');
const receiptDate = new Intl.DateTimeFormat('fa-IR-u-ca-persian',{timeZone:'Asia/Tehran',dateStyle:'short'});
const receiptTime = new Intl.DateTimeFormat('fa-IR',{timeZone:'Asia/Tehran',hour:'2-digit',minute:'2-digit',hourCycle:'h23'});
const headings = ['شماره رسید','تاریخ','ساعت','بیمار','مبلغ پرداختی (ریال)','روش پرداخت','پیگیری فیش','ثبت‌کننده'];

export function ApiRecentPaymentsTable({ entries, canPrint, onInstallmentReceipt }: {
  entries: readonly ApiPatientPaymentListEntry[];
  canPrint: boolean;
  onInstallmentReceipt?:(item:ApiPatientPaymentListEntry)=>void;
}) {
  const showDiscount = entries.some(item => Boolean(item.receipt_discount));
  if (entries.length === 0) return <p className="rounded-xl border border-[var(--border)] bg-[var(--surface-1)] p-6 text-center text-sm text-[var(--text-muted)]">پرداختی در این بازه ثبت نشده است.</p>;
  return <div className="overflow-x-auto rounded-xl border border-[var(--border)] bg-[var(--surface-1)]">
    <table aria-label="فهرست پرداخت‌های بیماران" className="w-full min-w-[790px] text-right text-xs">
      <thead className="bg-[var(--surface-2)] text-[var(--text-muted)]"><tr>
        {headings.map(title => <th scope="col" className="p-3 whitespace-nowrap" key={title}>{title}</th>)}
        {onInstallmentReceipt && <th scope="col" className="p-3 whitespace-nowrap">بابت</th>}
        {showDiscount && <th scope="col" className="p-3 whitespace-nowrap">تخفیف و دلیل</th>}
        {canPrint && <th scope="col" className="p-3 whitespace-nowrap">چاپ مجدد</th>}
      </tr></thead>
      <tbody>{entries.map(item => {
        const methods = [
          { amount:item.card_amount_rial, label:'کارت‌خوان', channel:item.payment_channel_name },
          { amount:item.cash_amount_rial, label:'نقدی' },
          { amount:item.transfer_amount_rial, label:'واریز بانکی', channel:item.bank_account_name },
          { amount:item.salary_amount_rial ?? 0, label:'از حقوق', channel:null },
        ].filter(method => method.amount > 0);
        const references = [...new Set([item.tracking_number,item.payment_reference].filter(Boolean))];
        return <tr className="border-t border-[var(--border)] align-top" key={item.ledger_entry_id}>
          <td className="p-3 tabular-nums"><bdi>{item.tracking_serial ? toPersianDigits(item.tracking_serial) : '—'}</bdi></td>
          <td className="p-3 whitespace-nowrap"><bdi>{receiptDate.format(new Date(item.created_at))}</bdi></td>
          <td className="p-3 whitespace-nowrap"><bdi>{receiptTime.format(new Date(item.created_at))}</bdi></td>
          <td className="p-3"><strong>{item.patient_name || 'پرونده ' + toPersianDigits(String(item.patient_file_number).replace(/^0+(?=\d)/, ''))}</strong>{item.patient_name && <small className="mt-1 block text-[var(--text-muted)]">پرونده {toPersianDigits(String(item.patient_file_number).replace(/^0+(?=\d)/, ''))}</small>}</td>
          <td className="p-3 whitespace-nowrap font-bold tabular-nums"><bdi>{rial.format(item.amount_rial)}</bdi></td>
          <td className="space-y-1 p-3">{methods.map(method => <div key={method.label}>{method.label}
            {methods.length>1 && <> <bdi>{rial.format(method.amount)}</bdi></>}
            {method.channel && <small className="block text-[var(--text-muted)]">{method.channel}</small>}
          </div>)}</td>
          <td className="space-y-1 p-3">{references.length ? references.map(value => <bdi className="block" key={value}>{toPersianDigits(value)}</bdi>) : '—'}</td>
          <td className="p-3">{item.created_by || '—'}</td>
          {onInstallmentReceipt&&<td className="p-3">{item.has_installment_allocations?<button type="button" className="patient-installment-row-action whitespace-nowrap" onClick={()=>onInstallmentReceipt(item)}>پرداخت قسط</button>:'دریافت عادی'}</td>}
          {showDiscount && <td className="p-3">{item.receipt_discount ? <><bdi>{rial.format(item.receipt_discount.amount_rial)} ریال</bdi><small className="block text-[var(--text-muted)]">{item.receipt_discount.reason}</small></> : '—'}</td>}
          {canPrint && <td className="p-3"><PatientPrint patientId={item.patient_id} id={item.ledger_entry_id} kind="payment"/></td>}
        </tr>;
      })}</tbody>
    </table>
  </div>;
}
