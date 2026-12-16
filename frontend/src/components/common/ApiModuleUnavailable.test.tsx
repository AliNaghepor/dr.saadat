import test, { afterEach } from 'node:test';
import assert from 'node:assert/strict';
import { cleanup, render, screen } from '@testing-library/react';
import { ApiModuleUnavailable } from './ApiModuleUnavailable';

afterEach(cleanup);

test('clearly blocks unsupported modules without rendering clinic data', () => {
  render(<ApiModuleUnavailable moduleName="انبار" />);
  assert.ok(screen.getByRole('alert').textContent?.includes('انبار هنوز به API متصل نشده است'));
  assert.ok(screen.getByRole('alert').textContent?.includes('هیچ داده‌ای'));
});
