import { PhysicalReceiptFields, type PhysicalReceipts } from '../components/common/PhysicalReceiptFields';
import { useState } from 'react';
import { medicalTextGroups, medicalTextPayload, medicalTextValues } from '../utils/patientMedicalText';
import type { PatientMedicalWriteInput } from '../api/patients';

export function RecordMedicalEditor({ draft, busy, onCancel, onSave }: {
  draft: PatientMedicalWriteInput;
  busy: boolean;
  onCancel: () => void;
  onSave: (value: PatientMedicalWriteInput) => void | Promise<void>;
}) {
  const [values,setValues] = useState(()=>medicalTextValues(draft));
  const [physical,setPhysical]=useState<PhysicalReceipts>(()=>({
    physical_pre_treatment_photo_received:draft.physical_pre_treatment_photo_received,
    physical_post_treatment_photo_received:draft.physical_post_treatment_photo_received,
    physical_cbct_received:draft.physical_cbct_received,
  }));
  const [hasOpg,setHasOpg] = useState(!!draft.has_opg);
  return <div className="record-medical-edit space-y-3">
    {medicalTextGroups.map(({key,label})=><label key={key} className="block text-sm">
      {label}
      <textarea className="mt-1 block w-full resize-y rounded-lg border p-2" value={values[key]}
        disabled={busy} rows={2} placeholder="هر مورد در یک خط"
        onChange={event=>setValues(old=>({...old,[key]:event.target.value}))}/>
    </label>)}
    <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={hasOpg}
      disabled={busy} onChange={event=>setHasOpg(event.target.checked)}/> تصویر OPG تحویل شده است</label>
    <PhysicalReceiptFields values={physical} onChange={setPhysical} disabled={busy}/>
    <div className="flex justify-end gap-3">
      <button type="button" className="record-button" disabled={busy} onClick={onCancel}>انصراف</button>
      <button type="button" className="record-button record-primary" disabled={busy}
        onClick={()=>void onSave(medicalTextPayload({...draft,...physical,has_opg:hasOpg},values))}>
        {busy?'در حال ذخیره…':'ذخیره سوابق پزشکی'}
      </button>
    </div>
  </div>;
}
