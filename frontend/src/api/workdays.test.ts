import test, { mock } from 'node:test';
import assert from 'node:assert/strict';

const calls: Array<{ path: string; options?: RequestInit }> = [];
let response: unknown = {};

mock.module('./client', {
  namedExports: {
    apiRequest: async (path: string, options?: RequestInit) => {
      calls.push({ path, options });
      return response;
    },
  },
});

const { workdaysApi } = await import('./workdays');

test('reads the current workday through the documented endpoint', async () => {
  calls.length = 0;
  response = { business_date: '2026-12-05', state: 'open' };

  const result = await workdaysApi.current();

  assert.equal(result.business_date, '2026-12-05');
  assert.deepEqual(calls, [{ path: 'api/v1/workdays/current/', options: undefined }]);
});

test('reads a historical workday using an encoded ISO date path', async () => {
  calls.length = 0;
  response = { business_date: '2026-12-04', state: 'closed' };

  await workdaysApi.byDate('2026-12-04');

  assert.equal(calls[0].path, 'api/v1/workdays/2026-12-04/');
});

test('closes the current workday with an empty strict payload by default', async () => {
  calls.length = 0;
  response = { business_date: '2026-12-05', state: 'closed', snapshot: { version: 1 } };

  await workdaysApi.close();

  assert.equal(calls[0].path, 'api/v1/workdays/close/');
  assert.equal(calls[0].options?.method, 'POST');
  assert.equal(calls[0].options?.body, '{}');
});

test('sends only the documented date and reason when reopening', async () => {
  calls.length = 0;
  response = { business_date: '2026-12-05', state: 'open', reason: 'اصلاح ثبت' };

  await workdaysApi.reopen({ business_date: '2026-12-05', reason: 'اصلاح ثبت' });

  assert.equal(calls[0].path, 'api/v1/workdays/reopen/');
  assert.equal(calls[0].options?.method, 'POST');
  assert.equal(calls[0].options?.body, JSON.stringify({
    business_date: '2026-12-05',
    reason: 'اصلاح ثبت',
  }));
});
