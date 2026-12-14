import { useState } from 'react';
import { ApiClinicIntervalReport } from './ApiClinicIntervalReport';
import { ApiPaymentBreakdownReport } from './ApiPaymentBreakdownReport';
import { ApiDoctorReportsPanel } from './ApiDoctorReportsPanel';
import { ApiDebtorsRegister } from './ApiDebtorsRegister';
import { ApiInsuranceBatchRegister } from './ApiInsuranceBatchRegister';
import { ApiOrganizationInstallmentDues } from './ApiOrganizationInstallmentDues';
import { BarChart3 } from 'lucide-react';
import { ReviewWorkspaceHeader, ReviewWorkspaceNav } from './ReportsDocumentsLayout';
import { useClinic } from '../context/ClinicContext';
import { useClinicNavigationOptional } from '../context/ClinicNavigationContext';

type Tab='daily'|'doctor'|'debtors'|'claims'|'range'|'organizations'|'payments';

export function ApiReportsPage(){
  const {currentUser}=useClinic();
  const grants=currentUser?.apiPermissionCodes??[];
  const has=(...codes:string[])=>codes.every(code=>grants.includes(code));
  const panel=useClinicNavigationOptional()?.activePanel;
  const [tab,setTab]=useState<Tab>(()=>panel==='doctor'||panel==='payments'||panel==='organizations'?panel:'daily');
  if(currentUser?.role==='receptionist'||!has('finance.reports'))return <p role="alert">مجوز مشاهده گزارش‌های مالی برای این حساب فعال نیست.</p>;
  const canDoctor=(has('doctors.read')||has('workforce.manage'))&&(has('patients.read','treatments.read')||has('payroll.doctor_commission.view'));
  const all:{id:Tab;label:string;available:boolean}[]=[
    {id:'daily',label:'گزارش جامع فعالیت روزانه',available:true},
    {id:'doctor',label:'عملکرد و تسویه‌حساب پزشک معالج',available:canDoctor},
    {id:'debtors',label:'صورت بیماران بدهکار',available:has('patients.read')},
    {id:'claims',label:'تحلیل مطالبات و اسناد بیمه‌ها',available:has('patients.read','insurance.claims.read')},
    {id:'range',label:'عملکرد از تاریخ تا تاریخ',available:true},
    {id:'organizations',label:'سررسید اقساط سازمان‌ها',available:has('patients.read','finance.view_installment_plan')},
    {id:'payments',label:'تفکیک دریافتی‌ها',available:true},
  ];
  const tabs=all.filter(item=>item.available);
  const active=tabs.some(item=>item.id===tab)?tab:'daily';
  return <section className="space-y-4" dir="rtl">
    <ReviewWorkspaceHeader breadcrumb="گزارش‌گیری" title="گزارش‌های مطب" icon={BarChart3} description="عملکرد، دریافتی‌ها و مطالبات را در بازهٔ دلخواه بررسی کنید."/>
    <ReviewWorkspaceNav label="گزارش‌های مطب" tabs={tabs} active={active} onChange={setTab}/>
    <div className="min-w-0" aria-label={tabs.find(item=>item.id===active)?.label}>
    {active==='daily'&&<ApiClinicIntervalReport key="daily" daily grants={grants}/>}
    {active==='range'&&<ApiClinicIntervalReport key="range" daily={false} grants={grants}/>}
    {active==='doctor'&&<ApiDoctorReportsPanel/>}
    {active==='debtors'&&<ApiDebtorsRegister/>}
    {active==='claims'&&<ApiInsuranceBatchRegister/>}
    {active==='organizations'&&<ApiOrganizationInstallmentDues initiallyOpen/>}
    {active==='payments'&&<ApiPaymentBreakdownReport/>}
    </div>
  </section>;
}
