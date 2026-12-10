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

module.exports = { hasTrustedRendererOrigin, isTrustedRendererUrl, desktopLogoutHeaders };
