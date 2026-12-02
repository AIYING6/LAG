import { useMemo } from 'react';
import { Polygon } from 'react-leaflet';
import type { PathOptions } from 'leaflet';

export type CoverageGridCell = {
  row: number;
  col: number;
  covered: boolean;
  bounds: {
    min_lat: number;
    max_lat: number;
    min_lon: number;
    max_lon: number;
  };
};

type SearchCoverageGrid2DProps = {
  cells: CoverageGridCell[];
};

const COVERED_STYLE: PathOptions = {
  color: 'rgba(34, 197, 94, 0.55)',
  fillColor: 'rgba(34, 197, 94, 0.18)',
  fillOpacity: 0.35,
  weight: 1,
  dashArray: '',
};

const UNCOVERED_STYLE: PathOptions = {
  color: 'rgba(251, 191, 36, 0.85)',
  fillColor: 'rgba(251, 191, 36, 0.28)',
  fillOpacity: 0.45,
  weight: 1.5,
  dashArray: '6 4',
};

export default function SearchCoverageGrid2D({ cells }: SearchCoverageGrid2DProps) {
  const polygons = useMemo(
    () => cells.map((cell) => {
      const b = cell.bounds;
      const covered = Boolean(cell.covered);
      const positions: [number, number][] = [
        [b.min_lat, b.min_lon],
        [b.min_lat, b.max_lon],
        [b.max_lat, b.max_lon],
        [b.max_lat, b.min_lon],
      ];
      return {
        // Include covered in the key so Leaflet remounts when yellow→green.
        // pathOptions-only updates often leave stale dashArray/color on Path.
        key: `cov-${cell.row}-${cell.col}-${covered ? 'g' : 'y'}`,
        positions,
        pathOptions: covered ? COVERED_STYLE : UNCOVERED_STYLE,
      };
    }),
    [cells],
  );

  if (polygons.length === 0) return null;

  return (
    <>
      {polygons.map((item) => (
        <Polygon
          key={item.key}
          positions={item.positions}
          pathOptions={item.pathOptions}
        />
      ))}
    </>
  );
}
