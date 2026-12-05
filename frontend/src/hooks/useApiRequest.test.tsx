import test, { afterEach } from 'node:test';
import assert from 'node:assert/strict';
import { useEffect } from 'react';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { ApiError } from '../api/client';
import { classifyApiRequestFailure, useApiRequest } from './useApiRequest';

type HarnessProps = {
  request: () => Promise<string[]>;
  isEmpty?: (data: string[]) => boolean;
};

const RequestHarness = ({ request, isEmpty }: HarnessProps) => {
  const { state, execute, retry } = useApiRequest<string[]>({
    isEmpty,
    allowRetry: true,
  });

  useEffect(() => {
    void execute(request);
  }, [execute, request]);

  return (
    <section>
      <output data-testid="status">{state.status}</output>
      <output data-testid="data">{state.data?.join(',') ?? ''}</output>
      <output data-testid="error">{state.error?.message ?? ''}</output>
      <button type="button" disabled={!state.error?.retryable} onClick={() => void retry()}>
        retry
      </button>
    </section>
  );
};

afterEach(() => {
  cleanup();
});

test('classifies a successful empty collection as empty rather than an error', async () => {
  const request = async () => [];

  render(<RequestHarness request={request} isEmpty={data => data.length === 0} />);

  await waitFor(() => assert.equal(screen.getByTestId('status').textContent, 'empty'));
  assert.equal(screen.getByTestId('error').textContent, '');
});

test('maps forbidden, conflict and validation responses without enabling retry', () => {
  const forbidden = classifyApiRequestFailure(
    new ApiError(403, { code: 'PERMISSION_DENIED', message: 'اجازه دسترسی ندارید.' }, 'Forbidden'),
    true,
  );
  const conflict = classifyApiRequestFailure(
    new ApiError(409, { code: 'CONFLICT', message: 'تعارض در وضعیت داده.' }, 'Conflict'),
    true,
  );
  const validation = classifyApiRequestFailure(
    new ApiError(422, { code: 'INVALID', message: 'داده نامعتبر است.' }, 'Invalid'),
    true,
  );

  assert.equal(forbidden.status, 'forbidden');
  assert.equal(forbidden.error.retryable, false);
  assert.equal(conflict.status, 'conflict');
  assert.equal(conflict.error.retryable, false);
  assert.equal(validation.status, 'validation');
  assert.equal(validation.error.retryable, false);
});

test('allows an explicit manual retry for a transient read failure', async () => {
  let calls = 0;
  const request = async () => {
    calls += 1;
    if (calls === 1) throw new TypeError('ارتباط با سرور برقرار نشد');
    return ['پاسخ موفق'];
  };

  render(<RequestHarness request={request} />);

  await waitFor(() => assert.equal(screen.getByTestId('status').textContent, 'error'));
  assert.equal(screen.getByRole('button', { name: 'retry' }).hasAttribute('disabled'), false);

  fireEvent.click(screen.getByRole('button', { name: 'retry' }));

  await waitFor(() => assert.equal(screen.getByTestId('status').textContent, 'success'));
  assert.equal(screen.getByTestId('data').textContent, 'پاسخ موفق');
  assert.equal(calls, 2);
});

test('does not expose retry for transient server errors unless the caller opts in', () => {
  const failure = classifyApiRequestFailure(
    new ApiError(503, { code: 'UNAVAILABLE', message: 'سرویس موقتاً در دسترس نیست.' }, 'Unavailable'),
    false,
  );

  assert.equal(failure.status, 'error');
  assert.equal(failure.error.retryable, false);

  const optedIn = classifyApiRequestFailure(
    new ApiError(503, { code: 'UNAVAILABLE', message: 'سرویس موقتاً در دسترس نیست.' }, 'Unavailable'),
    true,
  );
  assert.equal(optedIn.error.retryable, true);
});
