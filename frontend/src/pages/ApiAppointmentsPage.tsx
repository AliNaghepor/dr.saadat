import { CalendarDays, CalendarPlus, Pencil, Printer, Trash2, UsersRound } from 'lucide-react';
import { printElement } from '../utils/printing';
import { formatPatientPhones } from '../utils/patientDisplay';
import { formatApiError } from '../api/client';
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useOperationNotice } from '../context/operationNotice';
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
import { getCurrentJalaliDate, isValidIranianNationalId, toEnglishDigits, toPersianDigits } from '../utils/jalali';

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
  temporary_national_id: string;
  temporary_alternate_identifier: string;
};

const emptyDraft = (date: string): AppointmentDraft => ({
  doctor_id: '', appointment_date: date, start_time: '09:00', duration_minutes: toPersianDigits(DEFAULT_APPOINTMENT_DURATION_MINUTES),
  reason: '', followup_status: '', patient_id: '',
  temporary_first_name: '', temporary_last_name: '', temporary_mobile: '', temporary_landline: '', temporary_national_id: '', temporary_alternate_identifier: '',
});

const PRINT_HEADINGS = ['ساعت', 'شماره پرونده', 'نام و نام خانوادگی', 'علت مراجعه', 'پیگیری'] as const;

function appointmentContact(appointment: ApiAppointment, canReadPatients: boolean) {
  const temporary = appointment.temporary_patient_info as Partial<ApiTemporaryPatientInfo>;
  const patient = canReadPatients ? appointment.patient : null;
  const identity = appointment.patient_id ? patient : temporary;
  const temporaryName = [temporary.first_name, temporary.last_name].filter(Boolean).join(' ');
  return {
    patientName: appointment.patient_id ? patient?.full_name || '—' : temporaryName || '—',
    phones: appointment.patient_id ? patient : temporary,
    identity: identity?.national_id || identity?.alternate_identifier || '',
    fileNumber: patient?.file_number ? toPersianDigits(patient.file_number.replace(/^0+(?=\d)/, '')) : '—',
  };
}

export const ApiAppointmentsPage: React.FC = () => {
  const { currentUser } = useClinic();
  const notify=useOperationNotice();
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
    const day = /^(?:day|new-day):(\d{4}-\d{2}-\d{2})$/.exec(navigation?.activePanel ?? '')?.[1];
    return day ?? currentGregorianDate();
  });
  const [selectedDoctor, setSelectedDoctor] = useState('');
  const [dayOccasion, setDayOccasion] = useState<string|null>(null);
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
  const [patientMode, setPatientMode] = useState<'lookup'|'temporary'>(canReadPatients?'lookup':'temporary');
  const [pickedPatient, setPickedPatient] = useState<ApiPatient | null>(null);
  const [patientQuery, setPatientQuery] = useState('');
  const [patientSearchAttempt, setPatientSearchAttempt] = useState(0);
  const [patientMatch, setPatientMatch] = useState<{query:string;patient:ApiPatient}|null>(null);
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

  const searchingPatients = Boolean(draft && !draft.patient_id && patientMode==='lookup');
  useEffect(() => {
    setPatientSearchLoading(false);
    setPatientMatch(null);
    setPatientSearchError('');
    const query = normalizePatientQuery(patientQuery);
    if (!searchingPatients || !canReadPatients || !query) return;

    let active = true;
    setPatientSearchLoading(true);
    const timer = window.setTimeout(async () => {
      try {
        const response = await patientsApi.list({ q: query, page: 1, page_size: 1, ordering: 'file_number' });
        if (active) {
          setPatientMatch(response.results[0] ? {query,patient:response.results[0]} : null);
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

  const firstPatient=patientMatch?.query===normalizePatientQuery(patientQuery) ? patientMatch?.patient : undefined;
  const choosePatient=(patient:ApiPatient) => {
    setPickedPatient(patient);
    setDraft(current=>current ? {...current,patient_id:patient.id}:current);
  };
  const changePatientMode=(mode:'lookup'|'temporary')=>{
    setPatientMode(mode);setPickedPatient(null);setPatientQuery('');setActionError(null);
    setDraft(current=>current ? {...current,patient_id:''}:current);
  };
  const selectedPatientId = draft?.patient_id;
  // Patient history must not depend on the date chosen for a new booking.
  const upcomingFromDate = currentGregorianDate();
  useEffect(() => {
    if (!selectedPatientId || !canReadPatients || !canReadAppointments) {
      setPatientUpcoming(null);
      return;
    }
    let active = true;
    setPatientUpcoming({ patientId: selectedPatientId, fromDate: upcomingFromDate, rows: [], loading: true, error: '' });
    const loadUpcoming = async () => {
      try {
        let pageNumber = 1;
        let page = await appointmentsApi.upcoming(selectedPatientId, upcomingFromDate, pageNumber);
        const rows = [...page.results];
        while (active && page.next) {
          page = await appointmentsApi.upcoming(selectedPatientId, upcomingFromDate, ++pageNumber);
          rows.push(...page.results);
        }
        if (active) setPatientUpcoming({
          patientId: selectedPatientId,
          fromDate: upcomingFromDate,
          rows: rows.filter((row) => row.patient_id === selectedPatientId && row.appointment_date >= upcomingFromDate && ['scheduled', 'confirmed'].includes(row.status)),
          loading: false,
          error: '',
        });
      } catch (cause) {
        if (active) setPatientUpcoming({
          patientId: selectedPatientId,
          fromDate: upcomingFromDate,
          rows: [],
          loading: false,
          error: errorMessage(cause, 'نوبت‌های آیندهٔ بیمار دریافت نشد.'),
        });
      }
    };
    void loadUpcoming();
    return () => { active = false; };
  }, [selectedPatientId, upcomingFromDate, canReadAppointments, canReadPatients, upcomingRetry]);

  const upcoming = patientUpcoming?.patientId === selectedPatientId && patientUpcoming?.fromDate === upcomingFromDate ? patientUpcoming : null;

  const jalaliDate = useMemo(() => jalaliDateLabel(selectedDate), [selectedDate]);
  const canOpenCreate = canCreate && canReadDoctors && doctors.length > 0;
  const quickCreateUsed = useRef(false);
  useEffect(()=>{
    if(quickCreateUsed.current || !canOpenCreate || doctorsLoading || !navigation?.activePanel?.startsWith('new-day:'))return;
    quickCreateUsed.current=true;
    setPatientMode(canReadPatients?'lookup':'temporary');
    setDraft({...emptyDraft(selectedDate),doctor_id:doctors.length===1 ? doctors[0].id : ''});
  },[canOpenCreate,canReadPatients,doctors,doctorsLoading,navigation?.activePanel,selectedDate]);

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
      const duration = checkDuration(draft.duration_minutes) ?? DEFAULT_APPOINTMENT_DURATION_MINUTES;
      const common = {
        doctor_id: draft.doctor_id,
        appointment_date: draft.appointment_date,
        start_time: startTime,
        duration_minutes: duration,
        reason: draft.reason.trim(),
        ...(draft.followup_status ? { followup_status: draft.followup_status } : {}),
      };
      let saved:ApiAppointment;
      if (draft.patient_id) {
        if (!canReadPatients || !draft.patient_id) throw new Error('یک بیمار دارای پرونده انتخاب کنید.');
        saved=await appointmentsApi.create({ ...common, patient_id: draft.patient_id });
      } else {
        if(patientMode==='lookup'&&canReadPatients) throw new AppointmentFormError('یک بیمار از نتایج جست‌وجو انتخاب کنید یا «مراجع جدید» را بزنید.');
        const nationalId=toEnglishDigits(draft.temporary_national_id.trim());
        const alternateId=toEnglishDigits(draft.temporary_alternate_identifier.trim());
        const temporary: ApiTemporaryPatientInfo = {
          first_name: draft.temporary_first_name.trim(),
          last_name: draft.temporary_last_name.trim(),
          mobile: draft.temporary_mobile.trim(),
          landline: draft.temporary_landline.trim(),
          ...(nationalId ? {national_id:nationalId}:{}),
          ...(alternateId ? {alternate_identifier:alternateId}:{}),
        };
        if (!temporary.first_name || !temporary.last_name) throw new AppointmentFormError('یک بیمار از نتایج جست‌وجو انتخاب کنید یا نام و نام خانوادگی مراجعه‌کننده را وارد کنید.');
        if(!nationalId&&!alternateId)throw new AppointmentFormError('اگر کد ملی ندارید، شناسه اتباع را وارد کنید.');
        if(nationalId&&alternateId)throw new AppointmentFormError('فقط یکی از کد ملی و شناسه اتباع را وارد کنید.');
        if(nationalId&&!isValidIranianNationalId(nationalId))throw new AppointmentFormError('کد ملی معتبر ۱۰ رقمی وارد کنید.');
        saved=await appointmentsApi.create({ ...common, temporary_patient_info: temporary });
      }
      setDraft(null);
      setPickedPatient(null);
      setPatientQuery('');
      setSelectedDate(draft.appointment_date);
      setSelectedDoctor(draft.doctor_id);
      refresh();
      if(saved.appointment_number)notify({title:'نوبت ثبت شد',referenceLabel:'شمارهٔ نوبت',reference:saved.appointment_number.replace(/^0+(?=\d)/,'')});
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

  const canRowAction=canUpdate||canCancel||canReschedule;
  const activeRows=appointments.filter(row=>!['cancelled','rescheduled'].includes(row.status));
  const uniquePatientCount=new Set(activeRows.map(row=>row.patient_id || row.temporary_patient_info.national_id || row.temporary_patient_info.alternate_identifier || row.temporary_patient_info.mobile || row.id)).size;
  const printDoctor = doctors.find(doctor => doctor.id === selectedDoctor);
  const printRows = appointments.filter(row => row.doctor_id === selectedDoctor && row.appointment_date === selectedDate);
  const canPrintList = canPrint && Boolean(printDoctor) && !loading && !error && printRows.length > 0;
  const fieldClass = 'h-10 w-full rounded-lg border border-[#3D4050] bg-[#343644] px-3 text-sm text-[#F4F3F8]';
  const labelClass = 'block space-y-1 text-xs text-[#B9B8C8]';

  return (
    <div className="appointment-workspace appointment-live-design space-y-3">
      <header className="appointment-title appointment-live-hero print:hidden">
        <div><h2 className="text-lg font-bold">برنامهٔ نوبت‌ها</h2></div>
        <div className="flex flex-wrap items-center gap-2">
          {canPrint && <button type="button" disabled={!canPrintList} onClick={() => { if (canPrintList) printElement(".appointment-day-print"); }} className="inline-flex min-h-10 items-center gap-2 rounded-xl bg-[#8B5CF6] px-4 text-sm font-bold text-white focus-visible:outline-2 focus-visible:outline-violet-500 disabled:opacity-50 disabled:cursor-not-allowed"><Printer size={16}/> چاپ لیست</button>}
          {canOpenCreate && <button type="button" onClick={() => { setActionError(null); setPatientMode(canReadPatients?'lookup':'temporary'); setPickedPatient(null); setPatientQuery(''); setDraft({...emptyDraft(selectedDate), doctor_id:selectedDoctor || (doctors.length===1 ? doctors[0].id : '')}); }}
            className="inline-flex min-h-10 items-center gap-2 rounded-xl bg-[#8B5CF6] px-4 text-sm font-bold text-white focus-visible:outline-2 focus-visible:outline-violet-500"><CalendarPlus size={16}/> ثبت نوبت جدید</button>}
        </div>
      </header>
      <ApiRequestState
        status={error?.status ?? 'idle'}
        message={error?.message}
        onRetry={error?.status === 'error' ? refresh : undefined}
      />
      <ApiRequestState status={!draft && !editing && !rescheduling && !cancellation ? actionError?.status ?? 'idle' : 'idle'} message={actionError?.message} />

      <div className="appointment-desk appointment-live-desk print:hidden">
        <section className="studio-day appointment-day-toolbar appointment-live-summary">
          <header><div><h3>روز انتخاب‌شده</h3><small>{toPersianDigits(jalaliDate)}</small></div><CalendarDays size={20} aria-hidden="true"/></header>
          <div className="appointment-live-summary-body">
          {canReadDoctors && doctors.length > 0 && <label className={labelClass} aria-label="پزشک">
            <span>انتخاب پزشک</span>
            <select aria-label="پزشک" className={fieldClass} value={selectedDoctor} onChange={event => { setAppointments([]); setSelectedDoctor(event.target.value); }}>
              <option value="">انتخاب پزشک</option>
              {doctors.map(doctor => <option key={doctor.id} value={doctor.id}>{doctor.first_name} {doctor.last_name}</option>)}
            </select>
          </label>}
          <div className="appointment-live-count" aria-live="polite">
            <span><UsersRound size={17} aria-hidden="true"/> تعداد بیماران روز</span>
            <strong>{!selectedDoctor || error ? '—' : loading ? '…' : toPersianDigits(uniquePatientCount)}</strong>
            <small>{!selectedDoctor?'ابتدا پزشک را انتخاب کنید':error?'دریافت ناموفق بود':loading?'در حال دریافت…':toPersianDigits(activeRows.length)+' نوبت ثبت‌شده'}</small>
          </div>
          {dayOccasion&&<p role="status" className="appointment-live-holiday">{dayOccasion.startsWith('تعطیل رسمی')?<><strong>تعطیل رسمی</strong>{dayOccasion.slice('تعطیل رسمی'.length)}</>:dayOccasion}</p>}
          {!canCreate && <p className="text-sm text-[#B9B8C8]">مجوز ثبت نوبت برای حساب فعلی فعال نیست.</p>}
          {canCreate && !canReadDoctors && <p className="text-sm text-[#B9B8C8]">این حساب اجازهٔ مشاهدهٔ پزشکان را ندارد. از مدیر مطب بخواهید دسترسی را بررسی کند.</p>}
          {canCreate && canReadDoctors && !doctorsLoading && !doctorError && doctors.length === 0 && <div className="space-y-2 rounded-xl border border-[#3D4050] bg-[#2B2D39] p-3 text-sm">
            <strong>برای ثبت نوبت، ابتدا یک پزشک فعال لازم است.</strong>
            <p className="text-xs text-[#B9B8C8]">{grants.includes('workforce.manage') ? 'پزشک را در تنظیمات تعریف کنید و سپس به نوبت‌دهی برگردید.' : 'از مدیر مطب بخواهید پزشک را در تنظیمات تعریف کند.'}</p>
            {navigation && grants.includes('workforce.manage') && <button type="button" className="rounded-lg bg-[#8B5CF6] px-3 py-2 font-semibold text-white" onClick={() => navigation.setActiveModule('settings', 'doctors')}>تعریف پزشک</button>}
          </div>}
          {doctorError && <p role="alert" className="text-sm text-[#EF8B96]">{doctorError}</p>}
          </div>
        </section>
        <div className="min-w-0">
        <AppointmentMonthCalendar value={selectedDate} onChange={setSelectedDate}
          readOfficialCalendar={grants.includes('appointments.calendar.read')}
          counts={canReadAppointments && canReadDoctors && calendarSummary?.key === calendarKey ? calendarSummary.counts : undefined}
          countError={canReadAppointments && canReadDoctors && calendarSummary?.key === calendarKey && calendarSummary.error} onOccasionChange={setDayOccasion}/>
        </div>
      </div>
      <section className="studio-appointment-list appointment-day-list no-print min-w-0 overflow-hidden rounded-2xl border border-[#3D4050] bg-[#242631]">
        <div className="border-b border-[#30323E] px-4 py-3">
          <h3 className="text-sm font-bold text-[#F4F3F8]">نوبت‌های روز {toPersianDigits(jalaliDate)}</h3>
        </div>
        {!selectedDoctor && <p className="px-4 py-10 text-center text-sm text-[#B9B8C8]">برای دیدن نوبت‌های این روز، پزشک را انتخاب کنید.</p>}
        {selectedDoctor && !loading && !error && appointments.length === 0 && <p className="px-4 py-10 text-center text-sm text-[#B9B8C8]">برای این روز نوبتی ثبت نشده است.</p>}
        {selectedDoctor && (loading || appointments.length > 0) && <div className="w-full overflow-x-auto">
          <table className="appointment-live-list w-full text-right text-xs">
            <thead className="bg-[#2B2D39] text-[#85869A]"><tr>
              {['ساعت', 'شماره پرونده', 'نام و نام خانوادگی', 'کد ملی / شناسه اتباع', 'شماره تماس', 'علت مراجعه', 'وضعیت نوبت', 'پیگیری', 'کاربر ثبت‌کننده', 'کاربر پیگیری‌کننده'].map((heading) => <th key={heading} title={heading} scope="col" className="px-1.5 py-3 font-medium">{heading}</th>)}
              {canRowAction && <th scope="col" className="no-print print:hidden"><span className="sr-only">عملیات</span></th>}
            </tr></thead>
            <tbody className="divide-y divide-[#30323E]">
              {appointments.map((appointment) => {
                const { patientName, phones, fileNumber, identity } = appointmentContact(appointment, canReadPatients);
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
                  <td className="px-1.5 py-3 tabular-nums"><bdi dir="ltr">{identity ? toPersianDigits(identity) : '—'}</bdi></td>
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
                  {canRowAction && <td className="no-print py-3 text-center print:hidden">
                    {(canEditDetails||canMove)&&<button type="button" aria-label={`ویرایش نوبت: ${patientName}`} className="inline-flex rounded p-1 focus-visible:outline" onClick={()=>canEditDetails ? openEdit(appointment) : openReschedule(appointment)}><Pencil size={15}/></button>}
                    {canCancel&&!isClosedAppointment(appointment) && <button type="button" aria-label="لغو نوبت" title="لغو نوبت" onClick={() => { setActionError(null); setCancellation({ appointment, reason: '' }); }} className="inline-flex rounded p-1 text-[#EF8B96] hover:bg-red-500/10 focus-visible:outline"><Trash2 size={15} aria-hidden="true" /></button>}
                  </td>}
                </tr>;
              })}
              {loading && <tr><td colSpan={canRowAction ? 11 : 10} className="px-4 py-12 text-center text-[#85869A]">در حال دریافت نوبت‌ها از سرور…</td></tr>}
            </tbody>
          </table>
        </div>}
      </section>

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

      {draft && <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-3" role="dialog" aria-modal="true" aria-labelledby="create-appointment-title"
        onKeyDown={event=>{if(event.key==='Escape'&&!saving){setDraft(null);setActionError(null);}}}>
        <form noValidate onSubmit={saveNewAppointment} className="appointment-live-modal w-full max-w-[880px]">
          <h3 id="create-appointment-title">ثبت نوبت جدید</h3>
          <div className="appointment-live-form-body">
            <section className="appointment-live-patient" aria-label="بیمار">
              {canReadPatients&&<div className="flex flex-wrap gap-2" role="group" aria-label="نوع انتخاب بیمار">
                <button type="button" aria-pressed={patientMode==='lookup'} onClick={()=>changePatientMode('lookup')}>جست‌وجوی پرونده</button>
                <button type="button" aria-pressed={patientMode==='temporary'} onClick={()=>changePatientMode('temporary')}>مراجع جدید</button>
              </div>}
              {canReadPatients&&patientMode==='lookup'&&(pickedPatient?<div>
                <div className="flex items-center justify-between gap-2">
                  <strong>{pickedPatient.first_name} {pickedPatient.last_name}</strong>
                  <button type="button" className="text-xs underline" onClick={()=>changePatientMode('lookup')}>برداشتن انتخاب</button>
                </div>
                <dl className="appointment-live-patient-details">
                  <div><dt>شماره پرونده</dt><dd>{toPersianDigits(String(pickedPatient.file_number).replace(/^0+(?=\d)/, ''))}</dd></div>
                  <div><dt>{pickedPatient.national_id?'کد ملی':'شناسه اتباع'}</dt><dd><bdi dir="ltr">{toPersianDigits(pickedPatient.national_id||pickedPatient.alternate_identifier)||'—'}</bdi></dd></div>
                  <div><dt>تلفن همراه</dt><dd><bdi dir="ltr">{toPersianDigits(pickedPatient.mobile)||'—'}</bdi></dd></div>
                  <div><dt>تلفن ثابت</dt><dd><bdi dir="ltr">{toPersianDigits(pickedPatient.landline)||'—'}</bdi></dd></div>
                </dl>
              </div>:<>
                <div className="flex items-end gap-2">
                  <label className={labelClass+' min-w-0 flex-1'}>جست‌وجوی بیمار<input type="search" autoComplete="off" value={patientQuery}
                    onChange={event=>setPatientQuery(event.target.value)}
                    onKeyDown={event=>{if(event.key==='Enter'&&!event.nativeEvent.isComposing){event.preventDefault();if(firstPatient)choosePatient(firstPatient);else if(normalizePatientQuery(patientQuery))setPatientSearchAttempt(value=>value+1);}}}
                    placeholder="نام، شماره پرونده، کد ملی، شناسه اتباع یا تلفن" className={fieldClass}/></label>
                  <button type="button" disabled={!normalizePatientQuery(patientQuery)} onClick={()=>setPatientSearchAttempt(value=>value+1)}>جست‌وجو</button>
                </div>
                {patientSearchLoading&&<p className="text-xs" role="status">در حال جست‌وجو…</p>}
                {patientSearchError&&<p className="text-xs" role="status">{patientSearchError}</p>}
                {firstPatient&&<div aria-label="اولین بیمار مشابه"><button type="button" className="appointment-live-match" onClick={()=>choosePatient(firstPatient)}>
                  <strong>نام و نام خانوادگی: {firstPatient.first_name} {firstPatient.last_name}</strong><span>شماره پرونده: {toPersianDigits(String(firstPatient.file_number).replace(/^0+(?=\d)/, ''))}</span><span>{firstPatient.national_id?'کد ملی':'شناسه اتباع'}: <bdi dir="ltr">{toPersianDigits(firstPatient.national_id||firstPatient.alternate_identifier)||'—'}</bdi></span><span>تلفن همراه: <bdi dir="ltr">{toPersianDigits(firstPatient.mobile)||'—'}</bdi></span><span>تلفن ثابت: <bdi dir="ltr">{toPersianDigits(firstPatient.landline)||'—'}</bdi></span>
                </button></div>}
              </>)}
              {patientMode==='temporary'&&!draft.patient_id&&<div className="appointment-live-fields">
                <label className={labelClass}>نام <span aria-hidden="true" className="text-rose-600">*</span><input aria-label="نام" required maxLength={100} value={draft.temporary_first_name} onChange={event=>setDraft({...draft,temporary_first_name:event.target.value})} className={fieldClass}/></label>
                <label className={labelClass}>نام خانوادگی <span aria-hidden="true" className="text-rose-600">*</span><input aria-label="نام خانوادگی" required maxLength={100} value={draft.temporary_last_name} onChange={event=>setDraft({...draft,temporary_last_name:event.target.value})} className={fieldClass}/></label>
                <label className={labelClass}>همراه<input type="tel" maxLength={20} dir="ltr" value={draft.temporary_mobile} onChange={event=>setDraft({...draft,temporary_mobile:event.target.value})} className={fieldClass}/></label>
                <label className={labelClass}>تلفن ثابت<input type="tel" maxLength={20} dir="ltr" value={draft.temporary_landline} onChange={event=>setDraft({...draft,temporary_landline:event.target.value})} className={fieldClass}/></label>
                <label className={labelClass}>کد ملی<input maxLength={10} inputMode="numeric" dir="ltr" value={draft.temporary_national_id} onChange={event=>setDraft({...draft,temporary_national_id:event.target.value})} className={fieldClass}/></label>
                <label className={labelClass}>شناسه اتباع<input maxLength={64} dir="ltr" value={draft.temporary_alternate_identifier} onChange={event=>setDraft({...draft,temporary_alternate_identifier:event.target.value})} className={fieldClass}/></label>
                <small className="self-center text-xs">وارد کردن یکی از کد ملی یا شناسه اتباع الزامی است.</small>
              </div>}
            </section>
            <div className="appointment-live-fields">
              <label className={labelClass}>پزشک<select required value={draft.doctor_id} onChange={event=>setDraft({...draft,doctor_id:event.target.value})} className={fieldClass}><option value="">انتخاب پزشک</option>{doctors.map(doctor=><option key={doctor.id} value={doctor.id}>{doctor.first_name} {doctor.last_name}{doctor.specialty?` — ${doctor.specialty}`:''}</option>)}</select></label>
              <JalaliDateControl label="تاریخ نوبت" value={draft.appointment_date} onChange={date=>setDraft({...draft,appointment_date:date})}/>
              <label className={labelClass}>ساعت<TimeInput24 required value={draft.start_time} onValueChange={start_time=>setDraft({...draft,start_time})} className={fieldClass}/></label>
              <label className={labelClass}>مدت (دقیقه)<input type="text" inputMode="numeric" maxLength={3} value={draft.duration_minutes} onChange={event=>setDraft({...draft,duration_minutes:event.target.value})} className={fieldClass}/></label>
              <label className={labelClass}>پیگیری اولیه<select value={draft.followup_status} onChange={event=>setDraft({...draft,followup_status:event.target.value as AppointmentDraft['followup_status']})} className={fieldClass}>
                <option value="">هنوز پیگیری نشده</option>{FOLLOW_UP_OPTIONS.filter(status=>status!=='not_contacted').map(status=><option key={status} value={status}>{FOLLOW_UP_LABELS[status]}</option>)}
              </select></label>
              <label className={labelClass+' appointment-live-reason'}>علت مراجعه<input maxLength={2000} placeholder="اختیاری" value={draft.reason} onChange={event=>setDraft({...draft,reason:event.target.value})} className={fieldClass}/></label>
            </div>
            {draft.patient_id&&canReadAppointments&&canReadPatients&&<section aria-label="نوبت‌های آیندهٔ بیمار" className="appointment-live-upcoming">
              <header><div><h4>نوبت‌های آیندهٔ بیمار</h4><small>از امروز ({toPersianDigits(jalaliDateLabel(upcomingFromDate))}) به بعد</small></div>
                {upcoming&&!upcoming.loading&&!upcoming.error&&<span>{toPersianDigits(upcoming.rows.length)} نوبت</span>}</header>
              {!upcoming||upcoming.loading?<p role="status">در حال دریافت نوبت‌های آینده…</p>
                :upcoming.error?<div className="flex flex-wrap items-center justify-between gap-2 p-3 text-xs"><p role="alert">{upcoming.error}</p><button type="button" className="underline" onClick={()=>setUpcomingRetry(value=>value+1)}>تلاش دوباره</button></div>
                :upcoming.rows.length?<div className="appointment-live-upcoming-scroll" role="region" aria-label="جدول نوبت‌های آینده" tabIndex={0}><table>
                  <thead><tr>{['تاریخ','ساعت','پزشک','علت مراجعه','وضعیت نوبت'].map(label=><th key={label} scope="col">{label}</th>)}</tr></thead>
                  <tbody>{upcoming.rows.map(row=><tr key={row.id}><td><bdi>{toPersianDigits(jalaliDateLabel(row.appointment_date))}</bdi></td><td><bdi className="appointment-live-time">{toPersianDigits(row.start_time.slice(0,5))}</bdi></td><td>{row.doctor?.full_name||'—'}</td><td>{row.reason||'—'}</td><td>{STATUS_LABELS[row.status]}</td></tr>)}</tbody>
                </table></div>:<p>این بیمار از امروز به بعد نوبت فعالی ندارد.</p>}
            </section>}
            <ApiRequestState status={actionError?.status ?? 'idle'} message={actionError?.message}/>
          </div>
          <footer><button type="button" disabled={saving} onClick={()=>{setDraft(null);setPickedPatient(null);setPatientQuery('');}}>انصراف</button>
            <button disabled={saving} type="submit" className="appointment-live-primary">{saving?'در حال ثبت…':'ثبت نوبت'}</button></footer>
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
