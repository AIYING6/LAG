import { memo } from 'react';
import { Circle, CircleMarker, Tooltip } from 'react-leaflet';
import type { ThreatZone } from '@/types/battlefield';
import { THREAT_WIRE_RING_COUNT_2D, getThreatSpherePalette } from '../effects/threatZoneVisuals';

interface ThreatZoneHeatmap2DProps {
  zones: ThreatZone[];
}

function ThreatZoneHeatmap2D({ zones }: ThreatZoneHeatmap2DProps) {
  return (
    <>
      {zones.flatMap((zone) => {
        const lat = zone.center?.lat;
        const lon = zone.center?.lon;
        const radius = zone.radius;
        if (!Number.isFinite(lat) || !Number.isFinite(lon) || !Number.isFinite(radius) || radius <= 0) {
          return [];
        }

        const isDynamicBlue = Boolean(
          zone.is_dynamic
          || String(zone.source_id ?? zone.id).startsWith('enemy:')
          || String(zone.id).startsWith('enemy-keepout-'),
        );
        // Dynamic blue-aircraft bubbles use the red threat palette: the hue
        // communicates danger to the red formation, while the faint dashed
        // treatment still distinguishes them from static keep-outs.
        const coalition = zone.coalition === 'blue' ? 'blue' : 'red';
        const palette = getThreatSpherePalette(isDynamicBlue ? 'red' : coalition);
        const center: [number, number] = [lat, lon];
        const layers = [];

        layers.push(
          <Circle
            key={`${zone.id}-fill`}
            center={center}
            radius={radius}
            pathOptions={{
              color: palette.stroke,
              weight: isDynamicBlue ? 1.5 : 3,
              opacity: isDynamicBlue ? 0.52 : 0.95,
              fillColor: palette.fill,
              fillOpacity: isDynamicBlue ? 0.035 : Math.max(palette.fillOpacity, 0.4),
              dashArray: isDynamicBlue ? '7 9' : undefined,
            }}
          />,
        );

        // Screen-space pin only (does not change the 500 m geodesic footprint).
        layers.push(
          <CircleMarker
            key={`${zone.id}-pin`}
            center={center}
            radius={isDynamicBlue ? 5 : 8}
            pathOptions={{
              color: '#ffffff',
              weight: 2,
              fillColor: palette.fill,
              fillOpacity: isDynamicBlue ? 0.55 : 0.95,
              opacity: isDynamicBlue ? 0.7 : 1,
            }}
          >
            <Tooltip direction="top" offset={[0, -8]} opacity={0.95}>
              {isDynamicBlue ? '蓝方动态威胁区' : '静态威胁区'} · {Math.round(radius)} m
            </Tooltip>
          </CircleMarker>,
        );

        const ringCount = isDynamicBlue ? 2 : THREAT_WIRE_RING_COUNT_2D;
        for (let i = 1; i <= ringCount; i += 1) {
          const ratio = i / ringCount;
          const ringRadius = radius * ratio;
          const isOuter = i === ringCount;
          layers.push(
            <Circle
              key={`${zone.id}-wire-${i}`}
              center={center}
              radius={ringRadius}
              pathOptions={{
                color: palette.stroke,
                weight: isOuter ? (isDynamicBlue ? 1.4 : 2.6) : 1.2,
                opacity: isDynamicBlue ? 0.22 + ratio * 0.25 : 0.4 + ratio * 0.55,
                fillOpacity: 0,
                dashArray: isDynamicBlue || i % 2 === 0 ? '5 7' : undefined,
              }}
            />,
          );
        }

        return layers;
      })}
    </>
  );
}

export default memo(ThreatZoneHeatmap2D);
