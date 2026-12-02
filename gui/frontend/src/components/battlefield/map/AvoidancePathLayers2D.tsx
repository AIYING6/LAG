import { Fragment } from 'react';
import { Polyline } from 'react-leaflet';
import type { ClusterAvoidanceGroupPathViz, ClusterAvoidanceViz } from '@/types/clusterControl';

type LatLng = [number, number];

function toLatLngs(points?: Array<{ lat: number; lon: number }> | null): LatLng[] {
  if (!Array.isArray(points)) return [];
  return points
    .filter((point) => Number.isFinite(point?.lat) && Number.isFinite(point?.lon))
    .map((point) => [point.lat, point.lon] as LatLng);
}

function pathKey(prefix: string, groupId: string | undefined, points: LatLng[]): string {
  const tip = points.length ? `${points[0][0].toFixed(5)},${points[points.length - 1][1].toFixed(5)}` : 'empty';
  return `${prefix}:${groupId || 'primary'}:${points.length}:${tip}`;
}

export type AvoidancePathLayers2DProps = {
  viz?: ClusterAvoidanceViz | null;
};

/**
 * 算法规划航路：
 * 灰=突防初始 / 蓝=突防活动 / 黄虚线=人机候选 / 青=返航航路。
 * 活动路径样式统一，不按算法区分颜色。
 */
export default function AvoidancePathLayers2D({ viz }: AvoidancePathLayers2DProps) {
  if (!viz) return null;

  const showOutbound = viz.phase !== 'rtb' && viz.phase !== 'complete';
  const groups: ClusterAvoidanceGroupPathViz[] =
    Array.isArray(viz.group_paths) && viz.group_paths.length > 0
      ? viz.group_paths
      : [
          {
            group_id: 'fleet',
            initial_path: viz.initial_path,
            active_path: viz.active_path,
            candidate_path: viz.candidate_path,
            rtb_path: viz.rtb_path,
          },
        ];

  return (
    <>
      {groups.map((group) => {
        const initial = toLatLngs(group.initial_path?.points);
        const active = toLatLngs(group.active_path?.points);
        const candidate = toLatLngs(group.candidate_path?.points);
        const rtb = toLatLngs(group.rtb_path?.points ?? (groups.length === 1 ? viz.rtb_path?.points : null));
        const gid = group.group_id;
        return (
          <Fragment key={`avoidance-group-${gid}`}>
            {/* Once an active path exists it supersedes the initial reference.
                Rendering both starts them at the same aircraft position and
                makes the two polylines look like a duplicate/overlap. */}
            {showOutbound && initial.length >= 2 && active.length < 2 && (
              <Polyline
                key={pathKey('initial', gid, initial)}
                positions={initial}
                pathOptions={{
                  color: '#9ca3af',
                  weight: 3,
                  opacity: 0.85,
                }}
                pane="overlayPane"
              />
            )}
            {showOutbound && active.length >= 2 && (
              <Polyline
                key={pathKey('active', gid, active)}
                positions={active}
                pathOptions={{
                  color: '#2563eb',
                  weight: 4,
                  opacity: 1,
                }}
                pane="overlayPane"
              />
            )}
            {showOutbound && candidate.length >= 2 && (
              <Polyline
                key={pathKey('candidate', gid, candidate)}
                positions={candidate}
                pathOptions={{
                  color: '#eab308',
                  weight: 3.2,
                  opacity: 0.98,
                  dashArray: '8 6',
                }}
                pane="overlayPane"
              />
            )}
            {rtb.length >= 2 && (
              <Polyline
                key={pathKey('rtb', gid, rtb)}
                positions={rtb}
                pathOptions={{
                  color: '#06b6d4',
                  weight: 4,
                  opacity: 1,
                  dashArray: '10 6',
                }}
                pane="overlayPane"
              />
            )}
          </Fragment>
        );
      })}
    </>
  );
}
