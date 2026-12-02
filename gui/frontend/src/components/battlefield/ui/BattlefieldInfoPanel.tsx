import { Plane, X } from 'lucide-react';
import type {
  Aircraft,
  BattlefieldEvent,
  CommMessage,
  CommunicationLink,
  Missile,
  ViewMode,
} from '@/types/battlefield';
import { getAircraftDisplayName } from '../utils/entityDisplay';
import {
  OVERLAY_PANEL_ACTION_BUTTON,
  OVERLAY_PANEL_BODY,
  OVERLAY_PANEL_HEADER,
  OVERLAY_PANEL_SHELL,
  OVERLAY_PANEL_TITLE,
} from './overlayPanelStyles';

interface BattlefieldInfoPanelProps {
  open?: boolean;
  selectedEntity: string | null;
  viewMode: ViewMode;
  aircrafts: Aircraft[];
  missiles?: Missile[];
  events?: BattlefieldEvent[];
  commLinks?: CommunicationLink[];
  commMessages?: CommMessage[];
  onEntitySelect?: (id: string | null) => void;
  onClose?: () => void;
}

function formatNumber(value: number | undefined, digits = 0): string {
  if (!Number.isFinite(value)) return '-';
  return (value as number).toFixed(digits);
}

function SelectionList({ aircrafts }: { aircrafts: Aircraft[] }) {
  const rows = aircrafts
    .slice()
    .sort((a, b) => getAircraftDisplayName(a).localeCompare(getAircraftDisplayName(b)))
    .map((aircraft) => {
      const displayName = getAircraftDisplayName(aircraft);
      const isBlue = aircraft.coalition === 'blue';

      return {
        id: displayName,
        isBlue,
        coalition: isBlue ? '蓝方' : '红方',
        status: aircraft.status === 'active' ? '在空' : aircraft.status === 'returning' ? '返航' : '失效',
        lon: formatNumber(aircraft.position.lon, 5),
        lat: formatNumber(aircraft.position.lat, 5),
        altitude: formatNumber(aircraft.position.alt, 0),
        speed: formatNumber(aircraft.velocity.speed, 0),
        heading: formatNumber(aircraft.attitude.heading, 0),
      };
    });

  if (rows.length === 0) {
    return <div className="py-6 text-center text-[11px] text-slate-500">暂无飞机可展示</div>;
  }

  const cellClass = 'px-1.5 py-1.5';

  return (
    <div className="overflow-hidden rounded-lg border border-slate-700/80 bg-slate-800/50">
      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-[11px] leading-4 text-slate-200">
          <thead>
            <tr className="border-b border-slate-700/80 text-slate-400">
              <th className={`${cellClass} text-left font-semibold`}>飞机</th>
              <th className={`${cellClass} text-left font-semibold`}>经度</th>
              <th className={`${cellClass} text-left font-semibold`}>纬度</th>
              <th className={`${cellClass} text-right font-semibold`}>高度</th>
              <th className={`${cellClass} text-right font-semibold`}>速度</th>
              <th className={`${cellClass} text-right font-semibold`}>航向</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id} className="border-b border-slate-700/60 align-top last:border-b-0 hover:bg-slate-700/30">
                <td className={cellClass}>
                  <div className="font-semibold text-slate-100">{row.id}</div>
                  <div className={`text-[9px] leading-3 ${row.isBlue ? 'text-blue-300/90' : 'text-red-300/90'}`}>
                    {row.coalition}/{row.status}
                  </div>
                </td>
                <td className={`${cellClass} tabular-nums text-slate-300`}>{row.lon}</td>
                <td className={`${cellClass} tabular-nums text-slate-300`}>{row.lat}</td>
                <td className={`${cellClass} tabular-nums text-right text-slate-300`}>{row.altitude}</td>
                <td className={`${cellClass} tabular-nums text-right text-slate-300`}>{row.speed}</td>
                <td className={`${cellClass} tabular-nums text-right text-slate-300`}>{row.heading}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export default function BattlefieldInfoPanel({
  open = true,
  selectedEntity,
  viewMode,
  aircrafts,
  missiles = [],
  events = [],
  commLinks = [],
  commMessages = [],
  onEntitySelect,
  onClose,
}: BattlefieldInfoPanelProps) {
  void selectedEntity;
  void viewMode;
  void missiles;
  void events;
  void commLinks;
  void commMessages;
  void onEntitySelect;

  if (!open) return null;

  return (
    <div className={`absolute right-14 top-4 z-[580] w-[320px] max-w-[calc(100vw-6rem)] ${OVERLAY_PANEL_SHELL}`}>
      <div className={OVERLAY_PANEL_HEADER}>
        <div className="flex min-w-0 items-center gap-2">
          <Plane className="h-3.5 w-3.5 shrink-0 text-blue-300" />
          <h3 className={OVERLAY_PANEL_TITLE}>飞机</h3>
          <span className="rounded-md border border-slate-600 bg-slate-700/80 px-1.5 py-0.5 text-[10px] text-slate-300">
            共 {aircrafts.length} 架
          </span>
        </div>
        {onClose && (
          <button
            type="button"
            onClick={onClose}
            className={OVERLAY_PANEL_ACTION_BUTTON}
            title="关闭"
            aria-label="关闭飞机面板"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        )}
      </div>

      <div
        className={`${OVERLAY_PANEL_BODY} max-h-[min(70vh,520px)] scrollbar-thin scrollbar-track-transparent scrollbar-thumb-slate-700`}
      >
        <SelectionList aircrafts={aircrafts} />
      </div>
    </div>
  );
}
