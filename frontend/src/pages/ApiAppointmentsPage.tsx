import React, { useEffect, useMemo, useState } from 'react';
import { useClinic } from '../context/ClinicContext';
import { appointmentsApi, type ApiAppointment, type ApiAppointmentFollowupStatus, type ApiAppointmentHistory, type ApiAppointmentStatus, type ApiTemporaryPatientInfo } from '../api/appointments';
import { toApiRequestFailure, type ApiRequestFailure } from '../api/requestState';
import { ApiRequestState } from '../components/common/ApiRequestState';
import { doctorsApi, type ApiDoctor } from '../api/doctors';
import { patientsApi, type ApiPatient } from '../api/patients';
import { gregorianToJalali, jalaliToGregorian, getCurrentJalaliDate, toEnglishDigits, toPersianDigits } from '../utils/jalali';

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

function currentGregorianDate(): string {
  const [year, month, day] = toEnglishDigits(getCurrentJalaliDate()).split('/').map(Number);
  const [gy, gm, gd] = jalaliToGregorian(year, month, day);
  return [gy, String(gm).padStart(2, '0'), String(gd).padStart(2, '0')].join('-');
}

function jalaliDateFromGregorian(value: string): string {
  const [year, month, day] = value.split('-').map(Number);
  const [jy, jm, jd] = gregorianToJalali(year, month, day);
  return [jy, String(jm).padStart(2, '0'), String(jd).padStart(2, '0')].join('/');
}

function errorMessage(cause: unknown, fallback: string): string {
  return cause instanceof Error ? cause.message : fallback;
}

type AppointmentDraft = {
  doctor_id: string;
  appointment_date: string;
  start_time: string;
  duration_minutes: string;
  reason: string;
  patient_source: 'existing' | 'temporary';
  patient_id: string;
  temporary_first_name: string;
  temporary_last_name: string;
  temporary_mobile: string;
  temporary_landline: string;
};

const emptyDraft = (date: string): AppointmentDraft => ({
  doctor_id: '', appointment_date: date, start_time: '09:00', duration_minutes: '30',
  reason: '', patient_source: 'temporary', patient_id: '',
  temporary_first_name: '', temporary_last_name: '', temporary_mobile: '', temporary_landline: '',
});

export const ApiAppointmentsPage: React.FC = () => {
  const { currentUser } = useClinic();
  const grants = currentUser?.apiPermissionCodes ?? [];
  const canRead = grants.includes('appointments.read');
  const canCreate = grants.includes('appointments.create');
  const canUpdate = grants.includes('appointments.update');
  const canCancel = grants.includes('appointments.cancel');
  const canReschedule = grants.includes('appointments.reschedule');
  const canReadPatients = grants.includes('patients.read');
  const canLinkPatient = canRead && canReadPatients && grants.includes('appointments.patient.link');
  const canReadDoctors = grants.includes('doctors.read') || grants.includes('workforce.manage');

  const [selectedDate, setSelectedDate] = useState(currentGregorianDate);
  const [pageNumber, setPageNumber] = useState(1);
  const [doctorFilter, setDoctorFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState<ApiAppointmentStatus | ''>('');
  const [followupFilter, setFollowupFilter] = useState<ApiAppointmentFollowupStatus | ''>('');
  const [appointments, setAppointments] = useState<ApiAppointment[]>([]);
  const [count, setCount] = useState(0);
  const [hasNext, setHasNext] = useState(false);
  const [hasPrevious, setHasPrevious] = useState(false);
  const [historyAppointment, setHistoryAppointment] = useState<ApiAppointment | null>(null);
  const [historyRows, setHistoryRows] = useState<ApiAppointmentHistory[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [linkingAppointment, setLinkingAppointment] = useState<ApiAppointment | null>(null);
  const [linkPatientQuery, setLinkPatientQuery] = useState('');
  const [linkPatientResults, setLinkPatientResults] = useState<ApiPatient[]>([]);
  const [linkPatientId, setLinkPatientId] = useState('');
  const [linkPatientNote, setLinkPatientNote] = useState('');
  const [linkPatientLoading, setLinkPatientLoading] = useState(false);
  const [linkPatientError, setLinkPatientError] = useState('');
  const [mutatingAppointmentId, setMutatingAppointmentId] = useState<string | null>(null);
  const [actionNotice, setActionNotice] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiRequestFailure | null>(null);
  const [refreshVersion, setRefreshVersion] = useState(0);
  const [doctors, setDoctors] = useState<ApiDoctor[]>([]);
  const [doctorError, setDoctorError] = useState('');
  const [draft, setDraft] = useState<AppointmentDraft | null>(null);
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
  const [rescheduleDuration, setRescheduleDuration] = useState('30');
  const [rescheduleNote, setRescheduleNote] = useState('');
  const [patientQuery, setPatientQuery] = useState('');
  const [patientResults, setPatientResults] = useState<ApiPatient[]>([]);
  const [patientSearchLoading, setPatientSearchLoading] = useState(false);
  const [patientSearchError, setPatientSearchError] = useState('');

  useEffect(() => {
    let active = true;
    const loadAppointments = async () => {
      if (!canRead) {
        setLoading(false);
        setAppointments([]);
        setCount(0);
        return;
      }
      setLoading(true);
      setError(null);
      try {
        const response = await appointmentsApi.list({
          date: selectedDate,
          doctor_id: doctorFilter || undefined,
          status: statusFilter || undefined,
          followup_status: followupFilter || undefined,
          page: pageNumber,
          page_size: 20,
        });
        if (active) {
          setAppointments(response.results);
          setCount(response.count);
          setHasNext(Boolean(response.next));
          setHasPrevious(Boolean(response.previous));
        }
      } catch (cause) {
        if (active) {
          setAppointments([]);
          setCount(0);
          setHasNext(false);
          setHasPrevious(false);
          setError(toApiRequestFailure(cause, 'دریافت نوبت‌ها از سرور ناموفق بود.'));
        }
      } finally {
        if (active) setLoading(false);
      }
    };
    void loadAppointments();
    return () => { active = false; };
  }, [canRead, selectedDate, doctorFilter, followupFilter, pageNumber, refreshVersion, statusFilter]);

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
      }
    };
    void loadDoctors();
    return () => { active = false; };
  }, [canReadDoctors]);

  useEffect(() => {
    if (!draft || draft.patient_source !== 'existing' || !canReadPatients) {
      setPatientResults([]);
      setPatientSearchError('');
      return;
    }
    const query = patientQuery.trim();
    if (query.length < 2) {
      setPatientResults([]);
      setPatientSearchError('برای جست‌وجوی بیمار حداقل دو نویسه وارد کنید.');
      return;
    }
    let active = true;
    const timer = window.setTimeout(async () => {
      setPatientSearchLoading(true);
      try {
        const response = await patientsApi.list({ q: query, page: 1, page_size: 20, ordering: 'file_number' });
        if (active) {
          setPatientResults(response.results);
          setPatientSearchError(response.results.length ? '' : 'بیماری با این عبارت پیدا نشد.');
        }
      } catch (cause) {
        if (active) setPatientSearchError(errorMessage(cause, 'جست‌وجوی بیمار ناموفق بود.'));
      } finally {
        if (active) setPatientSearchLoading(false);
      }
    }, 250);
    return () => { active = false; window.clearTimeout(timer); };
  }, [draft?.patient_source, patientQuery, canReadPatients]);

  const jalaliDate = useMemo(() => jalaliDateFromGregorian(selectedDate), [selectedDate]);
  const canOpenCreate = canCreate && canReadDoctors && doctors.length > 0;
  const refresh = () => setRefreshVersion((value) => value + 1);

  const saveNewAppointment = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!draft || !canCreate) return;
    setSaving(true);
    setActionError(null);
    try {
      const duration = Number(toEnglishDigits(draft.duration_minutes));
      if (!draft.doctor_id || !draft.appointment_date || !/^\\d{2}:\\d{2}$/.test(draft.start_time) ||
          !Number.isInteger(duration) || duration < 1 || duration > 480) {
        throw new Error('پزشک، تاریخ، ساعت و مدت معتبر را وارد کنید.');
      }
      const common = {
        doctor_id: draft.doctor_id,
        appointment_date: draft.appointment_date,
        start_time: draft.start_time,
        duration_minutes: duration,
        reason: draft.reason.trim(),
      };
      if (draft.patient_source === 'existing') {
        if (!canReadPatients || !draft.patient_id) throw new Error('یک بیمار دارای پرونده انتخاب کنید.');
        await appointmentsApi.create({ ...common, patient_id: draft.patient_id });
      } else {
        const temporary: ApiTemporaryPatientInfo = {
          first_name: draft.temporary_first_name.trim(),
          last_name: draft.temporary_last_name.trim(),
          mobile: draft.temporary_mobile.trim(),
          landline: draft.temporary_landline.trim(),
        };
        if (!temporary.first_name || !temporary.last_name) throw new Error('نام و نام خانوادگی مراجعه‌کننده الزامی است.');
        await appointmentsApi.create({ ...common, temporary_patient_info: temporary });
      }
      setDraft(null);
      setPatientQuery('');
      refresh();
    } catch (cause) {
      setActionError(toApiRequestFailure(cause, 'ثبت نوبت ناموفق بود.'));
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

  const cancelAppointment = async (appointment: ApiAppointment) => {
    if (!canCancel || mutatingAppointmentId || !window.confirm(`نوبت شماره ${appointment.appointment_number} لغو شود؟`)) return;
    setMutatingAppointmentId(appointment.id);
    setActionError(null);
    try {
      await appointmentsApi.cancel(appointment.id);
      setActionNotice(`نوبت شماره ${appointment.appointment_number} لغو شد.`);
      refresh();
    } catch (cause) {
      const failure = toApiRequestFailure(cause, 'لغو نوبت ناموفق بود.');
      setActionError(failure);
      if (failure.status === 'conflict') refresh();
    } finally {
      setMutatingAppointmentId(null);
    }
  };

  const openReschedule = (appointment: ApiAppointment) => {
    setActionError(null);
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
      const duration = Number(toEnglishDigits(rescheduleDuration));
      if (!rescheduleDate || !/^\\d{2}:\\d{2}$/.test(rescheduleTime) ||
          !Number.isInteger(duration) || duration < 1 || duration > 480) {
        throw new Error('تاریخ، ساعت و مدت معتبر وارد کنید.');
      }
      const result = await appointmentsApi.reschedule(rescheduling.id, {
        appointment_date: rescheduleDate,
        start_time: rescheduleTime,
        doctor_id: rescheduleDoctor || undefined,
        duration_minutes: duration,
        note: rescheduleNote.trim(),
      });
      setActionNotice(`نوبت جدید با شماره ${result.replacement.appointment_number} ثبت شد؛ پیوند نوبت قبلی حفظ شد.`);
      setRescheduling(null);
      setSelectedDate(result.replacement.appointment_date);
      setPageNumber(1);
      refresh();
    } catch (cause) {
      setActionError(toApiRequestFailure(cause, 'جابجایی نوبت ناموفق بود.'));
    } finally {
      setSaving(false);
    }
  };

  const openHistory = async (appointment: ApiAppointment) => {
    setHistoryAppointment(appointment);
    setHistoryRows([]);
    setHistoryLoading(true);
    setActionError(null);
    try {
      setHistoryRows(await appointmentsApi.history(appointment.id));
    } catch (cause) {
      setActionError(toApiRequestFailure(cause, 'دریافت تاریخچه نوبت ناموفق بود.'));
    } finally {
      setHistoryLoading(false);
    }
  };

  const searchPatientsForLink = async () => {
    const query = linkPatientQuery.trim();
    if (query.length < 2) {
      setLinkPatientError('برای جست‌وجوی بیمار حداقل دو نویسه وارد کنید.');
      setLinkPatientResults([]);
      return;
    }
    setLinkPatientLoading(true);
    setLinkPatientError('');
    try {
      const response = await patientsApi.list({ q: query, page: 1, page_size: 20, ordering: 'file_number' });
      setLinkPatientResults(response.results);
      setLinkPatientError(response.results.length ? '' : 'بیماری با این عبارت پیدا نشد.');
    } catch (cause) {
      setLinkPatientError(errorMessage(cause, 'جست‌وجوی بیمار ناموفق بود.'));
      setLinkPatientResults([]);
    } finally {
      setLinkPatientLoading(false);
    }
  };

  const savePatientLink = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!linkingAppointment || !canLinkPatient || !linkPatientId) return;
    setSaving(true);
    setLinkPatientError('');
    setActionError(null);
    try {
      await appointmentsApi.linkPatient(linkingAppointment.id, {
        patient_id: linkPatientId,
        note: linkPatientNote.trim(),
      });
      setLinkingAppointment(null);
      setLinkPatientQuery('');
      setLinkPatientResults([]);
      setLinkPatientId('');
      setLinkPatientNote('');
      setActionNotice('مراجعه‌کننده موقت به پرونده بیمار متصل شد.');
      refresh();
    } catch (cause) {
      const failure = toApiRequestFailure(cause, 'اتصال مراجعه‌کننده به پرونده ناموفق بود.');
      setActionError(failure);
      setLinkPatientError(failure.message);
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

  const fieldClass = 'h-10 w-full rounded-lg border border-[#3D4050] bg-[#343644] px-3 text-sm text-[#F4F3F8]';
  const labelClass = 'block space-y-1 text-xs text-[#B9B8C8]';

  if (!canRead) {
    return <ApiRequestState status="forbidden" message="مجوز appointments.read برای مشاهده نوبت‌ها فعال نیست." />;
  }

  const totalPages = Math.max(1, Math.ceil(count / 20));

  return (
    <div className="space-y-4">
      <section className="rounded-2xl border border-[#3D4050] bg-[#242631] p-4 md:p-5">
        <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
          <div>
            <h2 className="text-base font-bold text-[#F4F3F8]">نوبت‌دهی و تقویم هوشمند</h2>
            <p className="mt-1 text-xs text-[#B9B8C8]">فهرست نوبت‌ها و عملیات مجاز از سامانه مرکزی Django</p>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <label className="flex items-center gap-3 text-xs text-[#B9B8C8]">
              <span>تاریخ</span>
              <input aria-label="تاریخ نوبت‌ها" type="date" value={selectedDate}
                onChange={(event) => { if (event.target.value) { setSelectedDate(event.target.value); setPageNumber(1); } }}
                className={fieldClass} />
              <span className="tabular-nums text-[#F4F3F8]">{toPersianDigits(jalaliDate)}</span>
            </label>
            {canOpenCreate && <button type="button" onClick={() => { setActionError(null); setActionNotice(''); setDraft(emptyDraft(selectedDate)); }}
              className="rounded-lg bg-[#59A7F5] px-4 py-2.5 text-xs font-bold text-white">ثبت نوبت جدید</button>}
          </div>
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-[#30323E] pt-3 text-xs">
          <span className="rounded-lg border border-[#59A7F5]/30 bg-[#2B2D39] px-3 py-2 text-[#B9B8C8]">
            {loading ? 'در حال دریافت…' : `${toPersianDigits(count)} نوبت`}
          </span>
          {!canCreate && <span className="text-[#85869A]">مجوز ثبت نوبت برای حساب فعلی فعال نیست.</span>}
          {canCreate && !canReadDoctors && <span className="text-[#D6A85C]">برای انتخاب پزشک، دسترسی doctors.read نیز لازم است.</span>}
          {doctorError && <span role="alert" className="text-[#EF8B96]">{doctorError}</span>}
        </div>
        <div className="mt-4 grid grid-cols-1 gap-3 border-t border-[#30323E] pt-4 sm:grid-cols-3">
          <label className={labelClass}>پزشک
            <select aria-label="فیلتر پزشک" value={doctorFilter} onChange={(event) => { setDoctorFilter(event.target.value); setPageNumber(1); }} className={fieldClass}>
              <option value="">همه پزشکان</option>
              {doctors.map((doctor) => <option key={doctor.id} value={doctor.id}>{doctor.first_name} {doctor.last_name}</option>)}
            </select>
          </label>
          <label className={labelClass}>وضعیت نوبت
            <select aria-label="فیلتر وضعیت نوبت" value={statusFilter} onChange={(event) => { setStatusFilter(event.target.value as ApiAppointmentStatus | ''); setPageNumber(1); }} className={fieldClass}>
              <option value="">همه وضعیت‌ها</option>
              {Object.entries(STATUS_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </label>
          <label className={labelClass}>وضعیت پیگیری
            <select aria-label="فیلتر وضعیت پیگیری" value={followupFilter} onChange={(event) => { setFollowupFilter(event.target.value as ApiAppointmentFollowupStatus | ''); setPageNumber(1); }} className={fieldClass}>
              <option value="">همه وضعیت‌های پیگیری</option>
              {FOLLOW_UP_OPTIONS.map((value) => <option key={value} value={value}>{FOLLOW_UP_LABELS[value]}</option>)}
            </select>
          </label>
        </div>
      </section>

      {actionNotice && <p role="status" className="rounded-lg border border-emerald-400/30 bg-emerald-400/10 p-3 text-xs text-emerald-200">{actionNotice}</p>}
      <ApiRequestState
        status={loading ? 'loading' : error?.status ?? (appointments.length === 0 ? 'empty' : 'success')}
        message={error?.message}
        emptyMessage="برای این روز نوبتی ثبت نشده است."
        onRetry={error?.status === 'error' ? refresh : undefined}
      />
      <ApiRequestState status={actionError?.status ?? 'idle'} message={actionError?.message} />

      <section className="overflow-hidden rounded-2xl border border-[#3D4050] bg-[#242631]">
        <div className="border-b border-[#30323E] px-4 py-4">
          <h3 className="text-sm font-bold text-[#F4F3F8]">نوبت‌های روز {toPersianDigits(jalaliDate)}</h3>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[980px] text-right text-xs">
            <thead className="bg-[#2B2D39] text-[#85869A]"><tr>
              <th className="px-3 py-3 font-medium">شماره نوبت</th><th className="px-3 py-3 font-medium">ساعت</th>
              <th className="px-3 py-3 font-medium">بیمار</th><th className="px-3 py-3 font-medium">پزشک</th>
              <th className="px-3 py-3 font-medium">مدت</th><th className="px-3 py-3 font-medium">علت مراجعه</th>
              <th className="px-3 py-3 font-medium">وضعیت</th><th className="px-3 py-3 font-medium">پیگیری</th>
              {(canRead || canUpdate || canCancel || canReschedule) && <th className="px-3 py-3 font-medium">عملیات</th>}
            </tr></thead>
            <tbody className="divide-y divide-[#30323E]">
              {appointments.map((appointment) => {
                const temporary = appointment.temporary_patient_info as Partial<ApiTemporaryPatientInfo>;
                const temporaryName = [temporary.first_name, temporary.last_name].filter(Boolean).join(' ');
                const patientName = appointment.patient_id ? 'بیمار دارای پرونده' : temporaryName || 'مراجع موقت';
                const patientPhone = temporary.mobile || temporary.landline || '';
                return <tr key={appointment.id} className="text-[#B9B8C8]">
                  <td className="whitespace-nowrap px-3 py-3 font-semibold text-[#59A7F5]">{toPersianDigits(appointment.appointment_number)}</td>
                  <td className="whitespace-nowrap px-3 py-3" dir="ltr">{toPersianDigits(appointment.start_time.slice(0, 5))}</td>
                  <td className="px-3 py-3"><div className="font-medium text-[#F4F3F8]">{patientName}</div>{patientPhone && <div className="mt-1 text-[10px] text-[#85869A]" dir="ltr">{patientPhone}</div>}</td>
                  <td className="px-3 py-3">{appointment.doctor?.full_name || '—'}</td>
                  <td className="whitespace-nowrap px-3 py-3">{toPersianDigits(appointment.duration_minutes)} دقیقه</td>
                  <td className="max-w-[220px] truncate px-3 py-3" title={appointment.reason || '—'}>{appointment.reason || '—'}</td>
                  <td className="whitespace-nowrap px-3 py-3">{STATUS_LABELS[appointment.status]}</td>
                  <td className="whitespace-nowrap px-3 py-3">{FOLLOW_UP_LABELS[appointment.followup_status]}</td>
                  {(canRead || canUpdate || canCancel || canReschedule) && <td className="px-3 py-3"><div className="flex flex-wrap gap-2">
                    {canRead && <button type="button" onClick={() => void openHistory(appointment)} className="rounded-md border border-[#3D4050] px-2 py-1.5 text-[#B9B8C8]">تاریخچه</button>}
                    {canLinkPatient && !appointment.patient_id && <button type="button" onClick={() => { setLinkingAppointment(appointment); setLinkPatientQuery(''); setLinkPatientResults([]); setLinkPatientId(''); setLinkPatientNote(''); setLinkPatientError(''); }} className="rounded-md border border-[#59A7F5]/40 px-2 py-1.5 text-[#8CC4FA]">اتصال به پرونده</button>}
                    {canUpdate && !['cancelled', 'rescheduled'].includes(appointment.status) && <button type="button" onClick={() => openEdit(appointment)} className="rounded-md border border-[#3D4050] px-2 py-1.5 text-[#B9B8C8]">ویرایش</button>}
                    {canReschedule && !['cancelled', 'rescheduled', 'attended', 'no_show'].includes(appointment.status) && <button type="button" onClick={() => openReschedule(appointment)} className="rounded-md border border-[#59A7F5]/40 px-2 py-1.5 text-[#8CC4FA]">جابجایی</button>}
                    {canCancel && !['cancelled', 'rescheduled', 'attended', 'no_show'].includes(appointment.status) && <button type="button" disabled={mutatingAppointmentId === appointment.id} onClick={() => void cancelAppointment(appointment)} className="rounded-md border border-[#EF5B6B]/40 px-2 py-1.5 text-[#EF8B96] disabled:opacity-50">{mutatingAppointmentId === appointment.id ? 'در حال لغو…' : 'لغو'}</button>}
                  </div></td>}
                </tr>;
              })}
              {!loading && !error && appointments.length === 0 && <tr><td colSpan={canRead || canUpdate || canCancel || canReschedule ? 9 : 8} className="px-4 py-12 text-center text-[#85869A]">برای این تاریخ نوبتی ثبت نشده است.</td></tr>}
              {loading && <tr><td colSpan={canRead || canUpdate || canCancel || canReschedule ? 9 : 8} className="px-4 py-12 text-center text-[#85869A]">در حال دریافت نوبت‌ها از سرور…</td></tr>}
            </tbody>
          </table>
        </div>
      </section>
      <div className="flex items-center justify-between rounded-xl border border-[#3D4050] bg-[#242631] px-4 py-3 text-xs text-[#B9B8C8]">
        <span>صفحه {toPersianDigits(pageNumber)} از {toPersianDigits(totalPages)} — {toPersianDigits(count)} نوبت</span>
        <div className="flex gap-2">
          <button type="button" disabled={!hasPrevious || loading} onClick={() => setPageNumber((value) => Math.max(1, value - 1))} className="rounded-lg border border-[#3D4050] px-3 py-2 disabled:opacity-40">قبلی</button>
          <button type="button" disabled={!hasNext || loading} onClick={() => setPageNumber((value) => value + 1)} className="rounded-lg border border-[#3D4050] px-3 py-2 disabled:opacity-40">بعدی</button>
        </div>
      </div>

      {draft && <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
        <form onSubmit={saveNewAppointment} className="max-h-[92vh] w-full max-w-2xl space-y-4 overflow-y-auto rounded-2xl border border-[#3D4050] bg-[#242631] p-5">
          <h3 className="text-base font-bold text-[#F4F3F8]">ثبت نوبت جدید</h3>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <label className={labelClass}>پزشک<select required value={draft.doctor_id} onChange={(event) => setDraft({ ...draft, doctor_id: event.target.value })} className={fieldClass}><option value="">انتخاب پزشک</option>{doctors.map((doctor) => <option key={doctor.id} value={doctor.id}>{doctor.first_name} {doctor.last_name}{doctor.specialty ? ` — ${doctor.specialty}` : ''}</option>)}</select></label>
            <label className={labelClass}>تاریخ<input required type="date" value={draft.appointment_date} onChange={(event) => setDraft({ ...draft, appointment_date: event.target.value })} className={fieldClass} /></label>
            <label className={labelClass}>ساعت<input required type="time" value={draft.start_time} onChange={(event) => setDraft({ ...draft, start_time: event.target.value })} className={fieldClass} /></label>
            <label className={labelClass}>مدت (دقیقه)<input required type="number" min="1" max="480" value={draft.duration_minutes} onChange={(event) => setDraft({ ...draft, duration_minutes: event.target.value })} className={fieldClass} /></label>
            <label className={labelClass}>نوع مراجعه<select value={draft.patient_source} onChange={(event) => { setDraft({ ...draft, patient_source: event.target.value as AppointmentDraft['patient_source'], patient_id: '' }); setPatientQuery(''); }} className={fieldClass}><option value="temporary">مراجع موقت</option>{canReadPatients && <option value="existing">بیمار دارای پرونده</option>}</select></label>
            {draft.patient_source === 'existing' ? <>
              <label className={labelClass + ' sm:col-span-2'}>جست‌وجوی بیمار<input value={patientQuery} onChange={(event) => { setPatientQuery(event.target.value); setDraft({ ...draft, patient_id: '' }); }} placeholder="نام، نام خانوادگی یا شماره پرونده" className={fieldClass} /></label>
              <label className={labelClass + ' sm:col-span-2'}>انتخاب بیمار<select required value={draft.patient_id} onChange={(event) => setDraft({ ...draft, patient_id: event.target.value })} className={fieldClass}><option value="">انتخاب بیمار از نتایج</option>{patientResults.map((patient) => <option key={patient.id} value={patient.id}>{patient.file_number} — {patient.first_name} {patient.last_name}</option>)}</select>{patientSearchLoading && <span>در حال جست‌وجو…</span>}{patientSearchError && <span className="text-[#D6A85C]">{patientSearchError}</span>}</label>
            </> : <>
              <label className={labelClass}>نام<input required maxLength={100} value={draft.temporary_first_name} onChange={(event) => setDraft({ ...draft, temporary_first_name: event.target.value })} className={fieldClass} /></label>
              <label className={labelClass}>نام خانوادگی<input required maxLength={100} value={draft.temporary_last_name} onChange={(event) => setDraft({ ...draft, temporary_last_name: event.target.value })} className={fieldClass} /></label>
              <label className={labelClass}>همراه<input maxLength={20} value={draft.temporary_mobile} onChange={(event) => setDraft({ ...draft, temporary_mobile: event.target.value })} className={fieldClass} /></label>
              <label className={labelClass}>تلفن ثابت<input maxLength={20} value={draft.temporary_landline} onChange={(event) => setDraft({ ...draft, temporary_landline: event.target.value })} className={fieldClass} /></label>
            </>}
            <label className={labelClass + ' sm:col-span-2'}>علت مراجعه<textarea maxLength={2000} rows={3} value={draft.reason} onChange={(event) => setDraft({ ...draft, reason: event.target.value })} className="w-full rounded-lg border border-[#3D4050] bg-[#343644] p-3 text-sm text-[#F4F3F8]" /></label>
          </div>
          <ApiRequestState status={actionError?.status ?? 'idle'} message={actionError?.message} />
          <div className="flex justify-end gap-2"><button type="button" onClick={() => setDraft(null)} className="rounded-lg border border-[#3D4050] px-4 py-2 text-xs text-[#B9B8C8]">انصراف</button><button disabled={saving} type="submit" className="rounded-lg bg-[#59A7F5] px-4 py-2 text-xs font-bold text-white disabled:opacity-50">{saving ? 'در حال ثبت…' : 'ثبت نوبت'}</button></div>
        </form>
      </div>}

      {editing && <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
        <form onSubmit={saveAppointmentChanges} className="w-full max-w-xl space-y-4 rounded-2xl border border-[#3D4050] bg-[#242631] p-5">
          <h3 className="text-base font-bold text-[#F4F3F8]">ویرایش نوبت {toPersianDigits(editing.appointment_number)}</h3>
          {!isClosedAppointment(editing) && <>
            <label className={labelClass}>علت مراجعه<textarea rows={3} maxLength={2000} value={editReason} onChange={(event) => setEditReason(event.target.value)} className="w-full rounded-lg border border-[#3D4050] bg-[#343644] p-3 text-sm text-[#F4F3F8]" /></label>
            <label className={labelClass}>وضعیت<select value={editStatus} onChange={(event) => setEditStatus(event.target.value as ApiAppointmentStatus)} className={fieldClass}>{allowedStatusOptions(editing).map((status) => <option key={status} value={status}>{STATUS_LABELS[status]}</option>)}</select></label>
          </>}
          <label className={labelClass}>وضعیت پیگیری<select value={editFollowup} onChange={(event) => setEditFollowup(event.target.value as ApiAppointmentFollowupStatus)} className={fieldClass}>{FOLLOW_UP_OPTIONS.map((status) => <option key={status} value={status}>{FOLLOW_UP_LABELS[status]}</option>)}</select></label>
          <ApiRequestState status={actionError?.status ?? 'idle'} message={actionError?.message} />
          <div className="flex justify-end gap-2"><button type="button" onClick={() => setEditing(null)} className="rounded-lg border border-[#3D4050] px-4 py-2 text-xs text-[#B9B8C8]">انصراف</button><button disabled={saving} type="submit" className="rounded-lg bg-[#59A7F5] px-4 py-2 text-xs font-bold text-white disabled:opacity-50">ذخیره تغییرات</button></div>
        </form>
      </div>}

      {historyAppointment && <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
        <section className="max-h-[85vh] w-full max-w-2xl space-y-4 overflow-y-auto rounded-2xl border border-[#3D4050] bg-[#242631] p-5">
          <h3 className="text-base font-bold text-[#F4F3F8]">تاریخچه نوبت {toPersianDigits(historyAppointment.appointment_number)}</h3>
          {historyLoading ? <p className="text-sm text-[#B9B8C8]">در حال دریافت تاریخچه…</p> : historyRows.length === 0 ? <p className="text-sm text-[#85869A]">رویدادی برای نمایش وجود ندارد.</p> : <ol className="space-y-3">
            {historyRows.map((entry) => <li key={entry.id} className="rounded-lg border border-[#3D4050] p-3">
              <div className="flex flex-wrap justify-between gap-2 text-xs text-[#F4F3F8]"><span>{entry.change_type}</span><time dir="ltr">{new Date(entry.changed_at).toLocaleString('fa-IR')}</time></div>
              <p className="mt-2 text-xs text-[#B9B8C8]">ثبت‌کننده: {entry.changed_by_id ?? 'نامشخص'}</p>
              {entry.note && <p className="mt-2 whitespace-pre-wrap text-xs text-[#B9B8C8]">{entry.note}</p>}
            </li>)}
          </ol>}
          <div className="flex justify-end"><button type="button" onClick={() => setHistoryAppointment(null)} className="rounded-lg border border-[#3D4050] px-4 py-2 text-xs text-[#B9B8C8]">بستن</button></div>
        </section>
      </div>}

      {linkingAppointment && <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
        <form onSubmit={savePatientLink} className="max-h-[85vh] w-full max-w-xl space-y-4 overflow-y-auto rounded-2xl border border-[#3D4050] bg-[#242631] p-5">
          <h3 className="text-base font-bold text-[#F4F3F8]">اتصال مراجعه‌کننده نوبت {toPersianDigits(linkingAppointment.appointment_number)} به پرونده بیمار</h3>
          <label className={labelClass}>جست‌وجوی بیمار
            <input value={linkPatientQuery} onChange={(event) => { setLinkPatientQuery(event.target.value); setLinkPatientId(''); }} placeholder="نام یا شماره پرونده" className={fieldClass} />
          </label>
          <button type="button" disabled={linkPatientLoading} onClick={() => void searchPatientsForLink()} className="rounded-lg border border-[#3D4050] px-3 py-2 text-xs text-[#B9B8C8] disabled:opacity-50">{linkPatientLoading ? 'در حال جست‌وجو…' : 'جست‌وجو'}</button>
          <label className={labelClass}>پرونده بیمار
            <select required value={linkPatientId} onChange={(event) => setLinkPatientId(event.target.value)} className={fieldClass}>
              <option value="">انتخاب بیمار</option>
              {linkPatientResults.map((patient) => <option key={patient.id} value={patient.id}>{patient.file_number} — {patient.first_name} {patient.last_name}</option>)}
            </select>
          </label>
          {linkPatientError && <p role="alert" className="text-xs text-[#EF8B96]">{linkPatientError}</p>}
          <label className={labelClass}>یادداشت (اختیاری)<textarea maxLength={250} value={linkPatientNote} onChange={(event) => setLinkPatientNote(event.target.value)} rows={2} className="w-full rounded-lg border border-[#3D4050] bg-[#343644] p-3 text-sm text-[#F4F3F8]" /></label>
          <ApiRequestState status={actionError?.status ?? 'idle'} message={actionError?.message} />
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setLinkingAppointment(null)} className="rounded-lg border border-[#3D4050] px-4 py-2 text-xs text-[#B9B8C8]">انصراف</button>
            <button type="submit" disabled={saving || !linkPatientId} className="rounded-lg bg-[#59A7F5] px-4 py-2 text-xs font-bold text-white disabled:opacity-50">{saving ? 'در حال اتصال…' : 'اتصال پرونده'}</button>
          </div>
        </form>
      </div>}

      {rescheduling && <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
        <form onSubmit={saveReschedule} className="w-full max-w-xl space-y-4 rounded-2xl border border-[#3D4050] bg-[#242631] p-5">
          <h3 className="text-base font-bold text-[#F4F3F8]">جابجایی نوبت {toPersianDigits(rescheduling.appointment_number)}</h3>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <label className={labelClass}>تاریخ جدید<input required type="date" value={rescheduleDate} onChange={(event) => setRescheduleDate(event.target.value)} className={fieldClass} /></label>
            <label className={labelClass}>ساعت جدید<input required type="time" value={rescheduleTime} onChange={(event) => setRescheduleTime(event.target.value)} className={fieldClass} /></label>
            <label className={labelClass}>پزشک جدید<select value={rescheduleDoctor} onChange={(event) => setRescheduleDoctor(event.target.value)} className={fieldClass}><option value="">حفظ پزشک فعلی</option>{doctors.map((doctor) => <option key={doctor.id} value={doctor.id}>{doctor.first_name} {doctor.last_name}</option>)}</select></label>
            <label className={labelClass}>مدت (دقیقه)<input required type="number" min="1" max="480" value={rescheduleDuration} onChange={(event) => setRescheduleDuration(event.target.value)} className={fieldClass} /></label>
            <label className={labelClass + ' sm:col-span-2'}>یادداشت جابجایی<textarea maxLength={250} rows={2} value={rescheduleNote} onChange={(event) => setRescheduleNote(event.target.value)} className="w-full rounded-lg border border-[#3D4050] bg-[#343644] p-3 text-sm text-[#F4F3F8]" /></label>
          </div>
          <ApiRequestState status={actionError?.status ?? 'idle'} message={actionError?.message} />
          <div className="flex justify-end gap-2"><button type="button" onClick={() => setRescheduling(null)} className="rounded-lg border border-[#3D4050] px-4 py-2 text-xs text-[#B9B8C8]">انصراف</button><button disabled={saving} type="submit" className="rounded-lg bg-[#59A7F5] px-4 py-2 text-xs font-bold text-white disabled:opacity-50">ثبت جابجایی</button></div>
        </form>
      </div>}
    </div>
  );
};
