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
