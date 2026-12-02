import { CircleMarker, Marker, Polyline } from 'react-leaflet';
import L from 'leaflet';

import type { ClusterOrchestrationPayload } from '@/types/clusterControl';

type LatLng = [number, number];

type SearchOrchestrationRoutes2DProps = {
  orchestration?: ClusterOrchestrationPayload | null;
};

function toLatLngs(points?: Array<{ lat: number; lon: number }> | null): LatLng[] {
  if (!Array.isArray(points)) return [];
  return points
    .filter((point) => Number.isFinite(point?.lat) && Number.isFinite(point?.lon))
    .map((point) => [point.lat, point.lon] as LatLng);
}

const frozenAimIcon = L.divIcon({
  className: 'strike-frozen-aim-icon',
  html: '<div style="color:#f59e0b;font-size:18px;font-weight:700;text-shadow:0 0 2px #000;line-height:18px;text-align:center">✕</div>',
  iconSize: [18, 18],
  iconAnchor: [9, 9],
});

const liveAimIcon = L.divIcon({
  className: 'strike-live-aim-icon',
  html: '<div style="color:#38bdf8;font-size:14px;font-weight:700;text-shadow:0 0 2px #000;line-height:14px;text-align:center">●</div>',
  iconSize: [14, 14],
  iconAnchor: [7, 7],
});

/**
 * Strike / search orchestration overlays:
 * - approach polylines (planned_route)
 * - open-loop frozen aim (gold ✕)
 * - closed/human live aim (cyan dot) + track line from last route point
 */
export default function SearchOrchestrationRoutes2D({ orchestration }: SearchOrchestrationRoutes2DProps) {
  if (!orchestration) return null;

  const agents = Object.values(orchestration.agents || {});
  const frozen = Object.entries(orchestration.frozen_targets || {});
  const aims = Object.entries(orchestration.strike_aim_points || {});

  return (
    <>
      {agents.map((agent) => {
        const route = toLatLngs(agent.planned_route);
        const target = agent.active_target;
        const targetPos =
          target && Number.isFinite(target.lat) && Number.isFinite(target.lon)
            ? ([target.lat, target.lon] as LatLng)
            : null;
        const isFrozen = target?.kind === 'frozen_aim' || target?.kind === 'frozen_target';
        return (
          <span key={`orch-agent-${agent.agent_id}`}>
            {route.length >= 2 && (
              <Polyline
                positions={route}
                pathOptions={{
                  color: isFrozen ? '#f59e0b' : '#38bdf8',
                  weight: isFrozen ? 3 : 3,
                  opacity: 0.9,
                  dashArray: isFrozen ? undefined : '6 8',
                }}
                pane="overlayPane"
              />
            )}
            {route.length >= 1 && targetPos && !isFrozen && (
              <Polyline
                positions={[route[route.length - 1], targetPos]}
                pathOptions={{ color: '#38bdf8', weight: 2, opacity: 0.75, dashArray: '4 6' }}
                pane="overlayPane"
              />
            )}
            {targetPos && (
              <Marker
                position={targetPos}
                icon={isFrozen ? frozenAimIcon : liveAimIcon}
                zIndexOffset={400}
              />
            )}
          </span>
        );
      })}

      {frozen.map(([uid, pt]) => {
        if (!Number.isFinite(pt?.lat) || !Number.isFinite(pt?.lon)) return null;
        return (
          <Marker
            key={`frozen-${uid}`}
            position={[pt.lat, pt.lon]}
            icon={frozenAimIcon}
            zIndexOffset={450}
          />
        );
      })}

      {aims.map(([uid, pt]) => {
        if (!Number.isFinite(pt?.lat) || !Number.isFinite(pt?.lon)) return null;
        if (orchestration.frozen_targets?.[uid]) return null;
        const frozenKind = pt.kind === 'frozen_aim' || pt.kind === 'frozen_target';
        return (
          <Marker
            key={`aim-${uid}`}
            position={[pt.lat, pt.lon]}
            icon={frozenKind ? frozenAimIcon : liveAimIcon}
            zIndexOffset={420}
          />
        );
      })}

      {agents.map((agent) => {
        const target = agent.active_target;
        if (!target || target.kind !== 'frozen_aim') return null;
        if (!Number.isFinite(target.lat) || !Number.isFinite(target.lon)) return null;
        return (
          <CircleMarker
            key={`frozen-ring-${agent.agent_id}`}
            center={[target.lat, target.lon]}
            radius={7}
            pathOptions={{ color: '#f59e0b', weight: 1, fillOpacity: 0.05 }}
            pane="overlayPane"
          />
        );
      })}
    </>
  );
}
