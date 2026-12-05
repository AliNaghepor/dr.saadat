/** Shared appointment duration contract for all frontend scheduling surfaces. */
export const DEFAULT_APPOINTMENT_DURATION_MINUTES = 1;
export const MIN_APPOINTMENT_DURATION_MINUTES = 1;
export const MAX_APPOINTMENT_DURATION_MINUTES = 480;

/**
 * Parse an optional duration. An empty value deliberately leaves the decision
 * to the API's clinic-wide scheduling policy.
 */
export function parseOptionalAppointmentDuration(value: string): number | undefined {
  const normalized = value
    .replace(/[۰-۹]/g, (digit) => String("۰۱۲۳۴۵۶۷۸۹".indexOf(digit)))
    .replace(/[٠-٩]/g, (digit) => String("٠١٢٣٤٥٦٧٨٩".indexOf(digit)))
    .trim();

  if (!normalized) return undefined;

  const duration = Number(normalized);
  if (
    !Number.isSafeInteger(duration) ||
    duration < MIN_APPOINTMENT_DURATION_MINUTES ||
    duration > MAX_APPOINTMENT_DURATION_MINUTES
  ) {
    throw new Error("مدت نوبت باید عدد صحیحی بین ۱ دقیقه تا ۸ ساعت باشد.");
  }
  return duration;
}
