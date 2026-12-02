/**
 * 演示模式数据生成器
 * 生成逼真的 3v2 协同空战模拟数据
 */

import type { Aircraft, Missile, ThreatZone, BattlefieldEvent } from '@/types/battlefield';

const CENTER_LAT = 35.0;
const CENTER_LON = 118.0;

/** 生成单架飞机的动态位置 */
function pos(baseLon: number, baseLat: number, baseAlt: number, t: number, freq: number, amp: number, phase = 0) {
  return {
    lon: baseLon + Math.sin(t * freq + phase) * amp,
    lat: baseLat + Math.cos(t * freq * 0.8 + phase) * amp,
    alt: baseAlt + Math.sin(t * freq * 1.2 + phase) * (baseAlt * 0.03),
  };
}

export function generateDemoAircrafts(time: number): Aircraft[] {
  return [
    // 蓝方
    { id: 'blue-1', name: 'J-20 长机', coalition: 'blue', type: 'J-20', status: 'active',
      position: pos(CENTER_LON - 0.15, CENTER_LAT + 0.1, 8500, time, 0.3, 0.02),
      attitude: { heading: 45 + Math.sin(time * 0.3) * 15, pitch: Math.sin(time * 0.5) * 3, roll: Math.sin(time * 0.4) * 8 },
      velocity: { speed: 280 + Math.sin(time * 0.3) * 20, vx: 200, vy: 200, vz: Math.sin(time * 0.5) * 5 },
      fuel: 0.75, health: 1.0,
    },
    { id: 'blue-2', name: 'J-16 僚机A', coalition: 'blue', type: 'J-16', status: 'active',
      position: pos(CENTER_LON - 0.18, CENTER_LAT + 0.08, 8200, time, 0.3, 0.02, 0.5),
      attitude: { heading: 48 + Math.sin(time * 0.3 + 0.5) * 12, pitch: Math.sin(time * 0.5 + 1) * 2, roll: Math.sin(time * 0.4 + 1) * 6 },
      velocity: { speed: 275 + Math.sin(time * 0.3 + 1) * 18, vx: 195, vy: 195, vz: Math.sin(time * 0.5 + 1) * 4 },
      fuel: 0.68, health: 1.0,
    },
    { id: 'blue-3', name: 'GJ-11 无人机', coalition: 'blue', type: 'GJ-11', status: 'active',
      position: pos(CENTER_LON - 0.12, CENTER_LAT + 0.12, 7800, time, 0.4, 0.03),
      attitude: { heading: 50 + Math.sin(time * 0.4) * 20, pitch: Math.sin(time * 0.4) * 5, roll: Math.sin(time * 0.35) * 12 },
      velocity: { speed: 250 + Math.sin(time * 0.4) * 30, vx: 180, vy: 180, vz: Math.sin(time * 0.4) * 8 },
      fuel: 0.82, health: 1.0,
    },
    // 红方
    { id: 'red-1', name: 'F-22 长机', coalition: 'red', type: 'F-22A', status: 'active',
      position: pos(CENTER_LON + 0.15, CENTER_LAT - 0.05, 9000, time, 0.25, 0.02, 2),
      attitude: { heading: 225 + Math.sin(time * 0.25 + 2) * 15, pitch: Math.sin(time * 0.4 + 2) * 3, roll: Math.sin(time * 0.35 + 2) * 10 },
      velocity: { speed: 300 + Math.sin(time * 0.25 + 2) * 25, vx: -210, vy: -210, vz: Math.sin(time * 0.4 + 2) * 6 },
      fuel: 0.62, health: 1.0,
    },
    { id: 'red-2', name: 'F-35 僚机', coalition: 'red', type: 'F-35A', status: 'active',
      position: pos(CENTER_LON + 0.18, CENTER_LAT - 0.08, 8700, time, 0.25, 0.02, 3),
      attitude: { heading: 220 + Math.sin(time * 0.25 + 3) * 12, pitch: Math.sin(time * 0.4 + 3) * 2, roll: Math.sin(time * 0.35 + 3) * 8 },
      velocity: { speed: 290 + Math.sin(time * 0.25 + 3) * 20, vx: -205, vy: -205, vz: Math.sin(time * 0.4 + 3) * 4 },
      fuel: 0.58, health: 0.85,
    },
  ];
}

export function generateDemoMissiles(time: number): Missile[] {
  const missiles: Missile[] = [];
  if (time > 15 && time < 60) {
    missiles.push({
      id: 'missile-1', coalition: 'blue', target_id: 'red-2', type: 'PL-15',
      status: 'active', parent_id: 'blue-1',
      position: { lon: CENTER_LON - 0.15 + (time - 15) * 0.005, lat: CENTER_LAT + 0.1 - (time - 15) * 0.003, alt: 8500 + Math.sin(time) * 100 },
      velocity: { speed: 1200, vx: 800, vy: -500, vz: Math.sin(time) * 20 },
      attitude: { heading: 135, pitch: -2 },
    });
  }
  if (time > 25 && time < 70) {
    missiles.push({
      id: 'missile-2', coalition: 'red', target_id: 'blue-3', type: 'AIM-120D',
      status: 'active', parent_id: 'red-1',
      position: { lon: CENTER_LON + 0.15 - (time - 25) * 0.005, lat: CENTER_LAT - 0.05 + (time - 25) * 0.004, alt: 9000 - Math.sin(time) * 150 },
      velocity: { speed: 1350, vx: -900, vy: 600, vz: -Math.sin(time) * 30 },
      attitude: { heading: 315, pitch: -3 },
    });
  }
  return missiles;
}

export function generateDemoThreatZones(): ThreatZone[] {
  return [
    { id: 'tz-1', type: 'no_escape_zone', center: { lon: CENTER_LON + 0.05, lat: CENTER_LAT - 0.02 }, radius: 15000, threat_level: 0.8, coalition: 'red' },
    { id: 'tz-2', type: 'radar', center: { lon: CENTER_LON + 0.15, lat: CENTER_LAT - 0.05 }, radius: 80000, threat_level: 0.5, coalition: 'red' },
    { id: 'tz-3', type: 'radar', center: { lon: CENTER_LON - 0.15, lat: CENTER_LAT + 0.1 }, radius: 75000, threat_level: 0.4, coalition: 'blue' },
  ];
}

/** 按时间触发的脚本化事件 */
const DEMO_SCRIPT: Array<{ time: number; events: Omit<BattlefieldEvent, 'id'>[] }> = [
  { time: 0, events: [
    { timestamp: 0, type: 'episode_start', priority: 'medium', message: '对抗仿真回合开始 - 3v2 协同空战', coalition: 'blue' },
  ]},
  { time: 5, events: [
    { timestamp: 5, type: 'radar_lock', priority: 'high', coalition: 'blue', source_id: 'blue-1', target_id: 'red-1', message: 'J-20 长机雷达锁定 F-22 长机' },
  ]},
  { time: 8, events: [
    { timestamp: 8, type: 'formation_change', priority: 'medium', coalition: 'blue', message: '蓝方编队转换为攻击队形' },
  ]},
  { time: 12, events: [
    { timestamp: 12, type: 'rwr_alert', priority: 'high', coalition: 'blue', source_id: 'blue-3', message: 'GJ-11 无人机探测到雷达告警信号' },
  ]},
  { time: 15, events: [
    { timestamp: 15, type: 'missile_launch', priority: 'critical', coalition: 'blue', source_id: 'blue-1', target_id: 'red-2', message: 'J-20 发射 PL-15 → F-35 僚机' },
    { timestamp: 15, type: 'tactic_change', priority: 'medium', coalition: 'blue', source_id: 'blue-3', message: 'GJ-11 切换战术：前出诱饵' },
  ]},
  { time: 20, events: [
    { timestamp: 20, type: 'countermeasure_deploy', priority: 'high', coalition: 'red', source_id: 'red-2', message: 'F-35 释放箔条和热焰弹' },
  ]},
  { time: 25, events: [
    { timestamp: 25, type: 'missile_launch', priority: 'critical', coalition: 'red', source_id: 'red-1', target_id: 'blue-3', message: 'F-22 发射 AIM-120D → GJ-11 无人机' },
    { timestamp: 25, type: 'maws_alert', priority: 'critical', coalition: 'blue', source_id: 'blue-3', message: 'GJ-11 导弹逼近告警!' },
  ]},
  { time: 32, events: [
    { timestamp: 32, type: 'communication', priority: 'medium', coalition: 'blue', source_id: 'blue-1', message: '蓝方数据链：共享红方航迹数据' },
  ]},
  { time: 38, events: [
    { timestamp: 38, type: 'fuel_warning', priority: 'high', coalition: 'red', source_id: 'red-2', message: 'F-35 燃料低于30%' },
  ]},
];

let _firedScriptIndices = new Set<number>();

export function resetDemoScript() {
  _firedScriptIndices = new Set();
}

export function generateDemoEvents(time: number): BattlefieldEvent[] {
  const result: BattlefieldEvent[] = [];
  DEMO_SCRIPT.forEach((entry, idx) => {
    if (Math.floor(time) >= entry.time && !_firedScriptIndices.has(idx)) {
      _firedScriptIndices.add(idx);
      entry.events.forEach(e => {
        result.push({ ...e, id: `evt-${idx}-${Math.random().toString(36).slice(2, 6)}` } as BattlefieldEvent);
      });
    }
  });
  return result;
}

export const DEMO_CENTER: [number, number] = [CENTER_LAT, CENTER_LON];
