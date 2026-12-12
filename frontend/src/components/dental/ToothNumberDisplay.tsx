import React from 'react';
import { toEnglishDigits, toPersianDigits } from '../../utils/jalali';
import type { ToothNumberDisplay as ToothNumberDisplayMode } from '../../types';
import { formatPalmerCode, getPalmerToothPosition } from '../../utils/toothNotation';

interface Props {
  toothNumber: string | number;
  notation?: ToothNumberDisplayMode;
  className?: string;
  compact?: boolean;
}

const quadrantNames = {
  'upper-right': 'بالا راست', 'upper-left': 'بالا چپ',
  'lower-left': 'پایین چپ', 'lower-right': 'پایین راست',
};

export const ToothNumberDisplay: React.FC<Props> = ({
  toothNumber, notation = 'fdi', className = '', compact = false,
}) => {
  const code = toEnglishDigits(String(toothNumber)).trim();
  const number = /^\d{2}$/.test(code) ? Number(code) : NaN;
  const position = getPalmerToothPosition(number);
  if (!position) return <span className={className}>—</span>;
  if (notation === 'palmer') {
    const palmer = formatPalmerCode(number, toPersianDigits);
    const label = number >= 51 ? 'ABCDE'[position.position-1] : toPersianDigits(position.position);
    return <bdi dir="ltr"
      className={`inline-grid place-items-center whitespace-nowrap align-middle font-semibold leading-none tabular-nums ${compact ? 'text-xs' : ''} ${className}`}
      title={`Palmer ${position.quadrant} ${label} · FDI ${number}`}
      aria-label={`پالمر ${label}، ${quadrantNames[position.quadrant]}`}>
      <span className="sr-only">{palmer}</span>
      <span aria-hidden="true" data-quadrant={position.quadrant} data-label={label}
        className={`grid h-[1.12em] w-[1.16em] place-items-center border-solid border-current before:content-[attr(data-label)] ${position.quadrant.startsWith('upper') ? 'border-b-[max(1px,0.095em)] pb-[0.08em]' : 'border-t-[max(1px,0.095em)] pt-[0.08em]'} ${position.quadrant.endsWith('right') ? 'border-r-[max(1px,0.095em)]' : 'border-l-[max(1px,0.095em)]'}`}/>
    </bdi>;
  }
  return <bdi dir="ltr" className={`whitespace-nowrap tabular-nums ${className}`} title={`FDI ${number}`}>{toPersianDigits(number)}</bdi>;
};

export function ToothNumberList({toothNumbers, notation}: {
  toothNumbers: readonly (string | number)[];
  notation?: ToothNumberDisplayMode;
}) {
  const codes = [...new Set(toothNumbers.map(value=>toEnglishDigits(String(value)).trim()))];
  return codes.length ? <span className="inline-flex flex-wrap items-center gap-x-2 gap-y-1">
    {codes.map(code=><ToothNumberDisplay key={code} toothNumber={code} notation={notation} compact/>)}
  </span> : <span>—</span>;
}
