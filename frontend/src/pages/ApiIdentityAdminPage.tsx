import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { KeyRound, Plus, RefreshCw, ShieldCheck, Users } from 'lucide-react';
import { identityAdminApi, type AdminRole, type AdminUser, type PermissionCatalogItem } from '../api/identityAdmin';
import { useClinic } from '../context/ClinicContext';

type UserDraft = { id: number | null; username: string; first_name: string; last_name: string; password: string; role_ids: number[] };
type RoleDraft = { id: number | null; code: string; name: string; is_active: boolean; permission_ids: number[]; permission_editable: boolean };

const emptyUser = (): UserDraft => ({ id: null, username: '', first_name: '', last_name: '', password: '', role_ids: [] });
const emptyRole = (): RoleDraft => ({ id: null, code: '', name: '', is_active: true, permission_ids: [], permission_editable: true });
const statusLabels: Record<AdminUser['account_status'], string> = { active: 'فعال', inactive: 'غیرفعال', locked: 'قفل‌شده' };

export const ApiIdentityAdminPage: React.FC = () => {
  const { currentUser } = useClinic();
  const grants = currentUser?.apiPermissionCodes || [];
  const canManageUsers = grants.includes('users.manage');
  const canManageRoles = grants.includes('roles.manage');
  const isSuperuser = Boolean(currentUser?.apiIsSuperuser);
  const [tab, setTab] = useState<'users' | 'roles'>(canManageUsers ? 'users' : 'roles');
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [roles, setRoles] = useState<AdminRole[]>([]);
  const [permissions, setPermissions] = useState<PermissionCatalogItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [query, setQuery] = useState('');
  const [userDraft, setUserDraft] = useState<UserDraft | null>(null);
  const [roleDraft, setRoleDraft] = useState<RoleDraft | null>(null);
  const [passwordTarget, setPasswordTarget] = useState<AdminUser | null>(null);
  const [newPassword, setNewPassword] = useState('');
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    if (!canManageUsers && !canManageRoles) return;
    setLoading(true);
    setError('');
    try {
      const [userPage, rolePage, catalog] = await Promise.all([
        canManageUsers ? identityAdminApi.listUsers(1, 50) : Promise.resolve(null),
        canManageRoles ? identityAdminApi.listRoles(1, 100) : Promise.resolve(null),
        canManageRoles ? identityAdminApi.listPermissions() : Promise.resolve([]),
      ]);
      setUsers(userPage?.results ?? []);
      setRoles(rolePage?.results ?? []);
      setPermissions(catalog);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'دریافت اطلاعات مدیریت کاربران ناموفق بود.');
    } finally {
      setLoading(false);
    }
  }, [canManageUsers, canManageRoles]);

  useEffect(() => { void load(); }, [load]);

  const visibleUsers = useMemo(() => {
    const value = query.trim().toLocaleLowerCase();
    if (!value) return users;
    return users.filter(user => [user.username, user.first_name, user.last_name, ...user.roles].join(' ').toLocaleLowerCase().includes(value));
  }, [users, query]);

  if (!canManageUsers && !canManageRoles) {
    return <section role="alert" className="rounded-2xl border border-rose-400/40 bg-rose-400/10 p-6 text-sm text-rose-200">دسترسی مدیریت کاربران یا نقش‌ها برای این حساب فعال نیست. (users.manage / roles.manage)</section>;
  }

  const openUser = (user?: AdminUser) => {
    setError('');
    setNotice('');
    setUserDraft(user ? {
      id: user.id, username: user.username, first_name: user.first_name, last_name: user.last_name,
      password: '', role_ids: roles.filter(role => user.roles.includes(role.code)).map(role => role.id),
    } : emptyUser());
  };

  const saveUser = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!userDraft || !canManageUsers) return;
    setSaving(true); setError(''); setNotice('');
    try {
      let saved: AdminUser;
      if (userDraft.id === null) {
        saved = await identityAdminApi.createUser({
          username: userDraft.username.trim(), first_name: userDraft.first_name.trim(),
          last_name: userDraft.last_name.trim(), password: userDraft.password,
        });
        if (canManageRoles) {
          try {
            await identityAdminApi.assignRoles(saved.id, userDraft.role_ids);
          } catch (cause) {
            setUserDraft({ ...userDraft, id: saved.id, username: saved.username, password: '' });
            setError('حساب ایجاد شد، اما تخصیص نقش انجام نشد. فرم را دوباره ذخیره کنید تا فقط ویرایش و تخصیص نقش تکرار شود. ' + (cause instanceof Error ? cause.message : ''));
            await load();
            return;
          }
        }
      } else {
        saved = await identityAdminApi.updateUser(userDraft.id, {
          first_name: userDraft.first_name.trim(), last_name: userDraft.last_name.trim(),
        });
        if (canManageRoles) await identityAdminApi.assignRoles(saved.id, userDraft.role_ids);
      }
      setUserDraft(null);
      setNotice('اطلاعات حساب کاربری در سرور ذخیره شد.');
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'ذخیره حساب کاربری ناموفق بود.');
    } finally { setSaving(false); }
  };

  const saveRole = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!roleDraft || !canManageRoles) return;
    setSaving(true); setError(''); setNotice('');
    try {
      if (roleDraft.id === null) {
        await identityAdminApi.createRole({
          code: roleDraft.code.trim(), name: roleDraft.name.trim(), permission_ids: roleDraft.permission_ids,
        });
      } else {
        await identityAdminApi.updateRole(roleDraft.id, {
          name: roleDraft.name.trim(), is_active: roleDraft.is_active,
          ...(roleDraft.permission_editable ? { permission_ids: roleDraft.permission_ids } : {}),
        });
      }
      setRoleDraft(null);
      setNotice('نقش و مجوزهای آن در سرور ذخیره شد.');
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'ذخیره نقش ناموفق بود.');
    } finally { setSaving(false); }
  };

  const changeStatus = async (user: AdminUser, action: 'lock' | 'unlock' | 'activate' | 'deactivate') => {
    setSaving(true); setError(''); setNotice('');
    try {
      await identityAdminApi.setUserStatus(user.id, action);
      setNotice('وضعیت حساب در سرور تغییر کرد.');
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'تغییر وضعیت حساب ناموفق بود.');
    } finally { setSaving(false); }
  };

  const resetPassword = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!passwordTarget || !canManageUsers) return;
    setSaving(true); setError(''); setNotice('');
    try {
      await identityAdminApi.resetPassword(passwordTarget.id, newPassword);
      setPasswordTarget(null); setNewPassword('');
      setNotice('رمز عبور بازنشانی شد؛ کاربر در ورود بعدی باید رمز را تغییر دهد.');
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'بازنشانی رمز عبور ناموفق بود.');
    } finally { setSaving(false); }
  };

  const startRoleEdit = (role?: AdminRole) => {
    setError(''); setNotice('');
    setRoleDraft(role ? {
      id: role.id, code: role.code, name: role.name, is_active: role.is_active,
      permission_ids: permissions.filter(permission => role.permissions.includes(permission.code)).map(permission => permission.id),
      permission_editable: isSuperuser || role.permissions.every(code => grants.includes(code)),
    } : emptyRole());
  };

  const togglePermission = (id: number) => setRoleDraft(current => current ? ({
    ...current,
    permission_ids: current.permission_ids.includes(id)
      ? current.permission_ids.filter(value => value !== id)
      : [...current.permission_ids, id],
  }) : current);

  const delegatedPermissions = permissions.filter(permission => isSuperuser || grants.includes(permission.code));
  const groupedPermissions = delegatedPermissions.reduce<Record<string, PermissionCatalogItem[]>>((groups, permission) => {
    const group = permission.code.split('.')[0] || 'سایر';
    (groups[group] ||= []).push(permission);
    return groups;
  }, {});

  return (
    <section className="h-full min-h-0 space-y-4 overflow-y-auto p-1" dir="rtl">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div><h2 className="text-lg font-bold text-[#F4F3F8]">مدیریت کاربران و مجوزها</h2><p className="mt-1 text-xs text-[#A6A7B8]">تغییرات حساب‌ها و نقش‌ها مستقیماً در سرور اعمال می‌شوند؛ مجوزها در سمت سرور نیز کنترل می‌شوند.</p></div>
        <button type="button" onClick={() => void load()} disabled={loading} className="inline-flex items-center gap-2 rounded-lg border border-[#3D4050] px-3 py-2 text-xs text-[#D4D3DF] disabled:opacity-50"><RefreshCw size={14}/> بازخوانی</button>
      </header>

      {(error || notice) && <div role={error ? 'alert' : 'status'} className={error ? 'rounded-xl border border-rose-400/40 bg-rose-400/10 p-3 text-xs text-rose-200' : 'rounded-xl border border-emerald-400/30 bg-emerald-400/10 p-3 text-xs text-emerald-200'}>{error || notice}</div>}
      <div className="flex gap-2 border-b border-[#3D4050] pb-2">
        {canManageUsers && <button type="button" onClick={() => { setTab('users'); setError(''); }} className={tab === 'users' ? 'rounded-lg bg-[#352746] px-4 py-2 text-xs text-white' : 'rounded-lg px-4 py-2 text-xs text-[#A6A7B8]'}><Users size={14} className="ml-1 inline"/> حساب‌های کاربری</button>}
        {canManageRoles && <button type="button" onClick={() => { setTab('roles'); setError(''); }} className={tab === 'roles' ? 'rounded-lg bg-[#352746] px-4 py-2 text-xs text-white' : 'rounded-lg px-4 py-2 text-xs text-[#A6A7B8]'}><ShieldCheck size={14} className="ml-1 inline"/> نقش‌ها و مجوزها</button>}
      </div>

      {loading && <p role="status" className="text-xs text-[#A6A7B8]">در حال دریافت اطلاعات از سرور...</p>}

      {tab === 'users' && canManageUsers && <>
        <div className="flex flex-wrap items-center gap-2">
          <input value={query} onChange={event => setQuery(event.target.value)} placeholder="جستجوی نام کاربری، نام یا نقش" className="h-10 min-w-0 flex-1 rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-xs text-white"/>
          <button type="button" onClick={() => openUser()} className="inline-flex items-center gap-2 rounded-lg bg-[#59A7F5] px-3 py-2.5 text-xs font-bold text-white"><Plus size={14}/> حساب جدید</button>
        </div>
        <div className="overflow-x-auto rounded-xl border border-[#3D4050]">
          <table className="w-full min-w-[700px] text-right text-xs">
            <thead className="bg-[#1D1F29] text-[#A6A7B8]"><tr><th className="p-3">حساب</th><th className="p-3">نقش‌ها</th><th className="p-3">وضعیت</th><th className="p-3">آخرین ورود</th><th className="p-3">عملیات</th></tr></thead>
            <tbody>{visibleUsers.map(user => <tr key={user.id} className="border-t border-[#343644] text-[#D4D3DF]">
              <td className="p-3"><strong>{user.username}</strong><p className="mt-1 text-[10px] text-[#85869A]">{user.first_name} {user.last_name}</p>{user.must_change_password && <span className="text-[10px] text-amber-300">نیازمند تغییر رمز</span>}</td>
              <td className="p-3">{user.roles.length ? user.roles.join('، ') : 'بدون نقش'}</td>
              <td className="p-3">{statusLabels[user.account_status]}</td>
              <td className="p-3">{user.last_login ? new Date(user.last_login).toLocaleString('fa-IR') : '—'}</td>
              <td className="p-3"><div className="flex flex-wrap gap-1">
                <button type="button" onClick={() => openUser(user)} className="rounded-md border border-[#4A4D5C] px-2 py-1">ویرایش</button>
                <button type="button" disabled={user.username === currentUser?.username} onClick={() => { setPasswordTarget(user); setNewPassword(''); setError(''); }} className="rounded-md border border-[#4A4D5C] px-2 py-1"><KeyRound size={12} className="inline"/> رمز</button>
                {user.account_status === 'locked' ? <button type="button" disabled={saving || user.username === currentUser?.username} onClick={() => void changeStatus(user,'unlock')} className="rounded-md border border-[#4A4D5C] px-2 py-1">رفع قفل</button> : user.account_status === 'active' ? <button type="button" disabled={saving || user.username === currentUser?.username} onClick={() => void changeStatus(user,'lock')} className="rounded-md border border-[#4A4D5C] px-2 py-1">قفل</button> : null}
                {user.account_status === 'inactive' ? <button type="button" disabled={saving || user.username === currentUser?.username} onClick={() => void changeStatus(user,'activate')} className="rounded-md border border-[#4A4D5C] px-2 py-1">فعال‌سازی</button> : <button type="button" disabled={saving || user.username === currentUser?.username} onClick={() => void changeStatus(user,'deactivate')} className="rounded-md border border-[#4A4D5C] px-2 py-1">غیرفعال‌سازی</button>}
              </div></td>
            </tr>)}</tbody>
          </table>
          {!visibleUsers.length && !loading && <p className="p-5 text-center text-xs text-[#85869A]">حسابی برای نمایش پیدا نشد.</p>}
        </div>
      </>}

      {tab === 'roles' && canManageRoles && <>
        <div className="flex justify-end"><button type="button" onClick={() => startRoleEdit()} className="inline-flex items-center gap-2 rounded-lg bg-[#59A7F5] px-3 py-2.5 text-xs font-bold text-white"><Plus size={14}/> نقش جدید</button></div>
        <div className="grid gap-3 md:grid-cols-2">{roles.map(role => <article key={role.id} className="rounded-xl border border-[#3D4050] bg-[#1D1F29] p-4">
          <div className="flex items-start justify-between gap-2"><div><h3 className="text-sm font-bold text-[#F4F3F8]">{role.name}</h3><p className="mt-1 text-[10px] text-[#85869A]">{role.code} · {role.is_active ? 'فعال' : 'غیرفعال'}</p></div><button type="button" onClick={() => startRoleEdit(role)} className="rounded-md border border-[#4A4D5C] px-3 py-1.5 text-xs">ویرایش</button></div>
          <p className="mt-3 text-[11px] text-[#B9B8C8]">{role.permissions.length} مجوز فعال</p>
        </article>)}</div>
        {!roles.length && !loading && <p className="rounded-xl bg-[#1D1F29] p-5 text-center text-xs text-[#85869A]">نقشی برای نمایش وجود ندارد.</p>}
      </>}

      {userDraft && <div className="fixed inset-0 z-[120] flex items-center justify-center bg-black/70 p-4"><form onSubmit={saveUser} className="max-h-[90vh] w-full max-w-xl space-y-3 overflow-y-auto rounded-2xl border border-[#3D4050] bg-[#242631] p-5">
        <h3 className="text-sm font-bold">{userDraft.id === null ? 'ایجاد حساب کاربری' : 'ویرایش حساب کاربری'}</h3>
        <label className="block text-xs text-[#B9B8C8]">نام کاربری<input required disabled={userDraft.id !== null} maxLength={150} value={userDraft.username} onChange={event => setUserDraft(current => current ? {...current,username:event.target.value} : current)} className="mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-white"/></label>
        <div className="grid gap-3 sm:grid-cols-2"><label className="text-xs text-[#B9B8C8]">نام<input value={userDraft.first_name} onChange={event => setUserDraft(current => current ? {...current,first_name:event.target.value} : current)} className="mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-white"/></label><label className="text-xs text-[#B9B8C8]">نام خانوادگی<input value={userDraft.last_name} onChange={event => setUserDraft(current => current ? {...current,last_name:event.target.value} : current)} className="mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-white"/></label></div>
        {userDraft.id === null && <label className="block text-xs text-[#B9B8C8]">رمز عبور اولیه<input required minLength={8} maxLength={128} type="password" autoComplete="new-password" value={userDraft.password} onChange={event => setUserDraft(current => current ? {...current,password:event.target.value} : current)} className="mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-white"/><span className="mt-1 block text-[10px] text-[#85869A]">کاربر در اولین ورود ملزم به تغییر رمز خواهد بود.</span></label>}
        {canManageRoles && <fieldset className="rounded-lg border border-[#3D4050] p-3"><legend className="px-1 text-xs text-[#B9B8C8]">نقش‌های حساب</legend><div className="grid gap-2 sm:grid-cols-2">{roles.filter(role => role.is_active).map(role => <label key={role.id} className="flex items-center gap-2 text-xs text-[#D4D3DF]"><input type="checkbox" checked={userDraft.role_ids.includes(role.id)} onChange={() => setUserDraft(current => current ? {...current,role_ids:current.role_ids.includes(role.id)?current.role_ids.filter(id=>id!==role.id):[...current.role_ids,role.id]} : current)}/>{role.name} ({role.code})</label>)}</div></fieldset>}
        <div className="flex justify-end gap-2"><button type="button" onClick={() => setUserDraft(null)} className="rounded-lg border border-[#3D4050] px-3 py-2 text-xs">انصراف</button><button disabled={saving} className="rounded-lg bg-[#59A7F5] px-4 py-2 text-xs font-bold text-white disabled:opacity-50">{saving ? 'در حال ذخیره...' : 'ذخیره حساب'}</button></div>
      </form></div>}

      {roleDraft && <div className="fixed inset-0 z-[120] flex items-center justify-center bg-black/70 p-4"><form onSubmit={saveRole} className="max-h-[90vh] w-full max-w-3xl space-y-3 overflow-y-auto rounded-2xl border border-[#3D4050] bg-[#242631] p-5">
        <h3 className="text-sm font-bold">{roleDraft.id === null ? 'ایجاد نقش' : 'ویرایش نقش و مجوزها'}</h3>
        <div className="grid gap-3 sm:grid-cols-2"><label className="text-xs text-[#B9B8C8]">کد نقش<input required disabled={roleDraft.id !== null} pattern="[a-z][a-z0-9_]*" maxLength={64} value={roleDraft.code} onChange={event => setRoleDraft(current => current ? {...current,code:event.target.value} : current)} className="mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-white"/></label><label className="text-xs text-[#B9B8C8]">عنوان نقش<input required maxLength={100} value={roleDraft.name} onChange={event => setRoleDraft(current => current ? {...current,name:event.target.value} : current)} className="mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-white"/></label></div>
        {roleDraft.id !== null && <label className="flex items-center gap-2 text-xs text-[#D4D3DF]"><input type="checkbox" checked={roleDraft.is_active} disabled={!roleDraft.permission_editable && !roleDraft.is_active} onChange={event => setRoleDraft(current => current ? {...current,is_active:event.target.checked} : current)}/> نقش فعال باشد</label>}
        <div className="space-y-3 rounded-lg border border-[#3D4050] p-3"><div className="flex items-center justify-between"><strong className="text-xs">مجوزهای قابل واگذاری</strong><span className="text-[10px] text-[#85869A]">{roleDraft.permission_ids.length} انتخاب‌شده</span></div>
          {roleDraft.permission_editable ? <>
            {Object.entries(groupedPermissions).map(([group, items]) => <section key={group}><h4 className="mb-1 text-xs font-bold text-[#A78BFA]">{group}</h4><div className="grid gap-2 sm:grid-cols-2">{items.map(permission => <label key={permission.id} className="flex items-start gap-2 text-[11px] text-[#D4D3DF]"><input type="checkbox" checked={roleDraft.permission_ids.includes(permission.id)} onChange={() => togglePermission(permission.id)} className="mt-0.5"/><span><span className="block">{permission.description || permission.code}</span><span className="text-[9px] text-[#85869A]">{permission.code}</span></span></label>)}</div></section>)}
            {!delegatedPermissions.length && <p className="text-xs text-amber-200">این حساب مجوزی برای واگذاری ندارد.</p>}
          </> : <p className="text-xs text-amber-200">این نقش مجوزهایی دارد که حساب فعلی اجازه واگذاری یا تغییر آن‌ها را ندارد؛ برای جلوگیری از حذف ناخواسته، ویرایش مجوزها غیرفعال است.</p>}
          <p className="text-[10px] text-[#85869A]">فهرست فقط مجوزهایی را نشان می‌دهد که حساب فعلی مجاز به واگذاری آن‌هاست. سرور دوباره این محدودیت را بررسی می‌کند.</p>
        </div>
        <div className="flex justify-end gap-2"><button type="button" onClick={() => setRoleDraft(null)} className="rounded-lg border border-[#3D4050] px-3 py-2 text-xs">انصراف</button><button disabled={saving} className="rounded-lg bg-[#59A7F5] px-4 py-2 text-xs font-bold text-white disabled:opacity-50">{saving ? 'در حال ذخیره...' : 'ذخیره نقش'}</button></div>
      </form></div>}

      {passwordTarget && <div className="fixed inset-0 z-[120] flex items-center justify-center bg-black/70 p-4"><form onSubmit={resetPassword} className="w-full max-w-md space-y-3 rounded-2xl border border-[#3D4050] bg-[#242631] p-5"><h3 className="text-sm font-bold">بازنشانی رمز {passwordTarget.username}</h3><label className="block text-xs text-[#B9B8C8]">رمز جدید<input required minLength={8} maxLength={128} type="password" autoComplete="new-password" value={newPassword} onChange={event => setNewPassword(event.target.value)} className="mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-white"/></label><p className="text-[10px] text-[#85869A]">پس از بازنشانی، تغییر رمز در ورود بعدی اجباری است.</p><div className="flex justify-end gap-2"><button type="button" onClick={() => setPasswordTarget(null)} className="rounded-lg border border-[#3D4050] px-3 py-2 text-xs">انصراف</button><button disabled={saving} className="rounded-lg bg-[#59A7F5] px-4 py-2 text-xs font-bold text-white">بازنشانی رمز</button></div></form></div>}
    </section>
  );
};
