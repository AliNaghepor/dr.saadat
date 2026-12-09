import React, { useEffect, useState } from 'react';
import { ApiError, apiRequest, formatApiError } from '../../api/client';
import { WindowFrame } from '../layout/WindowFrame';

const fields = [
  { key: 'clinic_name', label: 'نام مطب', maxLength: 200 },
  { key: 'responsible_doctor_name', label: 'نام پزشک مسئول', maxLength: 200 },
  { key: 'address', label: 'نشانی مطب', maxLength: 2000, optional: true },
  { key: 'phone_number', label: 'شماره تماس مطب', maxLength: 32, optional: true },
  { key: 'first_name', label: 'نام مدیر', maxLength: 150 },
  { key: 'last_name', label: 'نام خانوادگی مدیر', maxLength: 150 },
  { key: 'username', label: 'نام کاربری مدیر', maxLength: 150 },
] as const;

export function ApiInitialSetup({ children }: { children: React.ReactNode }) {
  const [state, setState] = useState<'pending' | 'login' | 'recovery_required' | null>(null);
  const [revision, setRevision] = useState(0);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [values, setValues] = useState<Record<string, string>>({});
  const [password, setPassword] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [token, setToken] = useState('');

  useEffect(() => {
    let active = true;
    setState(null);
    setError('');
    apiRequest<{ state: string }>('api/v1/setup/status/', { cache: 'no-store' })
      .then((response) => {
        if (!active) return;
        if (response?.state === 'login' || response?.state === 'pending' ||
            response?.state === 'recovery_required') {
          setState(response.state);
        } else {
          setError('وضعیت راه‌اندازی اولیه معتبر نیست.');
        }
      })
      .catch(() => { if (active) setError('ارتباط با سرویس راه‌اندازی برقرار نشد.'); });
    return () => { active = false; };
  }, [revision]);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setError('');
    if (password !== confirmation) {
      setError('رمز عبور و تکرار آن یکسان نیستند.');
      return;
    }
    setBusy(true);
    try {
      await apiRequest('api/v1/setup/initialize/', {
        method: 'POST',
        headers: { 'X-DR-Setup-Token': token.trim() },
        body: JSON.stringify({ ...values, password }),
      });
      setPassword('');
      setConfirmation('');
      setToken('');
      setValues({});
      setRevision((value) => value + 1);
    } catch (cause) {
      setError(cause instanceof ApiError && cause.status === 403 && (cause.code === 'PERMISSION_DENIED' || cause.code === 'API_ERROR')
        ? 'مجوز راه‌اندازی Host یا نشست امنیتی معتبر نیست. کد InitialSetup را دوباره بررسی کنید و در صورت تکرار برنامه را باز کنید.'
        : formatApiError(cause, 'راه‌اندازی انجام نشد؛ دوباره تلاش کنید.'));
    } finally {
      setBusy(false);
    }
  }

  if (state === 'login') return <>{children}</>;

  const inputStyle = 'w-full rounded-xl bg-[#171821] p-3 text-sm text-white border border-white/10';
  return (
    <div dir="rtl" className="app-auth-screen w-screen h-screen flex flex-col bg-[#10131D] text-[#F4F3F8]">
      <WindowFrame />
      <main className="flex-1 overflow-auto p-6">
        <section className="mx-auto max-w-3xl rounded-3xl bg-[#202431] border border-white/10 p-8 space-y-5">
          <h1 className="text-2xl font-black">راه‌اندازی اولیه مطب</h1>
          {state === 'recovery_required' && (
            <p role="alert">ساخت مدیر اولیه برای این نصب مجاز نیست. برای حفظ اطلاعات با پشتیبانی تماس بگیرید.</p>
          )}
          {state === null && !error && <p role="status">در حال بررسی وضعیت راه‌اندازی…</p>}
          {state === 'pending' && (
            <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2">
              {fields.map((field) => (
                <label key={field.key} className="space-y-2 text-sm">
                  <span>{field.label}</span>
                  <input className={inputStyle} value={values[field.key] || ''}
                    required={!('optional' in field)} maxLength={field.maxLength}
                    onChange={(event) => setValues((old) => ({ ...old, [field.key]: event.target.value }))} />
                </label>
              ))}
              <label className="space-y-2 text-sm">رمز عبور مدیر
                <span id="setup-password-help" className="api-form-help block">حداقل ۸ نویسه؛ رمز کاملاً عددی، رایج یا شبیه نام و نام کاربری نباشد. ترکیب حروف و اعداد توصیه می‌شود.</span>
                <input className={inputStyle} type="password" autoComplete="new-password" aria-describedby="setup-password-help" required
                  minLength={8} maxLength={128} value={password}
                  onChange={(event) => setPassword(event.target.value)} />
              </label>
              <label className="space-y-2 text-sm">تکرار رمز عبور
                <input className={inputStyle} type="password" autoComplete="new-password" required
                  value={confirmation} onChange={(event) => setConfirmation(event.target.value)} />
              </label>
              <label className="sm:col-span-2 space-y-2 text-sm">مجوز راه‌اندازی اولیه Host
                <span className="api-form-help block">کد InitialSetup ارائه‌شده توسط مسئول نصب را وارد کنید؛ این کد با فایل لایسنس و کد فعال‌سازی تفاوت دارد.</span>
                <input className={inputStyle} type="password" autoComplete="off" dir="ltr" required
                  value={token} onChange={(event) => setToken(event.target.value)} />
              </label>
              <button type="submit" disabled={busy} className="sm:col-span-2 rounded-xl bg-[#7652C8] p-3 font-bold disabled:opacity-50">
                {busy ? 'در حال ثبت…' : 'تکمیل راه‌اندازی و ورود'}
              </button>
            </form>
          )}
          {error && <p role="alert" className="text-rose-300 text-sm">{error}</p>}
          <button type="button" disabled={busy} onClick={() => setRevision((value) => value + 1)}
            className="rounded-xl border border-white/15 px-4 py-2 text-sm">بررسی مجدد</button>
        </section>
      </main>
    </div>
  );
}
