// Node 26 supports mock.module({ exports: ... }), but the pinned Node 22
// declarations predate that option. Extend the existing interface only;
// do not replace node:test declarations or change runtime behavior.
// https://nodejs.org/docs/latest-v26.x/api/test.html#mockmodulespecifier-options
// Remove this compatibility declaration when the pinned upstream types
// include the option. Do not combine exports with namedExports/defaultExport.
import 'node:test';

declare module 'node:test' {
  interface MockModuleOptions {
    exports?: object;
  }
}
