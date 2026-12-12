import { gregorianToJalali, jalaliToGregorian, toEnglishDigits } from './jalali';

const two = (n: number) => String(n).padStart(2, '0');
export function jalaliDateLabel(iso: string): string {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(iso)) return '';
  const [y, m, d] = iso.split('-').map(Number);
  const [jy, jm, jd] = gregorianToJalali(y, m, d);
  return [jy, two(jm), two(jd)].join('/');
}
export function jalaliDateIso(jalali: string): string {
  const [y, m, d] = toEnglishDigits(jalali).split('/').map(Number);
  const [gy, gm, gd] = jalaliToGregorian(y, m, d);
  return [gy, two(gm), two(gd)].join('-');
}

