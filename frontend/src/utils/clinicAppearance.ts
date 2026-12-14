export type ClinicAppearance = 'royal' | 'midnight';
const key = 'saadat.clinic.appearance';
export function readClinicAppearance(): ClinicAppearance {
  try { return localStorage.getItem(key) === 'midnight' ? 'midnight' : 'royal'; }
  catch { return 'royal'; }
}
export function applyClinicAppearance(appearance: ClinicAppearance): void {
  const root = document.documentElement;
  // Keep existing shared workspace layout rules; the appearance tokens override its old palette.
  root.dataset.theme = 'cobalt-clinic';
  root.dataset.dashboardTheme = appearance;
  root.classList.toggle('dark', appearance === 'midnight');
}
export function saveClinicAppearance(appearance: ClinicAppearance): void {
  applyClinicAppearance(appearance);
  try { localStorage.setItem(key, appearance); } catch { /* keep current session usable */ }
}
