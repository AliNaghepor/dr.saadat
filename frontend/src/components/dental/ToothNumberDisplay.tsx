import React from 'react';
import { toEnglishDigits, toPersianDigits } from '../../utils/jalali';
import type { ToothNumberDisplay as ToothNumberDisplayMode } from '../../types';
import { getPalmerToothPosition } from '../../utils/toothNotation';

interface Props {
  toothNumber: string | number;
  notation?: ToothNumberDisplayMode;
  className?: string;
  compact?: boolean;
  formatDigit?: (value: number) => string;
}

const quadrantNames = {
  'upper-right': 'بالا راست', 'upper-left': 'بالا چپ',
  'lower-left': 'پایین چپ', 'lower-right': 'پایین راست',
};
const corners = {
  'upper-right': 'M1 15H15V1',
  'upper-left': 'M1 1V15H15',
  'lower-left': 'M1 15V1H15',
  'lower-right': 'M1 1H15V15',
};

export const ToothNumberDisplay: React.FC<Props> = ({
  toothNumber, notation = 'fdi', className = '', compact = false, formatDigit = toPersianDigits,
}) => {
  const code = toEnglishDigits(String(toothNumber)).trim();
  const number = /^\d{2}$/.test(code) ? Number(code) : NaN;
  const position = getPalmerToothPosition(number);
  if (!position) return <span className={className}>—</span>;
  if (notation === 'palmer') {
    const label = number >= 51 ? 'ABCDE'[position.position-1] : formatDigit(position.position);
    const isUpper = position.quadrant.startsWith('upper');
    const isRight = position.quadrant.endsWith('right');
    return <bdi dir="ltr"
      className={className}
      style={{ display: 'inline-flex', verticalAlign: 'middle', whiteSpace: 'nowrap', fontWeight: 600, fontVariantNumeric: 'tabular-nums', fontSize: compact ? '0.75rem' : undefined }}
      title={`Palmer ${position.quadrant} ${label} · FDI ${number}`}
      aria-label={`پالمر ${label}، ${quadrantNames[position.quadrant]}`}>
      <span aria-hidden="true" data-quadrant={position.quadrant} data-label={label}
        style={{ position: 'relative', display: 'inline-grid', placeItems: 'center', width: '1.26em', height: '1.26em', lineHeight: 1, flex: 'none' }}>
        <svg viewBox="0 0 16 16" focusable="false" style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', pointerEvents: 'none' }}>
          <path d={corners[position.quadrant]} fill="none" stroke="currentColor" strokeWidth="1.25" />
        </svg>
        <span style={{ transform: `translate(${isRight ? '-' : ''}0.13em, ${isUpper ? '-' : ''}0.11em)` }}>{label}</span>
      </span>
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
