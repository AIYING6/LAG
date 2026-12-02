import { memo, useMemo } from 'react';
import { Marker, Tooltip } from 'react-leaflet';
import L from 'leaflet';

import type { DetectedTargetInfo } from '@/types/clusterControl';

export type DetectionErrorOverlay2DProps = {
  targets: DetectedTargetInfo[];
};

const anchorIcon = L.divIcon({
  className: 'detection-error-marker',
  html: '',
  iconSize: [0, 0],
  iconAnchor: [0, 0],
});

function readErr(
  bag: Record<string, number | undefined> | undefined,
  ...keys: string[]
): number {
  if (!bag) return 0;
  for (const key of keys) {
    const value = bag[key];
    if (typeof value === 'number' && Number.isFinite(value)) return value;
  }
  return 0;
}

function fmt(n: number): string {
  const v = Math.abs(n) < 0.05 ? 0 : n;
  return v.toFixed(1);
}

function DetectionErrorOverlay2D({ targets }: DetectionErrorOverlay2DProps) {
  const markers = useMemo(
    () =>
      targets
        .filter((t) => typeof t.position?.lat === 'number' && typeof t.position?.lon === 'number')
        .slice(0, 10),
    [targets],
  );

  if (!markers.length) return null;

  return (
    <>
      {markers.map((target) => {
        const pe = target.position_error as Record<string, number | undefined> | undefined;
        const fpe = target.fine_position_error as Record<string, number | undefined> | undefined;
        const ve = target.velocity_error as Record<string, number | undefined> | undefined;
        const dx = readErr(pe, 'x', 'east_m', 'lon');
        const dy = readErr(pe, 'y', 'north_m', 'lat');
        const dz = readErr(fpe, 'z', 'up_m');
        const dv = readErr(ve, 'vx', 'east_mps', 'north_mps');
        return (
          <Marker
            key={target.target_id}
            position={[Number(target.position.lat), Number(target.position.lon)]}
            icon={anchorIcon}
            interactive={false}
          >
            <Tooltip
              permanent
              direction="top"
              offset={[0, -14]}
              opacity={1}
              className="detection-error-tooltip"
            >
              {`Δ ${fmt(dx)},${fmt(dy)}  z${fmt(dz)}  v${fmt(dv)}`}
            </Tooltip>
          </Marker>
        );
      })}
    </>
  );
}

export default memo(DetectionErrorOverlay2D);
