import { CalendarPlus, Printer, Trash2 } from 'lucide-react';
import { printElement } from '../utils/printing';
import { formatPatientPhones } from '../utils/patientDisplay';
import { formatApiError } from '../api/client';
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useClinic } from '../context/ClinicContext';
import { useClinicNavigationOptional } from '../context/ClinicNavigationContext';
import { AppointmentMonthCalendar } from '../components/common/AppointmentMonthCalendar';
import { JalaliDateControl } from '../components/common/JalaliDateControl';
import { TimeInput24 } from '../components/common/TimeInput24';
import { parseClockTime24 } from '../utils/clockTime';
import { jalaliDateIso, jalaliDateLabel } from '../utils/jalaliDateIso';
import { appointmentsApi, type ApiAppointment, type ApiAppointmentFollowupStatus, type ApiAppointmentStatus, type ApiTemporaryPatientInfo } from '../api/appointments';
import { toApiRequestFailure, type ApiRequestFailure } from '../api/requestState';
import { ApiRequestState } from '../components/common/ApiRequestState';
import { doctorsApi, type ApiDoctor } from '../api/doctors';
import { patientsApi, type ApiPatient } from '../api/patients';
import {
  DEFAULT_APPOINTMENT_DURATION_MINUTES,
  MAX_APPOINTMENT_DURATION_MINUTES,
  MIN_APPOINTMENT_DURATION_MINUTES,
  parseOptionalAppointmentDuration,
} from '../utils/appointmentDuration';
import { getCurrentJalaliDate, toPersianDigits } from '../utils/jalali';

const FOLLOW_UP_LABELS: Record<ApiAppointmentFollowupStatus, string> = {
  not_contacted: 'تماس گرفته نشده',
  contacted: 'تماس گرفته شده',
  no_answer: 'پاسخ داده نشد',
  waiting_patient: 'در انتظار پاسخ بیمار',
  confirmed: 'تأیید شده',
  needs_follow_up: 'نیازمند پیگیری',
};

const STATUS_LABELS: Record<ApiAppointmentStatus, string> = {
  scheduled: 'ثبت شده',
  confirmed: 'تأیید شده',
  attended: 'ویزیت انجام شده',
  no_show: 'عدم مراجعه',
  cancelled: 'لغو شده',
  rescheduled: 'جابجا شده',
};

const FOLLOW_UP_OPTIONS: ApiAppointmentFollowupStatus[] = [
  'not_contacted', 'contacted', 'no_answer', 'waiting_patient', 'confirmed', 'needs_follow_up',
];

class AppointmentFormError extends Error {}

function appointmentFailure(cause: unknown, fallback: string): ApiRequestFailure {
  return cause instanceof AppointmentFormError ? { status: 'validation', message: cause.message } : toApiRequestFailure(cause, fallback);
}

function checkDuration(value: string) {
  try {
    return parseOptionalAppointmentDuration(value);
  } catch {
    throw new AppointmentFormError('مدت نوبت باید یک عدد کامل بین ۱ تا ۴۸۰ دقیقه باشد.');
  }
}

function normalizePatientQuery(value: string) {
  const clean = value.normalize('NFKC').trim()
    .replace(/[۰-۹٠-٩]/g, digit => String('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩'.indexOf(digit) % 10));
  if (!/^\+?[0-9() .-]+$/.test(clean)) return clean;
  return clean.replace(/[() .-]/g, '').replace(/^(?:\+98|0098)(?=\d{10}$)/, '0');
}

function currentGregorianDate(): string {
  return jalaliDateIso(getCurrentJalaliDate());
}

function errorMessage(cause: unknown, fallback: string): string {
  return formatApiError(cause, fallback);
}

type AppointmentDraft = {
  doctor_id: string;
  appointment_date: string;
  start_time: string;
  duration_minutes: string;
  reason: string;
  followup_status: '' | ApiAppointmentFollowupStatus;
  patient_id: string;
  temporary_first_name: string;
  temporary_last_name: string;
  temporary_mobile: string;
  temporary_landline: string;
};

const emptyDraft = (date: string): AppointmentDraft => ({
  doctor_id: '', appointment_date: date, start_time: '09:00', duration_minutes: '',
  reason: '', followup_status: '', patient_id: '',
  temporary_first_name: '', temporary_last_name: '', temporary_mobile: '', temporary_landline: '',
});

const PRINT_HEADINGS = ['ساعت', 'شماره پرونده', 'نام و نام خانوادگی', 'علت مراجعه', 'پیگیری'] as const;

function appointmentContact(appointment: ApiAppointment, canReadPatients: boolean) {
  const temporary = appointment.temporary_patient_info as Partial<ApiTemporaryPatientInfo>;
  const patient = canReadPatients ? appointment.patient : null;
  const temporaryName = [temporary.first_name, temporary.last_name].filter(Boolean).join(' ');
  return {
    patientName: appointment.patient_id ? patient?.full_name || '—' : temporaryName || '—',
    phones: appointment.patient_id ? patient : temporary,
    fileNumber: patient?.file_number ? toPersianDigits(patient.file_number.replace(/^0+(?=\d)/, '')) : '—',
  };
}

export const ApiAppointmentsPage: React.FC = () => {
  const { currentUser } = useClinic();
  const navigation = useClinicNavigationOptional();
  const grants = currentUser?.apiPermissionCodes ?? [];
  const canCreate = grants.includes('appointments.create');
  const canReadAppointments = grants.includes('appointments.read');
  const canUpdate = grants.includes('appointments.update');
  const canCancel = grants.includes('appointments.cancel');
  const canPrint = grants.includes('appointments.print');
  const canReschedule = grants.includes('appointments.reschedule');
  const canReadPatients = grants.includes('patients.read');
  const canReadDoctors = grants.includes('doctors.read') || grants.includes('workforce.manage');

  const [selectedDate, setSelectedDate] = useState(() => {
    const day = /^(?:day|new-day):(\\d{4}-\\d{2}-\\d{2})$/.exec(navigation?.activePanel ?? '')?.[1];
    return day ?? currentGregorianDate();
  });
  const [selectedDoctor, setSelectedDoctor] = useState('');
  const [calendarSummary, setCalendarSummary] = useState<{ key: string; counts?: Record<string, number>; error?: boolean } | null>(null);
  const [appointments, setAppointments] = useState<ApiAppointment[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiRequestFailure | null>(null);
  const [refreshVersion, setRefreshVersion] = useState(0);
  const [doctors, setDoctors] = useState<ApiDoctor[]>([]);
  const [doctorError, setDoctorError] = useState('');
  const [doctorsLoading, setDoctorsLoading] = useState(true);
  const [draft, setDraft] = useState<AppointmentDraft | null>(null);
  const [cancellation, setCancellation] = useState<{ appointment: ApiAppointment; reason: string } | null>(null);
  const [saving, setSaving] = useState(false);
  const [actionError, setActionError] = useState<ApiRequestFailure | null>(null);
  const [editing, setEditing] = useState<ApiAppointment | null>(null);
  const [editReason, setEditReason] = useState('');
  const [editStatus, setEditStatus] = useState<ApiAppointmentStatus>('scheduled');
  const [editFollowup, setEditFollowup] = useState<ApiAppointmentFollowupStatus>('not_contacted');
  const [rescheduling, setRescheduling] = useState<ApiAppointment | null>(null);
  const [rescheduleDate, setRescheduleDate] = useState('');
  const [rescheduleTime, setRescheduleTime] = useState('09:00');
  const [rescheduleDoctor, setRescheduleDoctor] = useState('');
  const [rescheduleDuration, setRescheduleDuration] = useState(String(DEFAULT_APPOINTMENT_DURATION_MINUTES));
  const [rescheduleNote, setRescheduleNote] = useState('');
  const [pickedPatient, setPickedPatient] = useState<ApiPatient | null>(null);
  const [patientQuery, setPatientQuery] = useState('');
  const [patientSearchAttempt, setPatientSearchAttempt] = useState(0);
  const [patientResults, setPatientResults] = useState<ApiPatient[]>([]);
  const [patientSearchLoading, setPatientSearchLoading] = useState(false);
  const [patientSearchError, setPatientSearchError] = useState('');
  const [patientUpcoming, setPatientUpcoming] = useState<{
    patientId: string;
    fromDate: string;
    rows: ApiAppointment[];
    loading: boolean;
    error: string;
  } | null>(null);
  const [upcomingRetry, setUpcomingRetry] = useState(0);
  const pendingInlineWrites = useRef(new Map<string, Promise<void>>());
  const calendarMonth = jalaliDateLabel(selectedDate).slice(0, 7);
  const calendarKey = [selectedDoctor, calendarMonth, refreshVersion].join(':');

  useEffect(() => {
    if (!selectedDoctor || !canReadAppointments || !canReadDoctors || !calendarMonth) return;
    let active = true;
    const [year, month] = calendarMonth.split('/').map(Number);
    const from = jalaliDateIso([year, month, 1].join('/'));
    const next = new Date(jalaliDateIso([month === 12 ? year + 1 : year, month === 12 ? 1 : month + 1, 1].join('/')) + 'T00:00:00Z');
    next.setUTCDate(next.getUTCDate() - 1);
    void appointmentsApi.calendarCounts(selectedDoctor, from, next.toISOString().slice(0, 10))
      .then(({ results }) => {
        if (active) setCalendarSummary({ key: calendarKey, counts: Object.fromEntries(results.map(row => [row.date, row.count])) });
      })
      .catch(() => { if (active) setCalendarSummary({ key: calendarKey, error: true }); });
    return () => { active = false; };
  }, [selectedDoctor, canReadAppointments, canReadDoctors, calendarMonth, calendarKey]);

  useEffect(() => {
    let active = true;
    if (!selectedDoctor || !canReadDoctors) {
      setAppointments([]);
      setError(null);
      setLoading(false);
      return;
    }
    const loadAppointments = async () => {
      setAppointments([]);
      setLoading(true);
      setError(null);
      try {
        let page = 1;
        let response = await appointmentsApi.list({ date: selectedDate, doctor_id: selectedDoctor, page, page_size: 50 });
        const rows = [...response.results];
        while (response.next) {
          page += 1;
          response = await appointmentsApi.list({ date: selectedDate, doctor_id: selectedDoctor, page, page_size: 50 });
          rows.push(...response.results);
        }
        if (active) setAppointments(rows);
      } catch (cause) {
        if (active) {
          setAppointments([]);
          setError(toApiRequestFailure(cause, 'دریافت نوبت‌ها از سرور ناموفق بود.'));
        }
      } finally {
        if (active) setLoading(false);
      }
    };
    void loadAppointments();
    return () => { active = false; };
  }, [selectedDate, selectedDoctor, refreshVersion, canReadDoctors]);

  useEffect(() => {
    if (!canReadDoctors) return;
    let active = true;
    const loadDoctors = async () => {
      try {
        let page = 1;
        let response = await doctorsApi.list({ page, page_size: 50 });
        const rows = [...response.results];
        while (response.next) {
          page += 1;
          response = await doctorsApi.list({ page, page_size: 50 });
          rows.push(...response.results);
        }
        if (active) {
          setDoctors(rows.filter((doctor) => doctor.is_active));
          setDoctorError('');
        }
      } catch (cause) {
        if (active) setDoctorError(errorMessage(cause, 'دریافت فهرست پزشکان ناموفق بود.'));
      } finally {
        if (active) setDoctorsLoading(false);
      }
    };
    void loadDoctors();
    return () => { active = false; };
  }, [canReadDoctors]);

  const searchingPatients = Boolean(draft && !draft.patient_id);
  useEffect(() => {
    setPatientSearchLoading(false);
    setPatientResults([]);
    setPatientSearchError('');
    const query = normalizePatientQuery(patientQuery);
    if (!searchingPatients || !canReadPatients || !query) return;

    let active = true;
    setPatientSearchLoading(true);
    const timer = window.setTimeout(async () => {
      try {
        const response = await patientsApi.list({ q: query, page: 1, page_size: 20, ordering: 'file_number' });
        if (active) {
          setPatientResults(response.results);
          setPatientSearchError(response.results.length ? '' : 'بیماری پیدا نشد. نام، شماره پرونده، کد ملی یا تلفن را بررسی کنید.');
        }
      } catch (cause) {
        if (active) setPatientSearchError(errorMessage(cause, 'جست‌وجوی بیمار ناموفق بود. دوباره تلاش کنید.'));
      } finally {
        if (active) setPatientSearchLoading(false);
      }
    }, 200);
    return () => { active = false; window.clearTimeout(timer); };
  }, [searchingPatients, patientQuery, canReadPatients, patientSearchAttempt]);

  const selectedPatientId = draft?.patient_id;
  const draftDate = draft?.appointment_date;
  useEffect(() => {
    if (!selectedPatientId || !draftDate || !canReadPatients || !canReadAppointments) {
      setPatientUpcoming(null);
      return;
    }
    let active = true;
    setPatientUpcoming({ patientId: selectedPatientId, fromDate: draftDate, rows: [], loading: true, error: '' });
    const loadUpcoming = async () => {
      try {
        let pageNumber = 1;
        let page = await appointmentsApi.upcoming(selectedPatientId, draftDate, pageNumber);
        const rows = [...page.results];
        while (active && page.next) {
          page = await appointmentsApi.upcoming(selectedPatientId, draftDate, ++pageNumber);
          rows.push(...page.results);
        }
        if (active) setPatientUpcoming({
          patientId: selectedPatientId,
          fromDate: draftDate,
          rows: rows.filter((row) => row.patient_id === selectedPatientId && row.appointment_date >= draftDate && ['scheduled', 'confirmed'].includes(row.status)),
          loading: false,
          error: '',
        });
      } catch (cause) {
        if (active) setPatientUpcoming({
          patientId: selectedPatientId,
          fromDate: draftDate,
          rows: [],
          loading: false,
          error: errorMessage(cause, 'نوبت‌های آیندهٔ بیمار دریافت نشد.'),
        });
      }
    };
    void loadUpcoming();
    return () => { active = false; };
  }, [selectedPatientId, draftDate, canReadAppointments, canReadPatients, upcomingRetry]);

  const upcoming = patientUpcoming?.patientId === selectedPatientId && patientUpcoming?.fromDate === draftDate ? patientUpcoming : null;

  const jalaliDate = useMemo(() => jalaliDateLabel(selectedDate), [selectedDate]);
  const canOpenCreate = canCreate && canReadDoctors && doctors.length > 0;
  const quickCreateUsed = useRef(false);
  useEffect(()=>{
    if(quickCreateUsed.current || !canOpenCreate || doctorsLoading || !navigation?.activePanel?.startsWith('new-day:'))return;
    quickCreateUsed.current=true;
    setDraft({...emptyDraft(selectedDate),doctor_id:doctors.length===1 ? doctors[0].id : ''});
  },[canOpenCreate,doctors,doctorsLoading,navigation?.activePanel,selectedDate]);

  const refresh = () => setRefreshVersion((value) => value + 1);

  const saveNewAppointment = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!draft || !canCreate || saving) return;
    setSaving(true);
    setActionError(null);
    try {
      if (!draft.doctor_id) throw new AppointmentFormError('پزشک را انتخاب کنید.');
      if (!draft.appointment_date) throw new AppointmentFormError('تاریخ نوبت را انتخاب کنید.');
      const startTime = parseClockTime24(draft.start_time);
      if (!startTime) throw new AppointmentFormError('ساعت نوبت را به‌شکل ۲۴ساعته وارد کنید؛ مثلاً ۱۴:۳۰.');
      const duration = checkDuration(draft.duration_minutes);
      const common = {
        doctor_id: draft.doctor_id,
        appointment_date: draft.appointment_date,
        start_time: startTime,
        ...(duration !== undefined ? { duration_minutes: duration } : {}),
        reason: draft.reason.trim(),
        ...(draft.followup_status ? { followup_status: draft.followup_status } : {}),
      };
      if (draft.patient_id) {
        if (!canReadPatients || !draft.patient_id) throw new Error('یک بیمار دارای پرونده انتخاب کنید.');
        await appointmentsApi.create({ ...common, patient_id: draft.patient_id });
      } else {
        const temporary: ApiTemporaryPatientInfo = {
          first_name: draft.temporary_first_name.trim(),
          last_name: draft.temporary_last_name.trim(),
          mobile: draft.temporary_mobile.trim(),
          landline: draft.temporary_landline.trim(),
        };
        if (!temporary.first_name || !temporary.last_name) throw new AppointmentFormError('یک بیمار از نتایج جست‌وجو انتخاب کنید یا نام و نام خانوادگی مراجعه‌کننده را وارد کنید.');
        await appointmentsApi.create({ ...common, temporary_patient_info: temporary });
      }
      setDraft(null);
      setPickedPatient(null);
      setPatientQuery('');
      setSelectedDate(draft.appointment_date);
      setSelectedDoctor(draft.doctor_id);
      refresh();
    } catch (cause) {
      setActionError(appointmentFailure(cause, 'ثبت نوبت ناموفق بود.'));
    } finally {
      setSaving(false);
    }
  };

  const saveAppointmentChanges = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!editing || !canUpdate) return;
    setSaving(true);
    setActionError(null);
    try {
      await appointmentsApi.update(editing.id, {
        ...(!isClosedAppointment(editing) ? { reason: editReason, status: editStatus } : {}),
        followup_status: editFollowup,
      });
      setEditing(null);
      refresh();
    } catch (cause) {
      setActionError(toApiRequestFailure(cause, 'به‌روزرسانی نوبت ناموفق بود.'));
    } finally {
      setSaving(false);
    }
  };

  const saveCancellation = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!canCancel || !cancellation || saving) return;
    const reason = cancellation.reason.trim();
    if (!reason) return;
    setSaving(true);
    setActionError(null);
    try {
      await appointmentsApi.cancel(cancellation.appointment.id, reason);
      setCancellation(null);
      refresh();
    } catch (cause) {
      setActionError(toApiRequestFailure(cause, 'لغو نوبت ناموفق بود.'));
    } finally {
      setSaving(false);
    }
  };

  const updateInline = (
    appointment: ApiAppointment,
    change: { reason: string } | { status: ApiAppointmentStatus } | { followup_status: ApiAppointmentFollowupStatus },
  ) => {
    if (!canUpdate || ['cancelled', 'rescheduled'].includes(appointment.status)) return;
    if ('status' in change && !allowedStatusOptions(appointment).includes(change.status)) return;
    setActionError(null);
    const writes = pendingInlineWrites.current;
    const previous = writes.get(appointment.id) ?? Promise.resolve();
    const updated = previous.then(async () => {
      try {
        const row = await appointmentsApi.update(appointment.id, change);
        setAppointments((items) => items.map((item) => item.id === row.id ? row : item));
      } catch (cause) {
        setActionError(toApiRequestFailure(cause, 'تغییر نوبت ذخیره نشد.'));
      }
    });
    writes.set(appointment.id, updated);
    void updated.then(() => { if (writes.get(appointment.id) === updated) writes.delete(appointment.id); });
  };

  const openReschedule = (appointment: ApiAppointment) => {
    setActionError(null);
    setEditing(null);
    setRescheduling(appointment);
    setRescheduleDate(appointment.appointment_date);
    setRescheduleTime(appointment.start_time.slice(0, 5));
    setRescheduleDoctor(appointment.doctor_id);
    setRescheduleDuration(String(appointment.duration_minutes));
    setRescheduleNote('');
  };

  const saveReschedule = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!rescheduling || !canReschedule) return;
    setSaving(true);
    setActionError(null);
    try {
      if (!rescheduleDate) throw new AppointmentFormError('تاریخ جدید را انتخاب کنید.');
      const startTime = parseClockTime24(rescheduleTime);
      if (!startTime) throw new AppointmentFormError('ساعت جدید را به‌شکل ۲۴ساعته وارد کنید؛ مثلاً ۱۴:۳۰.');
      const duration = checkDuration(rescheduleDuration);
      await appointmentsApi.reschedule(rescheduling.id, {
        appointment_date: rescheduleDate,
        start_time: startTime,
        doctor_id: rescheduleDoctor || undefined,
        ...(duration !== undefined ? { duration_minutes: duration } : {}),
        note: rescheduleNote.trim(),
      });
      setRescheduling(null);
      refresh();
    } catch (cause) {
      setActionError(appointmentFailure(cause, 'جابجایی نوبت ناموفق بود.'));
    } finally {
      setSaving(false);
    }
  };

  const isClosedAppointment = (appointment: ApiAppointment) =>
    ['cancelled', 'rescheduled', 'attended', 'no_show'].includes(appointment.status);

  const allowedStatusOptions = (appointment: ApiAppointment): ApiAppointmentStatus[] => {
    if (appointment.status === 'scheduled') return ['scheduled', 'confirmed', 'attended', 'no_show'];
    if (appointment.status === 'confirmed') return ['confirmed', 'attended', 'no_show'];
    return [appointment.status];
  };

  const openEdit = (appointment: ApiAppointment) => {
    setActionError(null);
    setEditing(appointment);
    setEditReason(appointment.reason);
    setEditStatus(appointment.status);
    setEditFollowup(appointment.followup_status);
  };

  const printDoctor = doctors.find(doctor => doctor.id === selectedDoctor);
  const printRows = appointments.filter(row => row.doctor_id === selectedDoctor && row.appointment_date === selectedDate);
  const canPrintList = canPrint && Boolean(printDoctor) && !loading && !error && printRows.length > 0;
  const fieldClass = 'h-10 w-full rounded-lg border border-[#3D4050] bg-[#343644] px-3 text-sm text-[#F4F3F8]';
  const labelClass = 'block space-y-1 text-xs text-[#B9B8C8]';

  return (
    <div className="appointment-workspace space-y-3">
      <header className="flex flex-wrap items-center justify-between appointment-title gap-3 px-1 pb-1 print:hidden">
        <div><span className="studio-kicker">پذیرش مطب</span><h2 className="text-lg font-bold text-[#F4F3F8]">نوبت‌دهی و تقویم هوشمند</h2>
          <p className="mt-0.5 text-xs text-[#B9B8C8]">مدیریت وقت‌های ویزیت، کنترل تداخل زمانی و ثبت پیگیری‌های درمان</p></div>
        <div className="flex flex-wrap items-center gap-2">
          {canPrint && <button type="button" disabled={!canPrintList} onClick={() => { if (canPrintList) printElement(".appointment-day-print"); }} className="inline-flex min-h-10 items-center gap-2 rounded-xl border border-[#3D4050] bg-[#2B2D39] px-4 text-sm font-bold disabled:opacity-50"><Printer size={16}/> چاپ لیست</button>}
          {canOpenCreate && <button type="button" onClick={() => { setActionError(null); setPickedPatient(null); setPatientQuery(''); setDraft({...emptyDraft(selectedDate), doctor_id:selectedDoctor || (doctors.length===1 ? doctors[0].id : '')}); }}
            className="inline-flex min-h-10 items-center gap-2 rounded-xl bg-[#8B5CF6] px-4 text-sm font-bold text-white focus-visible:outline-2 focus-visible:outline-violet-500"><CalendarPlus size={16}/> ثبت نوبت جدید</button>}
        </div>
      </header>
      <ApiRequestState
        status={error?.status ?? 'idle'}
        message={error?.message}
        onRetry={error?.status === 'error' ? refresh : undefined}
      />
      <ApiRequestState status={!draft && !editing && !rescheduling && !cancellation ? actionError?.status ?? 'idle' : 'idle'} message={actionError?.message} />

      <div className="appointment-desk grid items-start gap-3 min-[1360px]:grid-cols-[minmax(0,1.8fr)_minmax(315px,1fr)] print:hidden">
        <section className="studio-day appointment-day-toolbar grid content-start items-center gap-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--surface-1)] px-3 py-2 sm:grid-cols-[minmax(100px,.65fr)_minmax(145px,1fr)_minmax(125px,.8fr)] [&>p]:col-span-full [&>div.space-y-2]:col-span-full">
          <div><h3 className="text-base font-bold text-[#F4F3F8]">انتخاب پزشک</h3>
            <p className="mt-1 text-xs text-[#B9B8C8]">نوبت‌های روز انتخاب‌شده در تقویم را ببینید.</p></div>
          {canReadDoctors && doctors.length > 0 && <label className={labelClass} aria-label="پزشک">
            <select aria-label="پزشک" className={fieldClass} value={selectedDoctor} onChange={event => { setAppointments([]); setSelectedDoctor(event.target.value); }}>
              <option value="">انتخاب پزشک</option>
              {doctors.map(doctor => <option key={doctor.id} value={doctor.id}>{doctor.first_name} {doctor.last_name}</option>)}
            </select>
          </label>}
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#3D4050] bg-[#2B2D39] px-3 py-1.5" aria-live="polite">
            <div className="text-xs text-[#B9B8C8]">نوبت‌های این روز <span className="block pt-1 tabular-nums">{toPersianDigits(jalaliDate)}</span></div>
            <strong className="studio-day-count text-sm tabular-nums text-[#F4F3F8]">{!selectedDoctor ? '—' : loading ? 'در حال دریافت…' : toPersianDigits(appointments.length)}</strong>
          </div>
          {!canCreate && <p className="text-sm text-[#B9B8C8]">مجوز ثبت نوبت برای حساب فعلی فعال نیست.</p>}
          {canCreate && !canReadDoctors && <p className="text-sm text-[#B9B8C8]">این حساب اجازهٔ مشاهدهٔ پزشکان را ندارد. از مدیر مطب بخواهید دسترسی را بررسی کند.</p>}
          {canCreate && canReadDoctors && !doctorsLoading && !doctorError && doctors.length === 0 && <div className="space-y-2 rounded-xl border border-[#3D4050] bg-[#2B2D39] p-3 text-sm">
            <strong>برای ثبت نوبت، ابتدا یک پزشک فعال لازم است.</strong>
            <p className="text-xs text-[#B9B8C8]">{grants.includes('workforce.manage') ? 'پزشک را در تنظیمات تعریف کنید و سپس به نوبت‌دهی برگردید.' : 'از مدیر مطب بخواهید پزشک را در تنظیمات تعریف کند.'}</p>
            {navigation && grants.includes('workforce.manage') && <button type="button" className="rounded-lg bg-[#8B5CF6] px-3 py-2 font-semibold text-white" onClick={() => navigation.setActiveModule('settings', 'doctors')}>تعریف پزشک</button>}
          </div>}
          {doctorError && <p role="alert" className="text-sm text-[#EF8B96]">{doctorError}</p>}
        </section>
        <div className="min-w-0 min-[1360px]:col-start-2 min-[1360px]:row-start-1 min-[1360px]:row-span-2">
        <AppointmentMonthCalendar value={selectedDate} onChange={setSelectedDate}
          readOfficialCalendar={grants.includes('appointments.calendar.read')}
          counts={canReadAppointments && canReadDoctors && calendarSummary?.key === calendarKey ? calendarSummary.counts : undefined}
          countError={canReadAppointments && canReadDoctors && calendarSummary?.key === calendarKey && calendarSummary.error}/>
        </div>
      <section className="studio-appointment-list appointment-day-list no-print min-w-0 min-[1360px]:col-start-1 min-[1360px]:row-start-2 overflow-hidden rounded-2xl border border-[#3D4050] bg-[#242631]">
        <div className="border-b border-[#30323E] px-4 py-3">
          <h3 className="text-sm font-bold text-[#F4F3F8]">نوبت‌های روز {toPersianDigits(jalaliDate)}</h3>
        </div>
        {!selectedDoctor && <p className="px-4 py-10 text-center text-sm text-[#B9B8C8]">برای دیدن نوبت‌های این روز، پزشک را انتخاب کنید.</p>}
        {selectedDoctor && !loading && !error && appointments.length === 0 && <p className="px-4 py-10 text-center text-sm text-[#B9B8C8]">برای این روز نوبتی ثبت نشده است.</p>}
        {selectedDoctor && (loading || appointments.length > 0) && <div className="w-full">
          <table className="w-full table-fixed text-right text-xs">
            <colgroup>{(canCancel ? [6, 7, 14, 15, 17, 8, 11, 9, 9, 4] : [6, 8, 15, 15, 17, 9, 11, 9, 10]).map((width, index) => <col key={index} style={{ width: `${width}%` }} />)}</colgroup>
            <thead className="bg-[#2B2D39] text-[#85869A]"><tr>
              {['ساعت', 'شماره پرونده', 'نام و نام خانوادگی', 'شماره تماس', 'علت مراجعه', 'وضعیت نوبت', 'پیگیری', 'ثبت‌کننده', 'مسئول پیگیری'].map((heading) => <th key={heading} title={heading} scope="col" className="px-1.5 py-3 font-medium">{heading}</th>)}
              {canCancel && <th scope="col" className="no-print print:hidden"><span className="sr-only">عملیات</span></th>}
            </tr></thead>
            <tbody className="divide-y divide-[#30323E]">
              {appointments.map((appointment) => {
                const { patientName, phones, fileNumber } = appointmentContact(appointment, canReadPatients);
                const patientPhone = formatPatientPhones(phones?.mobile, phones?.landline);
                const canEditDetails = canUpdate && !['cancelled', 'rescheduled'].includes(appointment.status);
                const canMove = canReschedule && !isClosedAppointment(appointment);
                const inlineClass = 'w-full min-w-0 truncate rounded border border-[#3D4050] bg-[#343644] px-1 py-1 text-[11px] print:hidden';
                return <tr key={appointment.id} className="text-[#B9B8C8]">
                  <td className="whitespace-nowrap px-1.5 py-3 font-semibold tabular-nums text-[#59A7F5]" title={`${toPersianDigits(appointment.duration_minutes)} دقیقه · ${STATUS_LABELS[appointment.status]}`}>{toPersianDigits(appointment.start_time.slice(0, 5))}</td>
                  <td className="truncate px-1.5 py-3 tabular-nums" title={fileNumber}>{fileNumber}</td>
                  <td className="px-1.5 py-3 font-medium text-[#F4F3F8]">
                    {canEditDetails || canMove ? <><button type="button" title={patientName} className="block w-full truncate text-right hover:underline print:hidden" aria-label={`جزئیات نوبت: ${patientName}`} onClick={() => canEditDetails ? openEdit(appointment) : openReschedule(appointment)}>{patientName}</button><span className="hidden print:inline">{patientName}</span></> : <span className="block truncate" title={patientName}>{patientName}</span>}
                  </td>
                  <td className="px-1.5 py-3 text-right tabular-nums" dir="ltr">
                    {patientPhone ? patientPhone.split(' - ').map((phone, index) => <div key={index} title={phone} className="truncate">{phone}</div>) : '—'}
                  </td>
                  <td className="truncate px-1.5 py-3" title={appointment.reason || '—'}>
                    {canEditDetails && !isClosedAppointment(appointment) ? <>
                      <input key={appointment.reason} aria-label={`علت مراجعه: ${patientName}`} className={inlineClass} defaultValue={appointment.reason} placeholder="—" maxLength={2000}
                        onBlur={(event) => {
                          const reason = event.currentTarget.value.trim();
                          event.currentTarget.value = appointment.reason;
                          if (reason !== appointment.reason) void updateInline(appointment, { reason });
                        }}
                        onKeyDown={(event) => { if (event.key === 'Enter') event.currentTarget.blur(); }} />
                      <span className="hidden print:inline">{appointment.reason || '—'}</span>
                    </> : appointment.reason || '—'}
                  </td>
                  <td className="truncate px-1.5 py-3" title={STATUS_LABELS[appointment.status]}>
                    {canEditDetails && !isClosedAppointment(appointment) ? <>
                      <select aria-label={`وضعیت نوبت: ${patientName}`} className={inlineClass} value={appointment.status} onChange={(event) => updateInline(appointment, { status: event.target.value as ApiAppointmentStatus })}>{allowedStatusOptions(appointment).map((status) => <option key={status} value={status}>{STATUS_LABELS[status]}</option>)}</select>
                      <span className="hidden print:inline">{STATUS_LABELS[appointment.status]}</span>
                    </> : STATUS_LABELS[appointment.status]}
                  </td>
                  <td className="truncate px-1.5 py-3" title={FOLLOW_UP_LABELS[appointment.followup_status]}>
                    {canEditDetails ? <>
                      <select aria-label={`پیگیری: ${patientName}`} className={inlineClass} value={appointment.followup_status} disabled={saving} onChange={(event) => void updateInline(appointment, { followup_status: event.target.value as ApiAppointmentFollowupStatus })}>{FOLLOW_UP_OPTIONS.map((status) => <option key={status} value={status}>{FOLLOW_UP_LABELS[status]}</option>)}</select>
                      <span className="hidden print:inline">{FOLLOW_UP_LABELS[appointment.followup_status]}</span>
                    </> : FOLLOW_UP_LABELS[appointment.followup_status]}
                  </td>
                  <td className="truncate px-1.5 py-3" title={appointment.created_by_name || undefined}>{appointment.created_by_name || '—'}</td>
                  <td className="truncate px-1.5 py-3" title={appointment.followup_by_name || undefined}>{appointment.followup_by_name || '—'}</td>
                  {canCancel && <td className="no-print py-3 text-center print:hidden">
                    {!isClosedAppointment(appointment) && <button type="button" aria-label="لغو نوبت" title="لغو نوبت" onClick={() => { setActionError(null); setCancellation({ appointment, reason: '' }); }} className="inline-flex rounded p-1 text-[#EF8B96] hover:bg-red-500/10 focus-visible:outline"><Trash2 size={15} aria-hidden="true" /></button>}
                  </td>}
                </tr>;
              })}
              {loading && <tr><td colSpan={canCancel ? 10 : 9} className="px-4 py-12 text-center text-[#85869A]">در حال دریافت نوبت‌ها از سرور…</td></tr>}
            </tbody>
          </table>
        </div>}
      </section>

      </div>

      {canPrintList && printDoctor && <section className="print-surface print-trigger-only appointment-day-print" dir="rtl" aria-label="برگه چاپ نوبت‌ها">
        <header className="appointment-print-header">
          <h1>فهرست نوبت‌ها</h1>
          <div><p><strong>پزشک:</strong> {printDoctor.first_name} {printDoctor.last_name}</p>
            <p><strong>تاریخ:</strong> <bdi>{toPersianDigits(jalaliDate)}</bdi></p></div>
        </header>
        <table>
          <colgroup>{[12, 14, 25, 30, 19].map((width, index) => <col key={index} style={{ width: width + '%' }} />)}</colgroup>
          <thead><tr>{PRINT_HEADINGS.map(heading => <th key={heading} scope="col">{heading}</th>)}</tr></thead>
          <tbody>{printRows.map(appointment => {
            const { fileNumber, patientName } = appointmentContact(appointment, canReadPatients);
            return <tr key={appointment.id}>
              <td><bdi>{toPersianDigits(appointment.start_time.slice(0, 5))}</bdi></td>
              <td><bdi>{fileNumber}</bdi></td>
              <td>{patientName}</td>
              <td>{appointment.reason || '—'}</td>
              <td>{FOLLOW_UP_LABELS[appointment.followup_status]}</td>
            </tr>;
          })}</tbody>
        </table>
      </section>}

      {cancellation && <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
        <form aria-labelledby="cancel-appointment-title" onSubmit={saveCancellation} className="w-full max-w-md space-y-4 rounded-2xl border border-[#3D4050] bg-[#242631] p-5">
          <h3 id="cancel-appointment-title" className="text-base font-bold text-[#F4F3F8]">لغو نوبت شماره {toPersianDigits(cancellation.appointment.appointment_number)}</h3>
          <label className={labelClass}>علت لغو
            <textarea required maxLength={250} rows={3} disabled={saving} value={cancellation.reason}
              onChange={(event) => setCancellation({ ...cancellation, reason: event.target.value })} className={fieldClass} />
          </label>
          <ApiRequestState status={actionError?.status ?? 'idle'} message={actionError?.message} />
          <div className="flex justify-end gap-2">
            <button type="button" disabled={saving} onClick={() => { setCancellation(null); setActionError(null); }} className="rounded-lg border border-[#3D4050] px-4 py-2 text-xs text-[#B9B8C8]">انصراف</button>
            <button type="submit" disabled={saving || !cancellation.reason.trim()} className="rounded-lg bg-[#EF5B6B] px-4 py-2 text-xs font-bold text-white disabled:opacity-50">{saving ? 'در حال ثبت…' : 'تأیید لغو'}</button>
          </div>
        </form>
      </div>}

      {draft && <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
        <form noValidate onSubmit={saveNewAppointment} className="max-h-[92vh] w-full max-w-2xl space-y-4 overflow-y-auto rounded-2xl border border-[#3D4050] bg-[#242631] p-5">
          <h3 className="text-base font-bold text-[#F4F3F8]">ثبت نوبت جدید</h3>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {canReadPatients && <div className="space-y-2 sm:col-span-2">
              {pickedPatient ? <div className="flex items-center justify-between gap-2 rounded-lg border border-[#3D4050] px-3 py-2 text-sm">
                <div><strong>{pickedPatient.first_name} {pickedPatient.last_name}</strong><span className="block text-xs text-[#B9B8C8]">پرونده {toPersianDigits(String(pickedPatient.file_number).replace(/^0+(?=\d)/, ''))}{formatPatientPhones(pickedPatient.mobile, pickedPatient.landline) && <> · <bdi>{formatPatientPhones(pickedPatient.mobile, pickedPatient.landline)}</bdi></>}</span></div>
                <button type="button" className="text-xs underline" onClick={() => { setPickedPatient(null); setPatientQuery(''); setDraft({ ...draft, patient_id: '' }); }}>برداشتن انتخاب</button>
              </div> : <>
                <div className="flex items-end gap-2">
                  <label className={labelClass + ' min-w-0 flex-1'}>جست‌وجوی بیمار<input type="search" autoComplete="off" value={patientQuery}
                    onChange={(event) => setPatientQuery(event.target.value)}
                    onKeyDown={(event) => { if (event.key === 'Enter' && !event.nativeEvent.isComposing) { event.preventDefault(); if (normalizePatientQuery(patientQuery)) setPatientSearchAttempt(value => value + 1); } }}
                    placeholder="نام، شماره پرونده، کد ملی یا تلفن" className={fieldClass} /></label>
                  <button type="button" disabled={!normalizePatientQuery(patientQuery)} onClick={() => setPatientSearchAttempt(value => value + 1)} className="rounded-lg border border-[#59A7F5]/50 px-3 py-2 text-sm text-[#8CC4FA] disabled:opacity-50">جست‌وجو</button>
                </div>
                {patientSearchLoading && <p className="text-xs text-[#B9B8C8]" role="status">در حال جست‌وجو…</p>}
                {patientSearchError && <p className="text-xs text-[#D6A85C]" role="status">{patientSearchError}</p>}
                {patientResults.length > 0 && <ul aria-label="نتایج جست‌وجوی بیمار" className="max-h-36 overflow-y-auto rounded-lg border border-[#3D4050]">
                  {patientResults.map((patient) => <li key={patient.id}><button type="button" className="flex w-full justify-between px-3 py-2 text-right text-xs hover:bg-[#343644]" onClick={() => { setPickedPatient(patient); setDraft({ ...draft, patient_id: patient.id }); }}>
                    <span>{patient.first_name} {patient.last_name} {formatPatientPhones(patient.mobile, patient.landline) && <bdi className="block text-[#B9B8C8]">{formatPatientPhones(patient.mobile, patient.landline)}</bdi>}</span><span>پرونده {toPersianDigits(String(patient.file_number).replace(/^0+(?=\d)/, ''))}</span>
                  </button></li>)}
                </ul>}
              </>}
            </div>}
            {draft.patient_id && canReadAppointments && canReadPatients && <section aria-label="نوبت‌های آیندهٔ بیمار" className="space-y-2 rounded-xl border border-[#3D4050] bg-[#2B2D39] p-3 sm:col-span-2">
              <h4 className="text-sm font-bold text-[#F4F3F8]">نوبت‌های آیندهٔ بیمار</h4>
              {(!upcoming || upcoming.loading) ? <p className="text-xs text-[#B9B8C8]" role="status">در حال دریافت نوبت‌های آینده…</p>
                : upcoming.error ? <div className="flex flex-wrap items-center justify-between gap-2 text-xs"><p role="alert" className="text-[#EF8B96]">{upcoming.error}</p><button type="button" className="underline" onClick={() => setUpcomingRetry((value) => value + 1)}>تلاش دوباره</button></div>
                : upcoming.rows.length ? <ul className="max-h-32 divide-y divide-[#3D4050] overflow-y-auto text-xs">
                  {upcoming.rows.map((row) => <li key={row.id} className="flex flex-wrap gap-x-3 gap-y-1 py-2">
                    <bdi>{toPersianDigits(jalaliDateLabel(row.appointment_date))}</bdi>
                    <bdi>{toPersianDigits(row.start_time.slice(0, 5))}</bdi>
                    {row.doctor?.full_name && <span>{row.doctor.full_name}</span>}
                  </li>)}
                </ul> : <p className="text-xs text-[#B9B8C8]">این بیمار از تاریخ انتخاب‌شده به بعد نوبت فعالی ندارد.</p>}
            </section>}
            {!draft.patient_id && <>
              <label className={labelClass}>نام<input required maxLength={100} value={draft.temporary_first_name} onChange={(event) => setDraft({ ...draft, temporary_first_name: event.target.value })} className={fieldClass} /></label>
              <label className={labelClass}>نام خانوادگی<input required maxLength={100} value={draft.temporary_last_name} onChange={(event) => setDraft({ ...draft, temporary_last_name: event.target.value })} className={fieldClass} /></label>
              <label className={labelClass}>همراه<input maxLength={20} type="tel" dir="ltr" value={draft.temporary_mobile} onChange={(event) => setDraft({ ...draft, temporary_mobile: event.target.value })} className={fieldClass} /></label>
              <label className={labelClass}>تلفن ثابت<input maxLength={20} type="tel" dir="ltr" value={draft.temporary_landline} onChange={(event) => setDraft({ ...draft, temporary_landline: event.target.value })} className={fieldClass} /></label>
            </>}
            <label className={labelClass}>پزشک<select required value={draft.doctor_id} onChange={(event) => setDraft({ ...draft, doctor_id: event.target.value })} className={fieldClass}><option value="">انتخاب پزشک</option>{doctors.map((doctor) => <option key={doctor.id} value={doctor.id}>{doctor.first_name} {doctor.last_name}{doctor.specialty ? ` — ${doctor.specialty}` : ''}</option>)}</select></label>
            <JalaliDateControl label="تاریخ نوبت" value={draft.appointment_date} onChange={date => setDraft({ ...draft, appointment_date: date })}/>
            <label className={labelClass}>ساعت<TimeInput24 required value={draft.start_time} onValueChange={start_time => setDraft({ ...draft, start_time })} className={fieldClass} /></label>
            <label className={labelClass}>مدت (دقیقه)<input type="number" min={MIN_APPOINTMENT_DURATION_MINUTES} max={MAX_APPOINTMENT_DURATION_MINUTES} step="1" placeholder="پیش‌فرض مطب" value={draft.duration_minutes} onChange={(event) => setDraft({ ...draft, duration_minutes: event.target.value })} className={fieldClass} /><span className="mt-1 block text-[10px] text-[#85869A]">در صورت خالی‌گذاشتن، مدت پیش‌فرض تنظیم‌شده برای مطب اعمال می‌شود.</span></label>
            <label className={labelClass}>پیگیری اولیه<select value={draft.followup_status} onChange={(event) => setDraft({ ...draft, followup_status: event.target.value as AppointmentDraft['followup_status'] })} className={fieldClass}>
              <option value="">هنوز پیگیری نشده</option>{FOLLOW_UP_OPTIONS.filter((status) => status !== 'not_contacted').map((status) => <option key={status} value={status}>{FOLLOW_UP_LABELS[status]}</option>)}
            </select></label>
            <label className={labelClass + ' sm:col-span-2'}>علت مراجعه<textarea maxLength={2000} rows={3} value={draft.reason} onChange={(event) => setDraft({ ...draft, reason: event.target.value })} className="w-full rounded-lg border border-[#3D4050] bg-[#343644] p-3 text-sm text-[#F4F3F8]" /></label>
          </div>
          <ApiRequestState status={actionError?.status ?? 'idle'} message={actionError?.message} />
          <div className="flex justify-end gap-2"><button type="button" onClick={() => { setDraft(null); setPickedPatient(null); setPatientQuery(''); }} className="rounded-lg border border-[#3D4050] px-4 py-2 text-xs text-[#B9B8C8]">انصراف</button><button disabled={saving} type="submit" className="rounded-lg bg-[#59A7F5] px-4 py-2 text-xs font-bold text-white disabled:opacity-50">{saving ? 'در حال ثبت…' : 'ثبت نوبت'}</button></div>
        </form>
      </div>}

      {editing && <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
        <form noValidate onSubmit={saveAppointmentChanges} className="w-full max-w-xl space-y-4 rounded-2xl border border-[#3D4050] bg-[#242631] p-5">
          <h3 className="text-base font-bold text-[#F4F3F8]">ویرایش نوبت {toPersianDigits(editing.appointment_number)}</h3>
          {!isClosedAppointment(editing) && <>
            <label className={labelClass}>علت مراجعه<textarea rows={3} maxLength={2000} value={editReason} onChange={(event) => setEditReason(event.target.value)} className="w-full rounded-lg border border-[#3D4050] bg-[#343644] p-3 text-sm text-[#F4F3F8]" /></label>
            <label className={labelClass}>وضعیت<select value={editStatus} onChange={(event) => setEditStatus(event.target.value as ApiAppointmentStatus)} className={fieldClass}>{allowedStatusOptions(editing).map((status) => <option key={status} value={status}>{STATUS_LABELS[status]}</option>)}</select></label>
          </>}
          <label className={labelClass}>وضعیت پیگیری<select value={editFollowup} onChange={(event) => setEditFollowup(event.target.value as ApiAppointmentFollowupStatus)} className={fieldClass}>{FOLLOW_UP_OPTIONS.map((status) => <option key={status} value={status}>{FOLLOW_UP_LABELS[status]}</option>)}</select></label>
          <ApiRequestState status={actionError?.status ?? 'idle'} message={actionError?.message} />
          <div className="flex flex-wrap justify-end gap-2">{canReschedule && !isClosedAppointment(editing) && <button type="button" disabled={saving} onClick={() => openReschedule(editing)} className="rounded-lg border border-[#59A7F5]/40 px-4 py-2 text-xs text-[#8CC4FA]">جابجایی نوبت</button>}<button type="button" onClick={() => setEditing(null)} className="rounded-lg border border-[#3D4050] px-4 py-2 text-xs text-[#B9B8C8]">انصراف</button><button disabled={saving} type="submit" className="rounded-lg bg-[#59A7F5] px-4 py-2 text-xs font-bold text-white disabled:opacity-50">ذخیره تغییرات</button></div>
        </form>
      </div>}


      {rescheduling && <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
        <form noValidate onSubmit={saveReschedule} className="w-full max-w-xl space-y-4 rounded-2xl border border-[#3D4050] bg-[#242631] p-5">
          <h3 className="text-base font-bold text-[#F4F3F8]">جابجایی نوبت {toPersianDigits(rescheduling.appointment_number)}</h3>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <JalaliDateControl label="تاریخ جدید" value={rescheduleDate} onChange={setRescheduleDate}/>
            <label className={labelClass}>ساعت جدید<TimeInput24 required value={rescheduleTime} onValueChange={setRescheduleTime} className={fieldClass} /></label>
            <label className={labelClass}>پزشک جدید<select value={rescheduleDoctor} onChange={(event) => setRescheduleDoctor(event.target.value)} className={fieldClass}><option value="">حفظ پزشک فعلی</option>{doctors.map((doctor) => <option key={doctor.id} value={doctor.id}>{doctor.first_name} {doctor.last_name}</option>)}</select></label>
            <label className={labelClass}>مدت (دقیقه)<input type="number" min={MIN_APPOINTMENT_DURATION_MINUTES} max={MAX_APPOINTMENT_DURATION_MINUTES} step="1" placeholder="حفظ مدت فعلی" value={rescheduleDuration} onChange={(event) => setRescheduleDuration(event.target.value)} className={fieldClass} /><span className="mt-1 block text-[10px] text-[#85869A]">در صورت خالی‌گذاشتن، مدت فعلی نوبت حفظ می‌شود.</span></label>
            <label className={labelClass + ' sm:col-span-2'}>یادداشت جابجایی<textarea maxLength={250} rows={2} value={rescheduleNote} onChange={(event) => setRescheduleNote(event.target.value)} className="w-full rounded-lg border border-[#3D4050] bg-[#343644] p-3 text-sm text-[#F4F3F8]" /></label>
          </div>
          <ApiRequestState status={actionError?.status ?? 'idle'} message={actionError?.message} />
          <div className="flex justify-end gap-2"><button type="button" onClick={() => setRescheduling(null)} className="rounded-lg border border-[#3D4050] px-4 py-2 text-xs text-[#B9B8C8]">انصراف</button><button disabled={saving} type="submit" className="rounded-lg bg-[#59A7F5] px-4 py-2 text-xs font-bold text-white disabled:opacity-50">ثبت جابجایی</button></div>
        </form>
      </div>}
    </div>
  );
};
