export type ApiErrorPayload = {
  code?: string;
  message?: string;
  details?: unknown;
};

// Backend denial, not renderer state, determines whether licensed access ends.
export const LICENSE_ACCESS_DENIED_EVENT = 'clinic:license-access-denied';

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: unknown;

  constructor(status: number, payload: ApiErrorPayload, fallbackMessage: string) {
    super(payload.message || fallbackMessage);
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
    const text = await response.text();
    if (!response.ok) {
      throw new ApiError(response.status, {}, text || response.statusText || 'درخواست ناموفق بود.');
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
      response.statusText || 'درخواست ناموفق بود.',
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
