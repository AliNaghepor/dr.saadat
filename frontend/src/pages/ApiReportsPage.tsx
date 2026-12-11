import { useState } from 'react';
import { ApiDashboardPage } from './ApiDashboardPage';
import { ApiPaymentBreakdownReport } from './ApiPaymentBreakdownReport';
import { useClinic } from '../context/ClinicContext';

export function ApiReportsPage() {
  const { currentUser } = useClinic();
  const [tab, setTab] = useState<'clinic' | 'payments'>('clinic');
  if (currentUser?.role === 'receptionist' || !currentUser?.apiPermissionCodes?.includes('finance.reports')) {
    return <p role="alert">مجوز مشاهده گزارش‌ها برای این حساب فعال نیست.</p>;
  }
  return <section className="space-y-4" dir="rtl">
    <nav className="flex flex-wrap gap-2" aria-label="گزارش‌های مدیریتی">
      {([{ key: 'clinic', label: 'عملکرد مطب' }, { key: 'payments', label: 'تفکیک پرداخت‌ها' }] as const).map(item =>
        <button key={item.key} type="button" aria-current={tab === item.key ? 'page' : undefined}
          className={'rounded-lg px-4 py-2 text-sm ' + (tab === item.key ? 'bg-[#8B5CF6] text-white' : 'border border-[#3D4050]')}
          onClick={() => setTab(item.key)}>{item.label}</button>)}
    </nav>
    {tab === 'clinic' ? <ApiDashboardPage reportMode/> : <ApiPaymentBreakdownReport/>}
  </section>;
}
