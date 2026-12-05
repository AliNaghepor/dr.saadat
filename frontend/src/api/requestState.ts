import { ApiError } from './client';

export type ApiRequestStatus =
  | 'idle'
  | 'loading'
  | 'success'
  | 'empty'
  | 'error'
  | 'forbidden'
  | 'conflict'
  | 'validation';

export type ApiRequestFailure = {
  status: Extract<ApiRequestStatus, 'error' | 'forbidden' | 'conflict' | 'validation'>;
  message: string;
};

export function toApiRequestFailure(cause: unknown, fallbackMessage: string): ApiRequestFailure {
  if (cause instanceof ApiError) {
    if (cause.status === 403) return { status: 'forbidden', message: cause.message || 'برای انجام این درخواست مجوز کافی ندارید.' };
    if (cause.status === 409) return { status: 'conflict', message: cause.message || 'وضعیت اطلاعات تغییر کرده است؛ اطلاعات را بازبینی کنید.' };
    if (cause.status === 400 || cause.status === 422) return { status: 'validation', message: cause.message || 'اطلاعات ارسالی معتبر نیست.' };
  }

  return {
    status: 'error',
    message: cause instanceof Error && cause.message ? cause.message : fallbackMessage,
  };
}
