const test = require('node:test');
const assert = require('node:assert/strict');

const { hasTrustedRendererOrigin, isTrustedRendererUrl, desktopLogoutHeaders, sameRuntimeOrigin, localApiRedirect, trustedProxyHeaders } = require('./request-origin.cjs');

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


test('only the configured origin may receive the live desktop session', () => {
  const initial = {mode:'client',apiBaseUrl:'https://clinic.example'};
  assert.equal(sameRuntimeOrigin(initial,{...initial}),true);
  assert.equal(sameRuntimeOrigin(initial,{mode:'client',apiBaseUrl:'https://other.example'}),false);
  assert.equal(sameRuntimeOrigin(initial,{mode:'host',apiBaseUrl:initial.apiBaseUrl}),false);
  assert.equal(sameRuntimeOrigin(null,initial),false);
});

test('API redirects cannot escape the configured upstream and local API route', () => {
  const upstream = new URL('https://clinic.example');
  assert.equal(localApiRedirect('/api/v1/patients/',upstream,localOrigin),localOrigin+'/api/v1/patients/');
  for (const location of ['https://other.example/api/', '//other.example/api/', '/login/', 'https://name:password@clinic.example/api/']) {
    assert.equal(localApiRedirect(location,upstream,localOrigin),null);
  }
});

test('proxy discards untrusted forwarding and hop-by-hop headers', () => {
  const upstream = new URL('https://clinic.example');
  const headers = trustedProxyHeaders({
    host:'wrong.example',origin:'http://127.0.0.1:123',referer:'wrong',
    'x-forwarded-host':'wrong.example','x-forwarded-for':'192.0.2.1','x-forwarded-proto':'http',
    forwarded:'for=192.0.2.1','x-real-ip':'192.0.2.1',connection:'x-untrusted',
    'x-untrusted':'discard',cookie:'sessionid=synthetic',
  },upstream);
  assert.deepEqual(headers,{origin:upstream.origin,referer:upstream.origin+'/',cookie:'sessionid=synthetic',host:upstream.host,'x-forwarded-proto':'https'});
});


test('a different private CA pin requires a fresh desktop process', () => {
  const initial = {mode:'client',apiBaseUrl:'https://clinic.example',caSha256:'a'.repeat(64)};
  assert.equal(sameRuntimeOrigin(initial,{...initial}),true);
  assert.equal(sameRuntimeOrigin(initial,{...initial,caSha256:'b'.repeat(64)}),false);
  assert.equal(sameRuntimeOrigin(initial,{mode:initial.mode,apiBaseUrl:initial.apiBaseUrl}),false);
});


test('device credential change or disappearance cannot carry the prior session to a new device identity', () => {
  const initial = {mode:'client',apiBaseUrl:'https://clinic.example',caSha256:'a'.repeat(64),deviceFingerprint:'b'.repeat(64)};
  assert.equal(sameRuntimeOrigin(initial,{...initial}),true);
  assert.equal(sameRuntimeOrigin(initial,{...initial,deviceFingerprint:'c'.repeat(64)}),false);
  assert.equal(sameRuntimeOrigin(initial,{...initial,deviceFingerprint:null}),false);
});
