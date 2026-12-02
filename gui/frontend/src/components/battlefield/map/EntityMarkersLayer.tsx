import { useEffect, useMemo, useRef, useState } from 'react';
import L from 'leaflet';
import { useMap } from 'react-leaflet';
import type { Aircraft, Missile } from '@/types/battlefield';
import { isRenderableMissile } from '../utils/entityFilters';
import { getAircraftDisplayName, getMissileDisplayName } from '../utils/entityDisplay';
import { resolveAircraftAirframe } from '@/utils/airframeUtils';
import { buildAircraftMarkerHtml } from './aircraftMapMarkerHtml';

interface EntityMarkersLayerProps {
  aircrafts: Aircraft[];
  missiles: Missile[];
  showLabels?: boolean;
  showFriendly?: boolean;
  showEnemy?: boolean;
  selectedEntity: string | null;
  onEntitySelect: (id: string | null) => void;
  destroyedEntityRemovalDelay?: number;
}

const MISSILE_ICONS: Record<string, string> = {
  red: '/models/2d/red_missile.png',
  blue: '/models/2d/blue_missile.png',
};

type MarkerEntry = {
  marker: L.Marker;
  signature: string;
};

function clampNumber(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

function calculateIconSize(zoom: number, baseSize = 28): number {
  if (zoom <= 5) return Math.max(baseSize * 0.45, 12);
  if (zoom <= 7) return Math.max(baseSize * 0.6, 16);
  if (zoom <= 9) return Math.max(baseSize * 0.8, 22);
  if (zoom <= 11) return baseSize;
  if (zoom <= 14) return Math.min(baseSize * 1.15, 34);
  return Math.min(baseSize * 1.25, 36);
}

function buildAircraftIcon(
  aircraft: Aircraft,
  heading: number,
  iconSize: number,
  showLabel: boolean,
  displayName: string,
): L.DivIcon {
  return L.divIcon({
    className: 'aircraft-marker',
    html: buildAircraftMarkerHtml({
      aircraft,
      heading,
      iconSize,
      showLabel,
      displayName,
      fontSize: 11,
    }),
    iconSize: [iconSize, iconSize],
    iconAnchor: [iconSize / 2, iconSize / 2],
  });
}

function buildMissileIcon(
  heading: number,
  iconSize: number,
  image: string,
  showLabel: boolean,
  displayName: string,
): L.DivIcon {
  const label = showLabel
    ? `<div style="color:#ffffff;font-size:10px;font-weight:bold;text-align:center;margin-top:2px;white-space:nowrap;pointer-events:none;text-shadow:1px 1px 2px rgba(0,0,0,0.9);">${displayName}</div>`
    : '';
  return L.divIcon({
    className: 'missile-marker',
    html: `
      <div class="bf-entity-rotator" style="transform: rotate(${heading}deg); width: ${iconSize}px; height: ${iconSize}px; text-align: center;">
        <img src="${image}" alt="" draggable="false" style="width:${iconSize}px;height:${iconSize}px;max-width:${iconSize}px;max-height:${iconSize}px;display:block;object-fit:contain;pointer-events:none;background:transparent;" />
      </div>
      ${label}
    `.trim(),
    iconSize: [iconSize, iconSize],
    iconAnchor: [iconSize / 2, iconSize / 2],
  });
}

/** 只更新旋转角，避免重建 DOM 打断 CSS 平滑过渡。 */
function applyHeading(marker: L.Marker, heading: number) {
  const rotator = marker.getElement()?.querySelector<HTMLElement>('.bf-entity-rotator');
  if (rotator) rotator.style.transform = `rotate(${heading}deg)`;
}

function missileHeading(missile: Missile): number {
  let heading = missile.attitude?.heading;
  if (heading === undefined && missile.velocity?.vx !== undefined && missile.velocity?.vy !== undefined) {
    heading = (Math.atan2(missile.velocity.vy, missile.velocity.vx) * 180) / Math.PI;
    if (heading < 0) heading += 360;
  }
  return heading ?? 0;
}

export default function EntityMarkersLayer({
  aircrafts,
  missiles,
  showLabels = true,
  showFriendly = true,
  showEnemy = true,
  selectedEntity,
  onEntitySelect,
  destroyedEntityRemovalDelay = 2000,
}: EntityMarkersLayerProps) {
  const map = useMap();
  const aircraftEntriesRef = useRef<Map<string, MarkerEntry>>(new Map());
  const missileEntriesRef = useRef<Map<string, MarkerEntry>>(new Map());
  const [currentZoom, setCurrentZoom] = useState(() => map.getZoom());
  const onSelectRef = useRef(onEntitySelect);

  useEffect(() => {
    onSelectRef.current = onEntitySelect;
  }, [onEntitySelect]);

  useEffect(() => {
    const updateZoom = () => setCurrentZoom(map.getZoom());
    map.on('zoomend', updateZoom);
    map.on('moveend', updateZoom);
    updateZoom();
    return () => {
      map.off('zoomend', updateZoom);
      map.off('moveend', updateZoom);
    };
  }, [map]);

  const filteredAircrafts = useMemo(
    () =>
      aircrafts.filter((aircraft) => {
        if (!aircraft.position) return false;
        if (!showFriendly && aircraft.coalition === 'blue') return false;
        if (!showEnemy && aircraft.coalition === 'red') return false;
        return true;
      }),
    [aircrafts, showFriendly, showEnemy],
  );

  const filteredMissiles = useMemo(
    () =>
      missiles.filter((missile) => {
        if (!isRenderableMissile(missile)) return false;
        if (!showFriendly && missile.coalition === 'blue') return false;
        if (!showEnemy && missile.coalition === 'red') return false;
        return true;
      }),
    [missiles, showFriendly, showEnemy],
  );

  useEffect(() => {
    const zoom = currentZoom;
    const entries = aircraftEntriesRef.current;
    const currentIds = new Set(filteredAircrafts.map((a) => a.id));

    filteredAircrafts.forEach((aircraft) => {
      const id = aircraft.id;
      if (aircraft.status === 'destroyed') {
        const existing = entries.get(id);
        if (existing) {
          map.removeLayer(existing.marker);
          entries.delete(id);
        }
        return;
      }

      const lat = aircraft.position.lat;
      const lon = aircraft.position.lon;
      const heading = aircraft.attitude?.heading ?? 0;
      const isSelected = selectedEntity === id;
      const iconSize = Math.round(calculateIconSize(zoom) * (isSelected ? 1.15 : 1));
      const displayName = getAircraftDisplayName(aircraft);
      const showLabel = showLabels && (isSelected || zoom >= 10);
      const signature = [
        iconSize,
        showLabel ? 1 : 0,
        displayName,
        aircraft.coalition,
        resolveAircraftAirframe(aircraft),
        isSelected ? 1 : 0,
      ].join('|');

      const existing = entries.get(id);
      if (!existing) {
        const marker = L.marker([lat, lon], {
          icon: buildAircraftIcon(aircraft, heading, iconSize, showLabel, displayName),
          keyboard: false,
          zIndexOffset: isSelected ? 1000 : 0,
        });
        marker.on('click', () => onSelectRef.current(id));
        marker.addTo(map);
        entries.set(id, { marker, signature });
        return;
      }

      existing.marker.setLatLng([lat, lon]);
      if (existing.signature !== signature) {
        existing.marker.setIcon(buildAircraftIcon(aircraft, heading, iconSize, showLabel, displayName));
        existing.marker.setZIndexOffset(isSelected ? 1000 : 0);
        existing.signature = signature;
        return;
      }
      applyHeading(existing.marker, heading);
    });

    entries.forEach((entry, id) => {
      if (currentIds.has(id)) return;
      map.removeLayer(entry.marker);
      entries.delete(id);
    });
  }, [filteredAircrafts, map, currentZoom, selectedEntity, showLabels]);

  useEffect(() => {
    const zoom = currentZoom;
    const entries = missileEntriesRef.current;
    const currentIds = new Set(filteredMissiles.map((m) => m.id));

    filteredMissiles.forEach((missile) => {
      const id = missile.id;
      const status = (missile as { status?: string }).status;
      if (status === 'destroyed' || status === 'hit' || status === 'miss') {
        const existing = entries.get(id);
        if (existing) {
          map.removeLayer(existing.marker);
          entries.delete(id);
        }
        return;
      }

      const lat = missile.position.lat;
      const lon = missile.position.lon;
      const heading = missileHeading(missile);
      const isSelected = selectedEntity === id;
      const iconSize = Math.round(clampNumber(calculateIconSize(zoom, 14) * (isSelected ? 1.15 : 1), 8, 28));
      const image = MISSILE_ICONS[missile.coalition] || MISSILE_ICONS.blue;
      const displayName = getMissileDisplayName(missile);
      const signature = [iconSize, isSelected ? 1 : 0, displayName, missile.coalition].join('|');

      const existing = entries.get(id);
      if (!existing) {
        const marker = L.marker([lat, lon], {
          icon: buildMissileIcon(heading, iconSize, image, isSelected, displayName),
          keyboard: false,
          zIndexOffset: isSelected ? 1200 : 100,
        });
        marker.on('click', () => onSelectRef.current(id));
        marker.addTo(map);
        entries.set(id, { marker, signature });
        return;
      }

      existing.marker.setLatLng([lat, lon]);
      if (existing.signature !== signature) {
        existing.marker.setIcon(buildMissileIcon(heading, iconSize, image, isSelected, displayName));
        existing.marker.setZIndexOffset(isSelected ? 1200 : 100);
        existing.signature = signature;
        return;
      }
      applyHeading(existing.marker, heading);
    });

    entries.forEach((entry, id) => {
      if (currentIds.has(id)) return;
      map.removeLayer(entry.marker);
      entries.delete(id);
    });
  }, [filteredMissiles, map, currentZoom, selectedEntity]);

  useEffect(() => {
    void destroyedEntityRemovalDelay;
    const aircraftEntries = aircraftEntriesRef.current;
    const missileEntries = missileEntriesRef.current;
    return () => {
      aircraftEntries.forEach((entry) => {
        try {
          map.removeLayer(entry.marker);
        } catch {
          // ignore
        }
      });
      missileEntries.forEach((entry) => {
        try {
          map.removeLayer(entry.marker);
        } catch {
          // ignore
        }
      });
      aircraftEntries.clear();
      missileEntries.clear();
    };
  }, [map, destroyedEntityRemovalDelay]);

  return null;
}
