import { useState, type ComponentPropsWithoutRef, type KeyboardEvent } from 'react';

// Group for display only. All callers and native form submissions receive plain ASCII digits.
const separator = /[,\u060c\u066c\s]/g;
const normalize = (value: string) => value
  .replace(/[\u06f0-\u06f9]/g, digit => String(digit.charCodeAt(0) - 0x06f0))
  .replace(/[\u0660-\u0669]/g, digit => String(digit.charCodeAt(0) - 0x0660))
  .replace(separator, '');
const group = (value: string) => value.replace(/\B(?=(\d{3})+(?!\d))/g, ',');
const digitPosition = (value: string, digits: number) => {
  if (digits <= 0) return 0;
  let index = 0;
  for (; index < value.length && digits > 0; index++) {
    if (value[index] !== ',') digits--;
  }
  return index;
};

type Props = Omit<ComponentPropsWithoutRef<'input'>, 'type' | 'inputMode' | 'value' | 'defaultValue' | 'onChange' | 'onKeyDown' | 'min' | 'max' | 'step'> & {
  value?: string;
  defaultValue?: string;
  onValueChange?: (digits: string) => void;
  min?: number;
  max?: number;
};

export function CurrencyInput({ value, defaultValue = '', name, onValueChange, disabled, form, min = 0, max = Number.MAX_SAFE_INTEGER, ...props }: Props) {
  const [uncontrolled, setUncontrolled] = useState(defaultValue);
  const raw = normalize(value ?? uncontrolled);
  const display = group(raw);
  const validate = (input: HTMLInputElement, digits: string) => {
    const number = Number(digits);
    input.setCustomValidity(digits !== '' && (!Number.isSafeInteger(number) || number < min || number > max)
      ? 'مبلغ واردشده خارج از محدودهٔ مجاز است.' : '');
  };
  const publish = (input: HTMLInputElement, digits: string, offset: number) => {
    const next = group(digits);
    input.value = next;
    const caret = digitPosition(next, offset);
    input.setSelectionRange(caret, caret);
    validate(input, digits);
    if (digits !== raw) {
      if (value === undefined) setUncontrolled(digits);
      onValueChange?.(digits);
    }
  };
  const handleKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    const input = event.currentTarget;
    const start = input.selectionStart;
    if (props.readOnly || start == null || start !== input.selectionEnd || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    if (event.key === 'Backspace' && display[start - 1] === ',') {
      event.preventDefault();
      const digits = normalize(display.slice(0, start)).length;
      publish(input, raw.slice(0, digits - 1) + raw.slice(digits), digits - 1);
    } else if (event.key === 'Delete' && display[start] === ',') {
      event.preventDefault();
      const digits = normalize(display.slice(0, start)).length;
      publish(input, raw.slice(0, digits) + raw.slice(digits + 1), digits);
    }
  };

  return <>
    <input {...props} type="text" inputMode="numeric" dir="ltr" form={form} disabled={disabled}
      value={display} ref={input => { if (input) validate(input, raw); }} onKeyDown={handleKeyDown}
      onChange={event => {
        const input = event.currentTarget;
        const candidate = normalize(input.value);
        const offset = normalize(input.value.slice(0, input.selectionStart ?? input.value.length)).length;
        if (!/^\d*$/.test(candidate)) {
          // Reject the whole invalid edit, never turn a decimal or minus amount into a new number.
          input.value = display;
          const previousOffset = digitPosition(display, Math.min(offset, raw.length));
          input.setSelectionRange(previousOffset, previousOffset);
          return;
        }
        publish(input, candidate, offset);
      }}/>
    {name && <input type="hidden" name={name} form={form} disabled={disabled} value={raw}/>}
  </>;
}
