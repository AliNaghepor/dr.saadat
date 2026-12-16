import type { ComponentPropsWithoutRef } from 'react';
import { parseClockTime24 } from '../../utils/clockTime';
import { toEnglishDigits } from '../../utils/jalali';

type Props = Omit<ComponentPropsWithoutRef<'input'>, 'type' | 'value' | 'onChange' | 'step'> & {
  value: string;
  onValueChange: (value: string) => void;
};

export function TimeInput24({ value, onValueChange, onBlur, ...props }: Props) {
  return <input {...props} type="text" inputMode="numeric" autoComplete="off" dir="ltr"
    data-clock-24="" placeholder={props.placeholder ?? '۱۴:۳۰'} value={value}
    onChange={event => onValueChange(toEnglishDigits(event.currentTarget.value))}
    onBlur={event => {
      const canonical = parseClockTime24(event.currentTarget.value);
      if (canonical && canonical !== value) onValueChange(canonical);
      onBlur?.(event);
    }} />;
}
