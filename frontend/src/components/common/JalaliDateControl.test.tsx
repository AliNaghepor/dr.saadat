import test, { afterEach } from 'node:test';
import assert from 'node:assert/strict';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { JalaliDateControl } from './JalaliDateControl';
import { jalaliDateIso, jalaliDateLabel } from '../../utils/jalaliDateIso';

afterEach(cleanup);

test('round-trips an appointment date at the Jalali New Year', () => {
  assert.equal(jalaliDateLabel('2026-03-21'), '1405/01/01');
  assert.equal(jalaliDateIso('۱۴۰۵/۰۱/۰۱'), '2026-03-21');
});

test('allows an in-range Shamsi day, excludes earlier days, and restores focus', () => {
  const changes: string[] = [];
  render(<JalaliDateControl label="از تاریخ" value="2026-03-22" min="2026-03-22" onChange={v => changes.push(v)}/>);
  const picker = screen.getByRole('button', { name: /^از تاریخ/ });
  fireEvent.click(picker);
  const outOfRange = screen.getByRole('button', { name: '۱۴۰۵/۰۱/۰۱' }) as HTMLButtonElement;
  assert.ok(outOfRange.disabled);
  fireEvent.click(screen.getByRole('button', { name: '۱۴۰۵/۰۱/۰۳' }));
  assert.deepEqual(changes, ['2026-03-23']);
  assert.equal(document.activeElement, picker);
});
