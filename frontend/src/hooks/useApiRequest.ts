import { useCallback, useRef, useState } from 'react';
import { ApiError } from '../api/client';

export type ApiRequestFailureStatus = 'error' | 'forbidden' | 'conflict' | 'validation';

export interface ApiRequestFailure {
  message: string;
  status: number | null;
  code: string;
  details: unknown;
  retryable: boolean;
}

export type ApiRequestState<T> =
  | { status: 'idle' | 'loading'; data: T | null; error: null }
  | { status: 'success' | 'empty'; data: T; error: null }
  | { status: ApiRequestFailureStatus; data: T | null; error: ApiRequestFailure };

export interface UseApiRequestOptions<T> {
  initialData?: T | null;
  isEmpty?: (data: T) => boolean;
  /** Opt in only for safe, idempotent read requests. Mutations must leave this false. */
  allowRetry?: boolean;
}

export interface UseApiRequestResult<T> {
  state: ApiRequestState<T>;
  execute: (request: () => Promise<T>) => Promise<T | null>;
  retry: () => Promise<T | null>;
  reset: () => void;
}

export function classifyApiRequestFailure(
  cause: unknown,
  allowRetry = false,
): { status: ApiRequestFailureStatus; error: ApiRequestFailure } {
  if (cause instanceof ApiError) {
    const status: ApiRequestFailureStatus = cause.status === 403
      ? 'forbidden'
      : cause.status === 409
        ? 'conflict'
        : cause.status === 400 || cause.status === 422
          ? 'validation'
          : 'error';
    const retryable = allowRetry && (
      cause.status === 408
      || cause.status === 429
      || cause.status >= 500
    );

    return {
      status,
      error: {
        message: cause.message || 'درخواست ناموفق بود.',
        status: cause.status,
        code: cause.code,
        details: cause.details,
        retryable,
      },
    };
  }

  return {
    status: 'error',
    error: {
      message: cause instanceof Error && cause.message
        ? cause.message
        : 'ارتباط با سرویس ناموفق بود.',
      status: null,
      code: 'REQUEST_FAILED',
      details: null,
      retryable: allowRetry && cause instanceof TypeError,
    },
  };
}

/**
 * Shared lifecycle for asynchronous API reads.
 * Retry is manual and opt-in; callers must never enable it for mutations.
 */
export function useApiRequest<T>(
  options: UseApiRequestOptions<T> = {},
): UseApiRequestResult<T> {
  const initialDataRef = useRef<T | null>(options.initialData ?? null);
  const isEmptyRef = useRef(options.isEmpty);
  const allowRetryRef = useRef(options.allowRetry ?? false);
  const requestRef = useRef<(() => Promise<T>) | null>(null);
  const requestSequenceRef = useRef(0);

  isEmptyRef.current = options.isEmpty;
  allowRetryRef.current = options.allowRetry ?? false;

  const [state, setState] = useState<ApiRequestState<T>>({
    status: 'idle',
    data: initialDataRef.current,
    error: null,
  });

  const execute = useCallback(async (request: () => Promise<T>): Promise<T | null> => {
    requestRef.current = request;
    const sequence = ++requestSequenceRef.current;
    setState(current => ({ status: 'loading', data: current.data, error: null }));

    try {
      const data = await request();
      if (sequence !== requestSequenceRef.current) return null;

      setState({
        status: isEmptyRef.current?.(data) ? 'empty' : 'success',
        data,
        error: null,
      });
      return data;
    } catch (cause) {
      if (sequence !== requestSequenceRef.current) return null;

      const failure = classifyApiRequestFailure(cause, allowRetryRef.current);
      setState(current => ({
        status: failure.status,
        data: current.data,
        error: failure.error,
      }));
      return null;
    }
  }, []);

  const retry = useCallback((): Promise<T | null> => {
    const request = requestRef.current;
    if (!state.error?.retryable || !request) return Promise.resolve(null);
    return execute(request);
  }, [execute, state]);

  const reset = useCallback(() => {
    requestSequenceRef.current += 1;
    requestRef.current = null;
    setState({
      status: 'idle',
      data: initialDataRef.current,
      error: null,
    });
  }, []);

  return { state, execute, retry, reset };
}
