import type { Aircraft, CommunicationLink } from '../../../types/battlefield';

/**
 * Distinct stroke colors for red-side formation links (2D / 3D).
 * Blue-side formation lines are not drawn on the map.
 */
export const FORMATION_LINK_COLORS = [
  '#22c55e', // green
  '#f59e0b', // amber
  '#ef4444', // red
  '#84cc16', // lime
  '#f97316', // orange
  '#eab308', // yellow
  '#06b6d4', // cyan
  '#3b82f6', // blue
  '#ec4899', // pink
  '#14b8a6', // teal
] as const;

const DEFAULT_FORMATIONATION_LINK_COLOR = FORMATION_LINK_COLORS[0];

export function getAircraftFormationId(aircraft: Aircraft): string | null {
  const fromInfo = aircraft.formationInfo?.formation_id;
  if (fromInfo) return String(fromInfo);
  const raw = (aircraft as Aircraft & { formation_id?: string; formationId?: string }).formation_id
    ?? (aircraft as Aircraft & { formationId?: string }).formationId;
  return raw ? String(raw) : null;
}

function hashFormationId(formationId: string): number {
  let hash = 0;
  for (let i = 0; i < formationId.length; i += 1) {
    hash = (hash * 31 + formationId.charCodeAt(i)) >>> 0;
  }
  return hash;
}

/** Stable color for a formation id so different formations stay visually distinct. */
export function getFormationLinkColor(formationId: string | null | undefined): string {
  if (!formationId) return DEFAULT_FORMATIONATION_LINK_COLOR;
  const index = hashFormationId(String(formationId)) % FORMATION_LINK_COLORS.length;
  return FORMATION_LINK_COLORS[index];
}

/**
 * Prefer sequential palette slots for currently visible formations so the first
 * N formations get distinct colors when N <= palette size.
 */
export function getFormationLinkColorByIndex(index: number, formationId?: string | null): string {
  if (index >= 0 && index < FORMATION_LINK_COLORS.length) {
    return FORMATION_LINK_COLORS[index];
  }
  return getFormationLinkColor(formationId ?? String(index));
}

/** Map sorted unique formation ids → palette colors (distinct for the first N). */
export function buildFormationLinkColorMap(formationIds: Iterable<string | null | undefined>): Map<string, string> {
  const uniqueSorted = Array.from(
    new Set(
      Array.from(formationIds)
        .map((id) => (id ? String(id) : null))
        .filter((id): id is string => Boolean(id)),
    ),
  ).sort();

  return new Map(
    uniqueSorted.map((formationId, index) => [
      formationId,
      getFormationLinkColorByIndex(index, formationId),
    ]),
  );
}

export function resolveFormationLinkColor(
  formationId: string | null | undefined,
  colorByFormationId?: Map<string, string>,
): string {
  if (!formationId) return DEFAULT_FORMATIONATION_LINK_COLOR;
  return colorByFormationId?.get(formationId) ?? getFormationLinkColor(formationId);
}

/** Keep same-formation links on the red side only — blue formation lines are hidden. */
export function filterCommLinksByFormation(
  links: CommunicationLink[],
  aircrafts: Aircraft[],
): CommunicationLink[] {
  if (links.length === 0 || aircrafts.length === 0) return links;

  const metaById = new Map<string, { formationId: string | null; coalition: string }>();
  for (const aircraft of aircrafts) {
    metaById.set(aircraft.id, {
      formationId: getAircraftFormationId(aircraft),
      coalition: String(aircraft.coalition || '').toLowerCase(),
    });
  }

  return links.filter((link) => {
    const fromMeta = metaById.get(link.from_id);
    const toMeta = metaById.get(link.to_id);
    if (!fromMeta || !toMeta) return false;
    // Hide blue-side formation lines on the map.
    if (fromMeta.coalition === 'blue' || toMeta.coalition === 'blue') return false;
    if (!fromMeta.formationId || !toMeta.formationId) return false;
    return fromMeta.formationId === toMeta.formationId;
  });
}
