import clusterControlService from '@/services/clusterControlService';

export type SearchOverrideBarProps = {
  taskId: number | null;
  visible?: boolean;
  operationalBbox?: { minLat: number; minLon: number; maxLat: number; maxLon: number } | null;
  onApplied?: (message: string) => void;
};

export default function SearchOverrideBar({
  taskId,
  visible = true,
  operationalBbox = null,
  onApplied,
}: SearchOverrideBarProps) {
  if (!visible || !taskId) return null;

  const run = async (command: string, payload: Record<string, unknown>, label: string) => {
    try {
      const result = await clusterControlService.searchOverride(taskId, command, payload);
      if (result.ok === false) {
        onApplied?.(`${label} 失败`);
        return;
      }
      onApplied?.(`${label} 已生效`);
    } catch {
      onApplied?.(`${label} 请求失败`);
    }
  };

  const applySearchAreaFromBbox = () => {
    if (!operationalBbox) {
      onApplied?.('H1 失败：未设置作战范围');
      return;
    }
    const centerLon = (operationalBbox.minLon + operationalBbox.maxLon) / 2;
    const centerLat = (operationalBbox.minLat + operationalBbox.maxLat) / 2;
    const latMid = (operationalBbox.minLat + operationalBbox.maxLat) / 2;
    const widthKm = Math.abs(operationalBbox.maxLon - operationalBbox.minLon) * 111.0 * Math.max(Math.cos((latMid * Math.PI) / 180), 0.2);
    const heightKm = Math.abs(operationalBbox.maxLat - operationalBbox.minLat) * 111.0;
    void run(
      'set_search_area',
      { center: [centerLon, centerLat], width_km: Math.max(widthKm, 1), height_km: Math.max(heightKm, 1) },
      'H1 搜索区',
    );
  };

  return (
    <div className="flex flex-wrap items-center gap-1 border-t border-slate-700/80 bg-[#0a1219] px-2 py-1.5">
      <span className="text-[10px] text-slate-500">人工 override</span>
      <button
        type="button"
        className="rounded bg-slate-800 px-2 py-0.5 text-[10px] text-sky-300 hover:bg-slate-700"
        onClick={applySearchAreaFromBbox}
      >
        H1 搜索区
      </button>
      <button
        type="button"
        className="rounded bg-slate-800 px-2 py-0.5 text-[10px] text-sky-300 hover:bg-slate-700"
        onClick={() => run('set_phase', { phase: 'rtb' }, 'H5 RTB')}
      >
        H5 RTB
      </button>
      <button
        type="button"
        className="rounded bg-slate-800 px-2 py-0.5 text-[10px] text-sky-300 hover:bg-slate-700"
        onClick={() => run('set_phase', { phase: 'patrol' }, 'H5 巡逻')}
      >
        H5 巡逻
      </button>
    </div>
  );
}
