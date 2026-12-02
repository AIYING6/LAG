import { Plane, Fan } from 'lucide-react';

import {
  FIXED_WING_INIT_SPEED_MPS,
  ROTARY_INIT_SPEED_MPS,
  getAirframeDefaultAltitudeM,
} from '@/utils/airframeUtils';
import { getAircraftModelConfig } from '@/types/scenarioConfig';

type AirframeCardSpec = {
  key: 'fixed_wing' | 'rotary_wing';
  modelName: string;
  airframeLabel: string;
  summary: string;
  icon: typeof Plane;
  accent: string;
  accentRing: string;
};

const AIRFRAME_CARDS: AirframeCardSpec[] = [
  {
    key: 'fixed_wing',
    modelName: '翼龙-1',
    airframeLabel: '固定翼',
    summary: '中空长航时察打一体平台，适合广域搜索与对抗打击。',
    icon: Plane,
    accent: 'text-sky-300',
    accentRing: 'ring-sky-500/30 bg-sky-500/10',
  },
  {
    key: 'rotary_wing',
    modelName: '彩虹-811',
    airframeLabel: '旋翼',
    summary: '垂直起降多旋翼平台，适合近距侦察与编队伴随。',
    icon: Fan,
    accent: 'text-amber-300',
    accentRing: 'ring-amber-500/30 bg-amber-500/10',
  },
];

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-baseline justify-between gap-3 border-b border-slate-800/80 py-2 last:border-b-0">
      <span className="shrink-0 text-sm text-slate-500">{label}</span>
      <span className="min-w-0 truncate text-right font-mono text-sm font-medium text-slate-100">
        {value}
      </span>
    </div>
  );
}

export function ClusterAirframeInfoPanel() {
  return (
    <div className="space-y-4">
      <p className="text-sm leading-relaxed text-slate-400">
        本任务支持两种国产无人机型号：翼龙-1（固定翼）与彩虹-811（旋翼）。
      </p>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {AIRFRAME_CARDS.map((card) => {
          const config = getAircraftModelConfig(card.key);
          const Icon = card.icon;
          const cruise = card.key === 'rotary_wing' ? ROTARY_INIT_SPEED_MPS : FIXED_WING_INIT_SPEED_MPS;
          const alt = getAirframeDefaultAltitudeM(card.key);
          return (
            <div
              key={card.key}
              className="rounded-xl border border-slate-700/50 bg-slate-950/40 p-4"
            >
              <div className="mb-3 flex items-start gap-3">
                <div
                  className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-lg ring-1 ${card.accentRing} ${card.accent}`}
                >
                  <Icon className="h-5 w-5" />
                </div>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-lg font-semibold tracking-tight text-slate-50">
                      {card.modelName}
                    </span>
                    <span className="rounded-md bg-slate-800/80 px-2 py-0.5 text-xs text-slate-400 ring-1 ring-slate-700/50">
                      {card.airframeLabel}
                    </span>
                  </div>
                  <p className="mt-1 text-sm leading-relaxed text-slate-500">{card.summary}</p>
                </div>
              </div>
              <div className="grid grid-cols-1 gap-x-6 sm:grid-cols-2">
                <Metric label="巡航速度" value={`${cruise} m/s`} />
                <Metric label="默认高度" value={`${alt} m`} />
                <Metric label="最大挂弹" value={`${config?.maxMissiles ?? '—'} 枚`} />
                <Metric label="默认导弹" value={config?.defaultMissile ?? '—'} />
                <Metric label="默认雷达" value={config?.defaultRadar ?? '—'} />
                <Metric
                  label="传感器"
                  value={(config?.defaultSensors ?? []).join(' / ') || '—'}
                />
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

export default ClusterAirframeInfoPanel;
