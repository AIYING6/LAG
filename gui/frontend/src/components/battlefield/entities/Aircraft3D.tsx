import { memo, useMemo, useRef } from 'react';
import { extend, useFrame, useLoader } from '@react-three/fiber';
import { Text } from '@react-three/drei';
import * as THREE from 'three';
import { OBJLoader } from 'three/examples/jsm/loaders/OBJLoader.js';
import type { Aircraft3DRuntime } from '@/types/battlefield';
import { getAircraftDisplayName } from '../utils/entityDisplay';
import Radar3D from '../effects/Radar3D';
import type { RadarVisualizationParams } from '../utils/radarVisualization';
import {
  AIRCRAFT_MODEL_DISPLAY_SCALE,
  getAircraftModelScale,
  VISUAL_ALTITUDE_DISPLAY_SCALE,
  VISUAL_DISTANCE_SCALE,
} from '@/utils/coordinateConverter';

extend({ Line_: THREE.Line });

interface Aircraft3DProps {
  runtime: Aircraft3DRuntime;
  visualVersion: number;
  selected?: boolean;
  showLabels?: boolean;
  labelFontSize?: number;
  showVelocity?: boolean;
  enableEffects?: boolean;
  showAltitudeLine?: boolean;
  simplified?: boolean;
  onClick?: () => void;
  radarOverlay?: (RadarVisualizationParams & { rangeScene: number }) | null;
}

const AIRCRAFT_SCALE = getAircraftModelScale();
/** 选中环、标签、尾焰等附属效果保持原视觉尺寸 */
const EFFECTS_VIS = 3;
const AIRCRAFT_OBJ_URL = '/models/3d/aircraft.obj';
const POSITION_CORRECTION_SPEED = 22;
const ATTITUDE_LERP_SPEED = 18;

function createCoalitionMaterial(coalition: 'red' | 'blue', status: string): THREE.MeshPhysicalMaterial {
  const isDestroyed = status === 'destroyed';
  const colors: Record<'red' | 'blue', { body: string }> = {
    red: { body: '#c03030' },
    blue: { body: '#2a5ea8' },
  };
  return new THREE.MeshPhysicalMaterial({
    color: isDestroyed ? '#555555' : colors[coalition].body,
    metalness: 0.82,
    roughness: 0.18,
    clearcoat: 0.4,
    clearcoatRoughness: 0.2,
    envMapIntensity: 0.6,
  });
}

function AircraftModel({
  coalition,
  status,
}: {
  coalition: 'red' | 'blue';
  status: string;
}) {
  const obj = useLoader(OBJLoader, AIRCRAFT_OBJ_URL);
  const model = useMemo(() => {
    const cloned = obj.clone(true);
    const material = createCoalitionMaterial(coalition, status);
    cloned.traverse((child) => {
      if ((child as THREE.Mesh).isMesh) {
        const mesh = child as THREE.Mesh;
        mesh.material = material;
        mesh.castShadow = true;
        mesh.receiveShadow = true;
        mesh.renderOrder = 20;
      }
    });
    return cloned;
  }, [obj, coalition, status]);

  return <primitive object={model} scale={[AIRCRAFT_SCALE, AIRCRAFT_SCALE, AIRCRAFT_SCALE]} />;
}

function AircraftFallbackGeometry({
  coalition,
  status,
}: {
  coalition: 'red' | 'blue';
  status: string;
}) {
  const material = useMemo(() => createCoalitionMaterial(coalition, status), [coalition, status]);
  return (
    <group scale={[AIRCRAFT_MODEL_DISPLAY_SCALE, AIRCRAFT_MODEL_DISPLAY_SCALE, AIRCRAFT_MODEL_DISPLAY_SCALE]}>
      <mesh material={material} renderOrder={20}>
        <boxGeometry args={[90, 20, 300]} />
      </mesh>
      <mesh material={material} position={[0, 0, 10]} renderOrder={20}>
        <boxGeometry args={[360, 12, 70]} />
      </mesh>
      <mesh material={material} position={[0, 20, -90]} renderOrder={20}>
        <boxGeometry args={[140, 10, 45]} />
      </mesh>
      <mesh material={material} position={[0, 0, 185]} rotation={[Math.PI / 2, 0, 0]} renderOrder={20}>
        <coneGeometry args={[38, 90, 12]} />
      </mesh>
    </group>
  );
}

function Afterburner({
  coalition,
  runtime,
}: {
  coalition: 'red' | 'blue';
  runtime: Aircraft3DRuntime;
}) {
  const innerRef = useRef<THREE.Mesh>(null);
  const outerRef = useRef<THREE.Mesh>(null);
  const innerMaterialRef = useRef<THREE.MeshBasicMaterial>(null);
  const outerMaterialRef = useRef<THREE.MeshBasicMaterial>(null);
  const lightRef = useRef<THREE.PointLight>(null);
  const baseColor = coalition === 'blue' ? '#4488ff' : '#ff6622';

  useFrame(({ clock }) => {
    const speed = runtime.motion.velocity.speed;
    const intensity = Math.min(1, speed / 300);
    const active = speed >= 30;
    const t = clock.getElapsedTime();
    const flicker = 0.7 + 0.3 * Math.sin(t * 25) * Math.cos(t * 17);

    if (innerRef.current) {
      innerRef.current.visible = active;
      const scaleZ = (1.2 + intensity * 2.5) * flicker;
      innerRef.current.scale.set(0.6, 0.6, scaleZ);
      innerRef.current.position.z = (-220 - scaleZ * 30) * EFFECTS_VIS;
    }
    if (outerRef.current) {
      outerRef.current.visible = active;
      const scaleZ = (1.5 + intensity * 3) * (0.8 + 0.2 * Math.sin(t * 22));
      outerRef.current.scale.set(1, 1, scaleZ);
      outerRef.current.position.z = (-230 - scaleZ * 35) * EFFECTS_VIS;
    }
    if (innerMaterialRef.current) {
      innerMaterialRef.current.opacity = active ? 0.65 * intensity : 0;
    }
    if (outerMaterialRef.current) {
      outerMaterialRef.current.opacity = active ? 0.4 * intensity : 0;
    }
    if (lightRef.current) {
      lightRef.current.visible = active;
      lightRef.current.intensity = active ? 1.2 * intensity : 0;
    }
  });

  return (
    <group>
      <mesh ref={innerRef} position={[0, 0, -220 * EFFECTS_VIS]} rotation={[-Math.PI / 2, 0, 0]}>
        <coneGeometry args={[30 * EFFECTS_VIS, 100 * EFFECTS_VIS, 12]} />
        <meshBasicMaterial
          ref={innerMaterialRef}
          color="#ffffff"
          transparent
          opacity={0}
          blending={THREE.AdditiveBlending}
          depthWrite={false}
        />
      </mesh>
      <mesh ref={outerRef} position={[0, 0, -240 * EFFECTS_VIS]} rotation={[-Math.PI / 2, 0, 0]}>
        <coneGeometry args={[45 * EFFECTS_VIS, 120 * EFFECTS_VIS, 12]} />
        <meshBasicMaterial
          ref={outerMaterialRef}
          color={baseColor}
          transparent
          opacity={0}
          blending={THREE.AdditiveBlending}
          depthWrite={false}
        />
      </mesh>
      <pointLight ref={lightRef} position={[0, 0, -230 * EFFECTS_VIS]} color={baseColor} intensity={0} distance={800 * EFFECTS_VIS} decay={2} />
    </group>
  );
}

function VelocityVector({
  runtime,
  color,
}: {
  runtime: Aircraft3DRuntime;
  color: string;
}) {
  const arrowRef = useRef<THREE.ArrowHelper>(null);
  const directionRef = useRef(new THREE.Vector3(0, 0, -1));

  useFrame(() => {
    if (!arrowRef.current) return;

    const velocity = runtime.motion.velocity;
    if (velocity.speed < 1) {
      arrowRef.current.visible = false;
      return;
    }

    arrowRef.current.visible = true;
    const len = Math.sqrt(velocity.vx ** 2 + velocity.vy ** 2 + velocity.vz ** 2);
    const dir = len > 0
      ? directionRef.current.set(velocity.vy / len, velocity.vz / len, -velocity.vx / len)
      : directionRef.current.set(0, 0, -1);
    const scale = Math.min(velocity.speed / 10, 500);
    arrowRef.current.setDirection(dir);
    arrowRef.current.setLength(scale, scale * 0.2, scale * 0.1);
  });

  return (
    <arrowHelper
      ref={arrowRef}
      args={[
        new THREE.Vector3(0, 0, -1),
        new THREE.Vector3(0, 0, 0),
        1,
        new THREE.Color(color),
        1,
        0.5,
      ]}
    />
  );
}

function lerpAngle(current: number, target: number, t: number): number {
  const diff = ((target - current + 540) % 360) - 180;
  return current + diff * t;
}

function Aircraft3D({
  runtime,
  selected = false,
  showLabels = true,
  labelFontSize = 180,
  showVelocity = false,
  enableEffects = true,
  showAltitudeLine = false,
  simplified = false,
  onClick,
  radarOverlay = null,
}: Aircraft3DProps) {
  const outerRef = useRef<THREE.Group>(null);
  const innerRef = useRef<THREE.Group>(null);
  const selRingRef = useRef<THREE.Group>(null);
  const altLineRef = useRef<THREE.Line>(null);
  const pulseRef = useRef<THREE.Mesh>(null);

  const initialMotion = runtime.motion;
  const targetPos = useRef(new THREE.Vector3(...initialMotion.position));
  const curPos = useRef(new THREE.Vector3(...initialMotion.position));
  const curAttitude = useRef({
    heading: initialMotion.attitude.heading,
    pitch: initialMotion.attitude.pitch,
    roll: initialMotion.attitude.roll,
  });
  const targetAttitude = useRef({
    heading: initialMotion.attitude.heading,
    pitch: initialMotion.attitude.pitch,
    roll: initialMotion.attitude.roll,
  });

  const color = useMemo(
    () => (runtime.status === 'destroyed' ? '#666' : runtime.coalition === 'blue' ? '#4a90e2' : '#e24a4a'),
    [runtime.coalition, runtime.status],
  );
  const accent = useMemo(() => (runtime.coalition === 'blue' ? '#60a5fa' : '#f87171'), [runtime.coalition]);

  const altLineGeo = useMemo(() => {
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.BufferAttribute(new Float32Array([0, 0, 0, 0, -1, 0]), 3));
    return geometry;
  }, []);

  const altLineMat = useMemo(
    () =>
      new THREE.LineDashedMaterial({
        color: runtime.coalition === 'blue' ? '#4a90e2' : '#e24a4a',
        dashSize: 600,
        gapSize: 450,
        transparent: true,
        opacity: 0.15,
      }),
    [runtime.coalition],
  );

  useFrame(({ clock }, delta) => {
    if (!outerRef.current || !innerRef.current) return;

    const motion = runtime.motion;
    const dt = Math.min(delta, 0.05);
    targetPos.current.set(...motion.position);
    targetAttitude.current.heading = motion.attitude.heading;
    targetAttitude.current.pitch = motion.attitude.pitch;
    targetAttitude.current.roll = motion.attitude.roll;

    const velX = motion.velocity.vy * VISUAL_DISTANCE_SCALE;
    const velY = motion.velocity.vz * VISUAL_ALTITUDE_DISPLAY_SCALE;
    const velZ = -motion.velocity.vx * VISUAL_DISTANCE_SCALE;
    if (motion.velocity.speed > 1) {
      curPos.current.x += velX * dt;
      curPos.current.y += velY * dt;
      curPos.current.z += velZ * dt;
    }

    const correction = Math.min(1, dt * POSITION_CORRECTION_SPEED);
    curPos.current.lerp(targetPos.current, correction);
    outerRef.current.position.copy(curPos.current);

    const attitudeLerp = Math.min(1, dt * ATTITUDE_LERP_SPEED);
    curAttitude.current.heading = lerpAngle(curAttitude.current.heading, targetAttitude.current.heading, attitudeLerp);
    curAttitude.current.pitch += (targetAttitude.current.pitch - curAttitude.current.pitch) * attitudeLerp;
    curAttitude.current.roll += (targetAttitude.current.roll - curAttitude.current.roll) * attitudeLerp;

    innerRef.current.rotation.set(0, 0, 0);
    innerRef.current.rotateY(Math.PI - (curAttitude.current.heading * Math.PI) / 180);
    innerRef.current.rotateX((curAttitude.current.pitch * Math.PI) / 180);
    innerRef.current.rotateZ((curAttitude.current.roll * Math.PI) / 180);

    if (altLineRef.current) {
      const attr = altLineRef.current.geometry.attributes.position as THREE.BufferAttribute;
      attr.setY(1, -curPos.current.y);
      attr.needsUpdate = true;
      altLineRef.current.computeLineDistances();
    }

    if (selRingRef.current) {
      selRingRef.current.rotation.y += delta * 1.2;
    }

    if (pulseRef.current && selected) {
      const scale = 1 + Math.sin(clock.getElapsedTime() * 3) * 0.12;
      pulseRef.current.scale.setScalar(scale);
    }
  });

  return (
    <group
      ref={outerRef}
      onClick={(event) => {
        event.stopPropagation();
        onClick?.();
      }}
      onPointerOver={(event) => {
        event.stopPropagation();
        document.body.style.cursor = 'pointer';
      }}
      onPointerOut={() => {
        document.body.style.cursor = 'auto';
      }}
    >
      <group ref={innerRef}>
        {radarOverlay && runtime.status === 'active' && (
          <Radar3D
            attached
            coalition={runtime.coalition}
            range={radarOverlay.rangeScene}
            azimuthFov={radarOverlay.azimuthFov}
            elevationFov={radarOverlay.elevationFov}
            scanAzimuth={radarOverlay.scanAzimuth}
            locked={radarOverlay.locked}
            dimmed={radarOverlay.dimmed}
          />
        )}
        {runtime.status !== 'destroyed' &&
          (simplified
            ? <AircraftFallbackGeometry coalition={runtime.coalition} status={runtime.status} />
            : <AircraftModel coalition={runtime.coalition} status={runtime.status} />)}
        {enableEffects && runtime.status === 'active' && <Afterburner coalition={runtime.coalition} runtime={runtime} />}
        {showVelocity && runtime.status === 'active' && <VelocityVector runtime={runtime} color={color} />}
      </group>

      {selected && (
        <group ref={selRingRef}>
          <mesh ref={pulseRef} rotation={[Math.PI / 2, 0, 0]}>
            <ringGeometry args={[500 * EFFECTS_VIS, 560 * EFFECTS_VIS, 48]} />
            <meshBasicMaterial color={accent} transparent opacity={0.45} side={THREE.DoubleSide} depthWrite={false} />
          </mesh>
          <mesh rotation={[Math.PI / 2, 0, 0]}>
            <ringGeometry args={[600 * EFFECTS_VIS, 630 * EFFECTS_VIS, 48]} />
            <meshBasicMaterial color="#ffffff" transparent opacity={0.15} side={THREE.DoubleSide} depthWrite={false} />
          </mesh>
          <mesh position={[0, 800 * EFFECTS_VIS, 0]}>
            <cylinderGeometry args={[3 * EFFECTS_VIS, 3 * EFFECTS_VIS, 1600 * EFFECTS_VIS, 4]} />
            <meshStandardMaterial
              color={accent}
              emissive={accent}
              emissiveIntensity={1.5}
              transparent
              opacity={0.25}
              toneMapped={false}
            />
          </mesh>
        </group>
      )}

      {runtime.status === 'destroyed' && (
        <group>
          <mesh>
            <sphereGeometry args={[300 * EFFECTS_VIS, 16, 16]} />
            <meshBasicMaterial color="#ff2200" transparent opacity={0.3} />
          </mesh>
          <mesh>
            <octahedronGeometry args={[200 * EFFECTS_VIS, 0]} />
            <meshBasicMaterial color="#666" wireframe />
          </mesh>
        </group>
      )}

      {showLabels && (
        <Text position={[0, 500 * EFFECTS_VIS, 0]} fontSize={labelFontSize} color={accent} anchorX="center" anchorY="middle" outlineWidth={8} outlineColor="#000000">
          {getAircraftDisplayName(runtime)}
        </Text>
      )}

      {showAltitudeLine && (
        // @ts-expect-error custom primitive registered via extend
        <line_ ref={altLineRef} geometry={altLineGeo} material={altLineMat} />
      )}
    </group>
  );
}

function areEqual(prev: Readonly<Aircraft3DProps>, next: Readonly<Aircraft3DProps>): boolean {
  return (
    prev.runtime === next.runtime &&
    prev.visualVersion === next.visualVersion &&
    prev.selected === next.selected &&
    prev.showLabels === next.showLabels &&
    prev.labelFontSize === next.labelFontSize &&
    prev.showVelocity === next.showVelocity &&
    prev.enableEffects === next.enableEffects &&
    prev.showAltitudeLine === next.showAltitudeLine &&
    prev.simplified === next.simplified &&
    prev.radarOverlay === next.radarOverlay
  );
}

export default memo(Aircraft3D, areEqual);
