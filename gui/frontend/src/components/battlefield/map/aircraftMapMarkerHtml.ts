import type { Aircraft } from '@/types/battlefield';
import { resolveAircraftAirframe } from '@/utils/airframeUtils';

const FIXED_WING_ICONS: Record<string, string> = {
  red: '/models/2d/red_plane.png',
  blue: '/models/2d/blue_plane.png',
};

function coalitionColors(coalition: string): { fill: string; stroke: string; glow: string } {
  if (coalition === 'red') {
    return { fill: '#ef4444', stroke: '#991b1b', glow: 'rgba(239,68,68,0.45)' };
  }
  return { fill: '#3b82f6', stroke: '#1e40af', glow: 'rgba(59,130,246,0.45)' };
}

function buildRotaryWingSvg(coalition: string, size: number): string {
  const { fill, stroke, glow } = coalitionColors(coalition);
  return `
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32" width="${size}" height="${size}" style="display:block;pointer-events:none;filter:drop-shadow(0 1px 2px ${glow});">
      <g fill="${fill}" stroke="${stroke}" stroke-width="0.75" stroke-linejoin="round">
        <line x1="16" y1="16" x2="9" y2="9" stroke-width="1.4" />
        <line x1="16" y1="16" x2="23" y2="9" stroke-width="1.4" />
        <line x1="16" y1="16" x2="9" y2="23" stroke-width="1.4" />
        <line x1="16" y1="16" x2="23" y2="23" stroke-width="1.4" />
        <circle cx="9" cy="9" r="2.6" fill="none" stroke-width="0.9" />
        <circle cx="23" cy="9" r="2.6" fill="none" stroke-width="0.9" />
        <circle cx="9" cy="23" r="2.6" fill="none" stroke-width="0.9" />
        <circle cx="23" cy="23" r="2.6" fill="none" stroke-width="0.9" />
        <ellipse cx="16" cy="16" rx="2.4" ry="4.8" />
      </g>
    </svg>
  `.trim();
}

function buildFixedWingImg(coalition: string, size: number): string {
  const src = FIXED_WING_ICONS[coalition] || FIXED_WING_ICONS.blue;
  return `<img src="${src}" alt="" style="width:${size}px;height:${size}px;max-width:${size}px;max-height:${size}px;display:block;pointer-events:none;object-fit:contain;background:transparent;" draggable="false" />`;
}

export function buildAircraftIconBodyHtml(aircraft: Aircraft, iconSize: number): string {
  const airframe = resolveAircraftAirframe(aircraft);
  if (airframe === 'rotary_wing') {
    return buildRotaryWingSvg(aircraft.coalition, iconSize);
  }
  return buildFixedWingImg(aircraft.coalition, iconSize);
}

export function buildAircraftMarkerHtml(options: {
  aircraft: Aircraft;
  heading: number;
  iconSize: number;
  showLabel: boolean;
  displayName: string;
  fontSize: number;
}): string {
  const { aircraft, heading, iconSize, showLabel, displayName, fontSize } = options;
  const color = aircraft.coalition === 'red' ? '#ef4444' : '#3b82f6';
  const body = buildAircraftIconBodyHtml(aircraft, iconSize);
  return `
    <div class="bf-entity-rotator" style="transform: rotate(${heading}deg); text-align: center; width: ${iconSize}px; height: ${iconSize}px;">
      ${body}
    </div>
    ${
      showLabel
        ? `<div style="color:${color}; font-size:${fontSize}px; text-align:center; margin-top:2px; font-weight:bold; text-shadow:1px 1px 2px rgba(0,0,0,0.9), -1px -1px 2px rgba(255,255,255,0.5); white-space:nowrap;">${displayName}</div>`
        : ''
    }
  `.trim();
}
