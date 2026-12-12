/**
 * @license
 * SPDX-License-Identifier: Apache-2.0
 */

import React from 'react';
import {
  LayoutDashboard,
  Users,
  Calendar,
  CreditCard,
  ShieldCheck,
  Calculator,
  UserCheck,
  Package,
  BarChart3,
  Printer,
  Settings,
  LogOut,
  Lock,
  Blocks,
  FlaskConical,
} from 'lucide-react';
import { useClinic } from '../../context/ClinicContext';
import { useClinicNavigation } from '../../context/ClinicNavigationContext';
import { canAccessClinicModule } from '../../utils/authorization';
import { additionalClinicFeatures } from '../../utils/additionalClinicFeatures';

interface SidebarItem {
  id: string;
  label: string;
  icon: React.ReactNode;
  featureKey?: string;
  requiredPermission?: string;
}

export const Sidebar: React.FC = () => {
  const { logout, isFeatureLocked, currentUser } = useClinic();
  const { activeModule, setActiveModule } = useClinicNavigation();

  const allNavItems: SidebarItem[] = [
    {
      id: 'dashboard',
      label: 'داشبورد',
      icon: <LayoutDashboard size={19} />,
      requiredPermission: 'access_dashboard_page',
    },
    {
      id: 'patients',
      label: 'پرونده بیماران',
      icon: <Users size={19} />,
      featureKey: 'module_patients',
      requiredPermission: 'access_patients_page',
    },
    {
      id: 'appointments',
      label: 'نوبت‌دهی',
      icon: <Calendar size={19} />,
      featureKey: 'module_appointments',
      requiredPermission: 'access_appointments_page',
    },
    {
      id: 'treatments',
      label: 'ثبت درمان',
      icon: (
        <svg className="w-5 h-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
          <path d="M12 2C7.5 2 4 4.5 4 8c0 3 1.5 6 2.5 9 1 3 2 5 3.5 5 1.5 0 1.5-3 2-5 .5 2 .5 5 2 5 1.5 0 2.5-2 3.5-5 1-3 2.5-6 2.5-9 0-3.5-3.5-6-8-6z" />
          <path d="M9 7c1 1 2 1 3 0" />
        </svg>
      ),
      featureKey: 'module_treatments',
      requiredPermission: 'access_treatments_page',
    },
    {
      id: 'laboratory',
      label: 'لابراتوار',
      icon: <FlaskConical size={19} />,
    },
    {
      id: 'payments',
      label: 'پرداخت و اقساط',
      icon: <CreditCard size={19} />,
      featureKey: 'module_payments',
      requiredPermission: 'access_payments_page',
    },
    {
      id: 'insurance',
      label: 'بیمه و تعرفه',
      icon: <ShieldCheck size={19} />,
      featureKey: 'module_insurance',
      requiredPermission: 'access_insurance_page',
    },
    {
      id: 'accounting',
      label: 'حسابداری',
      icon: <Calculator size={19} />,
      featureKey: 'module_accounting',
      requiredPermission: 'access_accounting_page',
    },
    {
      id: 'staff',
      label: 'مدیریت پرسنل',
      icon: <UserCheck size={19} />,
      featureKey: 'module_staff',
      requiredPermission: 'access_staff_page',
    },
    {
      id: 'inventory',
      label: 'انبار',
      icon: <Package size={19} />,
      featureKey: 'module_inventory',
      requiredPermission: 'access_inventory_page',
    },
    {
      id: 'reports',
      label: 'گزارش‌گیری',
      icon: <BarChart3 size={19} />,
      featureKey: 'module_reports',
      requiredPermission: 'access_reports_page',
    },
    {
      id: 'documents',
      label: 'اسناد و چاپ',
      icon: <Printer size={19} />,
      featureKey: 'module_documents',
      requiredPermission: 'access_documents_page',
    },
    {
      id: 'settings',
      label: 'تنظیمات',
      icon: <Settings size={19} />,
      requiredPermission: 'access_settings_page',
    },
  ];

  // One shared rule controls module entry. Data exposure and mutations remain
  // separately authorized by the Context and Electron's IPC storage layer.
  const visibleNavItems = allNavItems.filter((item) => {
    if (item.featureKey && isFeatureLocked(item.featureKey)) return false;
    return canAccessClinicModule(currentUser, item.id);
  });

  const navGroups = [
    { title: 'مراجعین و درمان', ids: ['dashboard', 'patients', 'appointments', 'treatments', 'laboratory'] },
    { title: 'مالی و بیمه', ids: ['payments', 'insurance', 'accounting'] },
    { title: 'مدیریت کلینیک', ids: ['staff', 'inventory', 'reports', 'documents', 'settings'] },
  ];

  const showAdditions = currentUser?.authorizationSource === 'api' && additionalClinicFeatures(currentUser.apiPermissionCodes ?? []).includes('warehouses');

  // If current activeModule is not in visibleNavItems, fallback to first visible item
  React.useEffect(() => {
    if (activeModule === 'additions' && showAdditions) return;
    if (visibleNavItems.length > 0 && !visibleNavItems.some((item) => item.id === activeModule)) {
      setActiveModule(visibleNavItems[0].id);
    }
  }, [visibleNavItems, activeModule, setActiveModule, showAdditions]);

  return (
    <aside className="app-sidebar sidebar-purple w-[196px] min-[1180px]:w-[240px] shrink-0 bg-[#20212B] border-l border-[#30323E] flex flex-col justify-between py-4 select-none h-full overflow-y-auto">
      {/* Navigation Items List */}
      <nav aria-label="بخش‌های برنامه" className="space-y-1 px-3">
        {navGroups.map(group => {
          const items = visibleNavItems.filter(item => group.ids.includes(item.id));
          if (!items.length) return null;
          return <div className="clinic-nav-group" key={group.title}>
            <p className="clinic-nav-group-title">{group.title}</p>
            {items.map((item) => {
          const isActive = activeModule === item.id;
          const isLocked = item.featureKey ? isFeatureLocked(item.featureKey) : false;

          return (
            <button
              key={item.id}
              aria-current={isActive ? "page" : undefined}
              onClick={() => {
                if (isLocked) {
                  alert('این قابلیت توسط مسئول فنی قفل شده است.');
                  return;
                }
                setActiveModule(item.id);
              }}
              title={isLocked ? 'این قابلیت توسط مسئول فنی قفل شده است' : item.label}
              className={`app-nav-item w-full h-11 flex items-center justify-between px-3.5 rounded-xl text-sm font-medium transition-all duration-150 cursor-pointer ${
                isActive
                  ? 'app-nav-item-active bg-[#352746] text-white shadow-sm border-r-4 border-[#8B5CF6]'
                  : isLocked
                  ? 'app-nav-item-locked text-[#85869A]/60 bg-[#171821]/40 cursor-not-allowed'
                  : 'app-nav-item-idle text-[#B9B8C8] hover:text-[#F4F3F8] hover:bg-[#2B2D39]'
              }`}
            >
              <div className="flex items-center gap-3">
                <span aria-hidden="true" className={isActive ? 'text-[#8B5CF6]' : 'text-[#85869A]'}>
                  {item.icon}
                </span>
                <span>{item.label}</span>
              </div>

              {isLocked && (
                <span title="قفل توسط مسئول فنی">
                  <Lock size={14} className="text-[#EF5B6B]" />
                </span>
              )}
            </button>
          );
            })}
          </div>;
        })}
        {showAdditions&&<div className="mt-3 border-t border-[#533c76] pt-2">
          <button type="button" aria-current={activeModule==='additions'?'page':undefined}
            className={'app-nav-item flex min-h-10 w-full items-center gap-2 rounded-xl px-3 text-xs font-semibold '+(activeModule==='additions'?'app-nav-item-active':'app-nav-item-idle')}
            onClick={()=>setActiveModule('additions')}><Blocks size={17} aria-hidden="true"/> افزوده‌ها برای جانمایی</button>
        </div>}
      </nav>

      {/* Bottom Logout Button matching Screenshot */}
      <div className="px-3 pt-4 border-t border-[#30323E]">
        <button
          onClick={logout}
          className="app-sidebar-logout w-full h-11 bg-gradient-to-r from-[#8B5CF6] to-[#7442D8] hover:from-[#9B70FA] hover:to-[#8B5CF6] active:scale-[0.98] text-white rounded-xl font-semibold text-sm flex items-center justify-center gap-2.5 transition-all shadow-md shadow-[#8B5CF6]/25"
        >
          <LogOut size={18} className="rotate-180" />
          <span>خروج از سیستم</span>
        </button>
      </div>
    </aside>
  );
};
