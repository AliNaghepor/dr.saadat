import { formatApiError } from '../api/client';
import React, { useEffect, useState } from 'react';
import { AlertCircle, CalendarDays, Layers, ShieldCheck, UserRoundPlus, ChevronLeft, ChevronRight, RefreshCw, Search, Users } from 'lucide-react';
import { doctorsApi, type ApiDoctor } from '../api/doctors';
import { staffApi, type ApiStaffMember, type ApiStaffStatus } from '../api/staff';
import { useClinic } from '../context/ClinicContext';
import { useApiLicenseStatus } from '../components/auth/ApiLicenseActivation';
import { ApiStaffPayrollPage } from './ApiStaffPayrollPage';
import { UsersPanel } from './SettingsIdentityPanels';
import { gregorianToJalali, toPersianDigits } from '../utils/jalali';

const PAGE_SIZE = 20;

type StaffFormState = {
  id: string | null;
  full_name: string;
  phone: string;
  mobile: string;
  position_code: string;
  status: ApiStaffStatus;
  start_date: string;
  end_date: string;
  notes: string;
};

type DoctorFormState = {
  id: string | null;
  first_name: string;
  last_name: string;
  license_number: string;
  specialty: string;
  phone: string;
  email: string;
  notes: string;
  is_active: boolean;
};

const emptyStaffForm = (): StaffFormState => ({
  id: null, full_name: '', phone: '', mobile: '', position_code: '',
  status: 'active', start_date: '', end_date: '', notes: '',
});

const emptyDoctorForm = (): DoctorFormState => ({
  id: null, first_name: '', last_name: '', license_number: '',
  specialty: '', phone: '', email: '', notes: '', is_active: true,
});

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

export const ApiStaffDirectoryPage: React.FC<{doctorsOnly?: boolean; readOnly?: boolean}> = ({doctorsOnly=false,readOnly=false}) => {
  const { currentUser } = useClinic();
  const licenseStatus = useApiLicenseStatus();
  const licenseReadOnly = readOnly || licenseStatus?.read_only === true;
  const grants = currentUser?.apiPermissionCodes || [];
  const hasDirectory = !doctorsOnly && (grants.includes('staff.directory.view') || grants.includes('staff.directory.manage'));
  const hasDoctors = grants.includes('doctors.read') || grants.includes('workforce.manage');
  const canManageStaff = !licenseReadOnly && grants.includes('staff.directory.manage');
  const canPayroll = !doctorsOnly && currentUser?.role !== 'receptionist' && grants.some(code => ['payroll.compensation.view','payroll.period.manage','payroll.adjustment.manage','payroll.statement.view','payroll.advance.manage'].includes(code));
  const canShifts = !doctorsOnly && currentUser?.role !== 'receptionist' && grants.includes('staff.shift.view');
  const canUsers = !doctorsOnly && grants.includes('users.manage');
  const staffTabs = [
    { key:'shifts', label:'شیفت‌های کاری و حضور و غیاب', allowed:canShifts },
    { key:'directory', label:'فهرست پرسنل مطب', allowed:hasDirectory || hasDoctors },
    { key:'payroll', label:'حقوق و کارانه', allowed:canPayroll },
    { key:'users', label:'کاربران سیستم', allowed:canUsers },
  ] as const;
  const [selectedTab,setSelectedTab] = useState<(typeof staffTabs)[number]['key']>(()=>staffTabs.find(tab=>tab.allowed)?.key??'directory');
  const activeTab = doctorsOnly?'directory':staffTabs.find(tab=>tab.allowed&&tab.key===selectedTab)?.key??staffTabs.find(tab=>tab.allowed)?.key;
  const canReadStaff = activeTab==='directory' && hasDirectory;
  const canReadDoctors = activeTab==='directory' && hasDoctors;
  const includeInactiveDoctors = grants.includes('workforce.manage');
  const canManageDoctors = !licenseReadOnly && includeInactiveDoctors;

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
  const [staffEditor, setStaffEditor] = useState<StaffFormState | null>(null);
  const [doctorEditor, setDoctorEditor] = useState<DoctorFormState | null>(null);
  const [editorError, setEditorError] = useState('');
  const [savingEditor, setSavingEditor] = useState(false);

  const openNewStaff = () => {
    setEditorError('');
    setStaffEditor(emptyStaffForm());
  };

  const openEditStaff = (person: ApiStaffMember) => {
    setEditorError('');
    setStaffEditor({
      id: person.id,
      full_name: person.full_name,
      phone: person.phone,
      mobile: person.mobile,
      position_code: person.position_code,
      status: person.status,
      start_date: person.start_date || '',
      end_date: person.end_date || '',
      notes: person.notes,
    });
  };

  const saveStaff = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!staffEditor || !canManageStaff) return;
    setSavingEditor(true);
    setEditorError('');
    try {
      const payload = {
        full_name: staffEditor.full_name.trim(),
        phone: staffEditor.phone.trim(),
        mobile: staffEditor.mobile.trim(),
        position_code: staffEditor.position_code.trim(),
        status: staffEditor.status,
        start_date: staffEditor.start_date || null,
        end_date: staffEditor.end_date || null,
        notes: staffEditor.notes.trim(),
      };
      if (staffEditor.id) await staffApi.update(staffEditor.id, payload);
      else await staffApi.create(payload);
      setStaffEditor(null);
      setReloadVersion((value) => value + 1);
    } catch (cause) {
      setEditorError(formatApiError(cause, 'ذخیره اطلاعات پرسنل ناموفق بود.'));
    } finally {
      setSavingEditor(false);
    }
  };

  const openNewDoctor = () => {
    setEditorError('');
    setDoctorEditor(emptyDoctorForm());
  };

  const openEditDoctor = (doctor: ApiDoctor) => {
    setEditorError('');
    setDoctorEditor({
      id: doctor.id,
      first_name: doctor.first_name,
      last_name: doctor.last_name,
      license_number: doctor.license_number,
      specialty: doctor.specialty,
      phone: doctor.phone,
      email: doctor.email,
      notes: doctor.notes,
      is_active: doctor.is_active,
    });
  };

  const saveDoctor = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!doctorEditor || !canManageDoctors || savingEditor) return;
    if (!doctorEditor.first_name.trim() || !doctorEditor.last_name.trim()) {
      setEditorError('نام و نام خانوادگی پزشک را وارد کنید.');
      return;
    }
    setSavingEditor(true);
    setEditorError('');
    try {
      const payload = {
        first_name: doctorEditor.first_name.trim(),
        last_name: doctorEditor.last_name.trim(),
        license_number: doctorEditor.license_number.trim(),
        specialty: doctorEditor.specialty.trim(),
        phone: doctorEditor.phone.trim(),
        email: doctorEditor.email.trim(),
        notes: doctorEditor.notes.trim(),
        is_active: doctorEditor.is_active,
      };
      if (doctorEditor.id) await doctorsApi.update(doctorEditor.id, payload);
      else await doctorsApi.create(payload);
      setDoctorEditor(null);
      setReloadVersion((value) => value + 1);
    } catch (cause) {
      setEditorError(formatApiError(cause, 'ذخیره اطلاعات پزشک ناموفق بود.'));
    } finally {
      setSavingEditor(false);
    }
  };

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
            error: formatApiError(cause, 'دریافت فهرست پرسنل ناموفق بود.'),
          }))
        : Promise.resolve({ data: null, error: '' });

      const doctorRequest = canReadDoctors
        ? doctorsApi.list({
            q: search.trim() || undefined,
            page,
            page_size: PAGE_SIZE,
            include_inactive: includeInactiveDoctors,
          }).then((data) => ({ data, error: '' })).catch((cause: unknown) => ({
            data: null,
            error: formatApiError(cause, 'دریافت فهرست پزشکان ناموفق بود.'),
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
  }, [canReadStaff, canReadDoctors, includeInactiveDoctors, search, status, page, reloadVersion]);

  const totalCount = staffCount + doctorCount;
  const hasNextPage = (canReadStaff && page * PAGE_SIZE < staffCount)
    || (canReadDoctors && page * PAGE_SIZE < doctorCount);


  return (
    <div className="personnel-workspace space-y-4" dir="rtl">
      <header className="personnel-header">
        <div><p>خانه / پرسنل</p><h2><Users size={24} aria-hidden="true"/>{doctorsOnly ? 'فهرست پزشکان' : 'مدیریت پرسنل، دسترسی‌ها و شیفت‌ها'}</h2></div>
        {canManageStaff && !doctorsOnly && <button type="button" className="personnel-primary" onClick={()=>{setSelectedTab('directory');openNewStaff();}}><UserRoundPlus size={16} aria-hidden="true"/>تعریف پرسنل جدید</button>}
      </header>
      {!doctorsOnly && <nav aria-label="بخش‌های مدیریت پرسنل" className="personnel-tabs">
        {staffTabs.filter(tab=>tab.allowed).map(tab=>{const Icon=tab.key==='shifts'?CalendarDays:tab.key==='payroll'?Layers:tab.key==='users'?ShieldCheck:Users;return <button type="button" key={tab.key} aria-current={tab.key===activeTab?'page':undefined}
          onClick={()=>{setSelectedTab(tab.key);setStaffEditor(null);setDoctorEditor(null);}}><Icon size={16} aria-hidden="true"/>{tab.label}</button>;})}
      </nav>}
      {activeTab==='shifts' && <ApiStaffPayrollPage key="shifts" section="shifts"/>}
      {activeTab==='payroll' && <ApiStaffPayrollPage key="payroll" section="payroll"/>}
      {activeTab==='users' && <UsersPanel readOnly={licenseReadOnly} canAssign={grants.includes('roles.manage')} username={currentUser?.username||''} grants={grants}/>}
      {activeTab==='directory' && <>
      <section className="rounded-2xl border border-[#3D4050] bg-[#242631] p-4">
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
                placeholder={doctorsOnly?'جستجوی پزشک':'نام، شماره تماس، سمت یا تخصص'}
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
        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-[#30323E] pt-3 text-xs">
          <span className="rounded-lg border border-[#59A7F5]/30 bg-[#2B2D39] px-3 py-2 text-[#B9B8C8]">
            {loading ? 'در حال دریافت…' : toPersianDigits(totalCount) + ' رکورد'}
          </span>
          <span className="text-[#85869A]">
            {canManageDoctors || canManageStaff ? 'برای تغییر اطلاعات، ویرایش را در کارت مربوط انتخاب کنید.' : 'فقط مشاهده اطلاعات مجاز است.'}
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

      {doctorEditor && canManageDoctors && (
        <div>
          <form onSubmit={saveDoctor} aria-labelledby="doctor-editor-title" className="w-full space-y-4 rounded-2xl border border-[#3D4050] bg-[#242631] p-5">
            <h3 id="doctor-editor-title" className="text-base font-bold text-[#F4F3F8]">{doctorEditor.id ? 'ویرایش پروفایل پزشک' : 'تعریف پزشک جدید'}</h3>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <label className="space-y-1 text-xs text-[#B9B8C8]">نام<input required maxLength={100} value={doctorEditor.first_name} onChange={(event) => setDoctorEditor({ ...doctorEditor, first_name: event.target.value })} className="h-10 w-full rounded-lg border border-[#3D4050] bg-[#343644] px-3 text-[#F4F3F8]" /></label>
              <label className="space-y-1 text-xs text-[#B9B8C8]">نام خانوادگی<input required maxLength={100} value={doctorEditor.last_name} onChange={(event) => setDoctorEditor({ ...doctorEditor, last_name: event.target.value })} className="h-10 w-full rounded-lg border border-[#3D4050] bg-[#343644] px-3 text-[#F4F3F8]" /></label>
              <label className="space-y-1 text-xs text-[#B9B8C8]">شماره نظام / پروانه<input maxLength={64} value={doctorEditor.license_number} onChange={(event) => setDoctorEditor({ ...doctorEditor, license_number: event.target.value })} className="h-10 w-full rounded-lg border border-[#3D4050] bg-[#343644] px-3 text-[#F4F3F8]" /></label>
              <label className="space-y-1 text-xs text-[#B9B8C8]">تخصص<input maxLength={120} value={doctorEditor.specialty} onChange={(event) => setDoctorEditor({ ...doctorEditor, specialty: event.target.value })} className="h-10 w-full rounded-lg border border-[#3D4050] bg-[#343644] px-3 text-[#F4F3F8]" /></label>
              <label className="space-y-1 text-xs text-[#B9B8C8]">تلفن<input maxLength={20} value={doctorEditor.phone} onChange={(event) => setDoctorEditor({ ...doctorEditor, phone: event.target.value })} className="h-10 w-full rounded-lg border border-[#3D4050] bg-[#343644] px-3 text-[#F4F3F8]" /></label>
              <label className="space-y-1 text-xs text-[#B9B8C8]">ایمیل<input type="email" maxLength={254} value={doctorEditor.email} onChange={(event) => setDoctorEditor({ ...doctorEditor, email: event.target.value })} className="h-10 w-full rounded-lg border border-[#3D4050] bg-[#343644] px-3 text-[#F4F3F8]" /></label>
              <label className="flex items-center gap-2 text-xs text-[#B9B8C8] sm:col-span-2"><input type="checkbox" checked={doctorEditor.is_active} onChange={(event) => setDoctorEditor({ ...doctorEditor, is_active: event.target.checked })} /> پروفایل پزشک فعال باشد</label>
              <label className="space-y-1 text-xs text-[#B9B8C8] sm:col-span-2">یادداشت<textarea maxLength={5000} value={doctorEditor.notes} onChange={(event) => setDoctorEditor({ ...doctorEditor, notes: event.target.value })} rows={3} className="w-full rounded-lg border border-[#3D4050] bg-[#343644] p-3 text-[#F4F3F8]" /></label>
            </div>
            {editorError && <p role="alert" className="rounded-lg bg-[#EF5B6B]/10 p-3 text-xs text-[#EF8B96]">{editorError}</p>}
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setDoctorEditor(null)} className="rounded-lg border border-[#3D4050] px-4 py-2 text-xs text-[#B9B8C8]">انصراف</button>
              <button type="submit" disabled={savingEditor} className="rounded-lg bg-[#59A7F5] px-4 py-2 text-xs font-bold text-white disabled:opacity-50">{savingEditor ? 'در حال ذخیره…' : 'ذخیره پزشک'}</button>
            </div>
          </form>
        </div>
      )}
      {canReadDoctors && (
        <section className="overflow-hidden rounded-2xl border border-[#3D4050] bg-[#242631]">
          <div className="flex items-center justify-between border-b border-[#30323E] px-4 py-4">
            <h3 className="text-sm font-bold text-[#F4F3F8]">پروفایل پزشکان</h3>
            <div className="flex items-center gap-3">
              <span className="text-xs text-[#85869A]">{toPersianDigits(doctorCount)} پزشک</span>
              {canManageDoctors && <button type="button" onClick={openNewDoctor} className="rounded-lg bg-[#59A7F5] px-3 py-2 text-xs font-bold text-white">افزودن پزشک</button>}
            </div>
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
                {canManageDoctors && <button type="button" onClick={() => openEditDoctor(doctor)} className="w-full rounded-lg border border-[#3D4050] px-3 py-2 text-xs font-semibold text-[#B9B8C8]">ویرایش پروفایل پزشک</button>}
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
            <div className="flex items-center gap-3">
              <span className="text-xs text-[#85869A]">{toPersianDigits(staffCount)} پرسنل</span>

            </div>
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
                {canManageStaff && <button type="button" onClick={() => openEditStaff(person)} className="w-full rounded-lg border border-[#3D4050] px-3 py-2 text-xs font-semibold text-[#B9B8C8]">ویرایش اطلاعات پرسنل</button>}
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
        <span className="text-[#85869A]">صفحه {toPersianDigits(page)} · {doctorsOnly?'فهرست پزشکان مطب':'پزشکان و کارکنان بر اساس مجوزهای مستقل نمایش داده می‌شوند.'}</span>
        <div className="flex items-center gap-2">
          <button type="button" disabled={loading || page <= 1} onClick={() => setPage((value) => Math.max(1, value - 1))} className="inline-flex h-9 items-center gap-1 rounded-lg border border-[#3D4050] px-3 text-[#B9B8C8] disabled:cursor-not-allowed disabled:opacity-40">
            <ChevronRight size={14} /> قبلی
          </button>
          <button type="button" disabled={loading || !hasNextPage} onClick={() => setPage((value) => value + 1)} className="inline-flex h-9 items-center gap-1 rounded-lg border border-[#3D4050] px-3 text-[#B9B8C8] disabled:cursor-not-allowed disabled:opacity-40">
            بعدی <ChevronLeft size={14} />
          </button>
        </div>
      </div>



      {staffEditor && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4" role="presentation">
          <form onSubmit={saveStaff} role="dialog" aria-modal="true" aria-labelledby="staff-editor-title" className="max-h-[90vh] w-full max-w-2xl space-y-4 overflow-y-auto rounded-2xl border border-[#3D4050] bg-[#242631] p-5">
            <h3 id="staff-editor-title" className="text-base font-bold text-[#F4F3F8]">{staffEditor.id ? 'ویرایش پرسنل' : 'تعریف پرسنل جدید'}</h3>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <label className="space-y-1 text-xs text-[#B9B8C8]">نام و نام خانوادگی<input required maxLength={160} value={staffEditor.full_name} onChange={(event) => setStaffEditor({ ...staffEditor, full_name: event.target.value })} className="h-10 w-full rounded-lg border border-[#3D4050] bg-[#343644] px-3 text-[#F4F3F8]" /></label>
              <label className="space-y-1 text-xs text-[#B9B8C8]">کد سمت<input required maxLength={80} value={staffEditor.position_code} onChange={(event) => setStaffEditor({ ...staffEditor, position_code: event.target.value })} placeholder="مثلاً assistant" className="h-10 w-full rounded-lg border border-[#3D4050] bg-[#343644] px-3 text-[#F4F3F8]" /></label>
              <label className="space-y-1 text-xs text-[#B9B8C8]">تلفن ثابت<input maxLength={20} value={staffEditor.phone} onChange={(event) => setStaffEditor({ ...staffEditor, phone: event.target.value })} className="h-10 w-full rounded-lg border border-[#3D4050] bg-[#343644] px-3 text-[#F4F3F8]" /></label>
              <label className="space-y-1 text-xs text-[#B9B8C8]">تلفن همراه<input maxLength={20} value={staffEditor.mobile} onChange={(event) => setStaffEditor({ ...staffEditor, mobile: event.target.value })} className="h-10 w-full rounded-lg border border-[#3D4050] bg-[#343644] px-3 text-[#F4F3F8]" /></label>
              <label className="space-y-1 text-xs text-[#B9B8C8]">تاریخ شروع (میلادی)<input type="date" value={staffEditor.start_date} onChange={(event) => setStaffEditor({ ...staffEditor, start_date: event.target.value })} className="h-10 w-full rounded-lg border border-[#3D4050] bg-[#343644] px-3 text-[#F4F3F8]" /></label>
              <label className="space-y-1 text-xs text-[#B9B8C8]">تاریخ پایان (میلادی)<input type="date" value={staffEditor.end_date} onChange={(event) => setStaffEditor({ ...staffEditor, end_date: event.target.value })} className="h-10 w-full rounded-lg border border-[#3D4050] bg-[#343644] px-3 text-[#F4F3F8]" /></label>
              <label className="space-y-1 text-xs text-[#B9B8C8]">وضعیت<select value={staffEditor.status} onChange={(event) => setStaffEditor({ ...staffEditor, status: event.target.value as ApiStaffStatus })} className="h-10 w-full rounded-lg border border-[#3D4050] bg-[#343644] px-3 text-[#F4F3F8]"><option value="active">فعال</option><option value="inactive">غیرفعال</option><option value="on_leave">مرخصی</option><option value="terminated">پایان همکاری</option></select></label>
              <label className="space-y-1 text-xs text-[#B9B8C8] sm:col-span-2">یادداشت<textarea maxLength={5000} value={staffEditor.notes} onChange={(event) => setStaffEditor({ ...staffEditor, notes: event.target.value })} rows={3} className="w-full rounded-lg border border-[#3D4050] bg-[#343644] p-3 text-[#F4F3F8]" /></label>
            </div>
            {editorError && <p role="alert" className="rounded-lg bg-[#EF5B6B]/10 p-3 text-xs text-[#EF8B96]">{editorError}</p>}
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setStaffEditor(null)} className="rounded-lg border border-[#3D4050] px-4 py-2 text-xs text-[#B9B8C8]">انصراف</button>
              <button type="submit" disabled={savingEditor} className="rounded-lg bg-[#59A7F5] px-4 py-2 text-xs font-bold text-white disabled:opacity-50">{savingEditor ? 'در حال ذخیره…' : 'ذخیره پرسنل'}</button>
            </div>
          </form>
        </div>
      )}



      </>}
    </div>
  );
};
