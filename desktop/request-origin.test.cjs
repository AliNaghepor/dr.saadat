const test = require('node:test');
const assert = require('node:assert/strict');

const { hasTrustedRendererOrigin } = require('./request-origin.cjs');

const localOrigin = 'http://127.0.0.1:43127';

test('allows safe read methods without browser origin headers', () => {
  assert.equal(hasTrustedRendererOrigin({ method: 'GET', headers: {} }, localOrigin), true);
  assert.equal(hasTrustedRendererOrigin({ method: 'HEAD', headers: {} }, localOrigin), true);
});

test('allows state-changing requests from the exact renderer origin', () => {
  for (const method of ['POST', 'PUT', 'PATCH', 'DELETE']) {
    assert.equal(
      hasTrustedRendererOrigin({ method, headers: { origin: localOrigin } }, localOrigin),
      true,
    );
  }
});

test('rejects state-changing requests from an external origin', () => {
  assert.equal(
    hasTrustedRendererOrigin(
      { method: 'POST', headers: { origin: 'https://attacker.example' } },
      localOrigin,
    ),
    false,
  );
});

test('rejects opaque, malformed, and non-canonical Origin values', () => {
  for (const origin of ['null', 'not a URL', localOrigin + '/unexpected-path']) {
    assert.equal(
      hasTrustedRendererOrigin({ method: 'POST', headers: { origin } }, localOrigin),
      false,
    );
  }
});

test('uses a same-origin Referer only when Origin is absent', () => {
  assert.equal(
    hasTrustedRendererOrigin(
      { method: 'POST', headers: { referer: localOrigin + '/patients' } },
      localOrigin,
    ),
    true,
  );
  assert.equal(
    hasTrustedRendererOrigin(
      { method: 'POST', headers: { referer: 'https://attacker.example/form' } },
      localOrigin,
    ),
    false,
  );
});

test('fails closed when a mutation has neither Origin nor Referer', () => {
  assert.equal(hasTrustedRendererOrigin({ method: 'POST', headers: {} }, localOrigin), false);
});

test('fails closed when the configured renderer origin is invalid', () => {
  assert.equal(hasTrustedRendererOrigin({ method: 'POST', headers: { origin: localOrigin } }, 'not a URL'), false);
});
