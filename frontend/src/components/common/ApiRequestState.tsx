import React from 'react';
import { AlertCircle, Loader2, RefreshCw } from 'lucide-react';
import type { ApiRequestStatus } from '../../api/requestState';

type Props = {
  status: ApiRequestStatus;
  message?: string;
  emptyMessage?: string;
  onRetry?: () => void;
  retryLabel?: string;
};

const defaultMessages: Partial<Record<ApiRequestStatus, string>> = {
  loading: 'در حال دریافت اطلاعات...',
  empty: 'اطلاعاتی برای نمایش وجود ندارد.',
  error: 'دریافت اطلاعات ناموفق بود.',
  forbidden: 'برای مشاهده این اطلاعات مجوز کافی ندارید.',
  conflict: 'اطلاعات در این فاصله تغییر کرده است؛ وضعیت را بازبینی کنید.',
  validation: 'اطلاعات ارسالی معتبر نیست.',
};

export const ApiRequestState: React.FC<Props> = ({
  status,
  message,
  emptyMessage,
  onRetry,
  retryLabel = 'تلاش مجدد',
}) => {
  if (status === 'idle' || status === 'success') return null;

  if (status === 'loading') {
    return (
      <div role="status" aria-live="polite" className="flex items-center justify-center gap-2 rounded-lg border border-[#3D4050] bg-[#242631] p-4 text-xs text-[#A6A7B8]">
        <Loader2 className="animate-spin" size={16} />
        <span>{message || defaultMessages.loading}</span>
      </div>
    );
  }

  if (status === 'empty') {
    return (
      <div role="status" className="rounded-lg border border-[#3D4050] bg-[#242631] p-4 text-center text-xs text-[#85869A]">
        {message || emptyMessage || defaultMessages.empty}
      </div>
    );
  }

  const isForbidden = status === 'forbidden';
  const isConflict = status === 'conflict';
  const isValidation = status === 'validation';
  const tone = isForbidden
    ? 'border-amber-400/30 bg-amber-400/10 text-amber-100'
    : isConflict || isValidation
      ? 'border-amber-400/30 bg-amber-400/10 text-amber-100'
      : 'border-rose-400/30 bg-rose-400/10 text-rose-200';

  return (
    <div role="alert" className={`flex items-center gap-2 rounded-lg border p-3 text-xs ${tone}`}>
      <AlertCircle size={16} className="shrink-0" />
      <span>{message || defaultMessages[status]}</span>
      {status === 'error' && onRetry && (
        <button type="button" onClick={onRetry} className="mr-auto inline-flex shrink-0 items-center gap-1 underline">
          <RefreshCw size={13} />
          {retryLabel}
        </button>
      )}
    </div>
  );
};
