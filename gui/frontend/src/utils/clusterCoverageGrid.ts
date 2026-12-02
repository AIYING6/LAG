import type { CoverageGridCell } from '@/components/battlefield/map/SearchCoverageGrid2D';
import type { OperationalBbox } from '@/utils/operationalBboxUtils';

/** 与 clustercontrol default_search_overlay coverage.grid_cell_km 一致 */
export const SEARCH_COVERAGE_GRID_CELL_KM = 1.0;

function bboxSizeKm(bbox: OperationalBbox): { widthKm: number; heightKm: number } {
  const latMid = (bbox.minLat + bbox.maxLat) / 2;
  const widthKm = Math.abs(bbox.maxLon - bbox.minLon) * 111.0 * Math.max(Math.cos((latMid * Math.PI) / 180), 0.2);
  const heightKm = Math.abs(bbox.maxLat - bbox.minLat) * 111.0;
  return { widthKm: Math.max(widthKm, 1), heightKm: Math.max(heightKm, 1) };
}

/** 根据作战范围生成搜索覆盖栅格（默认全部未覆盖，黄色格）。 */
export function buildSearchCoverageGridFromBbox(
  bbox: OperationalBbox,
  gridCellKm = SEARCH_COVERAGE_GRID_CELL_KM,
): CoverageGridCell[] {
  const { widthKm, heightKm } = bboxSizeKm(bbox);
  const cols = Math.max(2, Math.round(widthKm / gridCellKm));
  const rows = Math.max(2, Math.round(heightKm / gridCellKm));
  const latStep = (bbox.maxLat - bbox.minLat) / rows;
  const lonStep = (bbox.maxLon - bbox.minLon) / cols;
  const cells: CoverageGridCell[] = [];
  for (let row = 0; row < rows; row += 1) {
    for (let col = 0; col < cols; col += 1) {
      cells.push({
        row,
        col,
        covered: false,
        bounds: {
          min_lat: bbox.minLat + row * latStep,
          max_lat: bbox.minLat + (row + 1) * latStep,
          min_lon: bbox.minLon + col * lonStep,
          max_lon: bbox.minLon + (col + 1) * lonStep,
        },
      });
    }
  }
  return cells;
}
