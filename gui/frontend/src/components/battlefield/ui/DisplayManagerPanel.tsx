import { useMemo, useState } from 'react';
import {
  Crosshair,
  Eye,
  EyeOff,
  Grid3x3,
  Layers,
  Pencil,
  Radar,
  Radio,
  Route,
  Search,
  Shield,
  Sparkles,
  Video,
  Waypoints,
  X,
} from 'lucide-react';
import type { LucideIcon } from 'lucide-react';

import type { DisplayOptions } from '@/hooks/useBattlefieldState';
import type { ViewMode } from '@/types/battlefield';
import {
  OVERLAY_PANEL_ACTION_BUTTON,
  OVERLAY_PANEL_BODY,
  OVERLAY_PANEL_HEADER,
  OVERLAY_PANEL_SHELL,
  OVERLAY_PANEL_TITLE,
} from '@/components/battlefield/ui/overlayPanelStyles';

type LayerKey = keyof DisplayOptions;

type LayerItem = {
  key: LayerKey;
  label: string;
  icon: LucideIcon;
  hint?: string;
  /** 仅 2D / 3D 可用；缺省两边都可用 */
  viewModes?: ViewMode[];
};

type LayerGroup = {
  id: string;
  title: string;
  items: LayerItem[];
};

const LAYER_GROUPS: LayerGroup[] = [
  {
    id: 'radar',
    title: '雷达与探测',
    items: [
      { key: 'showRadar', label: '雷达扇区', icon: Radar },
      { key: 'showDetectionErrors', label: '探测误差标注', icon: Crosshair, hint: '飞机旁 Δ 数字；默认关闭' },
      { key: 'showDetectionErrorTrails', label: '误差轨迹线', icon: Route, hint: '灰色虚线；与真实尾迹平行；默认开启' },
    ],
  },
  {
    id: 'trails',
    title: '轨迹与链路',
    items: [
      { key: 'showTrails', label: '飞机轨迹线', icon: Route },
      { key: 'showMissileTrails', label: '导弹轨迹线', icon: Route, viewModes: ['3d'] },
      { key: 'showCommunicationLinks', label: '通信链路', icon: Radio },
    ],
  },
  {
    id: 'zones',
    title: '威胁与区域',
    items: [
      { key: 'showThreatZones', label: '威胁区', icon: Shield },
      { key: 'showBboxBorder', label: '作战范围框', icon: Grid3x3, hint: '默认关闭；任务启动后开启' },
      { key: 'showCoverageGrid', label: '搜索覆盖格', icon: Grid3x3, hint: '搜索任务' },
    ],
  },
  {
    id: 'routes',
    title: '航线与规划',
    items: [
      { key: 'showPatrolRoutes', label: '巡逻/参考航线', icon: Waypoints },
      { key: 'showAvoidancePaths', label: '追踪/绕障航路', icon: Route, hint: '追踪任务' },
    ],
  },
  {
    id: 'fx',
    title: '特效与标绘',
    items: [
      { key: 'showExplosions', label: '爆炸特效', icon: Sparkles },
      { key: 'showPlotOverlay', label: '态势标绘符号', icon: Pencil, viewModes: ['2d'], hint: '地图上已绘制的符号' },
      { key: 'showRecognitionWindows', label: '识别视频窗', icon: Video, hint: '需识别开启' },
    ],
  },
];

function Toggle({
  checked,
  onChange,
  disabled,
}: {
  checked: boolean;
  onChange: (v: boolean) => void;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={`relative h-[18px] w-8 shrink-0 rounded-full transition-all duration-200 ${
        disabled
          ? 'cursor-not-allowed bg-slate-700 opacity-50'
          : checked
            ? 'bg-blue-500'
            : 'bg-slate-600'
      }`}
      aria-pressed={checked}
    >
      <span
        className={`absolute top-[2px] h-3.5 w-3.5 rounded-full bg-white shadow-sm transition-all duration-200 ${
          checked ? 'left-[14px]' : 'left-[2px]'
        }`}
      />
    </button>
  );
}

export type DisplayManagerPanelProps = {
  open: boolean;
  onClose: () => void;
  display: DisplayOptions;
  onDisplayChange: (patch: Partial<DisplayOptions>) => void;
  onSetAllLayers: (visible: boolean) => void;
  viewMode: ViewMode;
};

export default function DisplayManagerPanel({
  open,
  onClose,
  display,
  onDisplayChange,
  onSetAllLayers,
  viewMode,
}: DisplayManagerPanelProps) {
  const [query, setQuery] = useState('');
  const [expanded, setExpanded] = useState<Set<string>>(
    () => new Set(LAYER_GROUPS.map((g) => g.id)),
  );

  const filteredGroups = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return LAYER_GROUPS;
    return LAYER_GROUPS.map((group) => ({
      ...group,
      items: group.items.filter(
        (item) =>
          item.label.toLowerCase().includes(q)
          || item.key.toLowerCase().includes(q)
          || (item.hint?.toLowerCase().includes(q) ?? false),
      ),
    })).filter((group) => group.items.length > 0);
  }, [query]);

  const toggleGroup = (id: string) => {
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  if (!open) return null;

  return (
    <div className={`absolute right-14 top-4 z-[580] w-[280px] ${OVERLAY_PANEL_SHELL}`}>
      <div className={OVERLAY_PANEL_HEADER}>
        <div className="flex min-w-0 items-center gap-2">
          <Layers className="h-3.5 w-3.5 shrink-0 text-blue-300" />
          <h3 className={OVERLAY_PANEL_TITLE}>显示管理</h3>
        </div>
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => onSetAllLayers(true)}
            className={`${OVERLAY_PANEL_ACTION_BUTTON} !h-7 !w-auto gap-1 px-1.5 text-[10px]`}
            title="全显"
          >
            <Eye className="h-3 w-3" />
            全显
          </button>
          <button
            type="button"
            onClick={() => onSetAllLayers(false)}
            className={`${OVERLAY_PANEL_ACTION_BUTTON} !h-7 !w-auto gap-1 px-1.5 text-[10px]`}
            title="全隐"
          >
            <EyeOff className="h-3 w-3" />
            全隐
          </button>
          <button
            type="button"
            onClick={onClose}
            className={OVERLAY_PANEL_ACTION_BUTTON}
            title="关闭"
            aria-label="关闭显示管理"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      <div className="border-b border-slate-700 bg-slate-800 px-2 py-1.5">
        <div className="relative">
          <Search className="pointer-events-none absolute left-2 top-1/2 h-3 w-3 -translate-y-1/2 text-slate-500" />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="搜索图层…"
            className="w-full rounded-md border border-slate-600 bg-slate-900 py-1 pl-7 pr-2 text-[11px] text-slate-200 placeholder:text-slate-500 outline-none focus:border-blue-500/50"
          />
        </div>
      </div>

      <div className={`${OVERLAY_PANEL_BODY} max-h-[min(70vh,520px)] space-y-1.5 scrollbar-thin scrollbar-track-transparent scrollbar-thumb-slate-700`}>
        {filteredGroups.map((group) => {
          const isOpen = expanded.has(group.id);
          return (
            <div key={group.id} className="overflow-hidden rounded-lg border border-slate-700/80 bg-slate-800/50">
              <button
                type="button"
                onClick={() => toggleGroup(group.id)}
                className="flex w-full items-center justify-between px-2.5 py-1.5 text-left hover:bg-slate-700/40"
              >
                <span className="text-[11px] font-semibold text-slate-200">{group.title}</span>
                <span className="text-[10px] text-slate-500">{isOpen ? '收起' : '展开'}</span>
              </button>
              {isOpen && (
                <div className="space-y-0.5 border-t border-slate-700/80 px-2 py-1.5">
                  {group.items.map((item) => {
                    const Icon = item.icon;
                    const modeOk = !item.viewModes || item.viewModes.includes(viewMode);
                    const checked = Boolean(display[item.key]);
                    return (
                      <div
                        key={item.key}
                        className={`flex items-center justify-between gap-2 rounded-md px-1 py-1 ${
                          modeOk ? '' : 'opacity-45'
                        }`}
                        title={
                          !modeOk
                            ? `仅 ${item.viewModes?.join('/').toUpperCase()} 可用`
                            : item.hint
                        }
                      >
                        <div className="flex min-w-0 items-center gap-1.5">
                          <Icon
                            className={`h-3 w-3 shrink-0 ${checked && modeOk ? 'text-blue-300' : 'text-slate-500'}`}
                          />
                          <div className="min-w-0">
                            <div
                              className={`truncate text-[11px] ${
                                checked && modeOk ? 'text-slate-100' : 'text-slate-400'
                              }`}
                            >
                              {item.label}
                            </div>
                            {!modeOk && (
                              <div className="text-[9px] text-slate-500">
                                仅 {item.viewModes?.map((m) => m.toUpperCase()).join('/')}
                              </div>
                            )}
                            {modeOk && item.hint && (
                              <div className="truncate text-[9px] text-slate-500">{item.hint}</div>
                            )}
                          </div>
                        </div>
                        <Toggle
                          checked={checked}
                          disabled={!modeOk}
                          onChange={(value) => onDisplayChange({ [item.key]: value })}
                        />
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          );
        })}
        {filteredGroups.length === 0 && (
          <div className="py-6 text-center text-[11px] text-slate-500">无匹配图层</div>
        )}
      </div>
    </div>
  );
}
