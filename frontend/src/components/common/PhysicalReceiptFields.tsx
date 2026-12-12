export type PhysicalReceipts = {
  physical_pre_treatment_photo_received?: boolean;
  physical_post_treatment_photo_received?: boolean;
  physical_cbct_received?: boolean;
};

const physicalReceiptLabels = [
  ['physical_pre_treatment_photo_received', 'نسخهٔ فیزیکی عکس قبل از کار تحویل شد'],
  ['physical_post_treatment_photo_received', 'نسخهٔ فیزیکی عکس پایان کار تحویل شد'],
  ['physical_cbct_received', 'نسخهٔ فیزیکی CBCT تحویل شد'],
] as const;

export function PhysicalReceiptFields({values,onChange,disabled=false,compact=false}:{
  values:PhysicalReceipts; onChange:(values:PhysicalReceipts)=>void; disabled?:boolean; compact?:boolean;
}) {
  return <fieldset disabled={disabled} className={"physical-receipts rounded-xl border border-[var(--border)] p-3"+(compact?" physical-receipts-compact":"")}>
    <legend className="px-1 text-sm font-bold">{compact?"مدارک و تصاویر (نسخهٔ فیزیکی)":"تحویل نسخهٔ فیزیکی"}</legend>
    {!compact&&<p className="mb-2 text-xs text-[var(--text-muted)]">فقط تحویل نسخهٔ فیزیکی ثبت می‌شود. نیاز به بارگذاری فایل نیست.</p>}
    <div className="grid gap-2">{physicalReceiptLabels.map(([key,label])=><label key={key} className="flex items-start gap-2 text-sm">
      <input type="checkbox" className="size-4 shrink-0" checked={!!values[key]} onChange={event=>onChange({...values,[key]:event.target.checked})}/>{compact?label.replace("نسخهٔ فیزیکی ","").replace(" تحویل شد",""):label}
    </label>)}</div>
  </fieldset>;
}
