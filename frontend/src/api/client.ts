export type ApiErrorPayload = {
  code?: string;
  message?: string;
  details?: unknown;
};


const FIELD_LABELS: Record<string, string> = {
  clinic_name: 'نام مطب', responsible_doctor_name: 'نام پزشک مسئول',
  first_name: 'نام', last_name: 'نام خانوادگی', username: 'نام کاربری',
  password: 'رمز عبور', new_password: 'رمز عبور جدید', old_password: 'رمز عبور فعلی',
  current_password: 'رمز عبور فعلی', password_confirmation: 'تکرار رمز عبور',
  national_id: 'کد ملی', alternate_identifier: 'شناسه جایگزین', birth_date: 'تاریخ تولد',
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
  UNSUPPORTED_MEDIA_TYPE: 'نوع فایل یا قالب اطلاعات ارسالی پشتیبانی نمی‌شود.',
  RATE_LIMITED: 'تعداد درخواست‌ها بیش از حد مجاز است؛ کمی بعد دوباره تلاش کنید.',
  SERVICE_UNAVAILABLE: 'سرویس موقتاً در دسترس نیست؛ اتصال به Host را بررسی کنید.',
  INTERNAL_ERROR: 'خطای داخلی سرویس؛ در صورت تکرار با پشتیبانی تماس بگیرید.',
  REQUEST_ERROR: 'درخواست انجام نشد؛ اطلاعات را بررسی کنید.',
  LICENSE_REQUIRED: 'مجوز نرم‌افزار معتبر نیست؛ وضعیت فعال‌سازی را بررسی کنید.',
  LICENSE_UNAVAILABLE: 'اعتبارسنجی مجوز در دسترس نیست؛ با پشتیبانی تماس بگیرید.',
  UNTRUSTED_RENDERER_ORIGIN: 'مبدأ درخواست معتبر نیست؛ برنامه را ببندید و دوباره باز کنید.',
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
    if (item.code === 'required') message = 'تکمیل این فیلد الزامی است.';
    if (item.code === 'blank') message = 'این فیلد نمی‌تواند خالی باشد.';
    if (item.code === 'null') message = 'این فیلد نمی‌تواند بدون مقدار باشد.';
    if (item.code === 'unique') message = 'این مقدار قبلاً ثبت شده است.';
    return [label ? label + ': ' + message : message];
  });
  return messages.length ? [...new Set(messages)].join('\n') : undefined;
}

function safeApiMessage(status: number, payload: ApiErrorPayload, fallback: string): string {
  if (status >= 500) return CODE_MESSAGES[payload.code || ''] || CODE_MESSAGES.INTERNAL_ERROR;
  if (status === 400 || status === 422) {
    const details = validationMessage(payload.details);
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

  const payload = await response.json() as T | { error?: ApiErrorPayload };
  if (!response.ok) {
    const envelope = payload as { error?: ApiErrorPayload };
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
  const response = await fetch(API_BASE_URL + '/' + normalizedPath, {
    ...options,
    method,
    headers,
    credentials: 'include',
  });
  return parseResponse<T>(response);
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
