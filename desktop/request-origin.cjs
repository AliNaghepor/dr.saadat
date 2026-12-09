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

module.exports = { hasTrustedRendererOrigin, isTrustedRendererUrl };
