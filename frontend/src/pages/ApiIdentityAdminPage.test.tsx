import test, { afterEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';

let grants = ['users.manage', 'roles.manage'];
let userRows = [{
  id: 8, username: 'reception', first_name: 'منشی', last_name: 'آزمایشی', is_active: true,
  is_locked: false, must_change_password: true, account_status: 'active' as const,
  date_joined: '2026-12-01T10:00:00Z', last_login: null, roles: ['receptionist'],
}];
const createCalls: Array<Record<string, unknown>> = [];
const assignCalls: Array<{ id: number; roleIds: number[] }> = [];
let listUsersCalls = 0;
const identityAdminApi = {
  listUsers: async () => { listUsersCalls += 1; return { count: userRows.length, next: null, previous: null, results: userRows }; },
  createUser: async (input: Record<string, unknown>) => { createCalls.push(input); return { ...userRows[0], id: 9, username: String(input.username), roles: [] }; },
  updateUser: async () => userRows[0],
  assignRoles: async (id: number, roleIds: number[]) => { assignCalls.push({ id, roleIds }); return userRows[0]; },
  resetPassword: async () => undefined,
  setUserStatus: async () => userRows[0],
  listRoles: async () => ({ count: 1, next: null, previous: null, results: [{ id: 2, code: 'receptionist', name: 'منشی', is_active: true, permissions: ['patients.read'] }] }),
  createRole: async (input: Record<string, unknown>) => ({ id: 3, code: String(input.code), name: String(input.name), is_active: true, permissions: [] }),
  updateRole: async () => ({ id: 2, code: 'receptionist', name: 'منشی', is_active: true, permissions: [] }),
  listPermissions: async () => [
    { id: 1, code: 'patients.read', description: 'مشاهده بیماران' },
    { id: 2, code: 'patients.update', description: 'ویرایش بیماران' },
  ],
};
mock.module('../api/identityAdmin', { namedExports: { identityAdminApi } });
mock.module('../context/ClinicContext', {
  namedExports: { useClinic: () => ({ currentUser: { apiPermissionCodes: grants, apiIsSuperuser: false } }) },
});
const { ApiIdentityAdminPage } = await import('./ApiIdentityAdminPage');

afterEach(() => {
  cleanup(); grants = ['users.manage', 'roles.manage']; createCalls.length = 0; assignCalls.length = 0; listUsersCalls = 0;
});

test('does not request or expose user data without server permission', () => {
  grants = [];
  render(<ApiIdentityAdminPage />);
  assert.match(screen.getByRole('alert').textContent || '', /users\.manage/);
  assert.equal(listUsersCalls, 0);
});

test('loads accounts and creates a user before assigning the selected role', async () => {
  render(<ApiIdentityAdminPage />);
  assert.ok(await screen.findByText('reception'));
  fireEvent.click(screen.getByRole('button', { name: /حساب جدید/ }));
  fireEvent.change(screen.getByLabelText('نام کاربری'), { target: { value: 'new-reception' } });
  fireEvent.change(screen.getByLabelText(/^رمز عبور اولیه/), { target: { value: 'StrongPass123!' } });
  fireEvent.click(await screen.findByRole('checkbox', { name: 'منشی (receptionist)' }));
  fireEvent.click(screen.getByRole('button', { name: 'ذخیره حساب' }));
  await waitFor(() => assert.equal(createCalls.length, 1));
  assert.equal(createCalls[0].username, 'new-reception');
  await waitFor(() => assert.equal(assignCalls.length, 1));
  assert.deepEqual(assignCalls[0], { id: 9, roleIds: [2] });
});

test('renders only delegated permissions in the role editor', async () => {
  grants = ['users.manage', 'roles.manage', 'patients.read'];
  render(<ApiIdentityAdminPage />);
  fireEvent.click(await screen.findByRole('button', { name: /نقش‌ها و مجوزها/ }));
  fireEvent.click(screen.getByRole('button', { name: /نقش جدید/ }));
  assert.ok(await screen.findByRole('checkbox', { name: /مشاهده بیماران/ }));
  assert.equal(screen.queryByRole('checkbox', { name: /ویرایش بیماران/ }), null);
});
