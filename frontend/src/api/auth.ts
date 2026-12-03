import type { Permission, User, UserRole } from '../types';
import { apiRequest, clearCsrfToken, obtainCsrfToken, updateCsrfToken } from './client';

export type AuthenticatedUser = {
  username: string;
  is_superuser: boolean;
  account_status: 'active' | 'inactive' | 'locked';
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
  'patients.read': [
    'view_patients',
    'access_patients_page',
    'view_patient_page_header',
    'view_patient_search',
    'view_patient_list',
    'open_patient_record',
  ],
  'patients.create': ['create_patients'],
  'patients.update': ['edit_patients'],
  'clinical.confidential.read': ['view_patient_medical_history'],
  'doctors.read': ['select_doctors'],
  'workforce.manage': [
    'access_staff_page',
    'view_staff',
    'create_staff',
    'edit_staff',
    'manage_staff',
  ],
  'users.manage': [
    'view_users',
    'create_users',
    'edit_users',
    'deactivate_users',
    'reset_user_passwords',
  ],
  'roles.manage': ['view_permissions', 'manage_permissions'],
  'audit.read': ['view_audit'],
  'settings.manage': ['access_settings_page', 'manage_settings'],
};

const FRONTEND_ROLES = new Set<UserRole>([
  'manager',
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
  const role = user.roles.find((candidate): candidate is UserRole =>
    FRONTEND_ROLES.has(candidate as UserRole) && candidate !== 'manager',
  ) || 'tech_admin';
  const permissions = [...new Set(
    user.permissions.flatMap((code) => DJANGO_PERMISSION_MAP[code] || []),
  )];

  return {
    id: user.username,
    username: user.username,
    fullName: user.username,
    role,
    roleTitle: user.roles.length ? user.roles.join('، ') : 'کاربر مطب',
    permissions,
    isActive: user.account_status === 'active',
    mustChangePassword: false,
    authorizationSource: 'api',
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
