/**
 * 天空球体组件 - 物理风格渲染 v2
 * Rayleigh / Mie 大气散射 + 多层云 + 真实太阳盘 + 地平线辉光
 */

import { memo, useEffect, useMemo, useRef } from 'react';
import { useFrame } from '@react-three/fiber';
import * as THREE from 'three';

interface SkySphereProps {
  radius?: number;
  sunDirection?: [number, number, number];
  widthSegments?: number;
  heightSegments?: number;
  animate?: boolean;
  updateIntervalMs?: number;
}

function SkySphere({
  radius = 200000,
  sunDirection = [0.4, 0.35, 0.3],
  widthSegments = 56,
  heightSegments = 36,
  animate = true,
  updateIntervalMs = 80,
}: SkySphereProps) {
  const updateAccumulatorRef = useRef(0);

  /* ==================== 天空着色器材质 ==================== */
  const skyMaterial = useMemo(() => {
    const vs = /* glsl */ `
      varying vec3 vWorldPos;
      varying vec3 vViewDir;

      void main() {
        vec4 wp = modelMatrix * vec4(position, 1.0);
        vWorldPos = wp.xyz;
        vViewDir = normalize(wp.xyz - cameraPosition);
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `;

    const fs = /* glsl */ `
      uniform vec3 uSunDir;
      uniform float uTime;
      varying vec3 vWorldPos;
      varying vec3 vViewDir;

      /* ---------- 大气散射 ---------- */
      vec3 rayleigh(float cosTheta) {
        // 蓝色散射更强，模拟晴空主色
        return vec3(0.12, 0.38, 0.72) * (0.8 + 0.7 * cosTheta * cosTheta);
      }

      float mie(float cosTheta) {
        // 较强前向散射，突出太阳附近的高亮
        float g = 0.82;
        float g2 = g * g;
        return 1.5 * (1.0 - g2) / (2.0 + g2)
               * (1.0 + cosTheta * cosTheta)
               / pow(1.0 + g2 - 2.0 * g * cosTheta, 1.5);
      }

      /* ---------- 2D Hash / Noise ---------- */
      float hash2(vec2 p) {
        return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453);
      }

      float noise2(vec2 p) {
        vec2 i = floor(p);
        vec2 f = fract(p);
        f = f * f * (3.0 - 2.0 * f);
        return mix(
          mix(hash2(i), hash2(i + vec2(1.0, 0.0)), f.x),
          mix(hash2(i + vec2(0.0, 1.0)), hash2(i + vec2(1.0, 1.0)), f.x),
          f.y
        );
      }

      float fbm2(vec2 p) {
        float v = 0.0;
        float a = 0.5;
        mat2 rot = mat2(0.8, 0.6, -0.6, 0.8);
        for (int i = 0; i < 5; i++) {
          v += a * noise2(p);
          p = rot * p * 2.0 + vec2(100.0);
          a *= 0.5;
        }
        return v;
      }

      void main() {
        vec3 dir = normalize(vWorldPos);
        float h = dir.y;
        float t = max(0.0, h);
        vec3 sunDir = normalize(uSunDir);
        float cosTheta = dot(dir, sunDir);

        /* --- 基础天空散射 --- */
        vec3 scatter = rayleigh(cosTheta) * 2.0;
        float mieVal = mie(cosTheta);
        vec3 sunColor = vec3(1.0, 0.88, 0.6);

        // 光学深度：靠近地平线时增强泛光
        float optDepth = 1.0 / (t + 0.06);
        vec3 sky = scatter * (0.55 + 0.45 * t) + sunColor * mieVal * 0.4 * optDepth;

        // 天顶冷色层
        vec3 zenith = vec3(0.04, 0.10, 0.35);
        sky = mix(sky, zenith, smoothstep(0.0, 1.0, pow(t, 0.6)));

        // 中层天空渐变，增加层次与自然感
        vec3 midSky = vec3(0.25, 0.50, 0.82);
        sky = mix(sky, midSky, smoothstep(0.0, 0.45, t) * (1.0 - smoothstep(0.45, 0.9, t)) * 0.35);

        /* --- 太阳盘与辉光 --- */
        float sunDisc = smoothstep(0.9996, 0.99985, cosTheta); // 更锐利的太阳圆盘
        sky += vec3(5.0, 4.0, 3.0) * sunDisc;
        // 核心高亮
        sky += sunColor * pow(max(cosTheta, 0.0), 300.0) * 1.2;
        // 外层晕光
        sky += sunColor * pow(max(cosTheta, 0.0), 80.0) * 0.45;
        sky += sunColor * pow(max(cosTheta, 0.0), 16.0) * 0.12;
        // 暖色散射尾迹
        sky += vec3(0.8, 0.6, 0.3) * pow(max(cosTheta, 0.0), 4.0) * 0.06;

        /* --- 地平线雾霭带 --- */
        float hazeT = exp(-abs(h) * 8.0);
        vec3 hazeCol = vec3(0.82, 0.86, 0.92) + sunColor * 0.1 * max(cosTheta, 0.0);
        sky = mix(sky, hazeCol, hazeT * 0.7);

        // 地平线暖色过渡
        float sunHorizon = pow(max(cosTheta, 0.0), 3.0);
        vec3 horizonWarm = vec3(0.95, 0.75, 0.5);
        sky = mix(sky, horizonWarm, hazeT * sunHorizon * 0.25);

        /* --- 云层 --- */
        if (h > 0.01) {
          // 高层薄云
          vec2 cloudUV1 = dir.xz / (dir.y + 0.08) * 2.2;
          float cloud1 = fbm2(cloudUV1 + uTime * 0.003);
          cloud1 = smoothstep(0.2, 0.7, cloud1); // 增加对比度

          // 低层厚云，增加细节与体积感
          vec2 cloudUV2 = dir.xz / (dir.y + 0.08) * 5.0;
          float cloud2 = fbm2(cloudUV2 * 0.8 + vec2(50.0) + uTime * 0.006);
          cloud2 = smoothstep(0.3, 0.75, cloud2);

          // 合成云层覆盖
          float cloud = max(cloud1 * 0.5, cloud2 * 0.9);

          // 云层受太阳照明的基础亮度
          float sunIllum = 0.6 + 0.4 * max(dot(sunDir, vec3(0.0, 1.0, 0.0)), 0.0);
          vec3 cloudCol = vec3(0.98, 0.98, 1.0) * sunIllum;

          // 云体明暗层次与体积感
          cloudCol = mix(cloudCol * 0.45, cloudCol, smoothstep(0.1, 0.5, cloud));

          // 银边效果（Silver Lining）
          float cloudSunGlow = pow(max(cosTheta, 0.0), 12.0) * 0.4;
          cloudCol += sunColor * cloudSunGlow * smoothstep(0.2, 0.8, cloud);

          // 云层透明度，靠近地平线时渐入
          float cloudAlpha = cloud * smoothstep(0.02, 0.2, h) * 0.85;
          // 越靠近天顶越略微透明
          cloudAlpha *= 1.0 - smoothstep(0.5, 0.9, h) * 0.4;

          sky = mix(sky, cloudCol, cloudAlpha);
        }

        /* --- 地平线以下 --- */
        if (h < 0.0) {
          vec3 groundCol = vec3(0.06, 0.1, 0.18);
          sky = mix(hazeCol, groundCol, smoothstep(0.0, -0.12, h));
        }

        /* --- 色调映射（Reinhard） --- */
        sky = sky / (sky + 1.0);
        sky = pow(sky, vec3(1.0 / 2.2));

        gl_FragColor = vec4(sky, 1.0);
      }
    `;

    return new THREE.ShaderMaterial({
      uniforms: {
        uSunDir: { value: new THREE.Vector3(...sunDirection).normalize() },
        uTime: { value: 0 },
      },
      vertexShader: vs,
      fragmentShader: fs,
      side: THREE.BackSide,
      depthWrite: false,
    });
  }, [sunDirection]);

  useEffect(() => () => {
    skyMaterial.dispose();
  }, [skyMaterial]);

  useFrame(({ clock }, delta) => {
    if (!animate || !skyMaterial.uniforms) return;

    updateAccumulatorRef.current += delta;
    if (updateAccumulatorRef.current < updateIntervalMs / 1000) return;

    updateAccumulatorRef.current = 0;
    skyMaterial.uniforms.uTime.value = clock.getElapsedTime();
  });

  return (
    <mesh>
      <sphereGeometry args={[radius, widthSegments, heightSegments]} />
      <primitive object={skyMaterial} attach="material" />
    </mesh>
  );
}

export default memo(SkySphere);
