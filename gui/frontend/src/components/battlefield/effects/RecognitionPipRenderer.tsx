import { useEffect, useRef } from 'react';
import { useFrame, useThree } from '@react-three/fiber';
import * as THREE from 'three';

import type { RecognitionWindowInfo } from '@/types/clusterControl';
import type { Position3D } from '@/types/battlefield';
import { geoTo3D, SCENE_SCALE } from '@/utils/coordinateConverter';
import { recognitionPipRegistry } from '../utils/recognitionPipRegistry';

export type RecognitionPipPose = {
  position: Position3D;
  heading: number;
};

type RecognitionPipRendererProps = {
  windows: RecognitionWindowInfo[];
  sceneCenter: [number, number];
  resolvePose: (targetId: string) => RecognitionPipPose | null;
  enabled?: boolean;
};

const PIP_WIDTH = 1280;
const PIP_HEIGHT = 720;
const PIP_INTERVAL_MS = 50;
const CHASE_DISTANCE = 900 * SCENE_SCALE;
const CHASE_HEIGHT = 280 * SCENE_SCALE;

type Scratch = {
  buf: Uint8Array;
};

function updateChaseCamera(camera: THREE.PerspectiveCamera, pose: RecognitionPipPose) {
  const [ex, ey, ez] = pose.position;
  const headingRad = ((Number.isFinite(pose.heading) ? pose.heading : 0) * Math.PI) / 180;
  const offsetX = -Math.sin(headingRad) * CHASE_DISTANCE;
  const offsetZ = -Math.cos(headingRad) * CHASE_DISTANCE;
  camera.position.set(ex + offsetX, ey + CHASE_HEIGHT, ez + offsetZ);
  camera.lookAt(ex, ey, ez);
  camera.updateMatrixWorld();
}

function resolveFallbackPose(
  window: RecognitionWindowInfo,
  sceneCenter: [number, number],
): RecognitionPipPose | null {
  const lat = window.position?.lat;
  const lon = window.position?.lon;
  const alt = window.position?.alt ?? 0;
  if (!Number.isFinite(lat) || !Number.isFinite(lon)) return null;
  try {
    return {
      position: geoTo3D(Number(lon), Number(lat), Number(alt), sceneCenter),
      heading: 0,
    };
  } catch {
    return null;
  }
}

function blitRenderTargetToCanvas(
  gl: THREE.WebGLRenderer,
  rt: THREE.WebGLRenderTarget,
  canvas: HTMLCanvasElement,
  scratch: Scratch,
) {
  const w = rt.width;
  const h = rt.height;
  if (canvas.width !== w) canvas.width = w;
  if (canvas.height !== h) canvas.height = h;

  const bufLen = w * h * 4;
  if (scratch.buf.length !== bufLen) {
    scratch.buf = new Uint8Array(bufLen);
  }

  gl.readRenderTargetPixels(rt, 0, 0, w, h, scratch.buf);

  const ctx = canvas.getContext('2d', { alpha: false });
  if (!ctx) return;

  const imageData = ctx.createImageData(w, h);
  const dst = imageData.data;
  const src = scratch.buf;
  for (let y = 0; y < h; y += 1) {
    const srcRow = (h - 1 - y) * w * 4;
    const dstRow = y * w * 4;
    dst.set(src.subarray(srcRow, srcRow + w * 4), dstRow);
  }
  ctx.putImageData(imageData, 0, 0);
}

/**
 * Renders chase-camera views of the shared main 3D scene into recognition panel canvases.
 */
export default function RecognitionPipRenderer({
  windows,
  sceneCenter,
  resolvePose,
  enabled = true,
}: RecognitionPipRendererProps) {
  const { gl, scene } = useThree();
  const camerasRef = useRef(new Map<string, THREE.PerspectiveCamera>());
  const renderTargetsRef = useRef(new Map<string, THREE.WebGLRenderTarget>());
  const scratchRef = useRef<Scratch>({ buf: new Uint8Array(PIP_WIDTH * PIP_HEIGHT * 4) });
  const lastBlitAtRef = useRef(0);
  const resolvePoseRef = useRef(resolvePose);
  const sceneCenterRef = useRef(sceneCenter);
  const windowsRef = useRef(windows);

  resolvePoseRef.current = resolvePose;
  sceneCenterRef.current = sceneCenter;
  windowsRef.current = windows;

  useEffect(() => {
    const cameras = camerasRef.current;
    const targets = renderTargetsRef.current;
    return () => {
      targets.forEach((rt) => rt.dispose());
      targets.clear();
      cameras.clear();
    };
  }, []);

  useEffect(() => {
    const activeIds = new Set(windows.map((window) => window.window_id));
    camerasRef.current.forEach((_, id) => {
      if (activeIds.has(id)) return;
      camerasRef.current.delete(id);
    });
    renderTargetsRef.current.forEach((rt, id) => {
      if (activeIds.has(id)) return;
      rt.dispose();
      renderTargetsRef.current.delete(id);
    });
  }, [windows]);

  useFrame(() => {
    if (!enabled) return;
    const activeWindows = windowsRef.current;
    if (activeWindows.length === 0) return;

    const now = performance.now();
    if (now - lastBlitAtRef.current < PIP_INTERVAL_MS) return;
    lastBlitAtRef.current = now;

    const prevTarget = gl.getRenderTarget();
    const prevAutoClear = gl.autoClear;

    for (const window of activeWindows) {
      const slot = recognitionPipRegistry.get(window.window_id);
      if (!slot?.canvas.isConnected) continue;

      const pose =
        resolvePoseRef.current(window.target_id) ??
        resolveFallbackPose(window, sceneCenterRef.current);
      if (!pose) continue;

      let camera = camerasRef.current.get(window.window_id);
      if (!camera) {
        camera = new THREE.PerspectiveCamera(52, PIP_WIDTH / PIP_HEIGHT, 1, 1_200_000 * SCENE_SCALE);
        camerasRef.current.set(window.window_id, camera);
      }
      updateChaseCamera(camera, pose);

      let rt = renderTargetsRef.current.get(window.window_id);
      if (!rt) {
        // 超采样 RT（无 MSAA），readPixels 更稳；CSS 缩到小窗时自然抗锯齿
        rt = new THREE.WebGLRenderTarget(PIP_WIDTH, PIP_HEIGHT, {
          samples: 0,
          colorSpace: THREE.SRGBColorSpace,
        });
        renderTargetsRef.current.set(window.window_id, rt);
      }

      gl.autoClear = true;
      gl.setRenderTarget(rt);
      gl.clear();
      gl.render(scene, camera);
      blitRenderTargetToCanvas(gl, rt, slot.canvas, scratchRef.current);
    }

    gl.setRenderTarget(prevTarget);
    gl.autoClear = prevAutoClear;
  }, 2);

  return null;
}
