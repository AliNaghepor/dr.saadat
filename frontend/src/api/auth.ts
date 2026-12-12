import type { Permission, User, UserRole } from '../types';
import { apiRequest, clearCsrfToken, obtainCsrfToken, updateCsrfToken } from './client';

export type AuthenticatedUser = {
  username: string;
  is_superuser: boolean;
  account_status: 'active' | 'inactive' | 'locked';
  must_change_password?: boolean;
  roles: string[];
  permissions: string[];
};

type LoginResponse = {
  user: AuthenticatedUser;
  csrf_token: string;
};

/**
 * The Django API is authoritative. This deliberately maps only permission
 * codes whose meaning is established by the current backend permission matrix.
 * Unknown server permissions are ignored rather than guessed.
 */
const DJANGO_PERMISSION_MAP: Record<string, Permission[]> = {
  // Only explicitly supported UI capabilities are bridged here. Module-entry
  // grants never authorize an operation; API screens still check raw Django grants.
  'patients.read': [
    'view_patients',
    'access_patients_page',
    'view_patient_page_header',
    'view_patient_search',
    'view_patient_list',
  ],
  // Appointment list access opens the API page. Write operations are gated
  // separately by their raw Django grants in ApiAppointmentsPage.
  'appointments.read': [
    'access_appointments_page',
    'view_appointments',
  ],
  // Operational staff read and management grants are bridged separately;
  // the API screen uses raw Django grants to gate create/update actions.
  'staff.directory.view': [
    'access_staff_page',
    'view_staff',
  ],
  'staff.directory.manage': [
    'access_staff_page',
    'view_staff',
  ],
  // Doctor profiles are a separate workforce resource from operational staff.
  'doctors.read': ['access_staff_page'],
  'workforce.manage': ['access_staff_page'],
  // The financial report grant opens the reports module; its API screen checks
  // this raw grant again before issuing the read-only request.
  'finance.reports': ['access_reports_page', 'access_dashboard_page'],
  'treatments.read': ['access_treatments_page'],
  'treatments.lab.read': ['access_treatments_page'],
  'inventory.catalog.view': ['access_inventory_page'],
  'inventory.stock.view': ['access_inventory_page'],
  'inventory.unit.view': ['access_inventory_page'],
  'inventory.warehouse.view': ['access_inventory_page'],
  'settings.manage': ['access_settings_page'],
  'organizations.manage': ['access_settings_page'],
  'users.manage': ['access_settings_page'],
  'roles.manage': ['access_settings_page'],
  'audit.read': ['access_settings_page'],
  // Finance module entry is derived only from a relevant finance capability.
  // Every data request and write remains gated by its raw Django permission.
  'finance.patient_payment.view': ['access_payments_page'],
  'finance.cashbox.view': ['access_accounting_page'],
  'finance.cashbox.adjust': ['access_accounting_page'],
  'finance.expense.view': ['access_accounting_page'],
  'finance.expense.create': ['access_accounting_page'],
  'insurance.claims.read': ['access_insurance_page'],
  'insurance.claims.create': ['access_insurance_page'],
  'insurance.claims.review': ['access_insurance_page'],
  'insurance.receipts.read': ['access_insurance_page'],
  'insurance.receipts.create': ['access_insurance_page'],
};

const FRONTEND_ROLES = new Set<UserRole>([
  'receptionist',
  'insurance_manager',
  'assistant',
  'doctor',
  'accountant',
  'tech_admin',
  // manager and software_support are intentionally excluded: both have legacy UI shortcuts.
]);

export function toClinicUser(user: AuthenticatedUser): User {
  // The legacy manager role bypasses all client-side checks. Represent it as a
  // neutral UI role and rely exclusively on explicitly mapped API permissions.
  const reception = user.roles.some(code => ['receptionist', 'reception', 'secretary'].includes(code));
  const role = reception ? 'receptionist' : user.roles.find((candidate): candidate is UserRole =>
    FRONTEND_ROLES.has(candidate as UserRole) && candidate !== 'manager',
  ) || 'tech_admin';
  const permissions = [...new Set(
    user.permissions.flatMap((code) => DJANGO_PERMISSION_MAP[code] || []),
  )].filter(permission => !reception || (permission !== 'access_dashboard_page' && permission !== 'access_reports_page'));

  const raw = new Set(user.permissions);
  if (raw.has('patients.read') && (['finance.patient_payment.record','finance.view_installment_plan','finance.create_installment_plan','finance.view_zero_receipt','finance.create_zero_receipt','finance.apply_patient_discount'].some(code=>raw.has(code))) &&
      !permissions.includes('access_payments_page')) permissions.push('access_payments_page');
  const printRequirements = [
    ['patients.print'],
    ['finance.patient_payment.view', 'finance.patient_payment.print'],
    ['finance.view_zero_receipt', 'finance.patient_payment.print'],
    ['appointments.read', 'appointments.print'],
    ['insurance.referrals.read', 'insurance.referrals.print'],
  ];
  if (raw.has('patients.read') && (raw.has('documents.read') || printRequirements.some(codes => codes.every(code => raw.has(code))))) {
    permissions.push('access_documents_page');
  }

  if (raw.has('patients.read') && raw.has('insurance.referrals.read') && !permissions.includes('access_insurance_page')) permissions.push('access_insurance_page');

  return {
    id: user.username,
    username: user.username,
    fullName: user.username,
    role,
    roleTitle: user.roles.length ? user.roles.map(code=>code==='manager'?'مدیر مطب':code).join('، ') : 'کاربر مطب',
    permissions,
    isActive: user.account_status === 'active',
    mustChangePassword: user.must_change_password === true,
    authorizationSource: 'api',
    apiPermissionCodes: [...user.permissions],
  };
}

export async function getCurrentUser(): Promise<AuthenticatedUser> {
  return apiRequest<AuthenticatedUser>('api/v1/auth/me/');
}

export async function loginWithPassword(username: string, password: string): Promise<AuthenticatedUser> {
  await obtainCsrfToken();
  const response = await apiRequest<LoginResponse>('api/v1/auth/login/', {
    method: 'POST',
    body: JSON.stringify({ username, password }),
  });
  updateCsrfToken(response.csrf_token);
  return response.user;
}

export async function logoutFromServer(): Promise<void> {
  try {
    await apiRequest<void>('api/v1/auth/logout/', { method: 'POST' });
  } finally {
    clearCsrfToken();
  }
}

export async function bootstrapSession(): Promise<AuthenticatedUser | null> {
  try {
    return await getCurrentUser();
  } catch (error) {
    if (error instanceof Error && 'status' in error && (error as { status: number }).status === 401) {
      return null;
    }
    throw error;
  }
}

export async function changeServerPassword(currentPassword:string,newPassword:string):Promise<AuthenticatedUser> {
  await apiRequest<void>('api/v1/auth/password/change/',{method:'POST',body:JSON.stringify({current_password:currentPassword,new_password:newPassword})});
  clearCsrfToken();
  return getCurrentUser();
}
