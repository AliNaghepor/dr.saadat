const faNumber = new Intl.NumberFormat("fa-IR");
const rialNumber = new Intl.NumberFormat("fa-IR", { maximumFractionDigits: 0 });
export function fa(value: number | string): string { return faNumber.format(typeof value === "string" ? Number(value) : value); }
export function faDigits(value: string): string { return value.replace(/[0-9]/g, digit => "۰۱۲۳۴۵۶۷۸۹"[Number(digit)]); }
export function rial(value: number): string { return `${rialNumber.format(value)} ریال`; }
export function shortDate(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "—" : new Intl.DateTimeFormat("fa-IR", { year: "numeric", month: "short", day: "numeric" }).format(date);
}
export function todayIso(): string {
  const date = new Date(); return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 10);
}
export function jalaliToday(): string {
  return new Intl.DateTimeFormat("fa-IR-u-ca-persian", { year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date());
}
export function displayName(firstName: string, lastName: string): string { return [firstName, lastName].filter(Boolean).join(" "); }
