import React, { useEffect, useState } from 'react';
import { AlertCircle, ChevronLeft, ChevronRight, RefreshCw, Search, Users } from 'lucide-react';
import { staffApi, type ApiStaffMember, type ApiStaffStatus } from '../api/staff';
import { gregorianToJalali, toPersianDigits } from '../utils/jalali';

const PAGE_SIZE = 20;

const STATUS_LABELS: Record<ApiStaffStatus, string> = {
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
  const [rows, setRows] = useState<ApiStaffMember[]>([]);
  const [count, setCount] = useState(0);
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState<ApiStaffStatus | ''>('');
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [reloadVersion, setReloadVersion] = useState(0);

  useEffect(() => {
    let active = true;
    const loadStaff = async () => {
      setLoading(true);
      setError('');
      try {
        const response = await staffApi.list({
          q: search.trim() || undefined,
          status: status || undefined,
          page,
          page_size: PAGE_SIZE,
        });
        if (active) {
          setRows(response.results);
          setCount(response.count);
        }
      } catch (cause) {
        if (active) {
          setRows([]);
          setCount(0);
          setError(
            cause instanceof Error
              ? cause.message
              : 'دریافت فهرست پرسنل از سرور ناموفق بود.',
          );
        }
      } finally {
        if (active) setLoading(false);
      }
    };
    void loadStaff();
    return () => {
      active = false;
    };
  }, [search, status, page, reloadVersion]);

  const firstItem = count === 0 ? 0 : (page - 1) * PAGE_SIZE + 1;
  const lastItem = Math.min(page * PAGE_SIZE, count);

  return (
    <div className="space-y-4">
      <section className="rounded-2xl border border-[#3D4050] bg-[#242631] p-4 md:p-5">
        <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
          <div>
            <div className="flex items-center gap-2">
              <Users size={20} className="text-[#59A7F5]" />
              <h2 className="text-base font-bold text-[#F4F3F8]">فهرست پرسنل مطب</h2>
            </div>
            <p className="mt-1 text-xs leading-6 text-[#B9B8C8]">
              اطلاعات پایه کارکنان عملیاتی دریافت‌شده از سامانه مرکزی
            </p>
          </div>
          <div className="flex flex-col gap-2 sm:flex-row">
            <label className="relative block">
              <span className="sr-only">جست‌وجوی پرسنل</span>
              <Search size={15} className="absolute right-3 top-3 text-[#85869A]" />
              <input
                value={search}
                onChange={(event) => {
                  setSearch(event.target.value);
                  setPage(1);
                }}
                placeholder="نام، شماره تماس یا سمت"
                className="h-10 w-full rounded-xl border border-[#3D4050] bg-[#343644] pr-9 pl-3 text-xs text-[#F4F3F8] outline-none focus:border-[#59A7F5] sm:w-64"
              />
            </label>
            <label className="flex items-center gap-2 text-xs text-[#B9B8C8]">
              <span>وضعیت</span>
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
          </div>
        </div>
        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-[#30323E] pt-3 text-xs">
          <span className="rounded-lg border border-[#59A7F5]/30 bg-[#2B2D39] px-3 py-2 text-[#B9B8C8]">
            {loading ? 'در حال دریافت…' : toPersianDigits(count) + ' پرسنل'}
          </span>
          <span className="text-[#85869A]">
            این صفحه فقط‌خواندنی است؛ تغییر اطلاعات، شیفت‌ها و حقوق هنوز به این صفحه متصل نشده‌اند.
          </span>
        </div>
      </section>

      {error && (
        <div
          role="alert"
          className="flex flex-col gap-3 rounded-xl border border-[#EF5B6B]/40 bg-[#EF5B6B]/10 p-4 text-sm text-[#EF8B96] sm:flex-row sm:items-center sm:justify-between"
        >
          <div className="flex items-center gap-2">
            <AlertCircle size={18} />
            <span>دریافت اطلاعات پرسنل ناموفق بود: {error}</span>
          </div>
          <button
            type="button"
            onClick={() => setReloadVersion((value) => value + 1)}
            className="inline-flex h-9 items-center justify-center gap-2 rounded-lg bg-[#343644] px-3 text-xs font-bold text-[#F4F3F8]"
          >
            <RefreshCw size={14} />
            تلاش دوباره
          </button>
        </div>
      )}

      <section className="overflow-hidden rounded-2xl border border-[#3D4050] bg-[#242631]">
        <div className="border-b border-[#30323E] px-4 py-4">
          <h3 className="text-sm font-bold text-[#F4F3F8]">اطلاعات کارکنان</h3>
        </div>
        <div className="grid grid-cols-1 gap-3 p-4 md:grid-cols-2 xl:grid-cols-3">
          {rows.map((person) => (
            <article
              key={person.id}
              className="space-y-3 rounded-xl border border-[#3D4050] bg-[#2B2D39] p-4"
            >
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <h4 className="truncate text-sm font-bold text-[#F4F3F8]">{person.full_name}</h4>
                  <p className="mt-1 text-xs text-[#85869A]" dir="ltr">
                    {formatPosition(person.position_code)}
                  </p>
                </div>
                <span className="shrink-0 rounded-lg border border-[#3D4050] bg-[#343644] px-2 py-1 text-[10px] font-semibold text-[#B9B8C8]">
                  {STATUS_LABELS[person.status]}
                </span>
              </div>

              <dl className="space-y-2 border-t border-[#3D4050] pt-3 text-xs">
                <div className="flex items-center justify-between gap-3">
                  <dt className="text-[#85869A]">تلفن ثابت</dt>
                  <dd className="text-left text-[#B9B8C8]" dir="ltr">{person.phone || '—'}</dd>
                </div>
                <div className="flex items-center justify-between gap-3">
                  <dt className="text-[#85869A]">تلفن همراه</dt>
                  <dd className="text-left text-[#B9B8C8]" dir="ltr">{person.mobile || '—'}</dd>
                </div>
                <div className="flex items-center justify-between gap-3">
                  <dt className="text-[#85869A]">تاریخ شروع</dt>
                  <dd className="text-[#B9B8C8]">{formatApiDate(person.start_date)}</dd>
                </div>
                <div className="flex items-center justify-between gap-3">
                  <dt className="text-[#85869A]">تاریخ پایان</dt>
                  <dd className="text-[#B9B8C8]">{formatApiDate(person.end_date)}</dd>
                </div>
              </dl>

              {person.notes && (
                <p className="border-t border-[#3D4050] pt-3 text-xs leading-6 text-[#85869A]">
                  {person.notes}
                </p>
              )}
            </article>
          ))}
          {!loading && !error && rows.length === 0 && (
            <div className="col-span-full py-12 text-center text-sm text-[#85869A]">
              برای این جست‌وجو یا فیلتر، پرسنلی پیدا نشد.
            </div>
          )}
          {loading && (
            <div className="col-span-full py-12 text-center text-sm text-[#85869A]">
              در حال دریافت فهرست پرسنل از سرور…
            </div>
          )}
        </div>
        <div className="flex flex-col gap-3 border-t border-[#30323E] px-4 py-3 text-xs sm:flex-row sm:items-center sm:justify-between">
          <span className="text-[#85869A]">
            {toPersianDigits(firstItem)} تا {toPersianDigits(lastItem)} از {toPersianDigits(count)}
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={loading || page <= 1}
              onClick={() => setPage((value) => Math.max(1, value - 1))}
              className="inline-flex h-9 items-center gap-1 rounded-lg border border-[#3D4050] px-3 text-[#B9B8C8] disabled:cursor-not-allowed disabled:opacity-40"
            >
              <ChevronRight size={14} />
              قبلی
            </button>
            <span className="text-[#B9B8C8]">صفحه {toPersianDigits(page)}</span>
            <button
              type="button"
              disabled={loading || lastItem >= count}
              onClick={() => setPage((value) => value + 1)}
              className="inline-flex h-9 items-center gap-1 rounded-lg border border-[#3D4050] px-3 text-[#B9B8C8] disabled:cursor-not-allowed disabled:opacity-40"
            >
              بعدی
              <ChevronLeft size={14} />
            </button>
          </div>
        </div>
      </section>

      <p className="px-1 text-[11px] leading-6 text-[#85869A]">
        پروفایل پزشکان در API جداگانه مدیریت می‌شود و هنوز با فهرست کارکنان عملیاتی ادغام نشده است.
        اطلاعات حقوق، بانکی، کد ملی و شیفت در این پاسخ API وجود ندارد و در این صفحه نمایش داده نمی‌شود.
      </p>
    </div>
  );
};
