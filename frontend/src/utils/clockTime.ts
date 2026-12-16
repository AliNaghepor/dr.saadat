import { toEnglishDigits } from './jalali';

/** Canonical 24-hour time at minute precision, with no locale-dependent AM/PM. */
export function parseClockTime24(value: string): string | null {
  const clean = toEnglishDigits(value).trim();
  const match = /^(\d{1,2})\s*[:：]\s*(\d{2})$/.exec(clean) ?? /^(\d{1,2})(\d{2})$/.exec(clean);
  if (!match || Number(match[1]) > 23 || Number(match[2]) > 59) return null;
  return match[1].padStart(2, '0') + ':' + match[2];
}
