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
    message: 'fallback',
  });
  assert.deepEqual(toApiRequestFailure('unknown', 'fallback'), {
    status: 'error',
    message: 'fallback',
  });
});


test('exposes all safe field-validation details instead of the generic backend message', () => {
  const error = new ApiError(400, {
    code: 'VALIDATION_ERROR', message: 'Request validation failed.',
    details: [
      {field: 'password', code: 'invalid', message: 'این رمز عبور بسیار رایج است.'},
      {field: 'password', code: 'invalid', message: 'رمز شما کلا عدد است'},
      {field: 'first_name', code: 'required', message: 'This field is required.'},
    ],
  }, 'fallback');
  const failure = toApiRequestFailure(error, 'fallback');
  assert.equal(failure.status, 'validation');
  assert.match(failure.message, /رمز عبور: این رمز عبور بسیار رایج است/);
  assert.match(failure.message, /رمز عبور: رمز شما کلا عدد است/);
  assert.match(failure.message, /نام: تکمیل این فیلد الزامی است/);
});

test('server exceptions do not leak raw response text', () => {
  const error = new ApiError(500, {message: 'secret database connection string'}, 'raw error');
  assert.doesNotMatch(error.message, /secret|raw error/);
});

test('shows only allowlisted appointment conflict guidance from an HTTP 409', () => {
  const message = 'پزشک در این بازه نوبت دیگری دارد. ساعت دیگری انتخاب کنید.';
  const error = new ApiError(409, {
    code: 'CONFLICT',
    details: [
      { field: null, code: 'appointment_doctor_slot_taken', message },
      { field: null, code: 'unexpected', message: 'do not expose this text' },
    ],
  }, 'fallback');
  assert.deepEqual(toApiRequestFailure(error, 'fallback'), { status: 'conflict', message });
});

test('explains signed-license rejection and connection failures without exposing raw output', () => {
  const license = new ApiError(403, {
    code: 'LICENSE_REQUIRED',
    details: [{ field: null, code: 'binding_mismatch', message: 'raw reason' }],
  }, 'fallback');
  assert.match(license.message, /Host دیگری/);
  assert.doesNotMatch(license.message, /raw reason/);
  const network = new ApiError(0, { code: 'NETWORK_UNAVAILABLE' }, 'fallback');
  assert.match(network.message, /ارتباط با Host/);
});
