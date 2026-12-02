import { useRef, useEffect, useCallback } from 'react';
import { useThree, useFrame } from '@react-three/fiber';
import { OrbitControls } from '@react-three/drei';
import * as THREE from 'three';
import { SCENE_SCALE } from '@/utils/coordinateConverter';
import type { CameraPreset } from '@/types/battlefield';

interface SceneFrameBounds {
  minX: number;
  maxX: number;
  minY: number;
  maxY: number;
  minZ: number;
  maxZ: number;
}

interface CameraControlsProps {
  preset?: CameraPreset;
  enableControls?: boolean;
  minDistance?: number;
  maxDistance?: number;
  minPolarAngle?: number;
  maxPolarAngle?: number;
  targetEntityPosition?: [number, number, number] | null;
  targetEntityHeading?: number;
  frameBounds?: SceneFrameBounds | null;
  frameResetKey?: number;
}

const s = SCENE_SCALE;

const STATIC_PRESETS: Partial<Record<CameraPreset, { position: [number, number, number]; target: [number, number, number] }>> = {
  overview: {
    position: [0, 4200 * s, 22000 * s],
    target: [0, 0, -3500 * s],
  },
  free: {
    position: [0, 5500 * s, 14000 * s],
    target: [0, 0, 0],
  },
};

function isDynamicPreset(preset: CameraPreset): boolean {
  return preset === 'follow';
}

export default function CameraControls({
  preset = 'overview',
  enableControls = true,
  minDistance = 500 * s,
  maxDistance = 250000 * s,
  minPolarAngle = 0,
  maxPolarAngle = Math.PI * 0.48,
  targetEntityPosition = null,
  targetEntityHeading = 0,
  frameBounds = null,
  frameResetKey = 0,
}: CameraControlsProps) {
  const { camera } = useThree();
  const controlsRef = useRef<any>(null);
  const userInteractedRef = useRef(false);
  const lastFrameSignatureRef = useRef('');

  const hasValidTarget =
    !!targetEntityPosition &&
    Number.isFinite(targetEntityPosition[0]) &&
    Number.isFinite(targetEntityPosition[1]) &&
    Number.isFinite(targetEntityPosition[2]);
  const safeHeading = Number.isFinite(targetEntityHeading) ? targetEntityHeading : 0;

  const isTransitioning = useRef(false);
  const transitionProgress = useRef(0);
  const transitionFrom = useRef(new THREE.Vector3());
  const transitionTo = useRef(new THREE.Vector3());
  const transitionTargetFrom = useRef(new THREE.Vector3());
  const transitionTargetTo = useRef(new THREE.Vector3());

  const desiredCameraPos = useRef(new THREE.Vector3());
  const desiredTargetPos = useRef(new THREE.Vector3());

  const lastPreset = useRef(preset);

  useEffect(() => {
    if (preset === lastPreset.current) return;
    lastPreset.current = preset;

    if (preset === 'free') return;

    if (isDynamicPreset(preset)) {
      if (!hasValidTarget || !targetEntityPosition) return;

      const [ex, ey, ez] = targetEntityPosition;
      transitionFrom.current.copy(camera.position);

      transitionTo.current.set(ex, ey + 400 * s, ez + 1200 * s);

      if (controlsRef.current) {
        transitionTargetFrom.current.copy(controlsRef.current.target);
      }
      transitionTargetTo.current.set(ex, ey, ez);

      transitionProgress.current = 0;
      isTransitioning.current = true;
      return;
    }

    const presetConfig = STATIC_PRESETS[preset];
    if (!presetConfig) return;

    transitionFrom.current.copy(camera.position);
    transitionTo.current.set(...presetConfig.position);

    if (controlsRef.current) {
      transitionTargetFrom.current.copy(controlsRef.current.target);
    }
    transitionTargetTo.current.set(...presetConfig.target);

    transitionProgress.current = 0;
    isTransitioning.current = true;
  }, [preset, camera, targetEntityPosition, hasValidTarget]);

  useEffect(() => {
    userInteractedRef.current = false;
  }, [frameResetKey]);

  useEffect(() => {
    if (!frameBounds || userInteractedRef.current || preset === 'follow') return;

    const signature = `${frameResetKey}:${frameBounds.minX},${frameBounds.maxX},${frameBounds.minY},${frameBounds.maxY},${frameBounds.minZ},${frameBounds.maxZ}`;
    if (signature === lastFrameSignatureRef.current) return;
    lastFrameSignatureRef.current = signature;

    const cx = (frameBounds.minX + frameBounds.maxX) / 2;
    const cy = (frameBounds.minY + frameBounds.maxY) / 2;
    const cz = (frameBounds.minZ + frameBounds.maxZ) / 2;
    const span = Math.max(
      frameBounds.maxX - frameBounds.minX,
      frameBounds.maxY - frameBounds.minY,
      frameBounds.maxZ - frameBounds.minZ,
      8000 * s,
    );
    const distance = span * 1.55;

    transitionFrom.current.copy(camera.position);
    transitionTo.current.set(cx - distance * 0.15, cy + distance * 0.55, cz + distance * 0.85);

    if (controlsRef.current) {
      transitionTargetFrom.current.copy(controlsRef.current.target);
    }
    transitionTargetTo.current.set(cx, cy, cz);

    transitionProgress.current = 0;
    isTransitioning.current = true;
  }, [camera, frameBounds, frameResetKey, preset]);

  const handleUserInteraction = useCallback(() => {
    userInteractedRef.current = true;
    if (isTransitioning.current) isTransitioning.current = false;
  }, []);

  useFrame((_, delta) => {
    if (isTransitioning.current) {
      transitionProgress.current += delta * 1.8;
      const t = Math.min(1, transitionProgress.current);
      const eased = 1 - Math.pow(1 - t, 3);

      desiredCameraPos.current.lerpVectors(transitionFrom.current, transitionTo.current, eased);
      camera.position.copy(desiredCameraPos.current);

      if (controlsRef.current) {
        desiredTargetPos.current.lerpVectors(transitionTargetFrom.current, transitionTargetTo.current, eased);
        controlsRef.current.target.copy(desiredTargetPos.current);
      }

      if (t >= 1) {
        isTransitioning.current = false;
      }
      return;
    }

    if (!isDynamicPreset(preset) || !hasValidTarget || !targetEntityPosition) return;

    const [ex, ey, ez] = targetEntityPosition;
    const headingRad = (safeHeading * Math.PI) / 180;
    const lerpFactor = 1 - Math.exp(-6 * Math.min(delta, 0.05));

    const offsetX = -Math.sin(headingRad) * 1200 * s;
    const offsetZ = -Math.cos(headingRad) * 1200 * s;
    desiredCameraPos.current.set(ex + offsetX, ey + 400 * s, ez + offsetZ);
    camera.position.lerp(desiredCameraPos.current, lerpFactor);

    if (controlsRef.current) {
      desiredTargetPos.current.set(ex, ey, ez);
      controlsRef.current.target.lerp(desiredTargetPos.current, lerpFactor);
    }
  });

  return (
    <OrbitControls
      ref={controlsRef}
      makeDefault
      enabled={enableControls}
      enableDamping
      dampingFactor={0.05}
      minDistance={minDistance}
      maxDistance={maxDistance}
      minPolarAngle={minPolarAngle}
      maxPolarAngle={maxPolarAngle}
      enablePan
      panSpeed={1.0}
      rotateSpeed={0.5}
      zoomSpeed={0.8}
      target={[0, 0, 0]}
      onStart={handleUserInteraction}
    />
  );
}
