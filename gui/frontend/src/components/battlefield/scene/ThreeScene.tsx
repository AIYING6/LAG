import { useRef, useEffect, useState, Component, type ReactNode } from 'react';
import { Canvas } from '@react-three/fiber';
import { PerspectiveCamera } from '@react-three/drei';
import * as THREE from 'three';
import SkySphere from './SkySphere';
import GroundGrid from './GroundGrid';
import ScenePostProcessing from './ScenePostProcessing';
import SceneEnvironment from './SceneEnvironment';
import CameraControls from '../controls/CameraControls';
import { SCENE_SCALE } from '@/utils/coordinateConverter';
import type { CameraPreset } from '@/types/battlefield';

function detectLowEndDevice(): boolean {
  if (typeof navigator === 'undefined') return false;
  const nav = navigator as Navigator & { deviceMemory?: number };
  const cores = nav.hardwareConcurrency ?? 8;
  const memory = nav.deviceMemory ?? 8;
  return cores <= 6 || memory <= 4;
}

interface WebGLErrorBoundaryState {
  hasError: boolean;
  message: string;
}

class WebGLErrorBoundary extends Component<{ children: ReactNode }, WebGLErrorBoundaryState> {
  state: WebGLErrorBoundaryState = { hasError: false, message: '' };

  static getDerivedStateFromError(error: Error) {
    return { hasError: true, message: error.message || 'WebGL context creation failed' };
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="w-full h-full flex items-center justify-center bg-gray-900 text-gray-300">
          <div className="text-center p-8 max-w-md">
            <div className="text-4xl mb-4">&#9888;</div>
            <h3 className="text-lg font-bold mb-2">3D scene failed to load</h3>
            <p className="text-sm text-gray-400 mb-4">
              WebGL context creation failed. This may be caused by limited GPU resources or browser restrictions.
            </p>
            <p className="text-xs text-gray-500 mb-4">{this.state.message}</p>
            <button
              className="px-4 py-2 bg-blue-600 hover:bg-blue-500 rounded text-white text-sm"
              onClick={() => this.setState({ hasError: false, message: '' })}
            >
              Retry
            </button>
          </div>
        </div>
      );
    }

    return this.props.children;
  }
}

interface ThreeSceneProps {
  children: ReactNode;
  cameraPosition?: [number, number, number];
  onSceneReady?: (scene: THREE.Scene) => void;
  cameraPreset?: CameraPreset;
  enableCameraControls?: boolean;
  showGroundGrid?: boolean;
  showSky?: boolean;
  qualityLevel?: 'high' | 'medium' | 'low';
  /** 强制开关后处理；默认随 qualityLevel（low 关闭） */
  enablePostProcessing?: boolean;
  targetEntityPosition?: [number, number, number] | null;
  targetEntityHeading?: number;
  frameBounds?: {
    minX: number;
    maxX: number;
    minY: number;
    maxY: number;
    minZ: number;
    maxZ: number;
  } | null;
  frameResetKey?: number;
}

export default function ThreeScene({
  children,
  cameraPosition = [0, 5000 * SCENE_SCALE, 10000 * SCENE_SCALE],
  onSceneReady,
  cameraPreset = 'overview',
  enableCameraControls = true,
  showGroundGrid = true,
  showSky = true,
  qualityLevel = 'high',
  enablePostProcessing: enablePostProcessingProp,
  targetEntityPosition = null,
  targetEntityHeading = 0,
  frameBounds = null,
  frameResetKey = 0,
}: ThreeSceneProps) {
  const sceneRef = useRef<THREE.Scene | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [contextLost, setContextLost] = useState(false);
  const isLowEndDevice = detectLowEndDevice();
  const effectiveQuality =
    qualityLevel === 'low' || isLowEndDevice
      ? 'low'
      : qualityLevel === 'medium'
        ? 'medium'
        : 'high';
  const deviceDpr = typeof window !== 'undefined' ? window.devicePixelRatio || 1 : 1;
  const maxDpr =
    effectiveQuality === 'low'
      ? Math.min(1, deviceDpr)
      : effectiveQuality === 'medium'
        ? Math.min(1.25, deviceDpr)
        : Math.min(1.75, deviceDpr);
  const terrainDetail = effectiveQuality === 'low' ? 64 : effectiveQuality === 'medium' ? 96 : 128;
  const groundDivisions = effectiveQuality === 'low' ? 36 : effectiveQuality === 'medium' ? 48 : 56;
  const groundMode = effectiveQuality === 'low' ? 'map' : 'realistic';
  const skySegments = effectiveQuality === 'low' ? [24, 14] : effectiveQuality === 'medium' ? [32, 18] : [40, 24];
  const skyUpdateIntervalMs = effectiveQuality === 'medium' ? 100 : 60;
  const enablePostProcessing =
    enablePostProcessingProp ?? effectiveQuality !== 'low';

  useEffect(() => {
    if (sceneRef.current && onSceneReady) {
      onSceneReady(sceneRef.current);
    }
  }, [onSceneReady]);

  useEffect(() => {
    return () => {
      if (!canvasRef.current) return;
      canvasRef.current.removeEventListener('webglcontextlost', handleContextLost as EventListener);
      canvasRef.current.removeEventListener('webglcontextrestored', handleContextRestored as EventListener);
    };
  }, []);

  const handleContextLost = (event: Event) => {
    event.preventDefault();
    setContextLost(true);
  };

  const handleContextRestored = () => {
    setContextLost(false);
  };

  return (
    <div className="relative h-full w-full">
      <WebGLErrorBoundary>
        <Canvas
          gl={{
            antialias: false,
            alpha: false,
            powerPreference: 'high-performance',
            failIfMajorPerformanceCaveat: false,
            toneMapping: THREE.ACESFilmicToneMapping,
            toneMappingExposure: 1.15,
          }}
          shadows={false}
          dpr={[1, maxDpr]}
          onCreated={({ scene, gl }) => {
            sceneRef.current = scene;
            scene.background = new THREE.Color(0x8cb8d8);
            scene.fog = new THREE.Fog(0x8cb8d8, 20000 * SCENE_SCALE, 450000 * SCENE_SCALE);

            gl.outputColorSpace = THREE.SRGBColorSpace;
            gl.setClearColor(0x8cb8d8, 1);
            gl.setPixelRatio(Math.min(window.devicePixelRatio || 1, maxDpr));

            const canvas = gl.domElement;
            canvasRef.current = canvas;
            canvas.addEventListener('webglcontextlost', handleContextLost as EventListener, false);
            canvas.addEventListener('webglcontextrestored', handleContextRestored as EventListener, false);
          }}
        >
          <PerspectiveCamera makeDefault position={cameraPosition} fov={68} near={1} far={1200000 * SCENE_SCALE} />

          {showSky && (
            <SkySphere
              radius={500000 * SCENE_SCALE}
              widthSegments={skySegments[0]}
              heightSegments={skySegments[1]}
              updateIntervalMs={skyUpdateIntervalMs}
            />
          )}

          {showGroundGrid && (
            <GroundGrid
              size={500000 * SCENE_SCALE}
              divisions={groundDivisions}
              terrainDetail={terrainDetail}
              mode={groundMode}
              position={[0, 0, 0]}
            />
          )}

          <ambientLight intensity={0.48} color={0xd8e8f5} />

          <directionalLight
            position={[60000 * SCENE_SCALE, 90000 * SCENE_SCALE, 40000 * SCENE_SCALE]}
            intensity={2.4}
            color={0xfff4e0}
          />

          <hemisphereLight color={0x8cb8d8} groundColor={0x2a3820} intensity={0.72} />

          {effectiveQuality !== 'low' && <SceneEnvironment intensity={0.45} />}

          {children}

          <ScenePostProcessing enabled={enablePostProcessing} />

          {enableCameraControls && (
            <CameraControls
              preset={cameraPreset}
              enableControls={true}
              targetEntityPosition={targetEntityPosition}
              targetEntityHeading={targetEntityHeading}
              frameBounds={frameBounds}
              frameResetKey={frameResetKey}
            />
          )}
        </Canvas>
      </WebGLErrorBoundary>

      {contextLost && (
        <div className="absolute inset-0 flex items-center justify-center bg-black/70 text-gray-200 text-sm z-10">
          WebGL context lost, trying to recover...
        </div>
      )}
    </div>
  );
}
