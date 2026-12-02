import { useEffect, useMemo, useRef } from 'react';
import * as THREE from 'three';
import { scaleDecorForScene3D } from '@/utils/coordinateConverter';
import type { Position3D } from '@/types/battlefield';

interface Trail3DProps {
  points: Position3D[];
  color?: string;
  lineWidth?: number;
  opacity?: number;
  fadeOut?: boolean;
  dashed?: boolean;
}

export default function Trail3D({
  points,
  color = '#4a90e2',
  lineWidth = 2,
  opacity = 0.8,
  fadeOut = true,
  dashed = false,
}: Trail3DProps) {
  const lineRef = useRef<any>(null);

  const positions = useMemo(() => {
    const result = new Float32Array(points.length * 3);
    points.forEach((point, i) => {
      result[i * 3] = point[0];
      result[i * 3 + 1] = point[1];
      result[i * 3 + 2] = point[2];
    });
    return result;
  }, [points]);

  const colors = useMemo(() => {
    if (!fadeOut || points.length < 2) return null;
    const result = new Float32Array(points.length * 3);
    const baseColor = new THREE.Color(color);

    points.forEach((_, i) => {
      const alpha = i / (points.length - 1);
      result[i * 3] = baseColor.r * alpha;
      result[i * 3 + 1] = baseColor.g * alpha;
      result[i * 3 + 2] = baseColor.b * alpha;
    });

    return result;
  }, [points, color, fadeOut]);

  const lineSignature = `${points.length}:${points[0]?.join(',') ?? ''}:${points[points.length - 1]?.join(',') ?? ''}`;

  useEffect(() => {
    if (dashed) {
      lineRef.current?.computeLineDistances();
    }
  }, [dashed, lineSignature]);

  if (points.length < 2) return null;

  return (
    <line ref={lineRef}>
      <bufferGeometry>
        <bufferAttribute attach="attributes-position" array={positions} count={points.length} itemSize={3} />
        {colors && <bufferAttribute attach="attributes-color" array={colors} count={points.length} itemSize={3} />}
      </bufferGeometry>

      {dashed ? (
        <lineDashedMaterial
          color={color}
          linewidth={lineWidth}
          transparent
          opacity={opacity}
          dashSize={scaleDecorForScene3D(90)}
          gapSize={scaleDecorForScene3D(45)}
          vertexColors={fadeOut}
        />
      ) : (
        <lineBasicMaterial color={color} linewidth={lineWidth} transparent opacity={opacity} vertexColors={fadeOut} />
      )}
    </line>
  );
}
