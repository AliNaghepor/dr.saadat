import { useId, useRef, useState } from 'react';
import { CalendarDays, ChevronLeft, ChevronRight } from 'lucide-react';
import { generateJalaliMonthDays, getCurrentJalaliDate, JALALI_MONTH_NAMES, toEnglishDigits, toPersianDigits } from '../../utils/jalali';

import { jalaliDateIso, jalaliDateLabel } from '../../utils/jalaliDateIso';

type Props = { label: string; value: string; onChange: (value: string) => void; min?: string; max?: string; optional?: boolean; monthYearSelect?: boolean; firstYear?: number; initialYearOffset?: number; pickerOnly?: boolean };
const itemClass = 'min-h-8 rounded-md border border-transparent hover:border-violet-400 focus-visible:outline-2 focus-visible:outline-violet-500 disabled:opacity-40';
export function JalaliDateControl({ label, value, onChange, min, max, optional, monthYearSelect, firstYear, initialYearOffset=0, pickerOnly=false }: Props) {
  const id = useId();
  const opener = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  const [month, setMonth] = useState({ y: 1405, m: 1 });
  const selected = jalaliDateLabel(value);
  function close() { setOpen(false); opener.current?.focus(); }
  function choose(iso: string) { onChange(iso); close(); }
  function move(delta: number) {
    setMonth(({ y, m }) => m + delta === 0 ? { y: y - 1, m: 12 } : m + delta === 13 ? { y: y + 1, m: 1 } : { y, m: m + delta });
  }
  const today = jalaliDateIso(getCurrentJalaliDate());
  const currentYear=Number(toEnglishDigits(getCurrentJalaliDate()).split('/')[0]);
  const earliest=firstYear??currentYear-2;
  const latest=max?Number(jalaliDateLabel(max).slice(0,4)):currentYear+8;
  const years=Array.from({length:Math.max(0,latest-earliest+1)},(_,i)=>latest-i);
  const outside = (date: string) => Boolean((min && date < min) || (max && date > max));
  return <div dir="rtl" className="relative min-w-0" onKeyDown={e => { if (open && e.key === 'Escape') { e.stopPropagation(); close(); } }}>
    <span id={id + '-label'} className={pickerOnly?"sr-only":"mb-1 block text-xs text-[#B9B8C8]"}>{label}</span>
    <button ref={opener} type="button" aria-labelledby={pickerOnly?id+'-label':id + '-label ' + id + '-value'} aria-expanded={open} aria-controls={open ? id : undefined}
      className={`flex min-h-10 items-center justify-between gap-3 rounded-lg border border-[#3D4050] bg-[#343644] px-3 text-sm text-[#F4F3F8] focus-visible:outline-2 focus-visible:outline-violet-500 ${pickerOnly?'w-auto':'w-full'}`} onClick={() => {
        if (open) { close(); return; }
        const [y, m] = toEnglishDigits(selected || getCurrentJalaliDate()).split('/').map(Number);
        setMonth({ y: selected? y : y+initialYearOffset, m }); setOpen(true);
      }}>
      {!pickerOnly&&<span id={id + '-value'} className="tabular-nums">{selected ? toPersianDigits(selected) : 'انتخاب تاریخ شمسی'}</span>}<CalendarDays size={16} aria-hidden="true"/>
    </button>
    {open && <div id={id} role="group" aria-label={'تقویم ' + label} className="absolute start-0 z-30 mt-2 w-72 max-w-[85vw] rounded-xl border border-[#3D4050] bg-[#242631] p-3 text-xs text-[#F4F3F8] shadow-xl">
      <div className="mb-2 flex items-center justify-between gap-2">
        <button type="button" className={itemClass + ' px-2'} aria-label="ماه قبل" onClick={() => move(-1)}><ChevronRight size={16}/></button>
        {monthYearSelect?<div className="grid flex-1 grid-cols-2 gap-1">
          <select aria-label="ماه" className="min-w-0 rounded border border-[var(--border)] bg-[var(--surface-1)] px-1 text-[var(--text-primary)]" value={month.m} onChange={event=>setMonth(value=>({...value,m:Number(event.target.value)}))}>
            {JALALI_MONTH_NAMES.map((name,i)=><option key={name} value={i+1}>{name}</option>)}
          </select>
          <select aria-label="سال" className="min-w-0 rounded border border-[var(--border)] bg-[var(--surface-1)] px-1 text-[var(--text-primary)]" value={month.y} onChange={event=>setMonth(value=>({...value,y:Number(event.target.value)}))}>
            {[...new Set([...years,month.y])].sort((a,b)=>firstYear===undefined?a-b:b-a).map(year=><option key={year} value={year}>{toPersianDigits(String(year))}</option>)}
          </select>
        </div>:<span aria-live="polite" className="font-bold">{JALALI_MONTH_NAMES[month.m - 1]} {toPersianDigits(String(month.y))}</span>}
        <button type="button" className={itemClass + ' px-2'} aria-label="ماه بعد" onClick={() => move(1)}><ChevronLeft size={16}/></button>
      </div>
      <div className="grid grid-cols-7 gap-1 text-center">
        {['ش', 'ی', 'د', 'س', 'چ', 'پ', 'ج'].map(day => <span key={day} aria-hidden="true" className="py-1 text-[#B9B8C8]">{day}</span>)}
        {generateJalaliMonthDays(month.y, month.m).map(d => {
          const iso = jalaliDateIso(d.fullDateJalali);
          return <button key={d.fullDateJalali} type="button" aria-label={toPersianDigits(d.fullDateJalali)} aria-pressed={iso === value}
            disabled={outside(iso)} className={itemClass + (iso === value ? ' bg-violet-700 text-white' : d.isCurrentMonth ? '' : ' opacity-55')}
            onClick={() => choose(iso)}>{toPersianDigits(d.dayNumber)}</button>;
        })}
      </div>
      <div className="mt-2 flex gap-2 border-t border-[#3D4050] pt-2">
        <button type="button" disabled={outside(today)} onClick={() => choose(today)} className={itemClass + ' px-2'}>امروز</button>
        {optional && <button type="button" onClick={() => choose('')} className={itemClass + ' px-2'}>پاک کردن تاریخ</button>}
        <button type="button" onClick={close} className={itemClass + ' ms-auto px-2'}>بستن</button>
      </div>
    </div>}
  </div>;
}
