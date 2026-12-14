import React, { useEffect, useMemo, useState } from 'react';
import { AlertCircle, CalendarClock, CheckCircle2, Loader2, Plus, RefreshCw, Save, Trash2 } from 'lucide-react';
import {
  appointmentsApi,
  type ApiDoctorScheduleException,
  type ApiDoctorWeeklyDay,
  type DoctorScheduleExceptionInput,
  type DoctorWeeklyScheduleReplaceInput,
} from '../api/appointments';
import { doctorsApi, type ApiDoctor } from '../api/doctors';
import { useClinic } from '../context/ClinicContext';
import { toPersianDigits } from '../utils/jalali';

const WEEKDAYS = ['دوشنبه', 'سه‌شنبه', 'چهارشنبه', 'پنجشنبه', 'جمعه', 'شنبه', 'یکشنبه'];
const EMPTY_DAYS: ApiDoctorWeeklyDay[] = Array.from({ length: 7 }, (_, weekday) => ({
  weekday,
  is_working: false,
  start_time: null,
  end_time: null,
  break_start: null,
  break_end: null,
}));
const timeInput = (value: string | null) => value ? value.slice(0, 5) : '';
const normalizeDays = (rows: ApiDoctorWeeklyDay[]): ApiDoctorWeeklyDay[] => {
  const byDay = new Map(rows.map((item) => [item.weekday, item]));
  return EMPTY_DAYS.map((empty) => {
    const row = byDay.get(empty.weekday);
    return row ? {
      ...row,
      start_time: timeInput(row.start_time),
      end_time: timeInput(row.end_time),
      break_start: timeInput(row.break_start),
      break_end: timeInput(row.break_end),
    } : { ...empty };
  });
};
const errorText = (cause: unknown, fallback: string) =>
  cause instanceof Error && cause.message ? cause.message : fallback;
const jalaliDateLabel = (value: string) => {
  const date = new Date(`${value}T00:00:00`);
  return Number.isNaN(date.getTime()) ? value : toPersianDigits(date.toLocaleDateString('fa-IR'));
};
const validateInterval = (value: {
  is_working: boolean;
  start_time: string | null;
  end_time: string | null;
  break_start: string | null;
  break_end: string | null;
}) => {
  if (!value.is_working) return '';
  if (!value.start_time || !value.end_time || value.start_time >= value.end_time) {
    return 'برای روز کاری، ساعت شروع باید قبل از ساعت پایان باشد.';
  }
  if (Boolean(value.break_start) !== Boolean(value.break_end)) {
    return 'برای زمان استراحت، هر دو ساعت شروع و پایان را وارد کنید.';
  }
  if (value.break_start && value.break_end &&
      !(value.start_time <= value.break_start && value.break_start < value.break_end &&
        value.break_end <= value.end_time)) {
    return 'بازه استراحت باید کاملاً داخل ساعات کاری باشد.';
  }
  return '';
};

type ExceptionDraft = {
  exception_date: string;
  is_working: boolean;
  start_time: string;
  end_time: string;
  break_start: string;
  break_end: string;
  reason: string;
};
const emptyException = (): ExceptionDraft => ({
  exception_date: '',
  is_working: false,
  start_time: '',
  end_time: '',
  break_start: '',
  break_end: '',
  reason: '',
});

export const ApiDoctorSchedulesPage: React.FC = () => {
  const { currentUser } = useClinic();
  const grants = currentUser?.apiPermissionCodes ?? [];
  const canRead = grants.includes('appointments.schedule.read');
  const canManage = grants.includes('appointments.schedule.manage');
  const canReadDoctors = grants.includes('doctors.read') || grants.includes('workforce.manage');

  const [doctors, setDoctors] = useState<ApiDoctor[]>([]);
  const [selectedDoctorId, setSelectedDoctorId] = useState('');
  const [doctorLoading, setDoctorLoading] = useState(false);
  const [doctorError, setDoctorError] = useState('');
  const [weeklyDays, setWeeklyDays] = useState<ApiDoctorWeeklyDay[]>(EMPTY_DAYS);
  const [weeklyConfigured, setWeeklyConfigured] = useState(false);
  const [exceptions, setExceptions] = useState<ApiDoctorScheduleException[]>([]);
  const [loading, setLoading] = useState(false);
  const [savingWeekly, setSavingWeekly] = useState(false);
  const [savingException, setSavingException] = useState(false);
  const [deletingExceptionId, setDeletingExceptionId] = useState<number | null>(null);
  const [pageError, setPageError] = useState('');
  const [actionError, setActionError] = useState('');
  const [success, setSuccess] = useState('');
  const [exceptionDraft, setExceptionDraft] = useState<ExceptionDraft>(emptyException);
  const [refreshVersion, setRefreshVersion] = useState(0);

  useEffect(() => {
    if (!canRead || !canReadDoctors) return;
    let active = true;
    const loadDoctors = async () => {
      setDoctorLoading(true);
      setDoctorError('');
      try {
        let page = 1;
        let response = await doctorsApi.list({ page, page_size: 50 });
        const rows = [...response.results];
        while (response.next) {
          page += 1;
          response = await doctorsApi.list({ page, page_size: 50 });
          rows.push(...response.results);
        }
        if (!active) return;
        const activeDoctors = rows.filter((doctor) => doctor.is_active);
        setDoctors(activeDoctors);
        setSelectedDoctorId((current) =>
          current && activeDoctors.some((doctor) => doctor.id === current)
            ? current
            : activeDoctors[0]?.id ?? '',
        );
      } catch (cause) {
        if (active) {
          setDoctors([]);
          setDoctorError(errorText(cause, 'دریافت فهرست پزشکان ناموفق بود.'));
        }
      } finally {
        if (active) setDoctorLoading(false);
      }
    };
    void loadDoctors();
    return () => { active = false; };
  }, [canRead, canReadDoctors]);

  useEffect(() => {
    if (!canRead || !selectedDoctorId) return;
    let active = true;
    const loadSchedule = async () => {
      setLoading(true);
      setPageError('');
      setActionError('');
      setSuccess('');
      try {
        const [days, dateExceptions] = await Promise.all([
          appointmentsApi.getWeeklySchedule(selectedDoctorId),
          appointmentsApi.listScheduleExceptions(selectedDoctorId),
        ]);
        if (!active) return;
        setWeeklyConfigured(days.length === 7);
        setWeeklyDays(normalizeDays(days));
        setExceptions([...dateExceptions].sort((a, b) => a.exception_date.localeCompare(b.exception_date)));
      } catch (cause) {
        if (active) {
          setWeeklyDays(EMPTY_DAYS);
          setExceptions([]);
          setPageError(errorText(cause, 'دریافت برنامه کاری پزشک ناموفق بود.'));
        }
      } finally {
        if (active) setLoading(false);
      }
    };
    void loadSchedule();
    return () => { active = false; };
  }, [canRead, selectedDoctorId, refreshVersion]);

  const selectedDoctor = useMemo(
    () => doctors.find((doctor) => doctor.id === selectedDoctorId) ?? null,
    [doctors, selectedDoctorId],
  );
  const updateDay = (weekday: number, patch: Partial<ApiDoctorWeeklyDay>) => {
    setWeeklyDays((current) => current.map((day) => {
      if (day.weekday !== weekday) return day;
      const next = { ...day, ...patch };
      if (patch.is_working === false) {
        next.start_time = null;
        next.end_time = null;
        next.break_start = null;
        next.break_end = null;
      }
      return next;
    }));
    setActionError('');
    setSuccess('');
  };
  const saveWeekly = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!canManage || !selectedDoctorId) return;
    const validation = weeklyDays.map((day) => validateInterval(day)).find(Boolean);
    if (validation) {
      setActionError(validation);
      return;
    }
    const input: DoctorWeeklyScheduleReplaceInput = {
      days: weeklyDays.map((day) => ({
        weekday: day.weekday,
        is_working: day.is_working,
        start_time: day.is_working ? day.start_time : null,
        end_time: day.is_working ? day.end_time : null,
        break_start: day.is_working ? day.break_start : null,
        break_end: day.is_working ? day.break_end : null,
      })),
    };
    setSavingWeekly(true);
    setActionError('');
    setSuccess('');
    try {
      const saved = await appointmentsApi.replaceWeeklySchedule(selectedDoctorId, input);
      setWeeklyDays(normalizeDays(saved));
      setWeeklyConfigured(saved.length === 7);
      setSuccess('برنامه هفتگی پزشک ذخیره شد.');
    } catch (cause) {
      setActionError(errorText(cause, 'ذخیره برنامه هفتگی ناموفق بود.'));
    } finally {
      setSavingWeekly(false);
    }
  };
  const saveException = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!canManage || !selectedDoctorId) return;
    if (!/^\d{4}-\d{2}-\d{2}$/.test(exceptionDraft.exception_date)) {
      setActionError('تاریخ استثنا را انتخاب کنید.');
      return;
    }
    const interval = {
      is_working: exceptionDraft.is_working,
      start_time: exceptionDraft.is_working ? exceptionDraft.start_time || null : null,
      end_time: exceptionDraft.is_working ? exceptionDraft.end_time || null : null,
      break_start: exceptionDraft.is_working ? exceptionDraft.break_start || null : null,
      break_end: exceptionDraft.is_working ? exceptionDraft.break_end || null : null,
    };
    const validation = validateInterval(interval);
    if (validation) {
      setActionError(validation);
      return;
    }
    const input: DoctorScheduleExceptionInput = {
      exception_date: exceptionDraft.exception_date,
      ...interval,
      reason: exceptionDraft.reason.trim(),
    };
    setSavingException(true);
    setActionError('');
    setSuccess('');
    try {
      const saved = await appointmentsApi.saveScheduleException(selectedDoctorId, input);
      setExceptions((current) => [
        ...current.filter((item) => item.exception_date !== saved.exception_date),
        saved,
      ].sort((a, b) => a.exception_date.localeCompare(b.exception_date)));
      setExceptionDraft(emptyException());
      setSuccess('استثنای تاریخ ذخیره شد.');
    } catch (cause) {
      setActionError(errorText(cause, 'ذخیره استثنای تاریخ ناموفق بود.'));
    } finally {
      setSavingException(false);
    }
  };
  const deleteException = async (exceptionId: number) => {
    if (!canManage || !selectedDoctorId) return;
    setDeletingExceptionId(exceptionId);
    setActionError('');
    setSuccess('');
    try {
      await appointmentsApi.deleteScheduleException(selectedDoctorId, exceptionId);
      setExceptions((current) => current.filter((item) => item.id !== exceptionId));
      setSuccess('استثنای تاریخ حذف شد.');
    } catch (cause) {
      setActionError(errorText(cause, 'حذف استثنا ناموفق بود.'));
    } finally {
      setDeletingExceptionId(null);
    }
  };

  if (!canRead) {
    return <div role="alert" className="rounded-2xl border border-rose-400/30 bg-rose-400/10 p-6 text-sm text-rose-100">مجوز مشاهده برنامه کاری پزشکان برای حساب شما فعال نیست.</div>;
  }
  if (!canReadDoctors) {
    return <div role="alert" className="rounded-2xl border border-rose-400/30 bg-rose-400/10 p-6 text-sm text-rose-100">برای انتخاب پزشک، مجوز مشاهده فهرست پزشکان لازم است.</div>;
  }

  return (
    <section className="space-y-5" dir="rtl">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2 text-violet-300">
            <CalendarClock size={20} />
            <span className="text-xs font-bold">مدیریت برنامه کاری</span>
          </div>
          <h1 className="mt-2 text-2xl font-black text-white">ساعات کاری و استثناهای پزشکان</h1>
          <p className="mt-2 text-sm leading-7 text-slate-400">برنامه هفتگی، مرخصی، تعطیلی و تغییر ساعت یک روز مشخص را از سرور مدیریت کنید. تعطیلات رسمیِ تقویم جداگانه مدیریت می‌شوند.</p>
        </div>
        <div className="flex items-center gap-2">
          <button type="button" onClick={() => setRefreshVersion((value) => value + 1)} disabled={!selectedDoctorId || loading} className="inline-flex items-center gap-2 rounded-xl border border-white/10 bg-white/5 px-4 py-2.5 text-sm text-slate-200 disabled:opacity-50">
            <RefreshCw size={16} /> تازه‌سازی
          </button>
        </div>
      </header>

      <section className="rounded-2xl border border-white/10 bg-white/[0.04] p-4">
        <label className="mb-2 block text-sm font-bold text-slate-200" htmlFor="schedule-doctor">پزشک</label>
        <select id="schedule-doctor" value={selectedDoctorId} onChange={(event) => setSelectedDoctorId(event.target.value)} className="w-full max-w-xl rounded-xl border border-white/10 bg-[#20212B] px-3 py-3 text-sm text-white">
          <option value="">انتخاب پزشک</option>
          {doctors.map((doctor) => <option key={doctor.id} value={doctor.id}>{doctor.first_name} {doctor.last_name} ـ {doctor.specialty || 'بدون تخصص ثبت‌شده'}</option>)}
        </select>
        {doctorLoading && <p className="mt-2 text-xs text-slate-400">در حال دریافت فهرست پزشکان...</p>}
        {doctorError && <p role="alert" className="mt-2 text-sm text-rose-300">{doctorError}</p>}
        {!doctorLoading && !doctorError && doctors.length === 0 && <p className="mt-2 text-sm text-slate-400">پزشک فعالی برای تنظیم برنامه پیدا نشد.</p>}
        {selectedDoctor && <p className="mt-2 text-xs text-slate-400">برنامه مربوط به {selectedDoctor.first_name} {selectedDoctor.last_name} است.</p>}
      </section>

      {loading ? (
        <div role="status" className="flex items-center gap-2 rounded-2xl border border-white/10 bg-white/[0.04] p-6 text-sm text-slate-300"><Loader2 className="animate-spin" size={18} /> در حال دریافت برنامه...</div>
      ) : pageError ? (
        <div role="alert" className="rounded-2xl border border-rose-400/30 bg-rose-400/10 p-5 text-sm text-rose-200"><AlertCircle className="ml-2 inline" size={16} />{pageError}</div>
      ) : selectedDoctorId ? (
        <>
          <form onSubmit={saveWeekly} className="space-y-4 rounded-2xl border border-white/10 bg-white/[0.04] p-4 sm:p-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-lg font-extrabold text-white">برنامه تکرارشونده هفتگی</h2>
                <p className="mt-1 text-xs text-slate-400">{weeklyConfigured ? 'هفت روز هفته از سرور دریافت شده است.' : 'برای این پزشک هنوز برنامه هفتگی ثبت نشده است.'}</p>
              </div>
              {canManage && <button type="submit" disabled={savingWeekly} className="inline-flex items-center gap-2 rounded-xl bg-violet-600 px-4 py-2.5 text-sm font-bold text-white disabled:opacity-50"><Save size={16} />{savingWeekly ? 'در حال ذخیره...' : 'ذخیره برنامه هفتگی'}</button>}
            </div>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[760px] text-sm">
                <thead><tr className="border-b border-white/10 text-right text-xs text-slate-400"><th className="p-3">روز</th><th className="p-3">فعال</th><th className="p-3">شروع</th><th className="p-3">پایان</th><th className="p-3">شروع استراحت</th><th className="p-3">پایان استراحت</th></tr></thead>
                <tbody>
                  {weeklyDays.map((day) => (
                    <tr key={day.weekday} className="border-b border-white/5">
                      <td className="p-3 font-bold text-slate-200">{WEEKDAYS[day.weekday]}</td>
                      <td className="p-3"><input aria-label={`فعال بودن ${WEEKDAYS[day.weekday]}`} type="checkbox" checked={day.is_working} disabled={!canManage} onChange={(event) => updateDay(day.weekday, { is_working: event.target.checked })} /></td>
                      {(['start_time', 'end_time', 'break_start', 'break_end'] as const).map((field) => (
                        <td className="p-3" key={field}><input aria-label={`${WEEKDAYS[day.weekday]} ${field}`} type="time" value={timeInput(day[field])} disabled={!canManage || !day.is_working} onChange={(event) => updateDay(day.weekday, { [field]: event.target.value || null })} className="rounded-lg border border-white/10 bg-[#20212B] px-2 py-2 text-white disabled:opacity-40" /></td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {!canManage && <p className="text-xs text-amber-200">این حساب فقط مجوز مشاهده دارد؛ برای تغییر برنامه به مجوز مدیریت برنامه کاری نیاز است.</p>}
          </form>

          <section className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(300px,0.8fr)]">
            <div className="space-y-3 rounded-2xl border border-white/10 bg-white/[0.04] p-4">
              <h2 className="text-lg font-extrabold text-white">مرخصی و استثنای تاریخ</h2>
              <p className="text-xs leading-6 text-slate-400">برای مرخصی یا تعطیلی، روز را غیرکاری ثبت کنید. برای تغییر موقت ساعت، بازه جایگزین همان تاریخ را وارد کنید. ثبت دوباره همان تاریخ، استثنای قبلی را جایگزین می‌کند.</p>
              {exceptions.length === 0 ? <p className="rounded-xl bg-white/[0.03] p-4 text-sm text-slate-400">استثنایی برای این پزشک ثبت نشده است.</p> : (
                <ul className="space-y-2">
                  {exceptions.map((item) => (
                    <li key={item.id} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-white/5 bg-black/10 p-3">
                      <div>
                        <p className="font-bold text-slate-100">{jalaliDateLabel(item.exception_date)}</p>
                        <p className="mt-1 text-xs text-slate-400">{item.is_working ? `${timeInput(item.start_time)} تا ${timeInput(item.end_time)}` : 'مرخصی / تعطیل'}{item.reason ? ` ـ ${item.reason}` : ''}</p>
                      </div>
                      {canManage && <button type="button" aria-label={`حذف استثنای ${item.exception_date}`} disabled={deletingExceptionId === item.id} onClick={() => void deleteException(item.id)} className="rounded-lg p-2 text-rose-300 hover:bg-rose-400/10 disabled:opacity-40"><Trash2 size={17} /></button>}
                    </li>
                  ))}
                </ul>
              )}
            </div>

            {canManage && (
              <form onSubmit={saveException} className="space-y-3 rounded-2xl border border-white/10 bg-white/[0.04] p-4">
                <h3 className="font-extrabold text-white">ثبت / جایگزینی استثنا</h3>
                <label className="block text-xs font-bold text-slate-300">تاریخ (شمسی در فهرست نمایش داده می‌شود)
                  <input aria-label="تاریخ استثنا" type="date" required value={exceptionDraft.exception_date} onChange={(event) => setExceptionDraft((current) => ({ ...current, exception_date: event.target.value }))} className="mt-2 w-full rounded-lg border border-white/10 bg-[#20212B] px-3 py-2.5 text-white" />
                </label>
                <label className="flex items-center gap-2 text-sm text-slate-200"><input type="checkbox" checked={exceptionDraft.is_working} onChange={(event) => setExceptionDraft((current) => ({ ...current, is_working: event.target.checked }))} />این روز کاری است (با ساعت متفاوت)</label>
                {exceptionDraft.is_working && (
                  <div className="grid grid-cols-2 gap-2">
                    {(['start_time', 'end_time', 'break_start', 'break_end'] as const).map((field) => <label key={field} className="text-xs text-slate-400">{({ start_time: 'شروع', end_time: 'پایان', break_start: 'شروع استراحت', break_end: 'پایان استراحت' })[field]}<input aria-label={({ start_time: 'شروع ساعت استثنا', end_time: 'پایان ساعت استثنا', break_start: 'شروع استراحت استثنا', break_end: 'پایان استراحت استثنا' })[field]} type="time" value={exceptionDraft[field]} onChange={(event) => setExceptionDraft((current) => ({ ...current, [field]: event.target.value }))} className="mt-1 w-full rounded-lg border border-white/10 bg-[#20212B] px-2 py-2 text-white" /></label>)}
                  </div>
                )}
                <label className="block text-xs text-slate-400">علت / توضیح<input value={exceptionDraft.reason} maxLength={250} onChange={(event) => setExceptionDraft((current) => ({ ...current, reason: event.target.value }))} className="mt-1 w-full rounded-lg border border-white/10 bg-[#20212B] px-3 py-2.5 text-white" placeholder="مثلاً مرخصی پزشک" /></label>
                <button type="submit" disabled={savingException} className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-violet-600 px-4 py-3 text-sm font-bold text-white disabled:opacity-50"><Plus size={16} />{savingException ? 'در حال ذخیره...' : 'ذخیره استثنای تاریخ'}</button>
              </form>
            )}
          </section>
        </>
      ) : null}

      {actionError && <div role="alert" className="rounded-xl border border-rose-400/30 bg-rose-400/10 p-4 text-sm text-rose-200">{actionError}</div>}
      {success && <div role="status" className="flex items-center gap-2 rounded-xl border border-emerald-400/20 bg-emerald-400/10 p-4 text-sm text-emerald-200"><CheckCircle2 size={17} />{success}</div>}
    </section>
  );
};
