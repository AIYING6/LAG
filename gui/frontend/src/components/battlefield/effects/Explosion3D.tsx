/**
 * 3D爆炸效果组件，使用 BufferGeometry + Points 实现高性能粒子效果
 */

import { useRef, useMemo, useState, useCallback, useEffect } from 'react';
import { useFrame } from '@react-three/fiber';
import * as THREE from 'three';
import type { Position3D } from '@/types/battlefield';

interface Explosion3DProps {
  position: Position3D;
  duration?: number;
  size?: number;
  color?: string;
  onComplete?: () => void;
}

const PARTICLE_COUNT = 120;

export default function Explosion3D({
  position,
  duration = 2000,
  size = 900,
  color = '#ff6600',
  onComplete,
}: Explosion3DProps) {
  const groupRef = useRef<THREE.Group>(null);
  const pointsRef = useRef<THREE.Points>(null);
  const flashRef = useRef<THREE.Mesh>(null);
  const shockRef = useRef<THREE.Mesh>(null);
  const smokeRef = useRef<THREE.Points>(null);
  const lightRef = useRef<THREE.PointLight>(null);
  const startTime = useRef(Date.now());
  const completedRef = useRef(false);

  const { positions, velocities, lifetimes, colors: particleColors } = useMemo(() => {
    const pos = new Float32Array(PARTICLE_COUNT * 3);
    const col = new Float32Array(PARTICLE_COUNT * 3);
    const vel: THREE.Vector3[] = [];
    const life: number[] = [];

    const baseColor = new THREE.Color(color);
    const whiteColor = new THREE.Color('#ffcc44');

    for (let i = 0; i < PARTICLE_COUNT; i += 1) {
      pos[i * 3] = 0;
      pos[i * 3 + 1] = 0;
      pos[i * 3 + 2] = 0;

      const theta = Math.random() * Math.PI * 2;
      const phi = Math.acos(2 * Math.random() - 1);
      const speed = (0.3 + Math.random() * 0.7) * size * 2;

      vel.push(
        new THREE.Vector3(
          Math.sin(phi) * Math.cos(theta) * speed,
          Math.cos(phi) * speed * 1.2,
          Math.sin(phi) * Math.sin(theta) * speed,
        ),
      );

      life.push(0.4 + Math.random() * 0.6);

      const particleColor = Math.random() < 0.3 ? whiteColor : baseColor;
      col[i * 3] = particleColor.r;
      col[i * 3 + 1] = particleColor.g;
      col[i * 3 + 2] = particleColor.b;
    }

    return { positions: pos, velocities: vel, lifetimes: life, colors: col };
  }, [color, size]);

  const smokeData = useMemo(() => {
    const count = 40;
    const pos = new Float32Array(count * 3);
    const vel: THREE.Vector3[] = [];

    for (let i = 0; i < count; i += 1) {
      pos[i * 3] = 0;
      pos[i * 3 + 1] = 0;
      pos[i * 3 + 2] = 0;
      const theta = Math.random() * Math.PI * 2;
      const speed = (0.1 + Math.random() * 0.3) * size;
      vel.push(
        new THREE.Vector3(
          Math.cos(theta) * speed,
          (0.3 + Math.random() * 0.5) * size,
          Math.sin(theta) * speed,
        ),
      );
    }

    return { positions: pos, velocities: vel, count };
  }, [size]);

  const posAttr = useMemo(() => new THREE.BufferAttribute(positions, 3), [positions]);
  const colAttr = useMemo(() => new THREE.BufferAttribute(particleColors, 3), [particleColors]);
  const smokePosAttr = useMemo(() => new THREE.BufferAttribute(smokeData.positions, 3), [smokeData.positions]);

  useFrame(() => {
    const elapsed = (Date.now() - startTime.current) / duration;
    const progress = Math.min(elapsed, 1);

    if (progress >= 1) {
      if (!completedRef.current) {
        completedRef.current = true;
        onComplete?.();
      }
      if (groupRef.current) groupRef.current.visible = false;
      return;
    }

    const dt = 0.016;

    if (pointsRef.current) {
      const attr = pointsRef.current.geometry.attributes.position as THREE.BufferAttribute;
      for (let i = 0; i < PARTICLE_COUNT; i += 1) {
        if (progress > lifetimes[i]) {
          attr.setXYZ(i, 0, -999999, 0);
          continue;
        }

        const velocity = velocities[i];
        attr.setXYZ(
          i,
          attr.getX(i) + velocity.x * dt,
          attr.getY(i) + velocity.y * dt,
          attr.getZ(i) + velocity.z * dt,
        );

        velocity.multiplyScalar(0.97);
        velocity.y -= size * 0.5 * dt;
      }
      attr.needsUpdate = true;

      const material = pointsRef.current.material as THREE.PointsMaterial;
      material.opacity = Math.max(0, 1 - progress * 1.3);
      material.size = size * 0.15 * (1 - progress * 0.7);
    }

    if (flashRef.current) {
      const flashProgress = Math.min(progress * 4, 1);
      flashRef.current.scale.setScalar(size * (0.5 + flashProgress * 2));
      (flashRef.current.material as THREE.MeshBasicMaterial).opacity = Math.max(0, (1 - flashProgress) * 0.9);
    }

    if (shockRef.current) {
      const shockProgress = Math.min(progress * 2.5, 1);
      const radius = size * shockProgress * 4;
      shockRef.current.scale.set(radius, radius, radius);
      (shockRef.current.material as THREE.MeshBasicMaterial).opacity = Math.max(0, (1 - shockProgress) * 0.4);
    }

    if (smokeRef.current && progress > 0.15) {
      const attr = smokeRef.current.geometry.attributes.position as THREE.BufferAttribute;
      const smokeProgress = (progress - 0.15) / 0.85;
      for (let i = 0; i < smokeData.count; i += 1) {
        const velocity = smokeData.velocities[i];
        attr.setXYZ(
          i,
          attr.getX(i) + velocity.x * dt * 0.3,
          attr.getY(i) + velocity.y * dt * 0.5,
          attr.getZ(i) + velocity.z * dt * 0.3,
        );
      }
      attr.needsUpdate = true;

      const material = smokeRef.current.material as THREE.PointsMaterial;
      material.opacity = Math.min(0.35, smokeProgress * 0.5) * (1 - Math.max(0, (progress - 0.6) / 0.4));
      material.size = size * 0.3 * (1 + smokeProgress);
    }

    if (lightRef.current) {
      lightRef.current.intensity = Math.max(0, 1 - progress * 1.5) * 5;
    }
  });

  return (
    <group ref={groupRef} position={position}>
      <mesh ref={flashRef}>
        <sphereGeometry args={[1, 16, 16]} />
        <meshBasicMaterial
          color="#ffffcc"
          transparent
          opacity={0.9}
          blending={THREE.AdditiveBlending}
          depthWrite={false}
          side={THREE.DoubleSide}
        />
      </mesh>

      <mesh ref={shockRef} rotation={[Math.PI / 2, 0, 0]}>
        <ringGeometry args={[0.8, 1, 32]} />
        <meshBasicMaterial
          color="#ffaa44"
          transparent
          opacity={0.4}
          blending={THREE.AdditiveBlending}
          depthWrite={false}
          side={THREE.DoubleSide}
        />
      </mesh>

      <points ref={pointsRef}>
        <bufferGeometry>
          <bufferAttribute attach="attributes-position" {...posAttr} />
          <bufferAttribute attach="attributes-color" {...colAttr} />
        </bufferGeometry>
        <pointsMaterial
          size={size * 0.15}
          vertexColors
          transparent
          opacity={1}
          blending={THREE.AdditiveBlending}
          depthWrite={false}
          sizeAttenuation
        />
      </points>

      <points ref={smokeRef}>
        <bufferGeometry>
          <bufferAttribute attach="attributes-position" {...smokePosAttr} />
        </bufferGeometry>
        <pointsMaterial
          size={size * 0.3}
          color="#332211"
          transparent
          opacity={0}
          depthWrite={false}
          sizeAttenuation
        />
      </points>

      <pointLight ref={lightRef} color={color} intensity={5} distance={size * 15} decay={2} />
    </group>
  );
}

interface ExplosionManagerProps {
  explosions: Array<{ id: string; position: Position3D; timestamp: number }>;
  duration?: number;
  size?: number;
}

export function ExplosionManager3D({ explosions, duration = 2000, size = 900 }: ExplosionManagerProps) {
  const [activeIds, setActiveIds] = useState<Set<string>>(new Set());
  const seenIdsRef = useRef<Set<string>>(new Set());

  useEffect(() => {
    const nextIds: string[] = [];
    explosions.forEach((exp) => {
      if (seenIdsRef.current.has(exp.id)) return;
      seenIdsRef.current.add(exp.id);
      nextIds.push(exp.id);
    });
    if (nextIds.length === 0) return;

    setActiveIds((prev) => {
      const next = new Set(prev);
      nextIds.forEach((id) => next.add(id));
      return next;
    });
  }, [explosions]);

  const handleComplete = useCallback((id: string) => {
    setActiveIds((prev) => {
      const next = new Set(prev);
      next.delete(id);
      return next;
    });
  }, []);

  return (
    <>
      {explosions
        .filter((exp) => activeIds.has(exp.id))
        .map((exp) => (
          <Explosion3D
            key={exp.id}
            position={exp.position}
            duration={duration}
            size={size}
            onComplete={() => handleComplete(exp.id)}
          />
        ))}
    </>
  );
}
