const test = require('node:test');
const assert = require('node:assert/strict');
const { assertSafeBuildPaths } = require('./build-path-security.cjs');

test('accepts ordinary existing build paths', () => {
  assert.doesNotThrow(() => assertSafeBuildPaths([__dirname, process.cwd()]));
});

test('rejects brace-containing input paths', () => {
  for (const candidate of ['build{1,2}', 'build{1}', 'build}']) {
    assert.throws(() => assertSafeBuildPaths([candidate], value => value), /must not contain braces/);
  }
});

test('rejects brace-containing resolved paths even with a safe alias', () => {
  assert.throws(() => assertSafeBuildPaths(['safe-alias'], () => '/real{1,2}/build'), /must not contain braces/);
});

test('fails closed on missing or inaccessible paths', () => {
  assert.throws(() => assertSafeBuildPaths(['']), /Missing required build path/);
  assert.throws(() => assertSafeBuildPaths(['missing'], () => { throw new Error('unavailable'); }), /unavailable/);
});
