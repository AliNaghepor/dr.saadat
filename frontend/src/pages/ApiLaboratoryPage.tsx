import { useState } from 'react';
import { FlaskConical, Plus, Search } from 'lucide-react';
import type { ApiPatient } from '../api/patients';
import { useClinic } from '../context/ClinicContext';
import { useApiLicenseStatus } from '../components/auth/ApiLicenseActivation';
import { PatientQuickPicker } from '../components/common/PatientQuickPicker';
import { ApiLaboratoryOrdersPanel } from './ApiLaboratoryOrdersPanel';
import { canAccessClinicModule } from '../utils/authorization';

const button = 'rounded-xl border border-[#3D4050] px-4 py-2 text-sm font-bold';
export function ApiLaboratoryPage() {
  const { currentUser } = useClinic();
  const grants = currentUser?.apiPermissionCodes ?? [];
  const readOnly = useApiLicenseStatus()?.read_only === true;
  const [mode,setMode]=useState<'new'|'search'|null>(null);
  const [patient, setPatient] = useState<ApiPatient | null>(null);
  if (!canAccessClinicModule(currentUser, 'laboratory')) return <p role="alert">مجوز دسترسی به لابراتوار را ندارید.</p>;
  const canCreate = !readOnly && grants.includes('treatments.lab.create');
  const canRead = grants.includes('treatments.lab.read');
  const picker = mode ?? (canCreate && !canRead ? 'new' : null);
  return <section className="lab-workspace" dir="rtl">
    <header className="lab-page-header">
      <div><p>خانه / لابراتوار</p><h2><FlaskConical size={23} aria-hidden="true"/>مدیریت ارسال و دریافت لابراتوار</h2></div>
      <div className="flex flex-wrap gap-2">
        {canCreate&&<button type="button" className="lab-primary" aria-expanded={picker==='new'} onClick={()=>{setMode('new');setPatient(null);}}><Plus size={16} aria-hidden="true"/>ثبت ارسال جدید</button>}
      </div>
    </header>
    {readOnly && <p role="status">حالت فقط مشاهده؛ ثبت و تغییر سفارش در دسترس نیست.</p>}
    {picker && !patient && <PatientQuickPicker title={picker==='new'?'انتخاب بیمار برای ارسال لابراتوار':'فیلتر سفارش‌ها بر اساس بیمار'} actionLabel="انتخاب بیمار" compact onPick={setPatient}/>}
    {patient && <div className="lab-picked"><strong>بیمار: {patient.first_name} {patient.last_name}</strong><button type="button" className={button} onClick={()=>{setPatient(null);setMode(null);}}>{picker==='new'&&!canRead?'انتخاب بیمار دیگر':'پاک‌کردن انتخاب بیمار'}</button></div>}
    {picker==='new' && patient && canCreate && <ApiLaboratoryOrdersPanel key={'new:'+patient.id} patientId={patient.id} grants={grants} readOnly={readOnly} createOnly onCreated={()=>{setPatient(null);setMode(null);}}/>}
    {canRead && <ApiLaboratoryOrdersPanel key={picker==='search'&&patient?patient.id:'all'} patientId={picker==='search'?patient?.id:undefined} grants={grants} readOnly={readOnly} toolbar={<button type="button" className={button} aria-expanded={mode==='search'} onClick={()=>{setMode(mode==='search'?null:'search');setPatient(null);}}><Search size={16} aria-hidden="true"/>جستجوی بیمار یا پرونده</button>}/>}
  </section>;
}