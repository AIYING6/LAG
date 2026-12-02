/**
 * 地面组件 v6 — 纯陆地，带地形突起
 * 丰富地形色彩 · 真实地形起伏 · 边缘大气透视融入天色 · 网格 · 罗盘
 */

import { useEffect, useMemo } from 'react';
import { Text } from '@react-three/drei';
import * as THREE from 'three';

interface GroundGridProps {
  size?: number;
  divisions?: number;
  position?: [number, number, number];
  mode?: 'realistic' | 'map' | 'performance'; // 新增模式切换
  terrainHeight?: number; // 地形最大高度
  terrainDetail?: number; // 地形细分程度
}

export default function GroundGrid({
  size = 500000,
  divisions = 50,
  position = [0, 0, 0],
  mode = 'realistic',
  terrainHeight = 25000, // 默认最大高度 25000 米（约珠峰高度的3倍，视觉效果更明显）
  terrainDetail = 512, // 地形网格细分数（更高细分 = 更细腻的起伏）
}: GroundGridProps) {
  const halfSize = size / 2;
  /** 地面实际渲染半径（plane 是 size*3，对角线更远） */
  const groundExtent = halfSize * 3;
  const isPerformanceMode = mode === 'performance';
  const isMapMode = mode === 'map';

  /* ==================== 地面着色器（带高度位移） ==================== */
  const groundMaterial = useMemo(() => {
    if (isPerformanceMode) {
      return new THREE.MeshStandardMaterial({
        color: '#678b59',
        roughness: 0.9,
        metalness: 0.05,
      });
    }
    if (isMapMode) {
      return new THREE.ShaderMaterial({
        uniforms: {
          uExtent: { value: groundExtent },
          uTerrainHeight: { value: terrainHeight * 0.6 },
        },
        vertexShader: /* glsl */ `
          uniform float uExtent;
          uniform float uTerrainHeight;
          varying vec2 vWorldXZ;
          varying float vHeight;

          float hash(vec2 p) {
            vec3 p3 = fract(vec3(p.xyx) * vec3(0.1031, 0.1030, 0.0973));
            p3 += dot(p3, p3.yzx + 33.33);
            return fract((p3.x + p3.y) * p3.z);
          }
          float noise(vec2 p) {
            vec2 i = floor(p);
            vec2 f = fract(p);
            f = f * f * (3.0 - 2.0 * f);
            return mix(
              mix(hash(i), hash(i + vec2(1.0, 0.0)), f.x),
              mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), f.x),
              f.y
            );
          }
          float fbm(vec2 p) {
            float value = 0.0;
            float amplitude = 0.5;
            mat2 rot = mat2(0.8, 0.6, -0.6, 0.8);
            for (int i = 0; i < 4; i++) {
              value += amplitude * noise(p);
              p = rot * p * 2.0 + vec2(100.0);
              amplitude *= 0.5;
            }
            return value;
          }

          void main() {
            vec4 wp = modelMatrix * vec4(position, 1.0);
            vWorldXZ = wp.xz;

            float dist = length(wp.xz) / uExtent;
            float height = 0.0;
            height += fbm(wp.xz * 0.00005) * 0.55;
            height += fbm(wp.xz * 0.00018) * 0.3;
            height += noise(wp.xz * 0.00075) * 0.15;
            height = pow(height * 0.85, 1.1);
            height *= 1.0 - smoothstep(0.45, 0.9, dist);

            vHeight = height;
            vec3 displaced = position;
            displaced.y += height * uTerrainHeight;

            gl_Position = projectionMatrix * modelViewMatrix * vec4(displaced, 1.0);
          }
        `,
        fragmentShader: /* glsl */ `
          uniform float uExtent;
          varying vec2 vWorldXZ;
          varying float vHeight;

          void main() {
            float dist = length(vWorldXZ) / uExtent;
            float waterLevel = 0.32;
            float waterEdge = smoothstep(waterLevel - 0.02, waterLevel + 0.02, vHeight);
            float contour = fract(vHeight * 16.0);
            float contourLine = smoothstep(0.46, 0.5, contour) * (1.0 - smoothstep(0.5, 0.54, contour));

            vec3 water = mix(vec3(0.62, 0.73, 0.83), vec3(0.7, 0.79, 0.88), smoothstep(0.0, waterLevel, vHeight));
            vec3 land = mix(vec3(0.92, 0.95, 0.88), vec3(0.9, 0.91, 0.82), smoothstep(waterLevel, 0.56, vHeight));
            land = mix(land, vec3(0.94, 0.92, 0.88), smoothstep(0.56, 0.78, vHeight));
            land = mix(land, vec3(0.97, 0.96, 0.94), smoothstep(0.78, 0.96, vHeight));
            land *= 0.92 + 0.12 * (1.0 - dist);
            land = mix(land, vec3(0.55, 0.5, 0.46), contourLine * smoothstep(waterLevel + 0.02, 1.0, vHeight) * 0.18);

            vec3 color = mix(water, land, waterEdge);
            color = mix(color, vec3(0.95, 0.95, 0.95), smoothstep(0.84, 1.0, dist));

            gl_FragColor = vec4(color, 1.0);
          }
        `,
        side: THREE.DoubleSide,
        depthWrite: true,
      });
    }
    return new THREE.ShaderMaterial({
      uniforms: {
        uExtent: { value: groundExtent },
        uMode: { value: 0.0 }, // 传入模式
        uTerrainHeight: { value: terrainHeight }, // 地形高度
      },
      vertexShader: /* glsl */ `
        uniform float uExtent;
        uniform float uTerrainHeight;
        varying vec2 vWorldXZ;
        varying float vHeight;
        
        // —— 噪声工具（顶点着色器版本） ——
        float hash(vec2 p) {
          vec3 p3 = fract(vec3(p.xyx) * vec3(0.1031, 0.1030, 0.0973));
          p3 += dot(p3, p3.yzx + 33.33);
          return fract((p3.x + p3.y) * p3.z);
        }
        float noise(vec2 p) {
          vec2 i = floor(p);
          vec2 f = fract(p);
          f = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
          return mix(
            mix(hash(i), hash(i + vec2(1.0, 0.0)), f.x),
            mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), f.x),
            f.y
          );
        }
        float fbm(vec2 p) {
          float v = 0.0, a = 0.5;
          mat2 rot = mat2(0.8, 0.6, -0.6, 0.8);
          for (int i = 0; i < 6; i++) {
            v += a * noise(p);
            p = rot * p * 2.0 + vec2(100.0);
            a *= 0.5;
          }
          return v;
        }
        
        // 山脊增强函数 - 产生更尖锐的山峰
        float ridgedNoise(vec2 p) {
          float v = 0.0, a = 0.5;
          mat2 rot = mat2(0.8, 0.6, -0.6, 0.8);
          for (int i = 0; i < 5; i++) {
            float n = abs(noise(p) - 0.5) * 2.0; // 折叠噪声产生山脊
            n = 1.0 - n; // 反转
            n = n * n;   // 锐化
            v += a * n;
            p = rot * p * 2.0 + vec2(100.0);
            a *= 0.5;
          }
          return v;
        }
        
        void main() {
          vec4 wp = modelMatrix * vec4(position, 1.0);
          vWorldXZ = wp.xz;
          
          // 计算到中心的距离比例
          float dist = length(wp.xz) / uExtent;
          
          // 多尺度地形高度计算 - 增强版
          float h = 0.0;
          
          // 大陆板块级别的起伏
          float continent = fbm(wp.xz * 0.000008) * 0.6;
          h += continent;
          
          // 山脉 - 使用山脊噪声产生更明显的山峰
          float mountains = ridgedNoise(wp.xz * 0.00004) * 0.5;
          // 只在某些区域产生高山
          float mountainMask = smoothstep(0.3, 0.6, fbm(wp.xz * 0.000015));
          h += mountains * mountainMask;
          
          // 丘陵
          h += fbm(wp.xz * 0.00012) * 0.25;
          
          // 小起伏
          h += fbm(wp.xz * 0.0004) * 0.1;
          
          // 细节纹理
          h += fbm(wp.xz * 0.0015) * 0.03;
          
          // 归一化到 0-1 范围（大约）
          h = h * 0.7;
          
          // 增加对比度 - 让高的更高，低的更低
          h = pow(h, 1.3);
          
          // 边缘衰减，让地形在边缘逐渐变平
          float edgeFade = 1.0 - smoothstep(0.35, 0.85, dist);
          h *= edgeFade;
          
          // 应用高度位移（沿 Y 轴）
          vHeight = h;
          vec3 displaced = position;
          displaced.y += h * uTerrainHeight;
          
          gl_Position = projectionMatrix * modelViewMatrix * vec4(displaced, 1.0);
        }
      `,
      fragmentShader: /* glsl */ `
        uniform float uExtent;
        uniform float uMode; // 0=realistic, 1=map
        uniform float uTerrainHeight;
        varying vec2 vWorldXZ;
        varying float vHeight; // 从顶点着色器传入的高度值

        // —— 噪声工具 ——
        float hash(vec2 p) {
          vec3 p3 = fract(vec3(p.xyx) * vec3(0.1031, 0.1030, 0.0973));
          p3 += dot(p3, p3.yzx + 33.33);
          return fract((p3.x + p3.y) * p3.z);
        }
        float noise(vec2 p) {
          vec2 i = floor(p);
          vec2 f = fract(p);
          f = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
          return mix(
            mix(hash(i), hash(i + vec2(1.0, 0.0)), f.x),
            mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), f.x),
            f.y
          );
        }
        float fbm(vec2 p) {
          float v = 0.0, a = 0.5;
          mat2 rot = mat2(0.8, 0.6, -0.6, 0.8);
          for (int i = 0; i < 6; i++) {
            v += a * noise(p);
            p = rot * p * 2.0 + vec2(100.0);
            a *= 0.5;
          }
          return v;
        }

        void main() {
          // dist: 0 在中心，1 在地面边缘
          float dist = length(vWorldXZ) / uExtent;
          
          // 使用顶点高度来增强颜色变化
          float heightFactor = vHeight;

          // —— 多尺度噪声 ——
          float n_macro  = fbm(vWorldXZ * 0.00001);   // 大区域色块
          float n_region = fbm(vWorldXZ * 0.00004);    // 区域
          float n_local  = fbm(vWorldXZ * 0.00018);    // 局部
          float n_detail = fbm(vWorldXZ * 0.0007);     // 细节
          float n_micro  = noise(vWorldXZ * 0.003);    // 微纹理

          vec3 col = vec3(0.0);

          if (uMode < 0.5) { 
            // === 真实模式 (Realistic) - 基于高度的地形着色 ===
            vec3 water       = vec3(0.15, 0.35, 0.45);   // 水域/低洼
            vec3 grassDark   = vec3(0.08, 0.22, 0.08);   // 低地深绿
            vec3 grassBright = vec3(0.22, 0.40, 0.15);   // 草地亮绿
            vec3 meadow      = vec3(0.30, 0.42, 0.18);   // 草甸
            vec3 forest      = vec3(0.05, 0.18, 0.06);   // 森林深绿
            vec3 dirt        = vec3(0.40, 0.32, 0.20);   // 泥土/裸地
            vec3 rock        = vec3(0.50, 0.48, 0.44);   // 岩石
            vec3 rockDark    = vec3(0.35, 0.32, 0.28);   // 深色岩石
            vec3 rockLight   = vec3(0.60, 0.58, 0.55);   // 浅色岩石
            vec3 snow        = vec3(0.95, 0.97, 0.99);   // 雪顶

            // 基于实际地形高度的颜色分层
            float h = heightFactor;
            
            // 极低处：水域/湿地效果
            col = mix(water, grassDark, smoothstep(0.0, 0.08, h));
            
            // 低地：草地
            col = mix(col, grassBright, smoothstep(0.05, 0.18, h));
            
            // 加入噪声变化使草地更自然
            col = mix(col, meadow, smoothstep(0.5, 0.7, n_macro) * 0.5);
            col = mix(col, forest, smoothstep(0.55, 0.75, n_region) * 0.6 * (1.0 - smoothstep(0.22, 0.38, h)));
            
            // 中等高度：泥土和裸地（过渡带）
            col = mix(col, dirt, smoothstep(0.18, 0.32, h) * 0.7);
            
            // 高处：岩石区域
            col = mix(col, rockDark, smoothstep(0.28, 0.42, h) * 0.8);
            col = mix(col, rock, smoothstep(0.38, 0.55, h) * 0.85);
            col = mix(col, rockLight, smoothstep(0.50, 0.68, h) * 0.7);
            
            // 山顶：雪线
            float snowLine = 0.58 + n_detail * 0.08; // 雪线随噪声变化
            col = mix(col, snow, smoothstep(snowLine, snowLine + 0.12, h));
            
            // 细节纹理
            col += (n_micro - 0.5) * 0.05;
            col = mix(col, rock * 0.75, smoothstep(0.55, 0.75, n_detail) * 0.12 * smoothstep(0.25, 0.5, h));

            // 基于坡度的光照（增强立体感）
            float epsilon = 300.0;
            float h_dx = fbm((vWorldXZ + vec2(epsilon, 0.0)) * 0.00004) * 0.5 +
                         fbm((vWorldXZ + vec2(epsilon, 0.0)) * 0.00012) * 0.3;
            float h_dz = fbm((vWorldXZ + vec2(0.0, epsilon)) * 0.00004) * 0.5 +
                         fbm((vWorldXZ + vec2(0.0, epsilon)) * 0.00012) * 0.3;
            float h_center = fbm(vWorldXZ * 0.00004) * 0.5 + fbm(vWorldXZ * 0.00012) * 0.3;
            vec2 slope = vec2(h_center - h_dx, h_center - h_dz) * 12.0; // 增强坡度效果
            vec3 normal = normalize(vec3(slope.x, 1.0, slope.y));
            vec3 lightDir = normalize(vec3(-0.4, 0.75, 0.35)); // 阳光方向
            float lighting = max(0.35, dot(normal, lightDir));
            col *= 0.65 + 0.55 * lighting;

            // 静态云影（更明显）
            float shadow = fbm(vWorldXZ * 0.000025 + vec2(37.0, 91.0)); 
            col *= 0.82 + 0.18 * smoothstep(0.3, 0.7, shadow);

            // 大气透视
            vec3 horizonCol = vec3(0.549, 0.722, 0.847);
            float atmosT = smoothstep(0.25, 0.9, dist);
            col = mix(col, horizonCol, atmosT);
          } else {
            // === 地图模式 (Map / Paper Style) - 增强版 ===
            // 调色板 - 灵感来自专业 GIS 地形图
            vec3 waterDeep   = vec3(0.60, 0.72, 0.82); // 深水
            vec3 waterShallow= vec3(0.68, 0.78, 0.88); // 浅水
            vec3 sand        = vec3(0.91, 0.89, 0.82); // 沙滩/岸边
            vec3 landLow     = vec3(0.93, 0.96, 0.88); // 低地草甸
            vec3 landMid     = vec3(0.90, 0.91, 0.82); // 丘陵
            vec3 landHigh    = vec3(0.93, 0.91, 0.86); // 高地
            vec3 mountain    = vec3(0.96, 0.95, 0.93); // 山峰/雪

            // 1. 高度图计算 (复用噪声，但调整权重)
            float h = 0.0;
            h += fbm(vWorldXZ * 0.00004) * 0.5;    // 地形大轮廓
            h += fbm(vWorldXZ * 0.00015) * 0.35;   // 山脉细节
            h += fbm(vWorldXZ * 0.00060) * 0.15;   // 粗糙度
            
            // 2. 模拟晕渲 (Hillshading)
            // 通过对周围采样计算“伪法线”，模拟西北方向光源的光照
            float epsilon = 100.0; // 采样间距
            float h_x = fbm((vWorldXZ + vec2(epsilon, 0.0)) * 0.00004) * 0.5 + 
                        fbm((vWorldXZ + vec2(epsilon, 0.0)) * 0.00015) * 0.35;
            float h_y = fbm((vWorldXZ + vec2(0.0, epsilon)) * 0.00004) * 0.5 + 
                        fbm((vWorldXZ + vec2(0.0, epsilon)) * 0.00015) * 0.35;
            
            // 地形坡度
            vec2 slope = vec2(h - h_x, h - h_y) * 15.0; // 增强立体感
            // 模拟光源方向 (-1, 1) 即西北光
            float lighting = dot(normalize(vec3(slope, 1.0)), normalize(vec3(-0.5, 0.5, 0.6)));
            lighting = 0.85 + 0.35 * lighting; // 调整光照对比度

            // 3. 水陆区分
            float waterLevel = 0.38;
            float waterEdge = smoothstep(waterLevel - 0.02, waterLevel, h);
            
            // 4. 陆地色彩混合
            vec3 landCol = mix(landLow, landMid, smoothstep(waterLevel, 0.55, h));
            landCol = mix(landCol, landHigh, smoothstep(0.55, 0.75, h));
            landCol = mix(landCol, mountain, smoothstep(0.75, 0.95, h));
            
            // 岸边沙滩
            landCol = mix(sand, landCol, smoothstep(waterLevel, waterLevel + 0.03, h));

            // 应用晕渲 (仅在陆地)
            landCol *= lighting;

            // 5. 等高线 (更锐利精致)
            float contourInterval = 20.0; // 频率
            float contour = fract(h * contourInterval);
            // 主等高线
            float contourLine = smoothstep(0.45, 0.5, contour) * (1.0 - smoothstep(0.5, 0.55, contour));
            // 仅在高处显示等高线，低处减淡
            float contourAlpha = smoothstep(waterLevel + 0.05, 1.0, h) * 0.15;
            landCol = mix(landCol, vec3(0.5, 0.45, 0.4), contourLine * contourAlpha);

            // 6. 水体渲染
            float waterDepth = smoothstep(0.0, waterLevel, h);
            vec3 waterCol = mix(waterDeep, waterShallow, waterDepth);
            // 水波纹
            float wave = fbm(vWorldXZ * 0.0005 + vec2(1.0));
            waterCol += (wave - 0.5) * 0.03;

            // 最终混合
            col = mix(waterCol, landCol, waterEdge);

            // 7. 城市道路细节 (极细微的纹理)
            if (waterEdge > 0.9) {
                float cityPattern = noise(vWorldXZ * 0.002);
                float cityMask = smoothstep(0.6, 0.8, n_region); // 仅在平原区域
                col -= vec3(0.05, 0.05, 0.04) * smoothstep(0.6, 0.7, cityPattern) * cityMask * 0.5;
            }

            // 边缘柔和淡出
            float paperFade = smoothstep(0.85, 1.0, dist);
            col = mix(col, vec3(0.95, 0.95, 0.95), paperFade);
          }

          gl_FragColor = vec4(col, 1.0);
        }
      `,
      side: THREE.DoubleSide,
      depthWrite: true,
    });
  }, [groundExtent, isMapMode, isPerformanceMode, mode, terrainHeight]); // 依赖 mode 和 terrainHeight

  /* ==================== 地形几何体（带细分） ==================== */
  const terrainGeometry = useMemo(() => {
    const detail = isPerformanceMode ? 32 : terrainDetail;
    const extent = isPerformanceMode ? size * 2.4 : size * 3;
    // 创建带有足够细分的平面几何体，以便顶点位移能产生平滑的地形
    const geo = new THREE.PlaneGeometry(
      extent,             // 宽度
      extent,             // 高度
      detail,             // 宽度细分
      detail              // 高度细分
    );
    return geo;
  }, [isPerformanceMode, size, terrainDetail]);

  /* ==================== 网格线 ==================== */
  const { gridGeo, gridMat } = useMemo(() => {
    // 地图模式下不需要网格，或者网格很淡
    const gridRadius = halfSize * 0.7;
    const step = (gridRadius * 2) / divisions;
    const positions: number[] = [];
    const colors: number[] = [];
    
    // Map模式下网格颜色更深更细，Realistic模式下发光
    const isMap = mode !== 'realistic';

    for (let i = 0; i <= divisions; i++) {
      const pos = -gridRadius + i * step;
      for (let end = 0; end < 2; end++) {
        const x = end === 0 ? -gridRadius : gridRadius;
        positions.push(x, 1, pos);
        const d = Math.sqrt(x * x + pos * pos) / gridRadius;
        const a = Math.max(0, 1.0 - Math.pow(d, 2.5)); 
        if (isMap) {
            colors.push(0.5, 0.5, 0.5, a * 0.1); // 灰色淡网格
        } else {
            colors.push(0.4, 0.6, 0.8, a * 0.15); // 蓝色发光网格
        }
      }
      for (let end = 0; end < 2; end++) {
        const z = end === 0 ? -gridRadius : gridRadius;
        positions.push(pos, 1, z);
        const d = Math.sqrt(pos * pos + z * z) / gridRadius;
        const a = Math.max(0, 1.0 - Math.pow(d, 2.5));
        if (isMap) {
            colors.push(0.4, 0.45, 0.5, a * 0.08);
        } else {
            colors.push(0.4, 0.6, 0.8, a * 0.15);
        }
      }
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
    g.setAttribute('color', new THREE.Float32BufferAttribute(colors, 4));
    const m = new THREE.LineBasicMaterial({ vertexColors: true, transparent: true, depthWrite: false });
    return { gridGeo: g, gridMat: m };
  }, [divisions, halfSize, mode]);

  /* ==================== 十字主轴 ==================== */
  const crossLen = halfSize * 0.7;
  const crossGeo = useMemo(() => {
    return new THREE.BufferGeometry().setFromPoints([
      new THREE.Vector3(-crossLen, 2, 0), new THREE.Vector3(crossLen, 2, 0),
      new THREE.Vector3(0, 2, -crossLen), new THREE.Vector3(0, 2, crossLen),
    ]);
  }, [crossLen]);

  // 地图模式下隐藏十字主轴
  const showCross = mode === 'realistic';

  /* ==================== 罗盘 ==================== */
  const compassLabels = useMemo(() => [
    { text: 'N', pos: [0, 80, -crossLen * 0.95] as [number, number, number], color: '#ff6666' },
    { text: 'S', pos: [0, 80, crossLen * 0.95] as [number, number, number], color: '#888888' },
    { text: 'E', pos: [crossLen * 0.95, 80, 0] as [number, number, number], color: '#888888' },
    { text: 'W', pos: [-crossLen * 0.95, 80, 0] as [number, number, number], color: '#888888' },
  ], [crossLen]);

  useEffect(() => () => {
    groundMaterial.dispose();
  }, [groundMaterial]);

  useEffect(() => () => {
    terrainGeometry.dispose();
  }, [terrainGeometry]);

  useEffect(() => () => {
    gridGeo.dispose();
    gridMat.dispose();
  }, [gridGeo, gridMat]);

  useEffect(() => () => {
    crossGeo.dispose();
  }, [crossGeo]);

  return (
    <group position={position}>
      {/* 地面（带地形起伏） */}
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0, 0]} geometry={terrainGeometry}>
        <primitive object={groundMaterial} attach="material" />
      </mesh>

      {/* 网格线 */}
      <lineSegments geometry={gridGeo} material={gridMat} />

      {/* 十字主轴 */}
      {showCross && (
        <lineSegments geometry={crossGeo}>
          <lineBasicMaterial color="#4a80b8" transparent opacity={0.2} />
        </lineSegments>
      )}

      {/* 罗盘标注 */}
      {showCross && compassLabels.map(({ text, pos, color }) => (
        <Text key={text} position={pos} fontSize={1000} color={color}
          anchorX="center" anchorY="middle" outlineWidth={4} outlineColor="#000000"
          fillOpacity={0.2}>
          {text}
        </Text>
      ))}
    </group>
  );
}
