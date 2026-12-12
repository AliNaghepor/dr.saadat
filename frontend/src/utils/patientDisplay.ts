export function formatPatientPhones(mobile?:string|null,landline?:string|null):string {
  return [mobile?.trim(), landline?.trim()].filter(Boolean).join(' - ');
}
