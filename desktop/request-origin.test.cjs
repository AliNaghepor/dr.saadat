const test = require('node:test');
const assert = require('node:assert/strict');

const { hasTrustedRendererOrigin, isTrustedRendererUrl, desktopLogoutHeaders } = require('./request-origin.cjs');

const localOrigin = 'http://127.0.0.1:43127';

test('allows navigation to the renderer loopback origin', () => {
  assert.equal(isTrustedRendererUrl(localOrigin + '/', localOrigin), true);
});

test('rejects navigation to local files and other loopback ports', () => {
  assert.equal(isTrustedRendererUrl('file:///untrusted.html', localOrigin), false);
  assert.equal(isTrustedRendererUrl('http://127.0.0.1:43128/', localOrigin), false);
});

test('rejects navigation to remote and malformed URLs or without a configured origin', () => {
  assert.equal(isTrustedRendererUrl('https://example.com/', localOrigin), false);
  assert.equal(isTrustedRendererUrl('not a URL', localOrigin), false);
  assert.equal(isTrustedRendererUrl(null, localOrigin), false);
  assert.equal(isTrustedRendererUrl(localOrigin + '/', undefined), false);
});

test('allows route fragments and requires the exact loopback authority', () => {
  assert.equal(isTrustedRendererUrl(localOrigin + '/#settings', localOrigin), true);
  assert.equal(isTrustedRendererUrl(localOrigin + '@example.com/', localOrigin), false);
});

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

test('desktop close forwards only the current valid Django cookies for logout', () => {
  const cookies = [
    { name: 'sessionid', value: 'a'.repeat(32) },
    { name: 'csrftoken', value: 'B'.repeat(32) },
    { name: 'unrelated', value: 'do-not-forward' },
  ];
  assert.deepEqual(desktopLogoutHeaders(cookies, localOrigin), {
    Origin: localOrigin,
    Cookie: 'sessionid=' + 'a'.repeat(32) + '; csrftoken=' + 'B'.repeat(32),
    'X-CSRFToken': 'B'.repeat(32),
  });
  assert.equal(desktopLogoutHeaders(cookies.slice(0, 1), localOrigin), null);
  assert.equal(desktopLogoutHeaders([...cookies, cookies[0]], localOrigin), null);
  assert.equal(desktopLogoutHeaders([{ name: 'sessionid', value: 'bad;cookie' }, cookies[1]], localOrigin), null);
});
