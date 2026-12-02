import { Fragment, memo } from 'react';
import { Circle, Polygon, Polyline } from 'react-leaflet';
import type { Aircraft } from '@/types/battlefield';
import { RADAR_COLORS } from '../effects/threatZoneVisuals';
import { resolveRadarVisualization } from '../utils/radarVisualization';

type LatLngTuple = [number, number];

export interface RadarScanOverlayItem {
  id: string;
  coalition: 'red' | 'blue';
  isLocked: boolean;
  dimmed: boolean;
  center: LatLngTuple;
  range: number;
  isOmni: boolean;
  coveragePolygon: LatLngTuple[] | null;
  beamPolygon: LatLngTuple[] | null;
  corePolygon: LatLngTuple[] | null;
  axisLine: LatLngTuple[] | null;
}

interface RadarScanOverlay2DProps {
  overlays: RadarScanOverlayItem[];
}

function RadarScanOverlay2D({ overlays }: RadarScanOverlay2DProps) {
  return (
    <>
      {overlays.map((overlay) => {
        const palette = overlay.coalition === 'blue' ? RADAR_COLORS.blue : RADAR_COLORS.red;
        const edgeColor = overlay.isLocked ? (overlay.coalition === 'blue' ? '#2563eb' : '#dc2626') : palette.edge;
        const fillOpacity = overlay.dimmed ? palette.dimmedFillOpacity : palette.fillOpacity;
        const edgeOpacity = overlay.dimmed ? palette.dimmedEdgeOpacity : palette.edgeOpacity;
        const coreOpacity = overlay.dimmed ? palette.coreOpacity * 0.55 : palette.coreOpacity;

        return (
          <Fragment key={`radar-${overlay.id}`}>
            {overlay.isOmni ? (
              <>
                <Circle
                  center={overlay.center}
                  radius={overlay.range}
                  pathOptions={{
                    color: edgeColor,
                    weight: overlay.isLocked ? 2 : 1.6,
                    opacity: edgeOpacity,
                    fillColor: palette.volume,
                    fillOpacity,
                  }}
                />
                <Circle
                  center={overlay.center}
                  radius={overlay.range * 0.65}
                  pathOptions={{
                    color: palette.edge,
                    weight: 1,
                    opacity: edgeOpacity * 0.45,
                    dashArray: '4 6',
                    fillOpacity: 0,
                  }}
                />
              </>
            ) : (
              <>
                {overlay.coveragePolygon && (
                  <Polygon
                    positions={overlay.coveragePolygon}
                    pathOptions={{
                      color: palette.edge,
                      weight: overlay.isLocked ? 2.2 : 1.8,
                      opacity: edgeOpacity,
                      fillColor: palette.volume,
                      fillOpacity,
                    }}
                  />
                )}
                {overlay.corePolygon && (
                  <Polygon
                    positions={overlay.corePolygon}
                    pathOptions={{
                      color: palette.beamCore,
                      weight: 1.2,
                      opacity: 0.9,
                      fillColor: palette.beamCore,
                      fillOpacity: coreOpacity,
                    }}
                  />
                )}
                {overlay.beamPolygon && (
                  <Polygon
                    positions={overlay.beamPolygon}
                    pathOptions={{
                      color: palette.beamCore,
                      weight: 1.4,
                      opacity: 0.88,
                      fillColor: palette.beam,
                      fillOpacity: overlay.isLocked ? palette.beamOpacity + 0.1 : palette.beamOpacity * (overlay.dimmed ? 0.7 : 1),
                    }}
                  />
                )}
                {overlay.axisLine && overlay.axisLine.length >= 2 && (
                  <Polyline
                    positions={overlay.axisLine}
                    pathOptions={{
                      color: palette.axis,
                      weight: 2,
                      opacity: overlay.dimmed ? 0.5 : 0.92,
                    }}
                  />
                )}
              </>
            )}
          </Fragment>
        );
      })}
    </>
  );
}

export default memo(RadarScanOverlay2D);

export function buildRadarOverlayItems(
  aircrafts: Aircraft[],
  effectiveVisualScale: number,
  buildSectorPolygon: (
    center: LatLngTuple,
    rangeMeters: number,
    centerBearingDeg: number,
    fovDeg: number,
    segments?: number,
  ) => LatLngTuple[],
  buildAxisLine: (
    center: LatLngTuple,
    rangeMeters: number,
    bearingDeg: number,
  ) => LatLngTuple[],
  radarPolygonDetail: { coverage: number; beam: number },
  _defaultRadarFovDeg: number,
): RadarScanOverlayItem[] {
  const clamp = (value: number, min: number, max: number) => Math.min(max, Math.max(min, value));
  const normalizeBearing = (deg: number) => ((deg % 360) + 360) % 360;

  return aircrafts
    .map((aircraft) => {
      const params = resolveRadarVisualization(aircraft, effectiveVisualScale, aircrafts);
      if (!params) return null;

      const centerPoint: LatLngTuple = [aircraft.position.lat, aircraft.position.lon];
      const beamBearing = normalizeBearing(params.heading + params.scanAzimuth);
      const beamWidth = clamp(params.azimuthFov * 0.12, 8, 24);
      const coreWidth = clamp(params.azimuthFov * 0.08, 5, 16);
      const isOmni = params.azimuthFov >= 359;

      return {
        id: aircraft.id,
        coalition: aircraft.coalition,
        isLocked: params.locked,
        dimmed: params.dimmed,
        center: centerPoint,
        range: params.range,
        isOmni,
        coveragePolygon: isOmni
          ? null
          : buildSectorPolygon(centerPoint, params.range, params.heading, params.azimuthFov, radarPolygonDetail.coverage),
        corePolygon: isOmni
          ? null
          : buildSectorPolygon(centerPoint, params.range * 0.92, params.heading, coreWidth, radarPolygonDetail.beam),
        beamPolygon: isOmni
          ? null
          : buildSectorPolygon(centerPoint, params.range, beamBearing, beamWidth, radarPolygonDetail.beam),
        axisLine: isOmni
          ? null
          : buildAxisLine(centerPoint, params.range, params.heading),
      };
    })
    .filter((overlay): overlay is RadarScanOverlayItem => overlay !== null);
}
