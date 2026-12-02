import { memo, useEffect, useMemo, useRef } from 'react';
import { useFrame } from '@react-three/fiber';
import * as THREE from 'three';
import type { Position3D } from '@/types/battlefield';
import { getRadarAttachedOriginOffset } from '@/utils/coordinateConverter';
import { RADAR_COLORS } from './threatZoneVisuals';

interface Radar3DProps {
  /** 挂载在飞机姿态组内时继承父级变换，不再单独设置世界坐标/朝向 */
  attached?: boolean;
  position?: Position3D;
  heading?: number;
  attitude?: {
    heading: number;
    pitch?: number;
  };
  range: number;
  azimuthFov?: number;
  elevationFov?: number;
  scanAzimuth?: number;
  coalition: 'red' | 'blue';
  visible?: boolean;
  animationFps?: number;
  locked?: boolean;
  dimmed?: boolean;
}

const AZIMUTH_SEGMENTS = 24;
const ELEVATION_SEGMENTS = 10;

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

function pointOnSector(
  az: number,
  el: number,
  dist: number,
): [number, number, number] {
  const cosEl = Math.cos(el);
  const sinEl = Math.sin(el);
  return [
    dist * cosEl * Math.sin(az),
    dist * sinEl,
    -dist * cosEl * Math.cos(az),
  ];
}

/** 实心雷达楔形：底面扇形 + 外曲面 + 左右侧壁，避免只有顶面可见 */
function createSolidRadarWedgeGeometry(
  range: number,
  azimuthFovDeg: number,
  elevationFovDeg: number,
): THREE.BufferGeometry {
  const azHalf = (clamp(azimuthFovDeg, 4, 360) / 2) * (Math.PI / 180);
  const elMax = clamp(elevationFovDeg, 4, 89) * (Math.PI / 180);
  const vertices: number[] = [0, 0, 0];
  const indices: number[] = [];
  const rowStride = AZIMUTH_SEGMENTS + 1;

  for (let j = 0; j <= ELEVATION_SEGMENTS; j += 1) {
    const el = (elMax * j) / ELEVATION_SEGMENTS;
    for (let i = 0; i <= AZIMUTH_SEGMENTS; i += 1) {
      const az = -azHalf + (2 * azHalf * i) / AZIMUTH_SEGMENTS;
      vertices.push(...pointOnSector(az, el, range));
    }
  }

  const ringIndex = (ring: number, azIdx: number) => 1 + ring * rowStride + azIdx;

  // 底面水平扇形（机头 → 地平线弧）
  for (let i = 0; i < AZIMUTH_SEGMENTS; i += 1) {
    indices.push(0, ringIndex(0, i), ringIndex(0, i + 1));
  }

  // 外曲面（各仰角环之间）
  for (let j = 0; j < ELEVATION_SEGMENTS; j += 1) {
    for (let i = 0; i < AZIMUTH_SEGMENTS; i += 1) {
      const a = ringIndex(j, i);
      const b = ringIndex(j, i + 1);
      const c = ringIndex(j + 1, i + 1);
      const d = ringIndex(j + 1, i);
      indices.push(a, b, c);
      indices.push(a, c, d);
    }
  }

  // 左右侧壁
  const leftH = ringIndex(0, 0);
  const leftT = ringIndex(ELEVATION_SEGMENTS, 0);
  const rightH = ringIndex(0, AZIMUTH_SEGMENTS);
  const rightT = ringIndex(ELEVATION_SEGMENTS, AZIMUTH_SEGMENTS);
  indices.push(0, leftT, leftH);
  indices.push(0, rightH, rightT);

  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(vertices, 3));
  geometry.setIndex(indices);
  geometry.computeVertexNormals();
  return geometry;
}

function createSphericalSectorGeometry(
  range: number,
  azimuthFovDeg: number,
  elevationFovDeg: number,
  shellStart = 0,
): THREE.BufferGeometry {
  if (shellStart <= 0) {
    return createSolidRadarWedgeGeometry(range, azimuthFovDeg, elevationFovDeg);
  }

  const azHalf = (clamp(azimuthFovDeg, 4, 360) / 2) * (Math.PI / 180);
  const elMax = clamp(elevationFovDeg, 4, 89) * (Math.PI / 180);
  const near = clamp(shellStart, 0, range * 0.45);
  const vertices: number[] = [];
  const indices: number[] = [];

  for (let i = 0; i <= AZIMUTH_SEGMENTS; i += 1) {
    const az = -azHalf + (2 * azHalf * i) / AZIMUTH_SEGMENTS;
    for (let j = 0; j <= ELEVATION_SEGMENTS; j += 1) {
      const el = (elMax * j) / ELEVATION_SEGMENTS;
      const dist = near + ((range - near) * j) / ELEVATION_SEGMENTS;
      vertices.push(...pointOnSector(az, el, dist));
    }
  }

  const rowStride = ELEVATION_SEGMENTS + 1;
  for (let i = 0; i < AZIMUTH_SEGMENTS; i += 1) {
    for (let j = 0; j < ELEVATION_SEGMENTS; j += 1) {
      const a = i * rowStride + j;
      const b = (i + 1) * rowStride + j;
      const c = (i + 1) * rowStride + (j + 1);
      const d = i * rowStride + (j + 1);
      indices.push(a, b, c);
      indices.push(a, c, d);
    }
  }

  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(vertices, 3));
  geometry.setIndex(indices);
  geometry.computeVertexNormals();
  return geometry;
}

function createSectorArcPositions(
  range: number,
  azimuthFovDeg: number,
  elevationFovDeg: number,
): {
  horizonArc: Float32Array;
  leftEdge: Float32Array;
  rightEdge: Float32Array;
  topArc: Float32Array;
  centerAxis: Float32Array;
} {
  const azHalf = (clamp(azimuthFovDeg, 4, 360) / 2) * (Math.PI / 180);
  const elMax = clamp(elevationFovDeg, 4, 89) * (Math.PI / 180);
  const horizon: number[] = [0, 0, 0];
  const left: number[] = [0, 0, 0];
  const right: number[] = [0, 0, 0];
  const top: number[] = [];

  for (let i = 0; i <= AZIMUTH_SEGMENTS; i += 1) {
    const az = -azHalf + (2 * azHalf * i) / AZIMUTH_SEGMENTS;
    horizon.push(
      range * Math.sin(az),
      0,
      -range * Math.cos(az),
    );
  }

  for (let j = 0; j <= ELEVATION_SEGMENTS; j += 1) {
    const el = (elMax * j) / ELEVATION_SEGMENTS;
    const cosEl = Math.cos(el);
    const sinEl = Math.sin(el);
    left.push(
      range * cosEl * Math.sin(-azHalf),
      range * sinEl,
      -range * cosEl * Math.cos(-azHalf),
    );
    right.push(
      range * cosEl * Math.sin(azHalf),
      range * sinEl,
      -range * cosEl * Math.cos(azHalf),
    );
  }

  for (let i = 0; i <= AZIMUTH_SEGMENTS; i += 1) {
    const az = -azHalf + (2 * azHalf * i) / AZIMUTH_SEGMENTS;
    const cosEl = Math.cos(elMax);
    const sinEl = Math.sin(elMax);
    top.push(
      range * cosEl * Math.sin(az),
      range * sinEl,
      -range * cosEl * Math.cos(az),
    );
  }

  const axisEl = elMax * 0.35;
  const centerAxis = new Float32Array([
    0, 0, 0,
    0, range * Math.sin(axisEl) * 0.15,
    -range * Math.cos(axisEl),
  ]);

  return {
    horizonArc: new Float32Array(horizon),
    leftEdge: new Float32Array(left),
    rightEdge: new Float32Array(right),
    topArc: new Float32Array(top),
    centerAxis,
  };
}

function Radar3D({
  attached = false,
  position = [0, 0, 0],
  heading = 0,
  attitude,
  range,
  azimuthFov = 120,
  elevationFov = 55,
  scanAzimuth = 0,
  coalition,
  visible = true,
  animationFps = 30,
  locked = false,
  dimmed = false,
}: Radar3DProps) {
  const groupRef = useRef<THREE.Group>(null);
  const beamRef = useRef<THREE.Group>(null);
  const sweepPhaseRef = useRef(0);
  const sweepAccumulatorRef = useRef(0);

  const palette = coalition === 'blue' ? RADAR_COLORS.blue : RADAR_COLORS.red;
  const fillOpacity = dimmed ? palette.dimmedFillOpacity : palette.fillOpacity;
  const edgeOpacity = dimmed ? palette.dimmedEdgeOpacity : palette.edgeOpacity;
  const beamOpacity = dimmed ? palette.beamOpacity * 0.65 : palette.beamOpacity;
  const coreOpacity = dimmed ? palette.coreOpacity * 0.55 : palette.coreOpacity;
  const effectiveAzimuth = azimuthFov >= 359 ? 120 : azimuthFov;
  const displayElevation = clamp(Math.min(elevationFov, 28), 8, 89);
  const shellStart = 0;
  const originOffset = attached ? getRadarAttachedOriginOffset() : 0;
  const volumeOpacity = attached ? fillOpacity * 0.72 : fillOpacity;
  const beamFillOpacity = attached ? beamOpacity * 0.58 : (locked ? beamOpacity + 0.12 : beamOpacity);

  const volumeGeometry = useMemo(
    () => createSphericalSectorGeometry(range, effectiveAzimuth, displayElevation, shellStart),
    [range, effectiveAzimuth, displayElevation, shellStart],
  );

  const arcPositions = useMemo(
    () => createSectorArcPositions(range, effectiveAzimuth, displayElevation),
    [range, effectiveAzimuth, displayElevation],
  );

  const coreGeometry = useMemo(() => {
    if (attached) return null;
    const coreWidth = locked ? 6 : 10;
    return createSphericalSectorGeometry(range * 0.92, coreWidth, displayElevation * 0.75);
  }, [attached, range, displayElevation, locked]);

  const beamGeometry = useMemo(() => {
    const beamWidth = locked ? 7 : 12;
    return createSphericalSectorGeometry(range, beamWidth, displayElevation * 0.8, shellStart);
  }, [range, displayElevation, locked, shellStart]);

  const groundRing = useMemo(() => {
    const segments = 64;
    const positions: number[] = [];
    for (let i = 0; i <= segments; i += 1) {
      const theta = (i / segments) * Math.PI * 2;
      positions.push(range * Math.sin(theta), 0, -range * Math.cos(theta));
    }
    return new Float32Array(positions);
  }, [range]);

  useEffect(() => () => {
    volumeGeometry.dispose();
    beamGeometry.dispose();
    coreGeometry?.dispose();
  }, [volumeGeometry, beamGeometry, coreGeometry]);

  useFrame((_, delta) => {
    if (!visible) return;

    if (!attached) {
      const group = groupRef.current;
      if (group) {
        group.position.set(position[0], position[1], position[2]);
        const headingRad = ((attitude?.heading ?? heading) * Math.PI) / 180;
        group.rotation.set(0, Math.PI - headingRad, 0);
      }
    }

    if (!beamRef.current || animationFps <= 0 || locked) return;

    sweepAccumulatorRef.current += delta;
    const sweepInterval = 1 / animationFps;
    if (sweepAccumulatorRef.current < sweepInterval) return;

    const stepDelta = sweepAccumulatorRef.current;
    sweepAccumulatorRef.current = 0;
    sweepPhaseRef.current += stepDelta * 1.6;
    if (sweepPhaseRef.current > Math.PI * 2) {
      sweepPhaseRef.current -= Math.PI * 2;
    }

    const azHalf = (clamp(effectiveAzimuth, 4, 360) / 2) * (Math.PI / 180);
    beamRef.current.rotation.y = Math.sin(sweepPhaseRef.current) * azHalf * 0.85 + (scanAzimuth * Math.PI) / 180;
  });

  if (!visible) return null;

  const radarRenderOrder = attached ? 0 : 10;
  const lineRenderOrder = attached ? 1 : 13;
  const beamRenderOrder = attached ? 2 : 14;

  return (
    <group
      ref={groupRef}
      position={attached ? [0, 0, originOffset] : undefined}
      rotation={attached ? [0, Math.PI, 0] : undefined}
    >
        <mesh geometry={volumeGeometry} renderOrder={radarRenderOrder}>
          <meshBasicMaterial
            color={palette.volume}
            transparent
            opacity={volumeOpacity}
            side={THREE.DoubleSide}
            depthWrite={false}
            depthTest
          />
        </mesh>

        {!attached && (
          <lineLoop renderOrder={11}>
            <bufferGeometry>
              <bufferAttribute
                attach="attributes-position"
                array={groundRing}
                count={groundRing.length / 3}
                itemSize={3}
              />
            </bufferGeometry>
            <lineBasicMaterial
              color={palette.edge}
              transparent
              opacity={dimmed ? palette.groundRingOpacity * 0.65 : palette.groundRingOpacity}
              depthWrite={false}
              depthTest
            />
          </lineLoop>
        )}

        {coreGeometry && (
          <mesh geometry={coreGeometry} renderOrder={12}>
            <meshBasicMaterial
              color={palette.beamCore}
              transparent
              opacity={coreOpacity}
              side={THREE.DoubleSide}
              depthWrite={false}
              depthTest
            />
          </mesh>
        )}

        <line renderOrder={lineRenderOrder}>
          <bufferGeometry>
            <bufferAttribute attach="attributes-position" array={arcPositions.centerAxis} count={2} itemSize={3} />
          </bufferGeometry>
          <lineBasicMaterial color={palette.axis} transparent opacity={dimmed ? 0.45 : 0.9} depthWrite={false} depthTest />
        </line>

        <lineLoop renderOrder={lineRenderOrder}>
          <bufferGeometry>
            <bufferAttribute attach="attributes-position" array={arcPositions.horizonArc} count={arcPositions.horizonArc.length / 3} itemSize={3} />
          </bufferGeometry>
          <lineBasicMaterial color={palette.edge} transparent opacity={edgeOpacity} depthWrite={false} depthTest />
        </lineLoop>

        <line renderOrder={lineRenderOrder}>
          <bufferGeometry>
            <bufferAttribute attach="attributes-position" array={arcPositions.leftEdge} count={arcPositions.leftEdge.length / 3} itemSize={3} />
          </bufferGeometry>
          <lineBasicMaterial color={palette.edge} transparent opacity={edgeOpacity * 0.9} depthWrite={false} depthTest />
        </line>

        <line renderOrder={lineRenderOrder}>
          <bufferGeometry>
            <bufferAttribute attach="attributes-position" array={arcPositions.rightEdge} count={arcPositions.rightEdge.length / 3} itemSize={3} />
          </bufferGeometry>
          <lineBasicMaterial color={palette.edge} transparent opacity={edgeOpacity * 0.9} depthWrite={false} depthTest />
        </line>

        <lineLoop renderOrder={lineRenderOrder}>
          <bufferGeometry>
            <bufferAttribute attach="attributes-position" array={arcPositions.topArc} count={arcPositions.topArc.length / 3} itemSize={3} />
          </bufferGeometry>
          <lineBasicMaterial color={palette.edge} transparent opacity={edgeOpacity * 0.75} depthWrite={false} depthTest />
        </lineLoop>

        <group ref={beamRef} rotation={[0, (scanAzimuth * Math.PI) / 180, 0]}>
          <mesh geometry={beamGeometry} renderOrder={beamRenderOrder}>
            <meshBasicMaterial
              color={palette.beamCore}
              transparent
              opacity={beamFillOpacity}
              side={THREE.DoubleSide}
              depthWrite={false}
              depthTest
            />
          </mesh>
        </group>
    </group>
  );
}

export default memo(Radar3D);
