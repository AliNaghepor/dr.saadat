import React, { useEffect, useState } from 'react';
import { apiRequest, formatApiError, LICENSE_ACCESS_DENIED_EVENT } from '../../api/client';
import { WindowFrame } from '../layout/WindowFrame';
import { ConnectionStatusScreen } from '../common/ConnectionStatusScreen';

import { LicenseStatusContext, type LicenseStatus } from './ApiLicenseStatusContext';

const messages: Record<string, string> = {
  activation_required: 'هنوز مجوزی برای این نصب ثبت نشده است.',
  license_revoked: 'این مجوز توسط صادرکننده ابطال شده است. با فروشنده تماس بگیرید.',
  revocation_snapshot_required: 'فهرست امضاشده ابطال مجوزها هنوز ثبت نشده است. مسئول نصب باید آن را ثبت کند.',
  revocation_outside_validity: 'اعتبار زمانی فهرست ابطال پایان یافته یا هنوز آغاز نشده است. نسخه معتبر را از فروشنده دریافت کنید.',
  stale_revocation_snapshot: 'نسخه فهرست ابطال قدیمی‌تر از نسخه ثبت‌شده است.',
  revocation_version_conflict: 'نسخه فهرست ابطال با سوابق ثبت‌شده سازگار نیست.',
  revocation_entries_removed: 'فهرست ابطال با سوابق قبلی سازگار نیست.',
  anchor_missing_or_corrupt: 'فایل محافظت‌شده وضعیت مجوز در دسترس نیست. به بازیابی مجاز نیاز است.',
  anchor_state_mismatch: 'وضعیت دیتابیس و فایل محافظت‌شده مجوز یکسان نیست. با پشتیبانی تماس بگیرید.',
  expired: 'اعتبار مجوز پایان یافته است.',
  offline_window_expired: 'بازه اعتبار آفلاین پایان یافته است.',
  clock_rollback: 'زمان سیستم با وضعیت ثبت‌شده سازگار نیست؛ با پشتیبانی تماس بگیرید.',
  missing_or_corrupt_state: 'وضعیت مجوز نیازمند بازیابی امن است.',
  host_license_configuration_unavailable: 'تنظیمات اعتبارسنجی Host آماده نیست؛ با مسئول نصب تماس بگیرید.',
  installation_missing: 'هویت نصب هنوز ایجاد نشده است.',
};

function formatDeadline(value?: string): string | null {
  if (!value) return null;
  const parsed = new Date(value);
  return Number.isFinite(parsed.getTime())
    ? new Intl.DateTimeFormat('fa-IR', { dateStyle: 'long', timeStyle: 'short', hourCycle: 'h23', timeZone: 'Asia/Tehran' }).format(parsed)
    : null;
}

export function ApiLicenseActivation({ children }: { children: React.ReactNode }) {
  const [status, setStatus] = useState<LicenseStatus | null>(null);
  const [revision, setRevision] = useState(0);
  const [invalidStatusResponse, setInvalidStatusResponse] = useState(false);
  const [error, setError] = useState('');
  const [artifact, setArtifact] = useState('');
  const [authorization, setAuthorization] = useState('');
  const [busy, setBusy] = useState(false);
  const [reading, setReading] = useState(false);
  const [showRenewal, setShowRenewal] = useState(false);

  useEffect(() => {
    let active = true;
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 8000);
    setStatus(null);
    setInvalidStatusResponse(false);
    setError('');
    apiRequest<LicenseStatus>('api/v1/license/status/', { cache: 'no-store', signal: controller.signal })
      .then((value) => {
        if (!active) return;
        if (!value || typeof value.licensed !== 'boolean') {
          setInvalidStatusResponse(true);
          setError('پاسخ معتبر وضعیت مجوز دریافت نشد.');
          return;
        }
        setStatus(value);
      })
      .catch(() => {
        if (active) setError('ارتباط با سرویس بررسی مجوز برقرار نشد.');
      })
      .finally(() => window.clearTimeout(timeout));
    return () => {
      active = false;
      window.clearTimeout(timeout);
      controller.abort();
    };
  }, [revision]);

  useEffect(() => {
    if (status?.licensed !== true && status?.read_only !== true) return;
    const onLicenseDenied = () => {
      // Remove the protected workspace before rechecking the Host.
      setStatus(null);
      setRevision((value) => value + 1);
    };
    let active = true;
    let pending = false;
    async function refreshStatus() {
      if (pending) return;
      pending = true;
      try {
        const value = await apiRequest<LicenseStatus>('api/v1/license/status/', { cache: 'no-store' });
        if (active && typeof value?.licensed === 'boolean') setStatus(value);
      } catch {
        // A transport failure is not an authoritative revocation; the Host
        // still checks every protected operation when connectivity returns.
      } finally {
        pending = false;
      }
    }
    const timer = window.setInterval(refreshStatus, 60_000);
    window.addEventListener('focus', refreshStatus);
    window.addEventListener(LICENSE_ACCESS_DENIED_EVENT, onLicenseDenied);
    return () => {
      active = false;
      window.clearInterval(timer);
      window.removeEventListener('focus', refreshStatus);
      window.removeEventListener(LICENSE_ACCESS_DENIED_EVENT, onLicenseDenied);
    };
  }, [status?.licensed, status?.read_only]);

  async function activate(event: React.FormEvent) {
    event.preventDefault();
    if (busy || reading) return;
    setBusy(true);
    setError('');
    try {
      if (new TextEncoder().encode(artifact).length > 65536) {
        setError('حجم فایل مجوز بیش از حد مجاز است.');
        return;
      }
      // Preserve the exact artifact text: parsing and serializing in the
      // renderer would erase duplicate JSON keys before server validation.
      await apiRequest('api/v1/license/activate/', {
        method: 'POST',
        headers: { 'X-DR-Activation-Token': authorization.trim() },
        body: artifact,
      });
      setArtifact('');
      setAuthorization('');
      setShowRenewal(false);
      setRevision((value) => value + 1);
    } catch (cause) {
      setError(formatApiError(cause, 'فعال‌سازی انجام نشد؛ فایل مجوز و مجوز ثبت Host را بررسی کنید.'));
    } finally {
      setBusy(false);
    }
  }

  async function loadArtifact(file: File | undefined) {
    if (!file || busy || reading) return;
    setError('');
    if (file.size === 0 || file.size > 65536) {
      setError('حجم فایل مجوز باید بین ۱ بایت و ۶۴ کیلوبایت باشد.');
      return;
    }
    setReading(true);
    try {
      // Preserve the signed envelope; do not parse or reserialize JSON.
      const bytes = await file.arrayBuffer();
      setArtifact(new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(bytes));
    } catch {
      setArtifact('');
      setError('خواندن فایل UTF-8 مجوز ناموفق بود.');
    } finally {
      setReading(false);
    }
  }

  const mayEnter = status?.licensed === true || status?.read_only === true;
  const renewing = mayEnter && showRenewal;
  const deadlineLabel = formatDeadline(status?.authorization_valid_until);
  const licenseDeadline = formatDeadline(status?.license_offline_valid_until);
  const revocationDeadline = formatDeadline(status?.revocation_valid_until);
  if (mayEnter && !showRenewal && status) return (
    <LicenseStatusContext.Provider value={{ ...status, requestRenewal: () => setShowRenewal(true) }}>
      {children}
    </LicenseStatusContext.Provider>
  );

  if (!status) return <ConnectionStatusScreen
    kind={error ? 'unavailable' : 'checking'}
    title={error ? (invalidStatusResponse ? 'پاسخ سرویس مجوز معتبر نبود' : 'ارتباط با میزبان برقرار نشد') : 'در حال بررسی اتصال و مجوز'}
    detail={error || 'در حال دریافت وضعیت مجوز از میزبان مطب…'}
    note={'برقرار نشدن ارتباط به معنی نامعتبر بودن مجوز نیست. تا دریافت پاسخ میزبان، ورود به سامانه ممکن نیست.'}
    actionLabel={error ? 'بررسی دوباره اتصال' : 'در حال بررسی…'}
    busy={!error}
    onAction={() => setRevision((value) => value + 1)}
  />;

  return (
    <div dir="rtl" className="app-auth-screen w-screen h-screen flex flex-col bg-[#10131D] text-[#F4F3F8]">
      <WindowFrame />
      <main className="flex-1 overflow-auto grid place-items-center p-6">
        <section className="w-full max-w-2xl rounded-3xl border border-white/10 bg-[#202431] p-8 space-y-5">
          <h1 className="text-2xl font-black">{renewing ? 'تمدید اعتبار آفلاین' : 'فعال‌سازی مدیریت مطب دکتر سعادت'}</h1>
          <p role="status" className="text-sm leading-7 text-[#B8BAC8]">
            {status ? (status.licensed ? 'مجوز فعلی معتبر است.' : messages[status.reason] || 'وضعیت مجوز نامشخص است؛ با پشتیبانی تماس بگیرید.') : 'در حال بررسی وضعیت مجوز…'}
          </p>
          {renewing && <p className="text-sm leading-7">تمدید اعتبارسنجی آفلاین نیاز به خرید دوباره نرم‌افزار ندارد. فایل مجوز تمدید امضاشده را از صادرکننده دریافت کنید.</p>}
          {deadlineLabel && <p className="text-sm leading-7">{status?.read_only ? 'پایان اعتبار قبلی:' : 'پایان اعتبار فعلی:'} <span className="font-bold">{deadlineLabel}</span> (وقت ایران)</p>}
          {(licenseDeadline || revocationDeadline) && <dl className="space-y-2 rounded-xl border border-white/10 p-3 text-sm">
            {licenseDeadline && <div><dt>اعتبار خود لایسنس</dt><dd className="font-bold">{licenseDeadline}</dd></div>}
            {revocationDeadline && <div><dt>اعتبار فهرست امضاشده ابطال</dt><dd className="font-bold">{revocationDeadline}</dd></div>}
            <p className="text-[#B8BAC8]">زودترین تاریخ اعتبار، پایان امکان ثبت و تغییر اطلاعات است.</p>
          </dl>}
          {status?.read_only && <p className="text-sm leading-7">اطلاعات مطب حذف نمی‌شوند؛ دسترسی مشاهده مطابق مجوز حساب حفظ می‌شود. ثبت و تغییر عملیات تا تمدید متوقف است.</p>}
          {status?.installation_id && (
            <div className="space-y-2">
              <p className="text-sm">شناسه نصب را برای {renewing ? 'تمدید' : 'صدور'} مجوز به فروشنده ارائه کنید.</p>
              <input aria-label="شناسه نصب" readOnly dir="ltr" value={status.installation_id}
                className="license-form-field w-full select-text rounded-xl bg-[#171821] p-3 text-sm" />
              <p className="text-sm leading-7">برای صدور یا تمدید سالانه، دو فایل امضاشده دریافت کنید: ابتدا مسئول Host فایل revocations.json را از مسیر نگهداری مجاز ثبت می‌کند؛ سپس فایل license.json را اینجا ثبت کنید. مجوز ثبت Host را برای فروشنده ارسال نکنید.</p>
              <form onSubmit={activate} className="space-y-3">
                <label htmlFor="api-license-file" className="block text-sm">انتخاب فایل license.json</label>
                <input id="api-license-file" type="file" accept=".json,application/json" disabled={busy || reading}
                  className="license-form-field w-full rounded-xl p-3 text-sm"
                  onChange={(event) => { const file=event.target.files?.[0]; event.target.value=''; void loadArtifact(file); }}/>
                <label htmlFor="api-license-artifact" className="block text-sm">{renewing ? 'محتوای فایل مجوز تمدید امضاشده' : 'محتوای فایل مجوز امضاشده'}</label>
                <textarea id="api-license-artifact" required dir="ltr" rows={6} spellCheck={false}
                  value={artifact} disabled={busy || reading} onChange={(event) => setArtifact(event.target.value)}
                  className="license-form-field w-full rounded-xl bg-[#171821] p-3 text-sm" />
                <label htmlFor="api-license-authority" className="block text-sm">مجوز ثبت Host (دریافت از مسئول نصب)</label>
                <input id="api-license-authority" required type="password" dir="ltr" autoComplete="off"
                  value={authorization} onChange={(event) => setAuthorization(event.target.value)}
                  className="license-form-field w-full rounded-xl bg-[#171821] p-3 text-sm" />
                <button disabled={busy || reading || !artifact.trim() || !authorization.trim()}
                  type="submit" className="w-full rounded-xl bg-[#7652C8] p-3 font-bold disabled:opacity-50">
                  {busy ? 'در حال اعتبارسنجی…' : renewing ? 'ثبت تمدید اعتبار' : 'فعال‌سازی'}
                </button>
              </form>
            </div>
          )}
          {mayEnter && showRenewal && (
            <button type="button" disabled={busy || reading} onClick={() => { setShowRenewal(false); setArtifact(''); setAuthorization(''); setError(''); }}
              className="rounded-xl border border-white/15 px-4 py-2 text-sm">بازگشت به برنامه</button>
          )}
          {error && <p role="alert" className="text-sm text-rose-300">{error}</p>}
          <button type="button" disabled={busy || reading} onClick={() => setRevision((value) => value + 1)}
            className="rounded-xl border border-white/15 px-4 py-2 text-sm disabled:opacity-50">
            بررسی مجدد
          </button>
        </section>
      </main>
    </div>
  );
}
