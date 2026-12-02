import type { Aircraft, Aircraft3DRuntime, Missile, Missile3DRuntime } from '@/types/battlefield';

function normalizeEntitySequence(digits: string): number {
  if (digits.length === 4 && digits.endsWith('00')) {
    return Number.parseInt(digits.slice(0, 2), 10);
  }

  return Number.parseInt(digits, 10);
}

export function formatEntityDisplayId(id: string | null | undefined): string {
  const raw = String(id || '').trim();
  if (!raw) return '-';

  const match = raw.match(/^([A-Za-z]+)(\d+)$/);
  if (!match) return raw.toUpperCase();

  const [, prefix, digits] = match;
  const sequence = normalizeEntitySequence(digits);
  if (!Number.isFinite(sequence)) return raw.toUpperCase();

  return `${prefix.toUpperCase()}${String(sequence).padStart(3, '0')}`;
}

export function getAircraftDisplayName(aircraft: Pick<Aircraft, 'id'> | Pick<Aircraft3DRuntime, 'id'>): string {
  return formatEntityDisplayId(aircraft.id);
}

export function getMissileDisplayName(missile: Pick<Missile, 'id'> | Pick<Missile3DRuntime, 'id'>): string {
  return formatEntityDisplayId(missile.id);
}
