import { memo, useEffect, useRef } from 'react';
import { useFrame } from '@react-three/fiber';
import { scaleDecorForScene3D } from '@/utils/coordinateConverter';
import type { Position3D } from '@/types/battlefield';

interface CommunicationLink {
  fromId: string;
  toId: string;
  fromPosition: Position3D;
  toPosition: Position3D;
  linkType: 'data' | 'voice' | 'radar_share' | 'command';
  quality: number;
  /** Formation-based stroke; falls back to linkType palette when omitted. */
  color?: string;
}

interface CommunicationLinks3DProps {
  links: CommunicationLink[];
  visible?: boolean;
}

const LINK_COLORS: Record<string, string> = {
  data: '#00ff88',
  voice: '#ffcc00',
  radar_share: '#00ccff',
  command: '#ff6600',
};

const DASH_SIZE = scaleDecorForScene3D(180);
const GAP_SIZE = scaleDecorForScene3D(90);
const LINK_UPDATE_INTERVAL = 1 / 15;

function CommunicationLinks3D({ links, visible = true }: CommunicationLinks3DProps) {
  if (!visible || links.length === 0) return null;

  return (
    <group>
      {links.map((link, index) => (
        <LinkLine
          key={`${link.fromId}-${link.toId}-${index}`}
          fromId={link.fromId}
          toId={link.toId}
          fromPosition={link.fromPosition}
          toPosition={link.toPosition}
          linkType={link.linkType}
          quality={link.quality}
          color={link.color}
        />
      ))}
    </group>
  );
}

interface LinkLineProps {
  fromId: string;
  toId: string;
  fromPosition: Position3D;
  toPosition: Position3D;
  linkType: CommunicationLink['linkType'];
  quality: number;
  color?: string;
}

const LinkLine = memo(function LinkLine({
  fromPosition,
  toPosition,
  linkType,
  quality,
  color: colorOverride,
}: LinkLineProps) {
  const lineRef = useRef<any>(null);
  const attributeRef = useRef<any>(null);
  const updateAccumulatorRef = useRef(0);
  const positionsRef = useRef<Float32Array>(
    new Float32Array([
      fromPosition[0],
      fromPosition[1],
      fromPosition[2],
      toPosition[0],
      toPosition[1],
      toPosition[2],
    ]),
  );

  useEffect(() => {
    lineRef.current?.computeLineDistances();
  }, []);

  useFrame((_, delta) => {
    updateAccumulatorRef.current += delta;
    if (updateAccumulatorRef.current < LINK_UPDATE_INTERVAL) return;
    updateAccumulatorRef.current = 0;

    const positions = positionsRef.current;
    const nextValues = [
      fromPosition[0],
      fromPosition[1],
      fromPosition[2],
      toPosition[0],
      toPosition[1],
      toPosition[2],
    ];

    let changed = false;
    for (let index = 0; index < nextValues.length; index += 1) {
      if (positions[index] === nextValues[index]) continue;
      positions[index] = nextValues[index];
      changed = true;
    }

    if (!changed) return;

    attributeRef.current.needsUpdate = true;
    lineRef.current?.geometry?.computeBoundingSphere?.();
    lineRef.current?.computeLineDistances();
  });

  const color = colorOverride || LINK_COLORS[linkType] || '#ffffff';
  const opacity = 0.3 + quality * 0.5;

  return (
    <line ref={lineRef}>
      <bufferGeometry>
        <bufferAttribute
          ref={attributeRef}
          attach="attributes-position"
          array={positionsRef.current}
          count={2}
          itemSize={3}
        />
      </bufferGeometry>
      <lineDashedMaterial
        color={color}
        transparent
        opacity={opacity}
        dashSize={DASH_SIZE}
        gapSize={GAP_SIZE}
        linewidth={2}
      />
    </line>
  );
});

function areLinksEqual(previous: CommunicationLinks3DProps, next: CommunicationLinks3DProps) {
  if (previous.visible !== next.visible) return false;
  if (previous.links.length !== next.links.length) return false;

  for (let index = 0; index < previous.links.length; index += 1) {
    const prevLink = previous.links[index];
    const nextLink = next.links[index];
    if (
      prevLink.fromId !== nextLink.fromId ||
      prevLink.toId !== nextLink.toId ||
      prevLink.linkType !== nextLink.linkType ||
      prevLink.quality !== nextLink.quality ||
      prevLink.color !== nextLink.color ||
      prevLink.fromPosition !== nextLink.fromPosition ||
      prevLink.toPosition !== nextLink.toPosition
    ) {
      return false;
    }
  }

  return true;
}

export default memo(CommunicationLinks3D, areLinksEqual);
