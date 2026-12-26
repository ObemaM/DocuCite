import type { Location } from '../types/api';
import { LOCATION_LABELS } from './labels';

/**
 * Slices a string by Unicode code point indices [start, end), matching backend semantics
 * from system-architecture.md (handles surrogate pairs properly).
 */
export function splitByCodePointSpan(
  text: string,
  startPos: number,
  endPos: number
): { before: string; highlight: string; after: string } {
  const cps = Array.from(text);
  const safeStart = Math.max(0, Math.min(startPos, cps.length));
  const safeEnd = Math.max(safeStart, Math.min(endPos, cps.length));
  return {
    before: cps.slice(0, safeStart).join(''),
    highlight: cps.slice(safeStart, safeEnd).join(''),
    after: cps.slice(safeEnd).join(''),
  };
}

export function formatLocations(locations: Location[]): string {
  if (!locations.length) return '';
  return locations
    .map((loc) => `${LOCATION_LABELS[loc.kind]} ${loc.ordinal}`)
    .join(', ');
}

export function todayIsoDate(): string {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, '0');
  const d = String(now.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

export function nowRfc3339(): string {
  const now = new Date();
  const offsetMin = -now.getTimezoneOffset();
  const sign = offsetMin >= 0 ? '+' : '-';
  const absMin = Math.abs(offsetMin);
  const hh = String(Math.floor(absMin / 60)).padStart(2, '0');
  const mm = String(absMin % 60).padStart(2, '0');
  const pad = (n: number) => String(n).padStart(2, '0');
  return (
    `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}` +
    `T${pad(now.getHours())}:${pad(now.getMinutes())}:${pad(now.getSeconds())}${sign}${hh}:${mm}`
  );
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString('ru-RU', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
}

export function formatDateShort(isoDate: string | null | undefined): string {
  if (!isoDate) return 'бессрочно';
  const parts = isoDate.split('-');
  if (parts.length !== 3) return isoDate;
  return `${parts[2]}.${parts[1]}.${parts[0]}`;
}

export const EMAIL_REGEX =
  /^[A-Za-z0-9_+%-]+(\.[A-Za-z0-9_+%-]+)*@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$/;

export function isValidEmail(email: string): boolean {
  const trimmed = email.trim();
  return trimmed.length >= 3 && trimmed.length <= 254 && EMAIL_REGEX.test(trimmed);
}
