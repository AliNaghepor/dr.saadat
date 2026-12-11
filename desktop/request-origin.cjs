const SAFE_METHODS = new Set(['GET', 'HEAD', 'OPTIONS']);

function isTrustedRendererUrl(url, localOrigin) {
  return typeof url === 'string' &&
    typeof localOrigin === 'string' &&
    localOrigin.length > 0 &&
    url.startsWith(localOrigin + '/');
}

function hasTrustedRendererOrigin(request, localOrigin) {
  const method = String(request.method || 'GET').toUpperCase();
  if (SAFE_METHODS.has(method)) return true;

  let expectedOrigin;
  try {
    expectedOrigin = new URL(localOrigin).origin;
  } catch {
    return false;
  }

  const originHeader = request.headers?.origin;
  if (typeof originHeader === 'string') {
    if (originHeader === 'null') return false;
    try {
      const parsedOrigin = new URL(originHeader);
      return parsedOrigin.origin === expectedOrigin && parsedOrigin.origin === originHeader;
    } catch {
      return false;
    }
  }

  const refererHeader = request.headers?.referer;
  if (typeof refererHeader !== 'string' || refererHeader.length === 0) return false;
  try {
    return new URL(refererHeader).origin === expectedOrigin;
  } catch {
    return false;
  }
}

// The Django database-session and CSRF cookies are the only credentials
// needed for best-effort logout of this particular desktop window.
function desktopLogoutHeaders(cookies, localOrigin) {
  const values = (name) => cookies.filter(cookie => cookie.name === name).map(cookie => cookie.value);
  const session = values('sessionid');
  const csrf = values('csrftoken');
  if (session.length !== 1 || csrf.length !== 1 ||
      !/^[a-z0-9]{32}$/.test(session[0]) || !/^[A-Za-z0-9]{32}$/.test(csrf[0])) {
    return null;
  }
  return {
    Origin: localOrigin,
    Cookie: 'sessionid=' + session[0] + '; csrftoken=' + csrf[0],
    'X-CSRFToken': csrf[0],
  };
}

// DNS may resolve the same configured hostname to a new address. Never
// silently move the current session to a different configured origin.
function sameRuntimeOrigin(initial, current) {
  return Boolean(initial && current && initial.apiBaseUrl &&
    initial.mode === current.mode && initial.apiBaseUrl === current.apiBaseUrl &&
    (initial.caSha256 ?? null) === (current.caSha256 ?? null) &&
    (initial.deviceFingerprint ?? null) === (current.deviceFingerprint ?? null));
}

function localApiRedirect(location, upstream, localOrigin) {
  if (typeof location !== 'string') return null;
  try {
    const target = new URL(location, upstream);
    if (target.origin !== upstream.origin || target.username || target.password ||
        !target.pathname.startsWith('/api/')) return null;
    return localOrigin + target.pathname + target.search + target.hash;
  } catch {
    return null;
  }
}

function trustedProxyHeaders(requestHeaders, upstream) {
  const headers = { ...requestHeaders };
  const connectionFields = String(headers.connection || '').toLowerCase().split(',').map(value => value.trim());
  for (const header of Object.keys(headers)) {
    if (connectionFields.includes(header) || header.startsWith('x-forwarded-') ||
        ['connection','host','keep-alive','proxy-authenticate','proxy-authorization','te','trailer','transfer-encoding','upgrade','forwarded','x-real-ip'].includes(header)) {
      delete headers[header];
    }
  }
  headers.host = upstream.host;
  headers.origin = upstream.origin;
  headers.referer = upstream.origin + '/';
  headers['x-forwarded-proto'] = upstream.protocol.slice(0, -1);
  return headers;
}

module.exports = { hasTrustedRendererOrigin, isTrustedRendererUrl, desktopLogoutHeaders, sameRuntimeOrigin, localApiRedirect, trustedProxyHeaders };
