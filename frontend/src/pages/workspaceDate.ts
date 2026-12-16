import { jalaliDateLabel } from '../utils/jalaliDateIso';
import { toPersianDigits } from '../utils/jalali';

const tehranDay = new Intl.DateTimeFormat('fa-IR',{calendar:'persian',timeZone:'Asia/Tehran',dateStyle:'short'});
export function workspaceDate(value:string){
  if(/^\d{4}-\d{2}-\d{2}$/.test(value))return toPersianDigits(jalaliDateLabel(value))||'—';
  const instant=new Date(value);
  return value&&!Number.isNaN(instant.getTime())?tehranDay.format(instant):'—';
}
