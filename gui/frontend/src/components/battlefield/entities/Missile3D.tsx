import { memo, Suspense, useMemo, useRef } from 'react';
import { useFrame, useLoader } from '@react-three/fiber';
import * as THREE from 'three';
import { OBJLoader } from 'three/examples/jsm/loaders/OBJLoader.js';
import type { Missile3DRuntime } from '@/types/battlefield';
import {
  VISUAL_ALTITUDE_DISPLAY_SCALE,
  VISUAL_DISTANCE_SCALE,
} from '@/utils/coordinateConverter';

interface Missile3DProps {
  runtime: Missile3DRuntime;
  visualVersion: number;
  enableEffects?: boolean;
  simplified?: boolean;
  onClick?: () => void;
}

const MISSILE_SCALE = 0.7;
const MISSILE_OBJ_URL = '/models/3d/missile.obj';
const POSITION_CORRECTION_SPEED = 26;
const ATTITUDE_LERP_SPEED = 20;

function createMissileMaterial(coalition: 'red' | 'blue'): THREE.MeshPhysicalMaterial {
  const colors: Record<'red' | 'blue', string> = { red: '#c03030', blue: '#2a5ea8' };
  return new THREE.MeshPhysicalMaterial({
    color: colors[coalition],
    metalness: 0.9,
    roughness: 0.08,
    clearcoat: 0.6,
    clearcoatRoughness: 0.15,
    envMapIntensity: 0.7,
  });
}

function MissileModel({ coalition }: { coalition: 'red' | 'blue' }) {
  const obj = useLoader(OBJLoader, MISSILE_OBJ_URL);
  const model = useMemo(() => {
    const cloned = obj.clone(true);
    const material = createMissileMaterial(coalition);
    cloned.traverse((child) => {
      if ((child as THREE.Mesh).isMesh) {
        const mesh = child as THREE.Mesh;
        mesh.material = material;
        mesh.castShadow = true;
        mesh.receiveShadow = true;
      }
    });
    return cloned;
  }, [obj, coalition]);

  return <primitive object={model} scale={[MISSILE_SCALE, MISSILE_SCALE, MISSILE_SCALE]} />;
}

function MissileFallbackGeometry({ coalition }: { coalition: 'red' | 'blue' }) {
  const color = coalition === 'blue' ? '#2a5ea8' : '#c03030';
  return (
    <group scale={[8, 8, 8]}>
      <mesh castShadow>
        <cylinderGeometry args={[1.8, 2.2, 30, 16]} />
        <meshPhysicalMaterial color={color} metalness={0.9} roughness={0.08} />
      </mesh>
      <mesh position={[0, 18, 0]} castShadow>
        <coneGeometry args={[1.8, 7, 16]} />
        <meshPhysicalMaterial color="#2a2a2a" metalness={0.92} roughness={0.06} />
      </mesh>
      {[0, 90, 180, 270].map((angle) => (
        <mesh key={angle} position={[0, -12, 0]} rotation={[0, (angle * Math.PI) / 180, 0]}>
          <boxGeometry args={[0.8, 6, 3.5]} />
          <meshPhysicalMaterial color={color} metalness={0.85} roughness={0.15} />
        </mesh>
      ))}
    </group>
  );
}

function ExhaustFlame({
  coalition,
  runtime,
}: {
  coalition: 'red' | 'blue';
  runtime: Missile3DRuntime;
}) {
  const flameRef = useRef<THREE.Mesh>(null);
  const outerRef = useRef<THREE.Mesh>(null);
  const flameMaterialRef = useRef<THREE.MeshBasicMaterial>(null);
  const outerMaterialRef = useRef<THREE.MeshBasicMaterial>(null);
  const lightRef = useRef<THREE.PointLight>(null);
  const flameColor = coalition === 'blue' ? '#4488ff' : '#ff6622';

  useFrame(({ clock }) => {
    const speed = runtime.motion.velocity.speed;
    const intensity = Math.min(1, speed / 400);
    const active = speed >= 50;
    const t = clock.getElapsedTime();
    const flicker = 0.65 + 0.35 * Math.sin(t * 30) * Math.cos(t * 19);

    if (flameRef.current) {
      flameRef.current.visible = active;
      const scale = (1.5 + intensity * 3.5) * flicker;
      flameRef.current.scale.set(0.6, scale, 0.6);
      flameRef.current.position.y = -16 - scale * 1.2;
    }
    if (outerRef.current) {
      outerRef.current.visible = active;
      const scale = (2 + intensity * 4) * (0.8 + 0.2 * Math.sin(t * 22));
      outerRef.current.scale.set(1, scale, 1);
      outerRef.current.position.y = -16 - scale * 1.5;
    }
    if (flameMaterialRef.current) {
      flameMaterialRef.current.opacity = active ? 0.7 * intensity : 0;
    }
    if (outerMaterialRef.current) {
      outerMaterialRef.current.opacity = active ? 0.4 * intensity : 0;
    }
    if (lightRef.current) {
      lightRef.current.visible = active;
      lightRef.current.intensity = active ? 1.5 * intensity : 0;
    }
  });

  return (
    <group>
      <mesh ref={flameRef} position={[0, -18, 0]}>
        <coneGeometry args={[1, 4, 8]} />
        <meshBasicMaterial ref={flameMaterialRef} color="#ffffff" transparent opacity={0} blending={THREE.AdditiveBlending} depthWrite={false} />
      </mesh>
      <mesh ref={outerRef} position={[0, -20, 0]}>
        <coneGeometry args={[1.8, 5, 8]} />
        <meshBasicMaterial ref={outerMaterialRef} color={flameColor} transparent opacity={0} blending={THREE.AdditiveBlending} depthWrite={false} />
      </mesh>
      <pointLight ref={lightRef} position={[0, -17, 0]} color={flameColor} intensity={0} distance={180} decay={2} />
    </group>
  );
}

function SmokeTrail({
  coalition,
  runtime,
}: {
  coalition: 'red' | 'blue';
  runtime: Missile3DRuntime;
}) {
  const pointsRef = useRef<THREE.Points>(null);
  const materialRef = useRef<THREE.PointsMaterial>(null);
  const count = 80;
  const positions = useMemo(() => {
    const data = new Float32Array(count * 3);
    for (let i = 0; i < count; i += 1) {
      data[i * 3] = (Math.random() - 0.5) * 4;
      data[i * 3 + 1] = -i * 4 - Math.random() * 6;
      data[i * 3 + 2] = (Math.random() - 0.5) * 4;
    }
    return data;
  }, [count]);

  useFrame(({ clock }) => {
    if (!pointsRef.current) return;
    const speed = runtime.motion.velocity.speed;
    const active = speed > 80;
    pointsRef.current.visible = active;
    if (materialRef.current) {
      materialRef.current.opacity = active ? 0.45 : 0;
    }
    if (active) {
      pointsRef.current.rotation.y = clock.getElapsedTime() * 0.3;
    }
  });

  const smokeTint = coalition === 'blue' ? '#aaccff' : '#ffccaa';
  return (
    <points ref={pointsRef}>
      <bufferGeometry>
        <bufferAttribute attach="attributes-position" count={count} array={positions} itemSize={3} />
      </bufferGeometry>
      <pointsMaterial
        ref={materialRef}
        size={6}
        color={smokeTint}
        transparent
        opacity={0}
        sizeAttenuation
        blending={THREE.AdditiveBlending}
        depthWrite={false}
      />
    </points>
  );
}

function lerpAngle(current: number, target: number, t: number): number {
  const diff = ((target - current + 540) % 360) - 180;
  return current + diff * t;
}

function resolveAttitude(runtime: Missile3DRuntime): { heading: number; pitch: number } {
  const { attitude, velocity } = runtime.motion;
  if (attitude?.heading !== undefined && attitude?.pitch !== undefined) {
    return {
      heading: attitude.heading,
      pitch: attitude.pitch,
    };
  }
  if (velocity.vx !== undefined && velocity.vy !== undefined && velocity.vz !== undefined) {
    const total = Math.sqrt(velocity.vx ** 2 + velocity.vy ** 2 + velocity.vz ** 2);
    let heading = Math.atan2(velocity.vy, velocity.vx) * (180 / Math.PI);
    if (heading < 0) heading += 360;
    return {
      heading,
      pitch: total > 0 ? Math.asin(velocity.vz / total) * (180 / Math.PI) : 0,
    };
  }
  return { heading: 0, pitch: 0 };
}

function ErrorBoundaryMissile({
  coalition,
  simplified,
}: {
  coalition: 'red' | 'blue';
  simplified: boolean;
}) {
  if (simplified) {
    return <MissileFallbackGeometry coalition={coalition} />;
  }

  return (
    <Suspense fallback={<MissileFallbackGeometry coalition={coalition} />}>
      <MissileModel coalition={coalition} />
    </Suspense>
  );
}

function Missile3D({
  runtime,
  enableEffects = true,
  simplified = false,
  onClick,
}: Missile3DProps) {
  const meshRef = useRef<THREE.Group>(null);
  const initialMotion = runtime.motion;
  const targetPositionRef = useRef(new THREE.Vector3(...initialMotion.position));
  const currentPositionRef = useRef(new THREE.Vector3(...initialMotion.position));
  const initialAttitude = resolveAttitude(runtime);
  const curAtt = useRef({ heading: initialAttitude.heading, pitch: initialAttitude.pitch });
  const targetAtt = useRef({ heading: initialAttitude.heading, pitch: initialAttitude.pitch });

  useFrame((_, delta) => {
    if (!meshRef.current) return;

    const dt = Math.min(delta, 0.05);
    const motion = runtime.motion;
    targetPositionRef.current.set(...motion.position);
    const attitude = resolveAttitude(runtime);
    targetAtt.current.heading = attitude.heading;
    targetAtt.current.pitch = attitude.pitch;

    const vel = motion.velocity;
    if (vel && (vel.speed ?? 0) > 1 && vel.vx !== undefined && vel.vy !== undefined && vel.vz !== undefined) {
      currentPositionRef.current.x += vel.vy * VISUAL_DISTANCE_SCALE * dt;
      currentPositionRef.current.y += vel.vz * VISUAL_ALTITUDE_DISPLAY_SCALE * dt;
      currentPositionRef.current.z += -vel.vx * VISUAL_DISTANCE_SCALE * dt;
    }

    const correction = Math.min(1, dt * POSITION_CORRECTION_SPEED);
    currentPositionRef.current.lerp(targetPositionRef.current, correction);
    meshRef.current.position.copy(currentPositionRef.current);

    const attitudeLerp = Math.min(1, dt * ATTITUDE_LERP_SPEED);
    curAtt.current.heading = lerpAngle(curAtt.current.heading, targetAtt.current.heading, attitudeLerp);
    curAtt.current.pitch += (targetAtt.current.pitch - curAtt.current.pitch) * attitudeLerp;

    meshRef.current.rotation.set(0, 0, 0);
    meshRef.current.rotateY((-curAtt.current.heading * Math.PI) / 180);
    meshRef.current.rotateX(-Math.PI / 2 + (curAtt.current.pitch * Math.PI) / 180);
  });

  return (
    <group
      ref={meshRef}
      onClick={(event) => {
        event.stopPropagation();
        onClick?.();
      }}
    >
      <ErrorBoundaryMissile coalition={runtime.coalition} simplified={simplified} />
      {enableEffects && <ExhaustFlame coalition={runtime.coalition} runtime={runtime} />}
      {enableEffects && <SmokeTrail coalition={runtime.coalition} runtime={runtime} />}
    </group>
  );
}

function areEqual(prev: Readonly<Missile3DProps>, next: Readonly<Missile3DProps>): boolean {
  return (
    prev.runtime === next.runtime &&
    prev.visualVersion === next.visualVersion &&
    prev.enableEffects === next.enableEffects &&
    prev.simplified === next.simplified
  );
}

export default memo(Missile3D, areEqual);
