import test from 'node:test';
import assert from 'node:assert/strict';
import { ApiError } from './client';
import { toApiRequestFailure } from './requestState';

test('maps authorization, conflict and validation responses to distinct request states', () => {
  assert.deepEqual(toApiRequestFailure(new ApiError(403, { message: 'دسترسی ندارید' }, 'fallback'), 'fallback'), {
    status: 'forbidden',
    message: 'دسترسی ندارید',
  });
  assert.equal(toApiRequestFailure(new ApiError(409, {}, 'conflict fallback'), 'fallback').status, 'conflict');
  assert.equal(toApiRequestFailure(new ApiError(400, {}, 'validation fallback'), 'fallback').status, 'validation');
  assert.equal(toApiRequestFailure(new ApiError(422, {}, 'validation fallback'), 'fallback').status, 'validation');
});

test('maps unexpected failures to a retryable error state with a safe fallback', () => {
  assert.deepEqual(toApiRequestFailure(new Error('network down'), 'fallback'), {
    status: 'error',
    message: 'network down',
  });
  assert.deepEqual(toApiRequestFailure('unknown', 'fallback'), {
    status: 'error',
    message: 'fallback',
  });
});
