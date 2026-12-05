import test, { afterEach } from 'node:test';
import assert from 'node:assert/strict';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { ApiError } from '../../api/client';
import { toApiRequestFailure } from '../../api/requestState';
import { ApiRequestState } from './ApiRequestState';

afterEach(cleanup);

test('maps API authorization, conflict and validation responses to distinct states', () => {
  assert.deepEqual(toApiRequestFailure(new ApiError(403, { message: 'دسترسی ندارید' }, 'fallback'), 'fallback'), {
    status: 'forbidden',
    message: 'دسترسی ندارید',
  });
  assert.equal(toApiRequestFailure(new ApiError(409, {}, 'conflict fallback'), 'fallback').status, 'conflict');
  assert.equal(toApiRequestFailure(new ApiError(422, {}, 'validation fallback'), 'fallback').status, 'validation');
});

test('maps network and unexpected failures to a retryable error state', () => {
  assert.deepEqual(toApiRequestFailure(new Error('network down'), 'fallback'), {
    status: 'error',
    message: 'network down',
  });
  assert.deepEqual(toApiRequestFailure('unknown', 'fallback'), {
    status: 'error',
    message: 'fallback',
  });
});

test('renders loading and empty states with accessible status roles', () => {
  const { rerender } = render(<ApiRequestState status="loading" />);
  assert.ok(screen.getByRole('status').textContent?.includes('در حال دریافت'));
  rerender(<ApiRequestState status="empty" emptyMessage="فهرست خالی است" />);
  assert.equal(screen.getByRole('status').textContent, 'فهرست خالی است');
});

test('renders forbidden, conflict and validation as alerts without retry controls', () => {
  const { rerender } = render(<ApiRequestState status="forbidden" message="ممنوع" onRetry={() => assert.fail('must not retry')} />);
  assert.equal(screen.getByRole('alert').textContent, 'ممنوع');
  assert.equal(screen.queryByRole('button'), null);

  rerender(<ApiRequestState status="conflict" message="تعارض" onRetry={() => assert.fail('must not retry')} />);
  assert.equal(screen.getByRole('alert').textContent, 'تعارض');
  rerender(<ApiRequestState status="validation" message="ورودی نامعتبر" />);
  assert.equal(screen.getByRole('alert').textContent, 'ورودی نامعتبر');
});

test('offers explicit retry only for retryable errors', () => {
  let retries = 0;
  render(<ApiRequestState status="error" message="خطای شبکه" onRetry={() => { retries += 1; }} />);
  fireEvent.click(screen.getByRole('button', { name: /تلاش مجدد/ }));
  assert.equal(retries, 1);
});

test('renders no block for idle and success states', () => {
  const { rerender, container } = render(<ApiRequestState status="idle" />);
  assert.equal(container.firstChild, null);
  rerender(<ApiRequestState status="success" />);
  assert.equal(container.firstChild, null);
});
