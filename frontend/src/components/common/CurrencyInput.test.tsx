import test, { afterEach } from 'node:test';
import assert from 'node:assert/strict';
import { useState } from 'react';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { CurrencyInput } from './CurrencyInput';

afterEach(cleanup);

const amountInput = () => screen.getByRole<HTMLInputElement>('textbox', { name: 'Amount' });

test('normalizes pasted Persian and Arabic Rial digits but submits only raw digits', () => {
  const {container} = render(<form><label>Amount<CurrencyInput name="amount" required/></label></form>);
  const input = amountInput();
  fireEvent.change(input, { target: { value: '۱۲\u066c٣٤٥\u060c۶۷۸' } });
  assert.equal(input.value, '12,345,678');
  assert.equal(new window.FormData(container.querySelector('form')!).get('amount'), '12345678');
});

test('updates controlled raw amounts and keeps cursor by digit when editing within a value', () => {
  const seen: string[] = [];
  function Example() {
    const [digits, setDigits] = useState('12345');
    return <CurrencyInput aria-label="Amount" value={digits} onValueChange={next => { seen.push(next); setDigits(next); }}/>;
  }
  render(<Example/>);
  const input = amountInput();
  input.focus();
  fireEvent.change(input, { target: { value: '129,345', selectionStart: 3, selectionEnd: 3 } });
  assert.equal(input.value, '129,345');
  assert.equal(input.selectionStart, 3);
  assert.deepEqual(seen, ['129345']);
  input.setSelectionRange(4,4);
  fireEvent.keyDown(input, { key: 'Backspace' });
  assert.equal(input.value, '12,345');
  assert.equal(input.selectionStart, 2);
  assert.deepEqual(seen, ['129345', '12345']);
  fireEvent.keyDown(input, { key: 'Delete' });
  assert.equal(input.value, '1,245');
  assert.deepEqual(seen, ['129345', '12345', '1245']);
});

test('keeps required and integer bounds; rejects decimals, negative or scientific notation', () => {
  render(<CurrencyInput aria-label="Amount" required min={1} max={1000}/>);
  const input = amountInput();
  assert.equal(input.checkValidity(), false);
  fireEvent.change(input, { target: { value: '0' } });
  assert.equal(input.checkValidity(), false);
  fireEvent.change(input, { target: { value: '1001' } });
  assert.equal(input.checkValidity(), false);
  fireEvent.change(input, { target: { value: '1000' } });
  assert.equal(input.checkValidity(), true);
  for (const invalid of ['1.23', '۱\u066b۲۳', '-123', '1e3']) {
    fireEvent.change(input, { target: { value: invalid } });
    assert.equal(input.value, '1,000');
  }
});
