import React, { useEffect, useState } from 'react';
import { AlertCircle, ChevronLeft, ChevronRight, RefreshCw, Search, Users } from 'lucide-react';
import { doctorsApi, type ApiDoctor } from '../api/doctors';
import { staffApi, type ApiStaffMember, type ApiStaffStatus } from '../api/staff';
import { useClinic } from '../context/ClinicContext';
import { gregorianToJalali, toPersianDigits } from '../utils/jalali';

const PAGE_SIZE = 20;

const STAFF_STATUS_LABELS: Record<ApiStaffStatus, string> = {
  active: 'فعال',
  inactive: 'غیرفعال',
  on_leave: 'مرخصی',
  terminated: 'پایان همکاری',
};

function formatApiDate(value: string | null): string {
  if (!value) return '—';
  const parts = value.split('-').map(Number);
  if (parts.length !== 3 || parts.some((part) => !Number.isFinite(part))) return value;
  const [year, month, day] = gregorianToJalali(parts[0], parts[1], parts[2]);
  return toPersianDigits(
    String(year) + '/' + String(month).padStart(2, '0') + '/' + String(day).padStart(2, '0'),
  );
}

function formatPosition(value: string): string {
  return value.replace(/[_-]+/g, ' ');
}

export const ApiStaffDirectoryPage: React.FC = () => {
  const { currentUser } = useClinic();
  const grants = currentUser?.apiPermissionCodes || [];
  const canReadStaff = grants.includes('staff.directory.view') || grants.includes('staff.directory.manage');
  const canReadDoctors = grants.includes('doctors.read') || grants.includes('workforce.manage');

  const [staffRows, setStaffRows] = useState<ApiStaffMember[]>([]);
  const [doctorRows, setDoctorRows] = useState<ApiDoctor[]>([]);
  const [staffCount, setStaffCount] = useState(0);
  const [doctorCount, setDoctorCount] = useState(0);
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState<ApiStaffStatus | ''>('');
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [staffError, setStaffError] = useState('');
  const [doctorError, setDoctorError] = useState('');
  const [reloadVersion, setReloadVersion] = useState(0);

  useEffect(() => {
    let active = true;
    const loadDirectory = async () => {
      setLoading(true);
      setStaffError('');
      setDoctorError('');

      const staffRequest = canReadStaff
        ? staffApi.list({
            q: search.trim() || undefined,
            status: status || undefined,
            page,
            page_size: PAGE_SIZE,
          }).then((data) => ({ data, error: '' })).catch((cause: unknown) => ({
            data: null,
            error: cause instanceof Error ? cause.message : 'دریافت فهرست پرسنل ناموفق بود.',
          }))
        : Promise.resolve({ data: null, error: '' });

      const doctorRequest = canReadDoctors
        ? doctorsApi.list({
            q: search.trim() || undefined,
            page,
            page_size: PAGE_SIZE,
          }).then((data) => ({ data, error: '' })).catch((cause: unknown) => ({
            data: null,
            error: cause instanceof Error ? cause.message : 'دریافت فهرست پزشکان ناموفق بود.',
          }))
        : Promise.resolve({ data: null, error: '' });

      const [staffResult, doctorResult] = await Promise.all([staffRequest, doctorRequest]);
      if (active) {
        setStaffRows(staffResult.data?.results || []);
        setStaffCount(staffResult.data?.count || 0);
        setStaffError(staffResult.error);
        setDoctorRows(doctorResult.data?.results || []);
        setDoctorCount(doctorResult.data?.count || 0);
        setDoctorError(doctorResult.error);
        setLoading(false);
      }
    };

    void loadDirectory();
    return () => {
      active = false;
    };
  }, [canReadStaff, canReadDoctors, search, status, page, reloadVersion]);

  const totalCount = staffCount + doctorCount;
  const hasNextPage = (canReadStaff && page * PAGE_SIZE < staffCount)
    || (canReadDoctors && page * PAGE_SIZE < doctorCount);

  return (
    <div className="space-y-4">
      <section className="rounded-2xl border border-[#3D4050] bg-[#242631] p-4 md:p-5">
        <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
          <div>
            <div className="flex items-center gap-2">
              <Users size={20} className="text-[#59A7F5]" />
              <h2 className="text-base font-bold text-[#F4F3F8]">فهرست پزشکان و پرسنل</h2>
            </div>
            <p className="mt-1 text-xs leading-6 text-[#B9B8C8]">
              اطلاعات پایه از دو منبع مستقل نیروی انسانی در سامانه مرکزی دریافت می‌شود.
            </p>
          </div>
          <div className="flex flex-col gap-2 sm:flex-row">
            <label className="relative block">
              <span className="sr-only">جست‌وجوی پزشک یا پرسنل</span>
              <Search size={15} className="absolute right-3 top-3 text-[#85869A]" />
              <input
                value={search}
                onChange={(event) => {
                  setSearch(event.target.value);
                  setPage(1);
                }}
                placeholder="نام، شماره تماس، سمت یا تخصص"
                className="h-10 w-full rounded-xl border border-[#3D4050] bg-[#343644] pr-9 pl-3 text-xs text-[#F4F3F8] outline-none focus:border-[#59A7F5] sm:w-64"
              />
            </label>
            {canReadStaff && (
              <label className="flex items-center gap-2 text-xs text-[#B9B8C8]">
                <span>وضعیت پرسنل</span>
                <select
                  value={status}
                  onChange={(event) => {
                    setStatus(event.target.value as ApiStaffStatus | '');
                    setPage(1);
                  }}
                  className="h-10 rounded-xl border border-[#3D4050] bg-[#343644] px-3 text-xs text-[#F4F3F8]"
                >
                  <option value="">همه وضعیت‌ها</option>
                  <option value="active">فعال</option>
                  <option value="inactive">غیرفعال</option>
                  <option value="on_leave">مرخصی</option>
                  <option value="terminated">پایان همکاری</option>
                </select>
              </label>
            )}
          </div>
        </div>
        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-[#30323E] pt-3 text-xs">
          <span className="rounded-lg border border-[#59A7F5]/30 bg-[#2B2D39] px-3 py-2 text-[#B9B8C8]">
            {loading ? 'در حال دریافت…' : toPersianDigits(totalCount) + ' رکورد'}
          </span>
          <span className="text-[#85869A]">
            این صفحه فقط‌خواندنی است؛ عملیات ایجاد و ویرایش هنوز در این صفحه فعال نشده‌اند.
          </span>
        </div>
      </section>

      {staffError && canReadStaff && (
        <div role="alert" className="flex flex-col gap-3 rounded-xl border border-[#EF5B6B]/40 bg-[#EF5B6B]/10 p-4 text-sm text-[#EF8B96] sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-center gap-2"><AlertCircle size={18} /><span>دریافت فهرست پرسنل ناموفق بود: {staffError}</span></div>
          <button type="button" onClick={() => setReloadVersion((value) => value + 1)} className="inline-flex h-9 items-center justify-center gap-2 rounded-lg bg-[#343644] px-3 text-xs font-bold text-[#F4F3F8]">
            <RefreshCw size={14} /> تلاش دوباره
          </button>
        </div>
      )}

      {doctorError && canReadDoctors && (
        <div role="alert" className="flex flex-col gap-3 rounded-xl border border-[#EF5B6B]/40 bg-[#EF5B6B]/10 p-4 text-sm text-[#EF8B96] sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-center gap-2"><AlertCircle size={18} /><span>دریافت فهرست پزشکان ناموفق بود: {doctorError}</span></div>
          <button type="button" onClick={() => setReloadVersion((value) => value + 1)} className="inline-flex h-9 items-center justify-center gap-2 rounded-lg bg-[#343644] px-3 text-xs font-bold text-[#F4F3F8]">
            <RefreshCw size={14} /> تلاش دوباره
          </button>
        </div>
      )}

      {canReadDoctors && (
        <section className="overflow-hidden rounded-2xl border border-[#3D4050] bg-[#242631]">
          <div className="flex items-center justify-between border-b border-[#30323E] px-4 py-4">
            <h3 className="text-sm font-bold text-[#F4F3F8]">پروفایل پزشکان</h3>
            <span className="text-xs text-[#85869A]">{toPersianDigits(doctorCount)} پزشک</span>
          </div>
          <div className="grid grid-cols-1 gap-3 p-4 md:grid-cols-2 xl:grid-cols-3">
            {doctorRows.map((doctor) => (
              <article key={doctor.id} className="space-y-3 rounded-xl border border-[#3D4050] bg-[#2B2D39] p-4">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <h4 className="truncate text-sm font-bold text-[#F4F3F8]">{doctor.first_name} {doctor.last_name}</h4>
                    <p className="mt-1 text-xs text-[#85869A]">{doctor.specialty || 'تخصص ثبت نشده'}</p>
                  </div>
                  <span className="shrink-0 rounded-lg border border-[#3D4050] bg-[#343644] px-2 py-1 text-[10px] font-semibold text-[#B9B8C8]">
                    {doctor.is_active ? 'فعال' : 'غیرفعال'}
                  </span>
                </div>
                <dl className="space-y-2 border-t border-[#3D4050] pt-3 text-xs">
                  <div className="flex items-center justify-between gap-3"><dt className="text-[#85869A]">شماره نظام / پروانه</dt><dd className="text-left text-[#B9B8C8]" dir="ltr">{doctor.license_number || '—'}</dd></div>
                  <div className="flex items-center justify-between gap-3"><dt className="text-[#85869A]">تلفن</dt><dd className="text-left text-[#B9B8C8]" dir="ltr">{doctor.phone || '—'}</dd></div>
                  <div className="flex items-center justify-between gap-3"><dt className="text-[#85869A]">ایمیل</dt><dd className="max-w-[65%] truncate text-left text-[#B9B8C8]" dir="ltr">{doctor.email || '—'}</dd></div>
                </dl>
              </article>
            ))}
            {!loading && !doctorError && doctorRows.length === 0 && (
              <div className="col-span-full py-8 text-center text-sm text-[#85869A]">پزشکی برای این جست‌وجو پیدا نشد.</div>
            )}
            {loading && <div className="col-span-full py-8 text-center text-sm text-[#85869A]">در حال دریافت فهرست پزشکان…</div>}
          </div>
        </section>
      )}

      {canReadStaff && (
        <section className="overflow-hidden rounded-2xl border border-[#3D4050] bg-[#242631]">
          <div className="flex items-center justify-between border-b border-[#30323E] px-4 py-4">
            <h3 className="text-sm font-bold text-[#F4F3F8]">پرسنل عملیاتی مطب</h3>
            <span className="text-xs text-[#85869A]">{toPersianDigits(staffCount)} پرسنل</span>
          </div>
          <div className="grid grid-cols-1 gap-3 p-4 md:grid-cols-2 xl:grid-cols-3">
            {staffRows.map((person) => (
              <article key={person.id} className="space-y-3 rounded-xl border border-[#3D4050] bg-[#2B2D39] p-4">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <h4 className="truncate text-sm font-bold text-[#F4F3F8]">{person.full_name}</h4>
                    <p className="mt-1 text-xs text-[#85869A]" dir="ltr">{formatPosition(person.position_code)}</p>
                  </div>
                  <span className="shrink-0 rounded-lg border border-[#3D4050] bg-[#343644] px-2 py-1 text-[10px] font-semibold text-[#B9B8C8]">
                    {STAFF_STATUS_LABELS[person.status]}
                  </span>
                </div>
                <dl className="space-y-2 border-t border-[#3D4050] pt-3 text-xs">
                  <div className="flex items-center justify-between gap-3"><dt className="text-[#85869A]">تلفن ثابت</dt><dd className="text-left text-[#B9B8C8]" dir="ltr">{person.phone || '—'}</dd></div>
                  <div className="flex items-center justify-between gap-3"><dt className="text-[#85869A]">تلفن همراه</dt><dd className="text-left text-[#B9B8C8]" dir="ltr">{person.mobile || '—'}</dd></div>
                  <div className="flex items-center justify-between gap-3"><dt className="text-[#85869A]">تاریخ شروع</dt><dd className="text-[#B9B8C8]">{formatApiDate(person.start_date)}</dd></div>
                  <div className="flex items-center justify-between gap-3"><dt className="text-[#85869A]">تاریخ پایان</dt><dd className="text-[#B9B8C8]">{formatApiDate(person.end_date)}</dd></div>
                </dl>
                {person.notes && <p className="border-t border-[#3D4050] pt-3 text-xs leading-6 text-[#85869A]">{person.notes}</p>}
              </article>
            ))}
            {!loading && !staffError && staffRows.length === 0 && (
              <div className="col-span-full py-8 text-center text-sm text-[#85869A]">پرسنلی برای این جست‌وجو یا فیلتر پیدا نشد.</div>
            )}
            {loading && <div className="col-span-full py-8 text-center text-sm text-[#85869A]">در حال دریافت فهرست پرسنل…</div>}
          </div>
        </section>
      )}

      <div className="flex flex-col gap-3 rounded-xl border border-[#3D4050] bg-[#242631] px-4 py-3 text-xs sm:flex-row sm:items-center sm:justify-between">
        <span className="text-[#85869A]">صفحه {toPersianDigits(page)} · پزشکان و کارکنان بر اساس مجوزهای مستقل نمایش داده می‌شوند.</span>
        <div className="flex items-center gap-2">
          <button type="button" disabled={loading || page <= 1} onClick={() => setPage((value) => Math.max(1, value - 1))} className="inline-flex h-9 items-center gap-1 rounded-lg border border-[#3D4050] px-3 text-[#B9B8C8] disabled:cursor-not-allowed disabled:opacity-40">
            <ChevronRight size={14} /> قبلی
          </button>
          <button type="button" disabled={loading || !hasNextPage} onClick={() => setPage((value) => value + 1)} className="inline-flex h-9 items-center gap-1 rounded-lg border border-[#3D4050] px-3 text-[#B9B8C8] disabled:cursor-not-allowed disabled:opacity-40">
            بعدی <ChevronLeft size={14} />
          </button>
        </div>
      </div>

      <p className="px-1 text-[11px] leading-6 text-[#85869A]">
        پروفایل پزشکان و کارکنان عملیاتی در APIهای جداگانه مدیریت می‌شوند. اطلاعات حقوق، بانکی، کد ملی،
        شیفت و حساب‌های کاربری در این صفحه نمایش داده نمی‌شود؛ عملیات ایجاد و ویرایش نیز هنوز متصل نیست.
      </p>
    </div>
  );
};
