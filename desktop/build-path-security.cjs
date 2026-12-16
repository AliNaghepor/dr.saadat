const fs = require('node:fs');
const path = require('node:path');

// Defense in depth for GHSA-c6wh-w8c3-cv3g while the packaging
// toolchain still resolves an affected glob version. This is not a
// replacement for upgrading that dependency.
function assertSafeBuildPaths(paths, resolveRealPath = fs.realpathSync) {
  for (const candidate of paths) {
    if (typeof candidate !== 'string' || !candidate.trim()) {
      throw new Error('Missing required build path');
    }
    const absolute = path.resolve(candidate);
    if (/[{}]/.test(absolute) || /[{}]/.test(resolveRealPath(absolute))) {
      throw new Error('Build paths must not contain braces, including resolved junction or symlink paths');
    }
  }
}

module.exports = { assertSafeBuildPaths };
