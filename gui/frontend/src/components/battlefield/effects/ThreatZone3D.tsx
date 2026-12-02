/**
 * 3D 威胁区 — 半透明线框球体（经纬线同心环）
 */

import { useEffect, useMemo } from 'react';
import * as THREE from 'three';
import type { Position3D, ThreatZoneType } from '@/types/battlefield';
import {
  THREAT_WIRE_LATITUDE_RINGS,
  THREAT_WIRE_LONGITUDE_LINES,
  THREAT_WIRE_RING_SEGMENTS,
  getThreatSpherePalette,
} from './threatZoneVisuals';

interface ThreatZone3DProps {
  center: Position3D;
  radius: number;
  type: ThreatZoneType;
  coalition: 'red' | 'blue';
  visible?: boolean;
}

function buildLatitudeRing(radius: number, phi: number): Float32Array {
  const y = radius * Math.cos(phi);
  const ringRadius = radius * Math.sin(phi);
  const positions: number[] = [];
  for (let i = 0; i <= THREAT_WIRE_RING_SEGMENTS; i += 1) {
    const theta = (i / THREAT_WIRE_RING_SEGMENTS) * Math.PI * 2;
    positions.push(ringRadius * Math.cos(theta), y, ringRadius * Math.sin(theta));
  }
  return new Float32Array(positions);
}

function buildLongitudeArc(radius: number, theta: number): Float32Array {
  const positions: number[] = [];
  const segments = Math.max(16, Math.floor(THREAT_WIRE_RING_SEGMENTS / 2));
  for (let i = 0; i <= segments; i += 1) {
    const phi = (i / segments) * Math.PI;
    const sinPhi = Math.sin(phi);
    const cosPhi = Math.cos(phi);
    positions.push(
      radius * sinPhi * Math.cos(theta),
      radius * cosPhi,
      radius * sinPhi * Math.sin(theta),
    );
  }
  return new Float32Array(positions);
}

export default function ThreatZone3D({
  center,
  radius,
  type,
  coalition,
  visible = true,
}: ThreatZone3DProps) {
  const palette = getThreatSpherePalette(coalition);
  const typeBoost = type === 'no_escape_zone' ? 0.04 : type === 'sam' ? 0.02 : 0;

  const wireframeLines = useMemo(() => {
    const latitude: Float32Array[] = [];
    for (let i = 1; i < THREAT_WIRE_LATITUDE_RINGS; i += 1) {
      const phi = (i / THREAT_WIRE_LATITUDE_RINGS) * Math.PI;
      latitude.push(buildLatitudeRing(radius, phi));
    }

    const longitude: Float32Array[] = [];
    for (let i = 0; i < THREAT_WIRE_LONGITUDE_LINES; i += 1) {
      const theta = (i / THREAT_WIRE_LONGITUDE_LINES) * Math.PI * 2;
      longitude.push(buildLongitudeArc(radius, theta));
    }

    const equator = buildLatitudeRing(radius, Math.PI / 2);
    return { latitude, longitude, equator };
  }, [radius]);

  const outerRing = useMemo(
    () => buildLatitudeRing(radius, Math.PI / 2),
    [radius],
  );

  if (!visible) return null;

  const fillOpacity = palette.fillOpacity + typeBoost;
  const wireOpacity = palette.wireOpacity + typeBoost;

  return (
    <group position={center}>
      <mesh>
        <sphereGeometry args={[radius, 48, 32]} />
        <meshBasicMaterial
          color={palette.fill}
          transparent
          opacity={fillOpacity}
          depthWrite={false}
          side={THREE.DoubleSide}
        />
      </mesh>

      <lineLoop>
        <bufferGeometry>
          <bufferAttribute
            attach="attributes-position"
            array={outerRing}
            count={outerRing.length / 3}
            itemSize={3}
          />
        </bufferGeometry>
        <lineBasicMaterial color={palette.stroke} transparent opacity={wireOpacity} />
      </lineLoop>

      {wireframeLines.latitude.map((positions, index) => (
        <lineLoop key={`lat-${index}`}>
          <bufferGeometry>
            <bufferAttribute
              attach="attributes-position"
              array={positions}
              count={positions.length / 3}
              itemSize={3}
            />
          </bufferGeometry>
          <lineBasicMaterial
            color={palette.stroke}
            transparent
            opacity={wireOpacity * (0.45 + (index / THREAT_WIRE_LATITUDE_RINGS) * 0.35)}
          />
        </lineLoop>
      ))}

      {wireframeLines.longitude.map((positions, index) => (
        <line key={`lon-${index}`}>
          <bufferGeometry>
            <bufferAttribute
              attach="attributes-position"
              array={positions}
              count={positions.length / 3}
              itemSize={3}
            />
          </bufferGeometry>
          <lineBasicMaterial
            color={palette.stroke}
            transparent
            opacity={wireOpacity * 0.55}
          />
        </line>
      ))}
    </group>
  );
}
