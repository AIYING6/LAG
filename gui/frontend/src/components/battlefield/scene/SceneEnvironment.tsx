import { useLayoutEffect } from 'react';
import { useThree } from '@react-three/fiber';
import * as THREE from 'three';
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js';

interface SceneEnvironmentProps {
  intensity?: number;
}

/**
 * 离线环境贴图：不依赖外网 HDR，避免 drei preset 拉取 venice_sunset_1k.hdr 失败。
 */
export default function SceneEnvironment({ intensity = 0.45 }: SceneEnvironmentProps) {
  const { gl, scene } = useThree();

  useLayoutEffect(() => {
    const pmrem = new THREE.PMREMGenerator(gl);
    pmrem.compileEquirectangularShader();

    const room = new RoomEnvironment();
    const envTexture = pmrem.fromScene(room, 0.04).texture;
    scene.environment = envTexture;
    scene.environmentIntensity = intensity;

    return () => {
      scene.environment = null;
      scene.environmentIntensity = 1;
      envTexture.dispose();
      pmrem.dispose();
      room.dispose?.();
    };
  }, [gl, scene, intensity]);

  return null;
}
