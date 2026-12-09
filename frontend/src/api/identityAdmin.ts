import { apiRequest } from './client';

export type AdminUser = {
  id: number;
  username: string;
  first_name: string;
  last_name: string;
  is_active: boolean;
  is_locked: boolean;
  must_change_password: boolean;
  account_status: 'active' | 'inactive' | 'locked';
  date_joined: string;
  last_login: string | null;
  roles: string[];
};

export type AdminRole = {
  id: number;
  code: string;
  name: string;
  is_active: boolean;
  permissions: string[];
};

export type PermissionCatalogItem = {
  id: number;
  code: string;
  description: string;
};

export type AdminPage<T> = {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
};

const root = 'api/v1/admin/identity/';

export const identityAdminApi = {
  listUsers(page = 1, pageSize = 50): Promise<AdminPage<AdminUser>> {
    return apiRequest(root + 'users/?page=' + page + '&page_size=' + pageSize);
  },
  createUser(input: { username: string; first_name: string; last_name: string; password: string }): Promise<AdminUser> {
    return apiRequest(root + 'users/', { method: 'POST', body: JSON.stringify(input) });
  },
  updateUser(id: number, input: { first_name: string; last_name: string }): Promise<AdminUser> {
    return apiRequest(root + 'users/' + id + '/', { method: 'PATCH', body: JSON.stringify(input) });
  },
  assignRoles(id: number, roleIds: number[]): Promise<AdminUser> {
    return apiRequest(root + 'users/' + id + '/roles/', { method: 'PUT', body: JSON.stringify({ role_ids: roleIds }) });
  },
  resetPassword(id: number, password: string): Promise<void> {
    return apiRequest(root + 'users/' + id + '/password/', { method: 'POST', body: JSON.stringify({ password }) });
  },
  setUserStatus(id: number, action: 'lock' | 'unlock' | 'activate' | 'deactivate'): Promise<AdminUser> {
    return apiRequest(root + 'users/' + id + '/' + action + '/', { method: 'POST' });
  },
  listRoles(page = 1, pageSize = 100): Promise<AdminPage<AdminRole>> {
    return apiRequest(root + 'roles/?page=' + page + '&page_size=' + pageSize);
  },
  createRole(input: { code: string; name: string; permission_ids: number[] }): Promise<AdminRole> {
    return apiRequest(root + 'roles/', { method: 'POST', body: JSON.stringify(input) });
  },
  updateRole(id: number, input: { name: string; is_active: boolean; permission_ids?: number[] }): Promise<AdminRole> {
    return apiRequest(root + 'roles/' + id + '/', { method: 'PATCH', body: JSON.stringify(input) });
  },
  listPermissions(): Promise<PermissionCatalogItem[]> {
    return apiRequest(root + 'permissions/');
  },
};
