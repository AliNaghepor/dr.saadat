import React, { useEffect, useState } from 'react';
import { appointmentsApi, type ApiAppointment } from '../api/appointments';
import { gregorianToJalali, getCurrentJalaliDate, toEnglishDigits, toPersianDigits } from '../utils/jalali';

const FOLLOW_UP_LABELS: Record<ApiAppointment['followup_status'], string> = {
  not_contacted: 'تماس گرفته نشده',
  contacted: 'تماس گرفته شده',
  no_answer: 'پاسخ داده نشد',
  waiting_patient: 'در انتظار پاسخ بیمار',
  confirmed: 'تأیید شده',
  needs_follow_up: 'نیازمند پیگیری',
};

const STATUS_LABELS: Record<ApiAppointment['status'], string> = {
  scheduled: 'ثبت شده',
  confirmed: 'تأیید شده',
  attended: 'ویزیت انجام شده',
  no_show: 'عدم مراجعه',
  cancelled: 'لغو شده',
  rescheduled: 'جابجا شده',
};

function currentGregorianDate(): string {
  const [year, month, day] = toEnglishDigits(getCurrentJalaliDate()).split('/').map(Number);
  const [gy, gm, gd] = jalaliToGregorian(year, month, day);
  return [gy, String(gm).padStart(2, '0'), String(gd).padStart(2, '0')].join('-');
}

import { jalaliToGregorian } from '../utils/jalali';

function jalaliDateFromGregorian(value: string): string {
  const [year, month, day] = value.split('-').map(Number);
  const [jy, jm, jd] = gregorianToJalali(year, month, day);
  return [jy, String(jm).padStart(2, '0'), String(jd).padStart(2, '0')].join('/');
}

export const ApiAppointmentsPage: React.FC = () => {
  const [selectedDate, setSelectedDate] = useState(currentGregorianDate);
  const [appointments, setAppointments] = useState<ApiAppointment[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    const loadAppointments = async () => {
      setLoading(true);
      setError('');
      try {
        let page = 1;
        let response = await appointmentsApi.list({ date: selectedDate, page, page_size: 50 });
        const rows = [...response.results];
        while (response.next) {
          page += 1;
          response = await appointmentsApi.list({ date: selectedDate, page, page_size: 50 });
          rows.push(...response.results);
        }
        if (active) setAppointments(rows);
      } catch (cause) {
        if (active) {
          setAppointments([]);
          setError(cause instanceof Error ? cause.message : 'دریافت نوبت‌ها از سرور ناموفق بود.');
        }
      } finally {
        if (active) setLoading(false);
      }
    };
    void loadAppointments();
    return () => { active = false; };
  }, [selectedDate]);

  const jalaliDate = jalaliDateFromGregorian(selectedDate);

  return (
    <div className="space-y-4">
      <section className="rounded-2xl border border-[#3D4050] bg-[#242631] p-4 md:p-5">
        <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
          <div>
            <h2 className="text-base font-bold text-[#F4F3F8]">نوبت‌دهی و تقویم هوشمند</h2>
            <p className="mt-1 text-xs text-[#B9B8C8]">فهرست نوبت‌های ثبت‌شده در سامانه مرکزی</p>
          </div>
          <label className="flex items-center gap-3 text-xs text-[#B9B8C8]">
            <span>تاریخ</span>
            <input
              aria-label="تاریخ نوبت‌ها"
              type="date"
              value={selectedDate}
              onChange={(event) => setSelectedDate(event.target.value)}
              className="h-10 rounded-xl border border-[#3D4050] bg-[#343644] px-3 text-sm text-[#F4F3F8]"
            />
            <span className="tabular-nums text-[#F4F3F8]">{toPersianDigits(jalaliDate)}</span>
          </label>
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-[#30323E] pt-3 text-xs">
          <span className="rounded-lg border border-[#59A7F5]/30 bg-[#2B2D39] px-3 py-2 text-[#B9B8C8]">
            {loading ? 'در حال دریافت…' : `${toPersianDigits(appointments.length)} نوبت`}
          </span>
          <span className="text-[#85869A]">این صفحه در حال حاضر فقط‌خواندنی است؛ عملیات ثبت و ویرایش هنوز به API متصل نشده‌اند.</span>
        </div>
      </section>

      {error && (
        <div role="alert" className="rounded-xl border border-[#EF5B6B]/40 bg-[#EF5B6B]/10 p-4 text-sm text-[#EF8B96]">
          دریافت اطلاعات نوبت‌ها ناموفق بود: {error}
        </div>
      )}

      <section className="overflow-hidden rounded-2xl border border-[#3D4050] bg-[#242631]">
        <div className="border-b border-[#30323E] px-4 py-4">
          <h3 className="text-sm font-bold text-[#F4F3F8]">نوبت‌های روز {toPersianDigits(jalaliDate)}</h3>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[760px] text-right text-xs">
            <thead className="bg-[#2B2D39] text-[#85869A]">
              <tr>
                <th className="px-3 py-3 font-medium">شماره نوبت</th>
                <th className="px-3 py-3 font-medium">ساعت</th>
                <th className="px-3 py-3 font-medium">بیمار</th>
                <th className="px-3 py-3 font-medium">پزشک</th>
                <th className="px-3 py-3 font-medium">مدت</th>
                <th className="px-3 py-3 font-medium">علت مراجعه</th>
                <th className="px-3 py-3 font-medium">وضعیت</th>
                <th className="px-3 py-3 font-medium">پیگیری</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#30323E]">
              {appointments.map((appointment) => {
                const temporary = appointment.temporary_patient_info;
                const temporaryName = 'first_name' in temporary
                  ? [temporary.first_name, temporary.last_name].filter(Boolean).join(' ')
                  : '';
                const patientName = appointment.patient_id ? 'بیمار دارای پرونده' : temporaryName || 'مراجع موقت';
                const patientPhone = 'mobile' in temporary
                  ? temporary.mobile || temporary.landline || ''
                  : '';
                return (
                  <tr key={appointment.id} className="text-[#B9B8C8]">
                    <td className="whitespace-nowrap px-3 py-3 font-semibold text-[#59A7F5]">{toPersianDigits(appointment.appointment_number)}</td>
                    <td className="whitespace-nowrap px-3 py-3" dir="ltr">{toPersianDigits(appointment.start_time.slice(0, 5))}</td>
                    <td className="px-3 py-3">
                      <div className="font-medium text-[#F4F3F8]">{patientName}</div>
                      {patientPhone && <div className="mt-1 text-[10px] text-[#85869A]" dir="ltr">{patientPhone}</div>}
                    </td>
                    <td className="px-3 py-3">{appointment.doctor?.full_name || '—'}</td>
                    <td className="whitespace-nowrap px-3 py-3">{toPersianDigits(appointment.duration_minutes)} دقیقه</td>
                    <td className="max-w-[220px] truncate px-3 py-3" title={appointment.reason || '—'}>{appointment.reason || '—'}</td>
                    <td className="whitespace-nowrap px-3 py-3">{STATUS_LABELS[appointment.status]}</td>
                    <td className="whitespace-nowrap px-3 py-3">{FOLLOW_UP_LABELS[appointment.followup_status]}</td>
                  </tr>
                );
              })}
              {!loading && !error && appointments.length === 0 && (
                <tr><td colSpan={8} className="px-4 py-12 text-center text-[#85869A]">برای این تاریخ نوبتی ثبت نشده است.</td></tr>
              )}
              {loading && (
                <tr><td colSpan={8} className="px-4 py-12 text-center text-[#85869A]">در حال دریافت نوبت‌ها از سرور…</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
};
