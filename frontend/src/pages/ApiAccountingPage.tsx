import { BarChart3, CalendarDays, Home, Layers, ShieldCheck, UserRound, Users } from 'lucide-react';
import { AccountingOverview } from './AccountingOverview';
import { useState } from 'react';
import { patientsApi, type ApiPatient } from '../api/patients';
import { formatApiError } from '../api/client';
import { useClinic } from '../context/ClinicContext';
import { useClinicNavigationOptional } from '../context/ClinicNavigationContext';
import { PatientQuickPicker } from '../components/common/PatientQuickPicker';
import { formatRial, toPersianDigits } from '../utils/jalali';
import { ApiFinanceOperationsPage } from './ApiFinanceOperationsPage';
import { ApiDoctorReportsPanel } from './ApiDoctorReportsPanel';
import { ApiStaffPayrollPage } from './ApiStaffPayrollPage';
import { ApiDebtorsRegister } from './ApiDebtorsRegister';
import { ApiInsuranceBatchRegister } from './ApiInsuranceBatchRegister';
import { ApiOrganizationInstallmentDues } from './ApiOrganizationInstallmentDues';
import { RecordPaymentHistory } from './RecordPaymentHistory';
import { WorkspaceTabs, workspaceButton, workspaceCard } from './ReferenceWorkspaceUi';

type Tab='summary'|'account'|'expenses'|'debtors'|'payroll'|'claims'|'installments';

function AccountDetails({patient,grants,onReset}:{patient:ApiPatient;grants:readonly string[];onReset:()=>void}){
  const balance=patient.financial_summary;
  const history=grants.some(code=>['finance.patient_payment.view','finance.view_installment_plan','finance.apply_patient_discount'].includes(code));
  return <section className="space-y-3">
    <article className={workspaceCard+' space-y-3'}>
      <header className="flex flex-wrap items-center justify-between gap-2"><h3 className="font-bold">{patient.first_name} {patient.last_name} · پروندهٔ {toPersianDigits(patient.file_number)}</h3>
        <button type="button" className={workspaceButton} onClick={onReset}>تغییر پرونده / بازگشت به نمای کل</button></header>
      {balance?<dl className="grid gap-3 sm:grid-cols-3">
        <div><dt>ماندهٔ حساب</dt><dd className="font-bold">{balance.balance_rial===0?'تسویه کامل':formatRial(Math.abs(balance.balance_rial))+' ریال '+(balance.balance_rial>0?'بدهکار':'بستانکار')}</dd></div>
        <div><dt>بدهی خارج از اقساط</dt><dd className="font-bold">{formatRial(balance.non_installment_debt_rial)} ریال</dd></div>
        <div><dt>ماندهٔ اقساط</dt><dd className="font-bold">{formatRial(balance.installment_remaining_rial)} ریال</dd></div>
      </dl>:<p>خلاصهٔ مالی این پرونده از سرور دریافت نشد.</p>}
    </article>
    {history&&<RecordPaymentHistory patientId={patient.id} grants={grants}/>}
  </section>;
}

export function ApiAccountingPage(){
  const {currentUser}=useClinic();
  const grants=currentUser?.apiPermissionCodes??[];
  const has=(...codes:string[])=>codes.every(code=>grants.includes(code));
  const panel=useClinicNavigationOptional()?.activePanel;
  const [tab,setTab]=useState<Tab>(panel==='installments'||panel==='debtors'?panel:'summary');
  const [patient,setPatient]=useState<ApiPatient|null>(null);
  const [loading,setLoading]=useState(false);
  const [error,setError]=useState('');
  const [staff,setStaff]=useState(false);
  const nonReception=currentUser?.role!=='receptionist';
  const canReports=nonReception&&has('finance.reports');
  const canAccount=has('patients.read')&&(has('finance.patient_summary.read')||canReports);
  const canDoctor=nonReception&&(has('doctors.read')||has('workforce.manage'))&&has('payroll.doctor_commission.view');
  const canStaff=nonReception&&has('payroll.statement.view');
  const tabs: {id:Tab;label:string;available:boolean}[]=[
    {id:'summary',label:'خلاصه شاخص‌های مالی',available:canReports||has('finance.cashbox.view')||has('finance.cashbox.adjust')},
    {id:'account',label:'تراکنش‌های پرونده',available:canAccount},
    {id:'expenses',label:'هزینه‌های مطب',available:has('finance.expense.view')||has('finance.expense.create')},
    {id:'debtors',label:'فهرست بدهکاران',available:canReports&&has('patients.read')},
    {id:'payroll',label:'حقوق و دستمزد',available:canStaff||canDoctor},
    {id:'claims',label:'مطالبات شرکت‌های بیمه',available:canReports&&has('patients.read','insurance.claims.read')},
    {id:'installments',label:'طرح‌ها و اقساط',available:canReports&&has('patients.read','finance.view_installment_plan')},
  ];
  const visible=tabs.filter(item=>item.available);
  const icons = { summary: Home, account: UserRound, expenses: Layers, debtors: Users, payroll: UserRound, claims: ShieldCheck, installments: CalendarDays };
  const active=visible.find(item=>item.id===tab)?.id??visible[0]?.id;
  async function pick(candidate:ApiPatient){
    if(loading)return;
    setLoading(true);setError('');setTab('account');setPatient(null);
    try{setPatient(await patientsApi.get(candidate.id));}
    catch(cause){setError(formatApiError(cause,'دریافت حساب بیمار ناموفق بود.'));}
    finally{setLoading(false);}
  }
  if(!active)return <p role="alert">مجوز مشاهده حسابداری یا ثبت هزینه برای این حساب فعال نیست.</p>;
  return <section className="accounting-workspace" dir="rtl">
    <header className="acct-header">
      <div><p>خانه / حسابداری</p><h2><BarChart3 size={24} aria-hidden="true"/>حسابداری و مدیریت مالی</h2></div>
      {canAccount && active !== 'account' && <PatientQuickPicker compact title="جستجوی حساب بیمار" label="شماره پرونده، نام یا کد ملی بیمار" submitText="جستجوی حساب بیمار" actionLabel="مشاهده حساب" onPick={candidate => void pick(candidate)}/>}
    </header>
    <nav className="acct-tabs" aria-label="بخش‌های حسابداری">
      {visible.filter(item => item.id !== 'account' || active === 'account').map(item => { const Icon = icons[item.id]; return <button type="button" key={item.id} aria-pressed={active === item.id} onClick={() => setTab(item.id)}><Icon size={16} aria-hidden="true"/>{item.label}</button>; })}
    </nav>
    {active==='summary'&&<>
      <AccountingOverview canReports={canReports} canCashbox={has('finance.cashbox.view')} canRecent={nonReception && has('finance.patient_payment.view')} canPrint={has('finance.patient_payment.print')}/>
      {(has('finance.cashbox.view')||has('finance.cashbox.adjust'))&&<details className="acct-card"><summary>جزئیات و عملیات صندوق</summary><ApiFinanceOperationsPage key="summary" initialSection="cashbox" allowedSections={['cashbox']} embeddedAccounting/></details>}
    </>}
    {active==='expenses'&&<ApiFinanceOperationsPage key="expenses" initialSection="expenses" allowedSections={['expenses']} embeddedAccounting/>}
    {active==='account'&&(patient?<AccountDetails patient={patient} grants={grants} onReset={()=>setPatient(null)}/>:<div className="space-y-3">
      {loading?<p role="status">در حال دریافت حساب بیمار…</p>:<PatientQuickPicker title="جست‌وجوی حساب بیمار" actionLabel="نمایش حساب" onPick={candidate=>void pick(candidate)}/>}
      {error&&<p role="alert">{error}</p>}
    </div>)}
    {active==='debtors'&&<ApiDebtorsRegister/>}
    {active==='claims'&&<ApiInsuranceBatchRegister/>}
    {active==='installments'&&<ApiOrganizationInstallmentDues initiallyOpen/>}
    {active==='payroll'&&<>
      {canDoctor&&canStaff&&<WorkspaceTabs label="نوع حقوق و دستمزد" tabs={[{id:'doctor',label:'کارانه پزشکان'},{id:'staff',label:'حقوق کارکنان'}]} active={staff?'staff':'doctor'} onChange={value=>setStaff(value==='staff')}/>}
      {(canStaff&&(!canDoctor||staff))?<ApiStaffPayrollPage/>:<ApiDoctorReportsPanel/>}
    </>}
  </section>;
}
