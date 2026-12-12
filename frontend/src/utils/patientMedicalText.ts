import type { PatientMedicalWriteInput } from '../api/patients';

export const medicalTextGroups = [
  { key: 'allergies', label: 'حساسیت‌های دارویی و پزشکی' },
  { key: 'conditions', label: 'بیماری‌های زمینه‌ای' },
  { key: 'medications', label: 'داروهای مصرفی' },
] as const;
export type MedicalTextKey = typeof medicalTextGroups[number]['key'];
export type MedicalTextValues = Record<MedicalTextKey,string>;
type Allergy = NonNullable<PatientMedicalWriteInput['allergies']>[number];
type Condition = NonNullable<PatientMedicalWriteInput['conditions']>[number];
type Medication = NonNullable<PatientMedicalWriteInput['medications']>[number];
const names = (value:string) => value.split(/\r?\n/).map(line=>line.trim()).filter(Boolean);

export function medicalTextValues(data: PatientMedicalWriteInput): MedicalTextValues {
  return {
    allergies: (data.allergies ?? []).map(item=>item.substance).join('\n'),
    conditions: (data.conditions ?? []).map(item=>item.name).join('\n'),
    medications: (data.medications ?? []).map(item=>item.name).join('\n'),
  };
}

function withNames<T>(text:string, previous:T[], get:(value:T)=>string, make:(name:string)=>T):T[] {
  const existing = new Map<string,T[]>();
  for (const item of previous) {
    const key=get(item).trim();
    existing.set(key,[...(existing.get(key) ?? []),item]);
  }
  return names(text).map(name=>existing.get(name)?.shift() ?? make(name));
}

export function medicalTextPayload(previous: PatientMedicalWriteInput, text: MedicalTextValues): PatientMedicalWriteInput {
  const original=medicalTextValues(previous);
  const result={...previous};
  // Keep the original clinical fields when a line is unchanged.
  if(text.allergies!==original.allergies) result.allergies=withNames<Allergy>(text.allergies, previous.allergies ?? [], x=>x.substance, substance=>({substance,severity:'unknown'}));
  if(text.conditions!==original.conditions) result.conditions=withNames<Condition>(text.conditions, previous.conditions ?? [], x=>x.name, name=>({name}));
  if(text.medications!==original.medications) result.medications=withNames<Medication>(text.medications, previous.medications ?? [], x=>x.name, name=>({name}));
  result.confirmed_absent=(previous.confirmed_absent ?? []).filter(key=>!(key in text) || !names(text[key as MedicalTextKey]).length);
  return result;
}
