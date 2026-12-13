export type ApiErrorPayload = {
  code?: string;
  message?: string;
  details?: unknown;
};


const FIELD_LABELS: Record<string, string> = {
  logo:'لوگوی مطب',issued_on:'تاریخ صدور',expires_at:'پایان اعتبار',franchise_percent:'فرانشیز',cap_amount_rial:'سقف تعهد',
  label:'عنوان گزینه', value:'شناسه گزینه', sort_order:'ترتیب نمایش',
  role_ids:'نقش‌ها', permission_ids:'مجوزها', phone:'تلفن', contact_person:'مسئول تماس',
  license_number:'شماره نظام پزشکی', specialty:'تخصص', notation:'شماره‌گذاری دندان',
  clinic_name: 'نام مطب', responsible_doctor_name: 'نام پزشک مسئول',
  first_name: 'نام', last_name: 'نام خانوادگی', username: 'نام کاربری',
  password: 'رمز عبور', new_password: 'رمز عبور جدید', old_password: 'رمز عبور فعلی',
  current_password: 'رمز عبور فعلی', password_confirmation: 'تکرار رمز عبور',
  national_id: 'کد ملی', alternate_identifier: 'شناسه جایگزین', birth_date: 'تاریخ تولد',
  birth_date_jalali: 'تاریخ تولد شمسی', gender: 'جنسیت', marital_status: 'وضعیت تأهل',
  occupation: 'شغل', education: 'تحصیلات', referral_source: 'نحوه آشنایی', father_name: 'نام پدر',
  primary_doctor_id: 'پزشک معالج', organization_id: 'سازمان',
  mobile: 'تلفن همراه', phone_number: 'شماره تماس', landline: 'تلفن ثابت', address: 'نشانی',
  patient: 'بیمار', patient_id: 'بیمار', doctor: 'پزشک', doctor_id: 'پزشک',
  amount: 'مبلغ', total_amount: 'مبلغ کل', paid_amount: 'مبلغ پرداختی',
  discount: 'تخفیف', discount_amount: 'مبلغ تخفیف', payment_channel: 'روش پرداخت',
  payment_channel_id: 'روش پرداخت', date: 'تاریخ', start_at: 'زمان شروع',
  end_at: 'زمان پایان', starts_at: 'زمان شروع', ends_at: 'زمان پایان',
  appointment_date: 'تاریخ نوبت', reason: 'دلیل', notes: 'توضیحات',
  name: 'نام', code: 'کد', email: 'ایمیل', quantity: 'تعداد', insurer: 'بیمه‌گر',
  insurer_id: 'بیمه‌گر', insurance: 'بیمه', tariff: 'تعرفه', service: 'خدمت',
  status: 'وضعیت', title: 'عنوان', role: 'نقش', roles: 'نقش‌ها',
};
const CODE_MESSAGES: Record<string, string> = {
  VALIDATION_ERROR: 'اطلاعات واردشده معتبر نیست؛ فیلدهای فرم را بررسی کنید.',
  REQUEST_PARSE_ERROR: 'ساختار اطلاعات ارسالی معتبر نیست. فرم را دوباره بررسی کنید.',
  AUTHENTICATION_REQUIRED: 'نشست ورود معتبر نیست؛ دوباره وارد برنامه شوید.',
  AUTHENTICATION_FAILED: 'نام کاربری یا رمز عبور معتبر نیست.',
  PERMISSION_DENIED: 'برای انجام این عملیات مجوز کافی ندارید.',
  RESOURCE_NOT_FOUND: 'اطلاعات درخواستی یافت نشد؛ فهرست را به‌روز کنید.',
  METHOD_NOT_ALLOWED: 'این عملیات در نسخه فعلی سرویس پشتیبانی نمی‌شود.',
  NOT_ACCEPTABLE: 'قالب پاسخ سرویس پشتیبانی نمی‌شود.',
  CONFLICT: 'اطلاعات یا وضعیت عملیات تغییر کرده است؛ اطلاعات را دوباره بررسی کنید.',
  LICENSE_READ_ONLY: 'اعتبار آفلاین پایان یافته است؛ فقط مشاهده اطلاعات مجاز است.',
  UNSUPPORTED_MEDIA_TYPE: 'نوع فایل یا قالب اطلاعات ارسالی پشتیبانی نمی‌شود.',
  RATE_LIMITED: 'تعداد درخواست‌ها بیش از حد مجاز است؛ کمی بعد دوباره تلاش کنید.',
  SERVICE_UNAVAILABLE: 'سرویس موقتاً در دسترس نیست؛ اتصال به Host را بررسی کنید.',
  INTERNAL_ERROR: 'خطای داخلی سرویس؛ در صورت تکرار با پشتیبانی تماس بگیرید.',
  REQUEST_ERROR: 'درخواست انجام نشد؛ اطلاعات را بررسی کنید.',
  LICENSE_REQUIRED: 'مجوز نرم‌افزار معتبر نیست؛ وضعیت فعال‌سازی را بررسی کنید.',
  LICENSE_UNAVAILABLE: 'اعتبارسنجی مجوز در دسترس نیست؛ با پشتیبانی تماس بگیرید.',
  UNTRUSTED_RENDERER_ORIGIN: 'مبدأ درخواست معتبر نیست؛ برنامه را ببندید و دوباره باز کنید.',
  API_NOT_CONFIGURED: 'آدرس میزبان هنوز تنظیم نشده است.',
  API_CONFIGURATION_INVALID: 'تنظیمات اتصال معتبر نیست؛ با مسئول نصب تماس بگیرید.',
  API_RESTART_REQUIRED: 'آدرس Host تغییر کرده است؛ برنامه را ببندید و دوباره وارد شوید.',
  API_TLS_INVALID: 'گواهی HTTPS میزبان معتبر نیست؛ مسئول شبکه باید آن را بررسی کند.',
  API_REDIRECT_REFUSED: 'تغییر مقصد سرویس مطب مجاز نیست.',
  API_UNAVAILABLE: 'ارتباط با Host برقرار نشد؛ وضعیت شبکه و سرویس را بررسی کنید.',
  NETWORK_UNAVAILABLE: 'ارتباط با Host برقرار نشد. اتصال شبکه و سرویس مطب را بررسی کنید.',
  INVALID_RESPONSE: 'پاسخ سرویس معتبر نیست؛ برنامه را به‌روز کنید یا با پشتیبانی تماس بگیرید.',
};

const LICENSE_REASONS: Record<string, string> = {
  activation_authority_unavailable: 'مجوز فعال‌سازی روی Host آماده نشده است؛ با مسئول نصب تماس بگیرید.',
  activation_authorization_required: 'کد مجوز فعال‌سازی Host نامعتبر است؛ کد Activation را دوباره بررسی کنید.',
  invalid_artifact_type: 'فایل لایسنس باید در قالب JSON باشد.',
  invalid_artifact_size: 'محتوای فایل لایسنس خالی یا بیش از حد مجاز است.',
  invalid_artifact: 'ساختار فایل لایسنس معتبر نیست؛ فایل اصلی صادرکننده را وارد کنید.',
  invalid_json: 'ساختار JSON فایل لایسنس نامعتبر است؛ محتوای فایل اصلی را وارد کنید.',
  duplicate_json_key: 'فایل لایسنس دارای فیلد تکراری است؛ نسخه اصلی را دریافت کنید.',
  invalid_envelope: 'ساختار فایل امضاشده معتبر نیست.',
  unsupported_algorithm: 'الگوریتم امضای لایسنس پشتیبانی نمی‌شود.',
  unsupported_schema: 'نسخه قالب لایسنس پشتیبانی نمی‌شود.',
  unknown_or_invalid_key: 'کلید صادرکننده لایسنس مورد اعتماد این نصب نیست.',
  invalid_signature_encoding: 'قالب امضای فایل لایسنس نامعتبر است.',
  invalid_signature: 'امضای لایسنس معتبر نیست؛ فایل را از فروشنده دریافت کنید.',
  binding_mismatch: 'این لایسنس متعلق به Host دیگری است؛ شناسه نصب را به فروشنده بدهید.',
  invalid_time_window: 'بازه زمانی لایسنس معتبر نیست.',
  offline_window_too_long: 'بازه اعتبار آفلاین بیشتر از مدت مجاز است.',
  not_yet_valid: 'زمان شروع اعتبار لایسنس هنوز نرسیده است؛ تاریخ سیستم را بررسی کنید.',
  expired: 'اعتبار لایسنس پایان یافته است.',
  offline_window_expired: 'اعتبار آفلاین پایان یافته است؛ مجوز تمدید را دریافت کنید.',
  license_revoked: 'این لایسنس ابطال شده است؛ با فروشنده تماس بگیرید.',
  stale_renewal: 'مجوز تمدید قدیمی است؛ نسخه جدید را دریافت کنید.',
  license_id_conflict: 'شناسه لایسنس با سوابق ثبت‌شده سازگار نیست.',
  revocation_snapshot_required: 'فهرست امضاشده ابطال‌ها باید ابتدا روی Host ثبت شود.',
  revocation_outside_validity: 'اعتبار فهرست ابطال‌ها معتبر نیست؛ نسخه به‌روز را دریافت کنید.',
  stale_revocation_snapshot: 'نسخه فهرست ابطال‌ها قدیمی است.',
  revocation_version_conflict: 'نسخه فهرست ابطال‌ها با سوابق Host سازگار نیست.',
  revocation_entries_removed: 'فهرست ابطال‌ها با سوابق قبلی سازگار نیست.',
  clock_rollback: 'زمان سیستم با سوابق لایسنس سازگار نیست؛ تاریخ سیستم را بررسی کنید.',
  anchor_missing_or_corrupt: 'فایل محافظت‌شده لایسنس در دسترس نیست؛ با پشتیبانی تماس بگیرید.',
  anchor_state_mismatch: 'وضعیت لایسنس و پایگاه داده سازگار نیست؛ به بازیابی مجاز نیاز است.',
  missing_or_corrupt_state: 'وضعیت لایسنس نامعتبر است؛ با پشتیبانی تماس بگیرید.',
  license_storage_unavailable: 'ذخیره‌سازی لایسنس در دسترس نیست؛ سرویس Host را بررسی کنید.',
};
const VALIDATION_TRANSLATIONS: Record<string, string> = {
  'You cannot grant permissions that you do not hold.': 'نمی‌توانید دسترسی‌ای را واگذار کنید که خودتان ندارید.',
  'Every assigned permission must exist and be active.': 'تمام مجوزهای انتخاب‌شده باید فعال و معتبر باشند.',
  'Every assigned role must exist and be active.': 'تمام نقش‌های انتخاب‌شده باید فعال و معتبر باشند.',
  'The current password is incorrect.': 'رمز عبور فعلی صحیح نیست.',
  'The new password must be different from the current password.': 'رمز جدید باید با رمز فعلی متفاوت باشد.',
  'This password is too common.': 'رمز عبور بسیار رایج است؛ رمز دیگری انتخاب کنید.',
  'This password is entirely numeric.': 'رمز عبور نباید کاملاً عددی باشد.',
  'Enter a valid email address.': 'نشانی ایمیل معتبر وارد کنید.',
  'Enter a valid date.': 'تاریخ معتبر وارد کنید.',
  'A valid integer is required.': 'عدد صحیح وارد کنید.',
  'A valid number is required.': 'عدد معتبر وارد کنید.',
  'Unknown field.': 'این فیلد پشتیبانی نمی‌شود.',
  'Calendar package exceeds the 5 MiB limit.': 'حجم بسته تقویم نباید بیشتر از ۵ مگابایت باشد.',
  'Uncompressed calendar package exceeds 5 MiB.': 'حجم محتوای استخراج‌شده بسته بیش از ۵ مگابایت است.',
  'Uploaded calendar package is not a valid ZIP archive.': 'فایل بسته تقویم باید یک ZIP معتبر باشد.',
  'Calendar package signature is invalid.': 'امضای دیجیتال بسته تقویم معتبر نیست؛ بسته معتبر را از صادرکننده دریافت کنید.',
  'Calendar package signature is not valid Base64.': 'قالب امضای دیجیتال بسته معتبر نیست.',
  'Calendar package signature has an invalid length.': 'طول امضای دیجیتال بسته معتبر نیست.',
  'Calendar day data checksum does not match the manifest.': 'محتوای روزهای تقویم با مشخصات امضاشده بسته تطابق ندارد.',
  'This calendar package version is already installed.': 'این نسخه بسته تقویم قبلاً نصب شده است.',
  'A calendar package cannot downgrade the active version.': 'نصب نسخه قدیمی‌تر از بسته فعال مجاز نیست.',
  'Calendar package conflicts with an installed version.': 'این بسته با نسخه نصب‌شده تعارض دارد.',
  'Closed days cannot include working or break times.': 'برای روز تعطیل نمی‌توان ساعت کار یا استراحت تعیین کرد.',
  'Working days require start_time earlier than end_time.': 'زمان شروع کار باید قبل از زمان پایان کار باشد.',
  'Both break_start and break_end must be provided together.': 'زمان شروع و پایان استراحت باید با هم مشخص شوند.',
  'The break must be fully inside working hours.': 'زمان استراحت باید کاملاً در بازه ساعات کاری باشد.',
  'Provide exactly seven weekday entries.': 'برنامه باید شامل هر هفت روز هفته باشد.',
  'Provide exactly one entry for every weekday (0-6).': 'هر روز هفته فقط یک بار در برنامه قابل ثبت است.',
};

function validationMessage(details: unknown): string | undefined {
  if (!Array.isArray(details)) return undefined;
  const messages = details.slice(0, 20).flatMap((detail: unknown) => {
    if (!detail || typeof detail !== 'object') return [];
    const item = detail as { field?: unknown; code?: unknown; message?: unknown };
    if (typeof item.message !== 'string' || !item.message.trim()) return [];
    const field = typeof item.field === 'string' ? item.field : '';
    const leaf = field.split('.').at(-1)?.replace(/\[\d+\]$/g, '') || '';
    const label = Object.hasOwn(FIELD_LABELS, leaf) ? FIELD_LABELS[leaf] : field;
    // Only the server's validation details (not exception text, headers,
    // submitted values, or raw HTTP bodies) are eligible for display.
    let message = item.message.trim().slice(0, 500);
    if (Object.hasOwn(VALIDATION_TRANSLATIONS, message)) message = VALIDATION_TRANSLATIONS[message];
    const lengthRule = /^Ensure this field has (at least|no more than) (\d+) characters\.?$/.exec(message);
    if (lengthRule) message = 'تعداد نویسه‌ها باید ' + (lengthRule[1] === 'at least' ? 'حداقل ' : 'حداکثر ') + lengthRule[2] + ' باشد.';
    if (item.code === 'password_too_similar') message = 'رمز عبور به مشخصات حساب شباهت زیادی دارد.';
    if (item.code === 'password_too_short') message = 'رمز عبور کوتاه است. حداقل ۸ نویسه وارد کنید.';
    if (item.code === 'required') message = 'تکمیل این فیلد الزامی است.';
    if (item.code === 'blank') message = 'این فیلد نمی‌تواند خالی باشد.';
    if (item.code === 'null') message = 'این فیلد نمی‌تواند بدون مقدار باشد.';
    if (item.code === 'unique') message = 'این مقدار قبلاً ثبت شده است.';
    return [label ? label + ': ' + message : message];
  });
  return messages.length ? [...new Set(messages)].join('\n') : undefined;
}

function safeApiMessage(status: number, payload: ApiErrorPayload, fallback: string): string {
  if ((payload.code === 'LICENSE_REQUIRED' || payload.code === 'LICENSE_UNAVAILABLE') && Array.isArray(payload.details)) {
    const reason = payload.details.find((entry: unknown) =>
      entry !== null && typeof entry === 'object' && 'code' in entry && typeof entry.code === 'string'
    )?.code;
    if (typeof reason === 'string' && Object.hasOwn(LICENSE_REASONS, reason)) return LICENSE_REASONS[reason];
  }
  if (status === 503 && payload.code === 'SERVICE_UNAVAILABLE' && Array.isArray(payload.details) &&
      payload.details.some(item=>item && typeof item === 'object' && item.code === 'calendar_signing_key_unconfigured')) {
    return 'کلید عمومی مورد اعتماد بسته تقویم روی سرور تنظیم نشده است؛ مسئول نصب باید آن را پیکربندی کند.';
  }
  if (status >= 500) return payload.code && Object.hasOwn(CODE_MESSAGES, payload.code) ? CODE_MESSAGES[payload.code] : CODE_MESSAGES.INTERNAL_ERROR;
  if (status === 403 && payload.code === 'PERMISSION_DENIED' && Array.isArray(payload.details)) {
    const allowed = new Set(['delegation_scope','system_account','target_scope','own_roles','own_password_reset','protected_manager_role','own_role_policy','last_manager','administration_access_changed']);
    const details = validationMessage(payload.details.filter(item=>item && typeof item === 'object' && typeof item.code === 'string' && allowed.has(item.code)));
    if (details) return details;
  }
  if (status === 400 || status === 422) {
    const details = validationMessage(payload.details);
    if (details) return details;
  }
  if (status === 409 && payload.code === 'CONFLICT' && Array.isArray(payload.details)) {
    const publicConflictReasons = new Set([
      'tariff_version_status_changed', 'tariff_version_inactive_insurer', 'tariff_version_active_conflict',
      'appointment_official_holiday',
      'appointment_crosses_midnight', 'appointment_doctor_slot_taken', 'appointment_patient_slot_taken',
      'appointment_workday_closed',
    ]);
    const details = validationMessage(payload.details.filter(item =>
      item && typeof item === 'object' && typeof item.code === 'string' && publicConflictReasons.has(item.code)));
    if (details) return details;
  }
  if (payload.code && Object.hasOwn(CODE_MESSAGES, payload.code)) return CODE_MESSAGES[payload.code];
  // Retain explicit Persian messages from trusted, structured API envelopes.
  if (typeof payload.message === 'string' && /[\u0600-\u06FF]/.test(payload.message)) return payload.message.slice(0, 500);
  if (status === 400 || status === 422) return CODE_MESSAGES.VALIDATION_ERROR;
  if (status === 401) return CODE_MESSAGES.AUTHENTICATION_FAILED;
  if (status === 403) return CODE_MESSAGES.PERMISSION_DENIED;
  if (status === 404) return CODE_MESSAGES.RESOURCE_NOT_FOUND;
  if (status === 409) return CODE_MESSAGES.CONFLICT;
  if (status === 429) return CODE_MESSAGES.RATE_LIMITED;
  return fallback;
}

export function formatApiError(error: unknown, fallback: string): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof TypeError) return 'ارتباط با سرویس برقرار نشد؛ اتصال به Host را بررسی کنید.';
  return fallback;
}

// Backend denial, not renderer state, determines whether licensed access ends.
export const LICENSE_ACCESS_DENIED_EVENT = 'clinic:license-access-denied';
const CONNECTION_ERRORS = new Set(['NETWORK_UNAVAILABLE','API_UNAVAILABLE','API_NOT_CONFIGURED','API_CONFIGURATION_INVALID','API_RESTART_REQUIRED','API_TLS_INVALID','API_REDIRECT_REFUSED']);
function signalConnectionFailure(code: string) {
  if (typeof window !== 'undefined') window.dispatchEvent(new CustomEvent('clinic:host-unavailable', { detail: code }));
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: unknown;

  constructor(status: number, payload: ApiErrorPayload, fallbackMessage: string) {
    super(safeApiMessage(status, payload, fallbackMessage));
    this.name = 'ApiError';
    this.status = status;
    this.code = payload.code || 'API_ERROR';
    this.details = payload.details;
  }
}

const API_BASE_URL = (import.meta.env?.VITE_API_BASE_URL || '').replace(/\/$/, '');
let csrfToken: string | null = null;
let csrfRequest: Promise<string> | null = null;

type RequestOptions = Omit<RequestInit, 'body'> & {
  body?: BodyInit | null;
};

function isUnsafeMethod(method: string): boolean {
  return !['GET', 'HEAD', 'OPTIONS', 'TRACE'].includes(method.toUpperCase());
}

async function parseResponse<T>(response: Response): Promise<T> {
  if (response.status === 204) return undefined as T;

  const contentType = response.headers.get('content-type') || '';
  if (!contentType.includes('application/json')) {
    if (!response.ok) {
      throw new ApiError(response.status, {}, 'درخواست ناموفق بود؛ اتصال و وضعیت سرویس را بررسی کنید.');
    }
    return undefined as T;
  }

  let payload: T | { error?: ApiErrorPayload };
  try { payload = await response.json() as T | { error?: ApiErrorPayload }; }
  catch { throw new ApiError(response.status, { code: 'INVALID_RESPONSE' }, 'پاسخ سرویس معتبر نیست.'); }
  if (!response.ok) {
    const envelope = payload && typeof payload === 'object' ? payload as { error?: ApiErrorPayload } : {};
    if ((response.status === 403 || response.status === 503) &&
        (envelope.error?.code === 'LICENSE_REQUIRED' ||
         envelope.error?.code === 'LICENSE_UNAVAILABLE')) {
      window.dispatchEvent(new Event(LICENSE_ACCESS_DENIED_EVENT));
    }
    throw new ApiError(
      response.status,
      envelope.error || {},
      'درخواست ناموفق بود؛ اطلاعات را بررسی کنید.',
    );
  }
  return payload as T;
}

async function send<T>(path: string, options: RequestOptions): Promise<T> {
  const method = (options.method || 'GET').toUpperCase();
  const headers = new Headers(options.headers);
  headers.set('Accept', 'application/json');

  if (options.body != null && !(options.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  if (isUnsafeMethod(method) && csrfToken) headers.set('X-CSRFToken', csrfToken);

  const normalizedPath = path.replace(/^\/+/, '');
  let response: Response;
  try {
    response = await fetch(API_BASE_URL + '/' + normalizedPath, {
      ...options,
      method,
      headers,
      credentials: 'include',
      redirect: 'error',
    });
  } catch (cause) {
    if (cause instanceof Error && cause.name === 'AbortError') throw cause;
    signalConnectionFailure('NETWORK_UNAVAILABLE');
    throw new ApiError(0, { code: 'NETWORK_UNAVAILABLE' }, 'ارتباط با Host برقرار نشد.');
  }
  try {
    return await parseResponse<T>(response);
  } catch (cause) {
    if (cause instanceof ApiError && CONNECTION_ERRORS.has(cause.code)) signalConnectionFailure(cause.code);
    throw cause;
  }
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const method = (options.method || 'GET').toUpperCase();
  if (isUnsafeMethod(method) && !csrfToken && path !== 'api/v1/auth/csrf/') {
    await obtainCsrfToken();
  }
  return send<T>(path, options);
}

export async function obtainCsrfToken(): Promise<string> {
  if (csrfToken) return csrfToken;
  if (!csrfRequest) {
    csrfRequest = send<{ csrf_token: string }>('api/v1/auth/csrf/', {}).then((response) => {
      csrfToken = response.csrf_token;
      return csrfToken;
    }).finally(() => {
      csrfRequest = null;
    });
  }
  return csrfRequest;
}

export function updateCsrfToken(token: string): void {
  csrfToken = token;
}

export function clearCsrfToken(): void {
  csrfToken = null;
  csrfRequest = null;
}
