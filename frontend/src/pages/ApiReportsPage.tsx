import { useState } from 'react';
import { ApiDashboardPage } from './ApiDashboardPage';
import { ApiPaymentBreakdownReport } from './ApiPaymentBreakdownReport';
import { ApiDoctorReportsPanel } from './ApiDoctorReportsPanel';
import { useClinic } from '../context/ClinicContext';

export function ApiReportsPage() {
  const { currentUser } = useClinic();
  const [tab, setTab] = useState<'clinic' | 'payments' | 'doctors'>('clinic');
  const grants = currentUser?.apiPermissionCodes ?? [];
  const canDoctors = (grants.includes('doctors.read') || grants.includes('workforce.manage')) && ((grants.includes('patients.read') && grants.includes('treatments.read')) || grants.includes('payroll.doctor.commission.view'));
  const activeTab = tab === 'doctors' && !canDoctors ? 'clinic' : tab;
  if (currentUser?.role === 'receptionist' || !currentUser?.apiPermissionCodes?.includes('finance.reports')) {
    return <p role="alert">مجوز مشاهده گزارش‌ها برای این حساب فعال نیست.</p>;
  }
  return <section className="space-y-4" dir="rtl">
    <nav className="flex flex-wrap gap-2" aria-label="گزارش‌های مدیریتی">
      {([{ key: 'clinic', label: 'عملکرد مطب' }, { key: 'payments', label: 'تفکیک پرداخت‌ها' }, { key: 'doctors', label: 'گزارش پزشکان' }] as const).filter(item => item.key !== 'doctors' || canDoctors).map(item =>
        <button key={item.key} type="button" aria-current={activeTab === item.key ? 'page' : undefined}
          className={'rounded-lg px-4 py-2 text-sm ' + (activeTab === item.key ? 'bg-[#8B5CF6] text-white' : 'border border-[#3D4050]')}
          onClick={() => setTab(item.key)}>{item.label}</button>)}
    </nav>
    {activeTab === 'clinic' ? <ApiDashboardPage reportMode/> : activeTab === 'doctors' ? <ApiDoctorReportsPanel/> : <ApiPaymentBreakdownReport/>}
  </section>;
}
