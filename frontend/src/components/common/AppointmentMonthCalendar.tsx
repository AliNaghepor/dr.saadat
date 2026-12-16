import { CalendarDays, ChevronLeft, ChevronRight } from 'lucide-react';
import { useEffect, useState } from 'react';
import { appointmentsApi } from '../../api/appointments';
import { generateJalaliMonthDays, getCurrentJalaliDate, getOfficialHoliday, JALALI_MONTH_NAMES, JALALI_WEEKDAY_NAMES, toEnglishDigits, toPersianDigits } from '../../utils/jalali';
import { jalaliDateIso, jalaliDateLabel } from '../../utils/jalaliDateIso';

export function AppointmentMonthCalendar({ value, onChange, counts, countError, readOfficialCalendar = false, onOccasionChange }: {
  value: string;
  onChange: (day: string) => void;
  counts?: Readonly<Record<string, number>>;
  countError?: boolean;
  readOfficialCalendar?: boolean;
  onOccasionChange?: (title: string | null) => void;
}) {
  const selected = jalaliDateLabel(value);
  const [year, month] = selected.split('/').map(Number);
  const thisYear = Number(toEnglishDigits(getCurrentJalaliDate()).split('/')[0]);
  const firstYear = Math.min(thisYear - 10, year);
  const lastYear = Math.max(thisYear + 10, year);
  const days = generateJalaliMonthDays(year, month);
  const monthKey = `${year}/${month}`;
  const [signedHolidays, setSignedHolidays] = useState<{ key: string; titlesByDate: Record<string, string> } | null>(null);
  useEffect(() => {
    if (!readOfficialCalendar || !Number.isInteger(year) || !Number.isInteger(month)) return;
    let active = true;
    void appointmentsApi.officialCalendarMonth(year, month).then(({ package: signedPackage, days: signedDays }) => {
      if (!active) return;
      if (!signedPackage) {
        setSignedHolidays(null);
        return;
      }
      const entries = signedDays.filter((day) => day.is_official_holiday).map((day) => {
        const official = day.events.filter((event) => event.is_official_holiday);
        const titles = [...new Set((official.length ? official : day.events).map((event) => event.title.trim()).filter(Boolean))];
        return [day.date, titles.join('، ')] as const;
      });
      setSignedHolidays({ key: monthKey, titlesByDate: Object.fromEntries(entries) });
    }).catch(() => { if (active) setSignedHolidays(null); });
    return () => { active = false; };
  }, [readOfficialCalendar, year, month, monthKey]);

  const installedMonth = readOfficialCalendar && signedHolidays?.key === monthKey ? signedHolidays.titlesByDate : null;
  const officialOccasion = (iso: string, jalali: string) => {
    if (installedMonth !== null) return installedMonth[iso];
    const [y, m, d] = jalali.split('/').map(Number);
    return getOfficialHoliday(y, m, d);
  };
  const selectedOccasion = officialOccasion(value, selected);
  const selectedIsFriday=days.findIndex(day=>day.fullDateJalali===selected)%7===6;
  useEffect(()=>{
    onOccasionChange?.(selectedOccasion!==undefined
      ? 'تعطیل رسمی'+(selectedOccasion ? ': '+selectedOccasion : '')
      : selectedIsFriday ? 'تعطیلی هفتگی جمعه' : null);
  },[selectedOccasion,selectedIsFriday,onOccasionChange]);
  const monthStart = (y: number, m: number) => onChange(jalaliDateIso([y,m,1].join('/')));
  const move = (delta: number) => {
    const m = month + delta;
    if (m === 0) monthStart(year - 1, 12);
    else if (m === 13) monthStart(year + 1, 1);
    else monthStart(year, m);
  };
  const nav = 'appointment-calendar-control inline-flex min-h-9 min-w-9 shrink-0 items-center justify-center rounded-lg border border-[#3D4050] px-2 text-sm focus-visible:outline-2 focus-visible:outline-violet-500';
  return <section aria-label="تقویم ماهانهٔ نوبت‌ها" className="studio-calendar min-w-0 rounded-2xl border border-[#3D4050] bg-[#242631] p-4">
    <header className="mb-3 flex flex-wrap items-center justify-between gap-3 border-b border-[#3D4050] pb-3">
      <h3 className="flex items-center gap-2 text-sm font-bold text-[#F4F3F8]"><CalendarDays size={18} aria-hidden="true"/> تقویم نوبت‌ها</h3>
      <div className="appointment-calendar-controls">
        <label><span>ماه</span><select className={nav} aria-label="ماه تقویم" value={month} onChange={e => monthStart(year, Number(e.target.value))}>
          {JALALI_MONTH_NAMES.map((name,i) => <option key={name} value={i+1}>{name}</option>)}
        </select></label>
        <label><span>سال</span><select className={nav} aria-label="سال تقویم" value={year} onChange={e => monthStart(Number(e.target.value), month)}>
          {Array.from({length:lastYear-firstYear+1},(_,i)=>i+firstYear).map(y => <option key={y} value={y}>{toPersianDigits(y)}</option>)}
        </select></label>
        <div className="appointment-calendar-actions">
          <button type="button" className={nav} onClick={() => onChange(jalaliDateIso(getCurrentJalaliDate()))}>برگشت به امروز</button>
          <button type="button" className={nav} aria-label="ماه قبل" onClick={() => move(-1)}><ChevronRight size={17}/></button>
          <button type="button" className={nav} aria-label="ماه بعد" onClick={() => move(1)}><ChevronLeft size={17}/></button>
        </div>
      </div>
    </header>
    <div className="studio-calendar-grid grid grid-cols-7 gap-1.5 text-center sm:gap-2">
      {JALALI_WEEKDAY_NAMES.map((day,i) => <div key={day} className={'min-w-0 truncate py-1 text-[10px] sm:text-xs '+(i===6?'text-[#EF8B96]':'text-[#B9B8C8]')}>{day}</div>)}
      {days.map((day, index) => {
        const active=day.fullDateJalali===selected;
        const iso = jalaliDateIso(day.fullDateJalali);
        const count = day.isCurrentMonth ? counts?.[iso] ?? 0 : 0;
        const occasion = day.isCurrentMonth ? officialOccasion(iso, day.fullDateJalali) : undefined;
        const isOfficial = occasion !== undefined;
        const description = [isOfficial && (occasion || 'تعطیل رسمی'), count > 0 && toPersianDigits(count) + ' نوبت'].filter(Boolean).join('، ');
        return <button type="button" key={day.fullDateJalali} disabled={!day.isCurrentMonth} data-today={day.isToday||undefined} aria-label={toPersianDigits(day.fullDateJalali)} aria-pressed={active} aria-description={description || undefined}
          title={isOfficial ? occasion || 'تعطیل رسمی' : toPersianDigits(day.fullDateJalali)}
          className={'min-h-9 rounded-lg border px-1 text-sm font-semibold tabular-nums flex flex-col items-center justify-center focus-visible:outline-2 focus-visible:outline-violet-500 sm:min-h-11 '+(active?'border-violet-500 bg-violet-700 text-white shadow-sm': !day.isCurrentMonth?'border-transparent opacity-35':(day.isToday?'border-violet-500':'border-[#3D4050]')+' bg-[#2B2D39] hover:border-violet-500 '+(isOfficial || index % 7 === 6?'text-[#EF8B96]':'text-[#F4F3F8]'))}
          onClick={() => onChange(iso)}>
          <span>{toPersianDigits(day.dayNumber)}</span>
          {count > 0 && <span data-appointment-count={count} aria-hidden="true" className={'rounded-full px-1.5 text-[10px] leading-4 '+(active?'bg-white/25 text-white':'bg-violet-500/15 text-inherit')}>{toPersianDigits(count)}</span>}
        </button>;
      })}
    </div>
    <div aria-live="polite">
      {!onOccasionChange && selectedOccasion !== undefined && <p className="mt-3 rounded-lg border border-[#EF8B96]/30 bg-[#EF8B96]/10 px-3 py-2 text-sm text-[#F4F3F8]">
        <strong className="text-[#EF8B96]">تعطیل رسمی</strong>{selectedOccasion && <>: {selectedOccasion}</>}
      </p>}
    </div>
    {countError && <p role="status" className="mt-2 text-xs text-[#EF8B96]">تعداد نوبت‌های تقویم دریافت نشد.</p>}
  </section>;
}
