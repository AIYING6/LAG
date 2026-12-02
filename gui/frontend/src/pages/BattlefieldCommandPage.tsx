import { memo, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { useSearchParams } from 'react-router-dom';
import {
  Box,
  ChevronDown,
  Map as MapIcon,
  Monitor,
  Loader2,
  X,
  Crosshair,
  Plane,
  Pencil,
  Plus,
  Minus,
  AlertCircle,
  Pause,
  Play,
  Square,
  Layers,
  ListPlus,
} from 'lucide-react';

import { haversineMeters } from '@/utils/coordinateConverter';

import {
  buildDefaultGanttRows,
  buildFallbackGanttSnapshots,
  createTaskItem,
  syncGanttRowsFromSimulation,
  applyAircraftStatusToGanttRows,
  type ClusterAircraftGanttSnapshot,
  type ClusterGanttRow,
} from '@/components/battlefield/utils/clusterGanttUtils';
import ClusterControlSidebar from '@/components/battlefield/ui/ClusterControlSidebar';
import ClusterMissionGantt from '@/components/battlefield/ui/ClusterMissionGantt';
import SearchOverrideBar from '@/components/battlefield/ui/SearchOverrideBar';
import ClusterRecognitionVideoPanel from '@/components/battlefield/ui/ClusterRecognitionVideoPanel';
import type { DetectionInfoResponse } from '@/types/clusterControl';
import {
  CLUSTER_DECISION_LABELS,
  CLUSTER_PRESET_DEFAULTS,
  CLUSTER_PRESET_LABELS,
  DEFAULT_CLUSTER_FORMATION_SPACING_M,
  FORMATION_TYPE_LABELS,
  isPresetFleetClusterMission,
  isRedFriendlyClusterPreset,
} from '@/components/battlefield/utils/clusterControlConstants';
import { API_BASE_URL, formatApiErrorDetail, isApiNotFoundError } from '@/lib/api';

import Battlefield2DView from '@/components/battlefield/ui/Battlefield2DView';
import Battlefield3DView from '@/components/battlefield/ui/Battlefield3DView';
import DisplayManagerPanel from '@/components/battlefield/ui/DisplayManagerPanel';
import { normalizeThreatZoneList } from '@/components/battlefield/utils/threatZoneNormalization';
import { filterCommLinksByFormation } from '@/components/battlefield/utils/commLinkUtils';
import BattlefieldInfoPanel from '@/components/battlefield/ui/BattlefieldInfoPanel';
import { useBattlefieldState } from '@/hooks/useBattlefieldState';
import { useThrottledValue } from '@/hooks/useThrottledValue';
import scenarioService, { type ScenarioFile } from '@/services/scenarioService';
import { trainingService, type CheckpointDetail } from '@/services/trainingService';
import equipmentService, { type AircraftOption } from '@/services/equipmentService';
import clusterControlService from '@/services/clusterControlService';
import { BattlefieldWebSocket, ClusterLogWebSocket, type BattlefieldState } from '@/services/websocket';
import toast from 'react-hot-toast';
import UserMenu from '@/components/layouts/UserMenu';
import type { TrainingTask } from '@/types';
import type {
  Aircraft,
  BattlefieldCapabilities,
  BattlefieldEvent,
  BattlefieldRealtimeStore,
  BattlefieldRenderSnapshot,
  CommMessage,
  CommunicationLink,
  Missile,
  ThreatZone,
} from '@/types/battlefield';
import { CoalitionPanel, AircraftEditModal } from '@/components/scenarios/editor/StepAircraftConfig';
import {
  buildStandardAircraftOptions,
  resolveAirframeModel,
  resolveAircraftAirframe,
  getAirframeCruiseSpeedMps,
  getAirframeDefaultAltitudeM,
  resolveClusterRadarModel,
} from '@/utils/airframeUtils';
import {
  clampLatLonToBbox,
  clampAircraftPositionsToBbox,
  constrainClusterAircraftMovementToBbox,
  displayClusterAircraftWithinBbox,
  pullPointInwardFromBboxEdges,
  formationOffsetScaleForBbox,
  reverseMovementAtBboxBoundary,
  formatOperationalBbox,
  isPointInOperationalBbox,
  isValidOperationalBbox,
  type OperationalBbox,
  isSearchScaleOperationalBbox,
  isLegacyArcticSearchBbox,
  loadSavedClusterOperationalBbox,
  needsDefaultClusterOperationalBbox,
  normalizeSearchOperationalBbox,
  operationalBboxCenter,
  parseOfflineTileStatusBbox,
  resolveInitialClusterOperationalBbox,
  saveClusterOperationalBbox,
  DEFAULT_OFFLINE_MAP_BBOX,
  scaleOperationalBboxFromCenter,
  scalePointFromOperationalCenter,
} from '@/utils/operationalBboxUtils';
import { CLUSTER_TACTICAL_DISPLAY_SCALE, VISUAL_DISTANCE_SCALE } from '@/utils/coordinateConverter';
import {
  buildAvoidanceFleetAircraft,
  buildFleetAircraft,
  buildSearchFleetAircraft,
  buildTrackStrikeFleetAircraft,
  createPresetFleetAircraft,
  DEFAULT_SEARCH_OPERATIONAL_BBOX,
  defaultSearchRedGanttIds,
  CLUSTER_FLEET_SIDE_MAX,
  SEARCH_FLEET_ALL_IDS,
  SEARCH_PATROL_ALTITUDE_M,
  TRACK_STRIKE_FLEET_ALL_IDS,
  TRACK_STRIKE_RED_AIRCRAFT_IDS,
} from '@/utils/clusterSearchFleet';
import {
  CLUSTER_DEFAULT_THREAT_ZONE_RADIUS_M,
  generateRandomThreatZones,
} from '@/utils/clusterThreatZoneUtils';
import {
  annotatePatrolWaypointRoles,
  clampToStartGoal,
  defaultPatrolWaypointsFromBbox,
  generateRandomPatrolRoute,
  generateRandomStartGoal,
  patrolCorridorPoints,
} from '@/utils/clusterRouteUtils';
import { formatAvoidanceFailureReason } from '@/utils/avoidanceFailureCopy';
import { buildSearchCoverageGridFromBbox } from '@/utils/clusterCoverageGrid';
import {
  type AircraftInfo,
  type AircraftType,
  type DataLinkType,
  type FormationRole,
  AIRCRAFT_MODEL_OPTIONS,
  AIRCRAFT_TYPE_DEFAULTS,
  generateAircraftId,
  getAircraftModelConfig,
} from '@/types/scenarioConfig';
import type {
  ClusterCommandResponse,
  ClusterAircraftConfig,
  ClusterDecisionMode,
  ClusterExecutionMode,
  ClusterForceConfig,
  ClusterPresetMissionType,
  ClusterSearchRouteMode,
  ClusterAvoidancePathAlgorithm,
  ClusterOpponentBehavior,
  ClusterStrikeTrackingAlgorithm,
  ClusterTaskCreateRequest,
  ClusterTemplateIndexItem,
  ClusterTaskLogItem,
  ClusterTaskPhase,
  ClusterTaskState,
  ClusterLogStatus,
  RecognitionWindowInfo,
  PatrolWaypoint,
  PendingCommandInfo,
  FormationPlanInput,
  SubFormationInfo,
  ClusterFormationExtractRequest,
  ClusterFormationMergeRequest,
  ClusterMissionProgress,
  ClusterAvoidanceViz,
  CoverageGridCell,
  ClusterOrchestrationPayload,
} from '@/types/clusterControl';
import {
  applyPresetTasksToAircraft,
  buildFormationsPlanFromAircraft,
  buildFormationMeterOffsets,
  filterFriendlySubFormations,
  formationsPlanToSubFormations,
  getFormationRelativeOffsetMeters,
  normalizeSubFormation,
  offsetLatLonByMeters,
  reconcileFormationsPlanWithFleet,
  resolveFriendlyCoalition,
  subFormationsToPlan,
  syncAircraftFormationIds,
  validateFormationsPlan,
} from '@/utils/clusterFormationUtils';

const UI_SNAPSHOT_INTERVAL_2D = 220;
const UI_SNAPSHOT_INTERVAL_3D = 280;
const ACTIVE_RENDER_STORAGE_KEY = 'simulation-eval-active-render';
const ACTIVE_RENDER_STATUS_STORAGE_KEY = 'simulation-eval-active-render-status';

const containerVariants = {
  hidden: { opacity: 0 },
  visible: { opacity: 1, transition: { staggerChildren: 0.08 } },
};

const itemVariants = {
  hidden: { opacity: 0, y: 12 },
  visible: {
    opacity: 1,
    y: 0,
    transition: { type: 'spring' as const, stiffness: 120, damping: 18 },
  },
};

type WeightModelOption = {
  key: string;
  taskId: number;
  taskName: string;
  taskStatus: string;
  algorithm: string;
  scenarioName: string | null;
  checkpointId: number;
  checkpointPath: string;
  checkpointName: string;
  episode: number;
  isBest: boolean;
  createdAt: string;
};

type OpponentMode = 'default' | 'selfplay' | 'checkpoint';

type RenderStatus = {
  scope?: 'task' | 'direct';
  taskId?: number | null;
  renderId?: string;
  taskName: string;
  scenarioName: string;
  status: string;
  progress: number;
  acmiFiles?: string[];
  error?: string | null;
};

type ActiveRenderState = {
  scope: 'task' | 'direct';
  taskId?: number | null;
  streamTaskId?: number | null;
  renderId: string;
  taskName: string;
  scenarioName: string;
};

type BattlefieldMode = 'simulation' | 'cluster';

type ClusterLogItemView = {
  id: string;
  timestamp: number;
  phase: ClusterTaskPhase;
  action: string;
  status: ClusterLogStatus;
  message: string;
  reason?: string | null;
};

type ClusterPatrolCursor = {
  fromIndex: number;
  toIndex: number;
  t: number;
  direction: 1 | -1;
};

type ClusterAircraftType = AircraftInfo;

// Use a larger visual spacing so formation changes are obvious at current map zoom levels.
const CLUSTER_FORMATION_OFFSET_SCALE = 0.02;
const CLUSTER_MAX_SIM_UAV = 12;
const CLUSTER_MAX_REAL_UAV = 5;
const CLUSTER_SUPPORTED_MODELS = ['fighter', 'reconnaissance'] as const;

function estimateMetersBetween(a: { lat: number; lon: number }, b: { lat: number; lon: number }): number {
  const latMeters = (b.lat - a.lat) * 111320;
  const avgLatRad = ((a.lat + b.lat) * 0.5 * Math.PI) / 180;
  const lonMeters = (b.lon - a.lon) * 111320 * Math.cos(avgLatRad);
  return Math.max(1, Math.hypot(latMeters, lonMeters));
}

function createClusterAircraftDefaults(coalition: 'Red' | 'Blue', index: number, bbox: { minLat: number; minLon: number; maxLat: number; maxLon: number }): AircraftInfo {
  // ``index`` is 1-based (leader = 1); generateAircraftId expects 0-based.
  const id = generateAircraftId(coalition, Math.max(0, index - 1));
  const model = resolveAirframeModel(index <= 1 ? 'fixed_wing' : 'rotary_wing');
  const modelConfig = getAircraftModelConfig(model) ?? AIRCRAFT_MODEL_OPTIONS[0];
  const defaultType = modelConfig?.defaultAircraftType ?? model;
  const defaults = AIRCRAFT_TYPE_DEFAULTS[defaultType];
  const cruiseSpeed = getAirframeCruiseSpeedMps(model);
  const lonSpan = Math.max(0.01, bbox.maxLon - bbox.minLon);
  const latSpan = Math.max(0.01, bbox.maxLat - bbox.minLat);
  const lon = coalition === 'Blue'
    ? bbox.minLon + lonSpan * 0.25 + (index - 1) * 0.01
    : bbox.maxLon - lonSpan * 0.25 - (index - 1) * 0.01;
  const lat = bbox.minLat + latSpan * (coalition === 'Blue' ? 0.25 : 0.75);
  return {
    id,
    name: id,
    coalition,
    model,
    position: { longitude: lon, latitude: lat, altitude: getAirframeDefaultAltitudeM(model) },
    heading: coalition === 'Blue' ? 180 : 0,
    speed: cruiseSpeed,
    missiles: coalition === 'Blue' ? 2 : 2,
    aircraftType: defaultType,
    formationRole: index === 1 ? 'leader' : 'wingman',
    formationId: coalition === 'Blue' ? 'blue_main' : 'red_main',
    datalinkType: defaults.datalinkType,
    autonomyLevel: defaults.autonomyLevel,
    deploymentMode: coalition === 'Blue' ? 'simulation' : undefined,
  };
}

function buildClusterScalePreset(
  bbox: { minLat: number; minLon: number; maxLat: number; maxLon: number },
): ClusterAircraftType[] {
  const blueSim: ClusterAircraftType[] = Array.from({ length: CLUSTER_MAX_SIM_UAV }, (_, index) => {
    const aircraft = createClusterAircraftDefaults('Blue', index + 1, bbox);
    return {
      ...aircraft,
      model: resolveAirframeModel(CLUSTER_SUPPORTED_MODELS[index % CLUSTER_SUPPORTED_MODELS.length]),
      deploymentMode: 'simulation' as const,
      formationRole: index === 0 ? 'leader' : 'wingman',
      formationId: index < 6 ? 'blue_main' : 'blue_sub_b',
    };
  });
  const blueReal: ClusterAircraftType[] = Array.from({ length: CLUSTER_MAX_REAL_UAV }, (_, index) => {
    const aircraft = createClusterAircraftDefaults('Blue', CLUSTER_MAX_SIM_UAV + index + 1, bbox);
    return {
      ...aircraft,
      model: resolveAirframeModel(CLUSTER_SUPPORTED_MODELS[(index + 1) % CLUSTER_SUPPORTED_MODELS.length]),
      deploymentMode: 'real_flight' as const,
      formationRole: 'wingman',
      formationId: 'blue_sub_a',
      datalinkType: 'enhanced',
    };
  });
  const red: ClusterAircraftType[] = Array.from({ length: 4 }, (_, index) => (
    createClusterAircraftDefaults('Red', index + 1, bbox)
  ));
  return [...blueSim, ...blueReal, ...red];
}


function syncClusterAircraftListToPatrolWaypoints(
  aircraftList: ClusterAircraftType[],
  waypoints: PatrolWaypoint[],
  formationType: string,
  forceConfig: ClusterForceConfig,
  operationalBbox?: OperationalBbox | null,
  formationsPlan?: FormationPlanInput[],
  friendlyCoalition: 'Red' | 'Blue' = 'Blue',
  options?: {
    /** Avoidance: spawn hunters randomly in the box, clear of start/goal. */
    enemyPlacement?: 'goal' | 'random';
    enemyClearMarginM?: number;
  },
): ClusterAircraftType[] {
  if (waypoints.length === 0) return aircraftList;

  const first = waypoints[0];
  const second = waypoints[waypoints.length > 1 ? 1 : 0];
  const initialHeading = estimateBearingDeg(first, second);
  const enemyOrigin = waypoints[waypoints.length > 1 ? waypoints.length - 1 : 0];
  const enemyHeading = (initialHeading + 180) % 360;
  const enemyPlacement = options?.enemyPlacement ?? 'goal';
  const enemyClearMarginM = Math.max(
    options?.enemyClearMarginM ?? CLUSTER_DEFAULT_THREAT_ZONE_RADIUS_M,
    CLUSTER_DEFAULT_THREAT_ZONE_RADIUS_M,
  );

  const blueAircraft = aircraftList.filter((aircraft) => aircraft.coalition === 'Blue');
  const redAircraft = aircraftList.filter((aircraft) => aircraft.coalition === 'Red');
  const friendlyAircraft = friendlyCoalition === 'Red' ? redAircraft : blueAircraft;
  const enemyAircraft = friendlyCoalition === 'Red' ? blueAircraft : redAircraft;
  const friendlyFormationType = friendlyCoalition === 'Red'
    ? forceConfig.red.formation_type
    : formationType;
  const enemyFormationType = friendlyCoalition === 'Red'
    ? formationType
    : forceConfig.red.formation_type;
  const plan = formationsPlan && formationsPlan.length > 0
    ? formationsPlan
    : buildFormationsPlanFromAircraft(friendlyAircraft, friendlyFormationType);

  const placeFriendlyByPlan = (): ClusterAircraftType[] => {
    const byId = new Map(friendlyAircraft.map((aircraft) => [aircraft.id, aircraft]));
    const placed: ClusterAircraftType[] = [];
    const planCount = plan.length;
    plan.forEach((group, groupIndex) => {
      const memberIds = group.member_ids.filter((uid) => byId.has(uid));
      if (memberIds.length === 0) return;
      const leaderId = group.leader_id && memberIds.includes(group.leader_id)
        ? group.leader_id
        : memberIds[0];
      const spacingM = Math.max(
        DEFAULT_CLUSTER_FORMATION_SPACING_M,
        group.spacing_m ?? DEFAULT_CLUSTER_FORMATION_SPACING_M,
      );
      const laneGapM = Math.max(spacingM * 4, 800);
      const laneIndex = groupIndex - (planCount - 1) / 2;
      const laneOrigin = offsetLatLonByMeters(
        first.lat,
        first.lon,
        initialHeading,
        0,
        laneIndex * laneGapM,
      );
      const wingmenIds = memberIds.filter((uid) => uid !== leaderId);
      const orderedIds = [leaderId, ...wingmenIds];
      orderedIds.forEach((uid, idx) => {
        const aircraft = byId.get(uid);
        if (!aircraft) return;
        let offset: { forwardM: number; rightM: number };
        if (idx === 0) {
          offset = { forwardM: 0, rightM: 0 };
        } else {
          offset = getFormationRelativeOffsetMeters(
            idx - 1,
            group.formation_type || formationType,
            spacingM,
          );
        }
        let { lat, lon } = offsetLatLonByMeters(
          laneOrigin.lat,
          laneOrigin.lon,
          initialHeading,
          offset.forwardM,
          offset.rightM,
        );
        if (isValidOperationalBbox(operationalBbox)) {
          const pulled = pullPointInwardFromBboxEdges(lat, lon, operationalBbox, 0.12);
          lat = pulled.lat;
          lon = pulled.lon;
        }
        placed.push({
          ...aircraft,
          position: { ...aircraft.position, longitude: lon, latitude: lat },
          heading: initialHeading,
          formationId: group.formation_id,
          formationRole: uid === leaderId ? 'leader' : 'wingman',
        });
      });
    });
    const placedIds = new Set(placed.map((item) => item.id));
    for (const aircraft of friendlyAircraft) {
      if (!placedIds.has(aircraft.id)) placed.push(aircraft);
    }
    return placed;
  };

  const pickRandomEnemyPoint = (
    keepOut: Array<{ lat: number; lon: number }>,
  ): { lat: number; lon: number; heading: number } => {
    const effectiveBbox = isValidOperationalBbox(operationalBbox)
      ? operationalBbox
      : DEFAULT_OFFLINE_MAP_BBOX;
    const latSpan = effectiveBbox.maxLat - effectiveBbox.minLat;
    const lonSpan = effectiveBbox.maxLon - effectiveBbox.minLon;
    for (let attempt = 0; attempt < 48; attempt += 1) {
      let lat = effectiveBbox.minLat + Math.random() * latSpan;
      let lon = effectiveBbox.minLon + Math.random() * lonSpan;
      const pulled = pullPointInwardFromBboxEdges(lat, lon, effectiveBbox, 0.18);
      lat = pulled.lat;
      lon = pulled.lon;
      const ok = keepOut.every((point) => haversineMeters(point, { lat, lon }) >= enemyClearMarginM);
      if (!ok) continue;
      const towardStart = estimateBearingDeg({ lat, lon }, first);
      return { lat, lon, heading: towardStart };
    }
    // Fallback: mid-box flank so we never sit on the goal.
    const mid = {
      lat: (first.lat + enemyOrigin.lat) / 2,
      lon: (first.lon + enemyOrigin.lon) / 2,
    };
    const flank = offsetLatLonByMeters(mid.lat, mid.lon, initialHeading, 0, enemyClearMarginM * 2.5);
    const pulled = pullPointInwardFromBboxEdges(flank.lat, flank.lon, effectiveBbox, 0.18);
    const ok = keepOut.every((point) => haversineMeters(point, { lat: pulled.lat, lon: pulled.lon }) >= enemyClearMarginM);
    if (ok) {
      return {
        lat: pulled.lat,
        lon: pulled.lon,
        heading: estimateBearingDeg(pulled, first),
      };
    }
    // Hard fallback: move away from the goal along the opposite bearing.
    const awayHeading = (estimateBearingDeg(enemyOrigin, first) + 180) % 360;
    const away = offsetLatLonByMeters(enemyOrigin.lat, enemyOrigin.lon, awayHeading, enemyClearMarginM * 2.0, 0);
    const pulled2 = pullPointInwardFromBboxEdges(away.lat, away.lon, effectiveBbox, 0.18);
    return {
      lat: pulled2.lat,
      lon: pulled2.lon,
      heading: estimateBearingDeg(pulled2, first),
    };
  };

  const enemyOffsets = buildFormationMeterOffsets(
    enemyAircraft.length,
    enemyFormationType,
    DEFAULT_CLUSTER_FORMATION_SPACING_M,
  );
  const applyEnemyOffsets = (): ClusterAircraftType[] => {
    if (enemyPlacement === 'random') {
      const keepOut: Array<{ lat: number; lon: number }> = [
        { lat: first.lat, lon: first.lon },
        { lat: enemyOrigin.lat, lon: enemyOrigin.lon },
      ];
      return enemyAircraft.map((aircraft) => {
        const spawn = pickRandomEnemyPoint(keepOut);
        keepOut.push({ lat: spawn.lat, lon: spawn.lon });
        return {
          ...aircraft,
          position: { ...aircraft.position, longitude: spawn.lon, latitude: spawn.lat },
          heading: spawn.heading,
        };
      });
    }
    return enemyAircraft.map((aircraft, idx) => {
      const offset = enemyOffsets[idx] ?? { forwardM: 0, rightM: 0 };
      let { lat, lon } = offsetLatLonByMeters(
        enemyOrigin.lat,
        enemyOrigin.lon,
        enemyHeading,
        offset.forwardM,
        offset.rightM,
      );
      if (isValidOperationalBbox(operationalBbox)) {
        const pulled = pullPointInwardFromBboxEdges(lat, lon, operationalBbox, 0.12);
        lat = pulled.lat;
        lon = pulled.lon;
      }
      return {
        ...aircraft,
        position: { ...aircraft.position, longitude: lon, latitude: lat },
        heading: enemyHeading,
      };
    });
  };

  return [...placeFriendlyByPlan(), ...applyEnemyOffsets()];
}

function clusterAircraftListToMapAircraft(
  aircraftList: ClusterAircraftType[],
  waypoints: PatrolWaypoint[],
  formationType: string,
  forceConfig: ClusterForceConfig,
  friendlyCoalition: 'Red' | 'Blue' = 'Blue',
): Aircraft[] {
  const synced = syncClusterAircraftListToPatrolWaypoints(
    aircraftList,
    waypoints,
    formationType,
    forceConfig,
    undefined,
    undefined,
    friendlyCoalition,
  );
  return synced.map((aircraft) => {
    const airframe = resolveAircraftAirframe({
      model: aircraft.model,
      aircraft_type: aircraft.aircraftType,
    });
    const speed = aircraft.speed ?? getAirframeCruiseSpeedMps(airframe);
    const alt = aircraft.position.altitude ?? SEARCH_PATROL_ALTITUDE_M;
    const heading = aircraft.heading ?? 0;
    const rad = (heading * Math.PI) / 180;
    const formationId = aircraft.formationId || (aircraft.coalition === 'Red' ? 'red_a' : 'blue_a');
    const formationRole = (aircraft.formationRole === 'leader' ? 'leader' : 'wingman') as 'leader' | 'wingman';
    return {
      id: aircraft.id,
      name: aircraft.name,
      position: {
        lon: aircraft.position.longitude,
        lat: aircraft.position.latitude,
        alt,
      },
      attitude: { heading, pitch: 0, roll: 0 },
      velocity: {
        speed,
        vx: speed * Math.sin(rad),
        vy: speed * Math.cos(rad),
        vz: 0,
      },
      coalition: aircraft.coalition === 'Red' ? 'red' : 'blue',
      type: airframe,
      aircraft_type: airframe,
      status: 'active',
      formationInfo: {
        role: formationRole,
        formation_id: formationId,
      },
    } satisfies Aircraft;
  });
}

function normalizeClusterAircraft(raw: any): Aircraft | null {
  if (!raw || typeof raw !== 'object') return null;

  const id = String(raw.id ?? raw.uid ?? raw.aircraft_id ?? raw.callsign ?? '').trim();
  if (!id) return null;

  const coalitionRaw = String(raw.coalition ?? raw.team ?? raw.side ?? '').toLowerCase();
  const coalition = coalitionRaw === 'red' ? 'red' : 'blue';

  const positionSource = raw.position ?? raw.geo_position ?? raw.state ?? raw;
  const lon = Number(positionSource.lon ?? positionSource.longitude ?? positionSource.ic_long_gc_deg ?? raw.longitude ?? raw.lon);
  const lat = Number(positionSource.lat ?? positionSource.latitude ?? positionSource.ic_lat_geod_deg ?? raw.latitude ?? raw.lat);
  const altSource = positionSource.alt ?? positionSource.altitude ?? raw.altitude ?? raw.alt;
  const alt = altSource != null && altSource !== ''
    ? Number(altSource)
    : Number(positionSource.ic_h_sl_ft ?? 0) * 0.3048;
  if (!Number.isFinite(lon) || !Number.isFinite(lat)) return null;

  const attitudeSource = raw.attitude ?? raw;
  const heading = Number(attitudeSource.heading ?? attitudeSource.yaw ?? raw.heading ?? 0);
  const pitch = Number(attitudeSource.pitch ?? raw.pitch ?? 0);
  const roll = Number(attitudeSource.roll ?? raw.roll ?? 0);

  const velocitySource = raw.velocity ?? raw;
  const vx = Number(velocitySource.vx ?? velocitySource.velocity_east ?? raw.velocity_east ?? 0);
  const vy = Number(velocitySource.vy ?? velocitySource.velocity_north ?? raw.velocity_north ?? 0);
  const vz = Number(velocitySource.vz ?? velocitySource.velocity_down ?? raw.velocity_down ?? 0);
  let speed = Number(velocitySource.speed ?? raw.speed ?? 0);
  if ((!Number.isFinite(speed) || speed <= 0) && (vx !== 0 || vy !== 0 || vz !== 0)) {
    speed = Math.hypot(vx, vy, vz);
  }

  const statusRaw = String(raw.status ?? (raw.alive === false ? 'destroyed' : 'active')).toLowerCase();
  const status: Aircraft['status'] = statusRaw === 'destroyed' || statusRaw === 'returning' ? statusRaw : 'active';

  const airframe = resolveAircraftAirframe(raw);

  return {
    id,
    name: String(raw.name ?? raw.callsign ?? id),
    position: { lon, lat, alt },
    attitude: { heading, pitch, roll },
    velocity: { speed, vx, vy, vz },
    coalition,
    type: airframe,
    status,
    fuel: typeof raw.fuel === 'number' ? raw.fuel : undefined,
    health: typeof raw.health === 'number' ? raw.health : undefined,
    weaponStatus: raw.weaponStatus,
    sensorStatus: raw.sensorStatus,
    formationInfo: raw.formationInfo ?? (
      raw.formation_id || raw.formationId
        ? {
          role: (raw.formation_role || raw.formationRole || 'wingman') as 'leader' | 'wingman' | 'free',
          formation_id: String(raw.formation_id || raw.formationId),
          formation_type: raw.formation_type || raw.formationType,
          leader_id: raw.leader_id || raw.leaderId,
        }
        : undefined
    ),
    tacticalInfo: raw.tacticalInfo,
    communicationInfo: raw.communicationInfo,
    aircraft_type: airframe,
    is_manned: raw.is_manned,
    is_expendable: raw.is_expendable,
    survival_priority: raw.survival_priority,
    current_g: raw.current_g,
    g_limit_exceeded: raw.g_limit_exceeded,
    g_limit_auto_clamp_supported: raw.g_limit_auto_clamp_supported,
    mobility_effectiveness: raw.mobility_effectiveness,
    sensor_effectiveness: raw.sensor_effectiveness,
    comm_effectiveness: raw.comm_effectiveness,
    weapon_effectiveness: raw.weapon_effectiveness,
    mobility_damage: raw.mobility_damage,
    sensor_damage: raw.sensor_damage,
    comm_damage: raw.comm_damage,
    weapon_damage: raw.weapon_damage,
    min_autonomy: raw.min_autonomy,
    max_autonomy: raw.max_autonomy,
    default_autonomy: raw.default_autonomy,
    autonomy_level: raw.autonomy_level,
    datalink_required: raw.datalink_required,
    datalink_active: raw.datalink_active,
    datalink_autonomy_degraded: raw.datalink_autonomy_degraded,
    can_be_leader: raw.can_be_leader,
    is_formation_leader: raw.is_formation_leader,
    has_radar: raw.has_radar,
    has_irst: raw.has_irst,
    has_rwr: raw.has_rwr,
    can_carry_missiles: raw.can_carry_missiles,
    max_missiles: raw.max_missiles,
  };
}

function normalizeClusterAircraftList(rawAircrafts: unknown): Aircraft[] {
  const list = Array.isArray(rawAircrafts) ? rawAircrafts : Object.values(rawAircrafts ?? {});
  return list.map((item) => normalizeClusterAircraft(item)).filter((item): item is Aircraft => item !== null);
}

function isRenderableClusterAircraftPosition(aircraft: Aircraft): boolean {
  const lat = aircraft.position?.lat;
  const lon = aircraft.position?.lon;
  if (typeof lat !== 'number' || typeof lon !== 'number') return false;
  if (!Number.isFinite(lat) || !Number.isFinite(lon)) return false;
  return !(Math.abs(lat) < 0.01 && Math.abs(lon) < 0.01);
}

/** Keep last valid fleet positions when WS sends empty or corrupted snapshots. */
function mergeClusterLiveAircraftSnapshots(
  previous: Aircraft[],
  incoming: Aircraft[],
  expectedIds: readonly string[],
): Aircraft[] {
  const validIncoming = incoming.filter(isRenderableClusterAircraftPosition);
  const byId = new Map(previous.map((aircraft) => [aircraft.id, aircraft]));
  for (const aircraft of validIncoming) {
    byId.set(aircraft.id, aircraft);
  }
  if (expectedIds.length > 0) {
    const ordered = expectedIds
      .map((id) => byId.get(id))
      .filter((aircraft): aircraft is Aircraft => Boolean(aircraft));
    if (ordered.length > 0) return ordered;
  }
  if (validIncoming.length === 0) {
    return previous.length > 0 ? previous : incoming;
  }
  const extras = validIncoming.filter((aircraft) => !expectedIds.includes(aircraft.id));
  return [...validIncoming, ...extras];
}

function coerceAutonomyLevel(value: unknown, fallback: number): number {
  if (typeof value === 'number' && Number.isFinite(value)) {
    return Math.min(5, Math.max(0, Math.round(value)));
  }
  if (typeof value === 'string') {
    const parsed = parseInt(value.replace(/^L/i, ''), 10);
    if (Number.isFinite(parsed)) {
      return Math.min(5, Math.max(0, parsed));
    }
  }
  return fallback;
}

/** Rebuild preset fleet while keeping per-aircraft 固/旋 choices from the previous list. */
function rebuildPresetFleetPreservingModels(
  previous: AircraftInfo[],
  bbox: OperationalBbox,
  builder: (bbox: OperationalBbox) => AircraftInfo[],
  options?: { strikeLoadout?: boolean; redOnly?: boolean },
): AircraftInfo[] {
  const prevRed = previous.filter((aircraft) => aircraft.coalition === 'Red');
  const prevBlue = options?.redOnly
    ? []
    : previous.filter((aircraft) => aircraft.coalition === 'Blue');
  const redCount = prevRed.length;
  const blueCount = prevBlue.length;
  const nextBase = redCount > 0
    ? buildFleetAircraft(bbox, redCount, blueCount)
    : builder(bbox);
  const savedById = new Map(
    previous.map((aircraft) => [aircraft.id, aircraft]),
  );
  let redOrdinal = 0;
  let blueOrdinal = 0;
  return nextBase.map((aircraft) => {
    const ordinal = aircraft.coalition === 'Red' ? redOrdinal++ : blueOrdinal++;
    const sidePrev = aircraft.coalition === 'Red' ? prevRed : prevBlue;
    // Prefer exact id match; fall back to same-side ordinal so legacy A0000→A0100 upgrades keep models.
    const saved = savedById.get(aircraft.id) ?? sidePrev[ordinal];
    const withLoadout = options?.strikeLoadout
      ? {
        ...aircraft,
        missiles: aircraft.coalition === 'Red' ? (saved?.missiles ?? 2) : 0,
        assignedTask: aircraft.coalition === 'Red'
          ? (saved?.assignedTask ?? 'ATTACK')
          : undefined,
      }
      : aircraft;
    if (!saved) return withLoadout;
    const airframe = resolveAircraftAirframe({
      model: saved.model,
      aircraft_type: saved.aircraftType,
    });
    return {
      ...withLoadout,
      model: airframe,
      aircraftType: airframe,
      speed: saved.speed ?? getAirframeCruiseSpeedMps(airframe),
      radarModel: resolveClusterRadarModel(saved.radarModel, airframe),
      missiles: options?.strikeLoadout
        ? (aircraft.coalition === 'Red' ? (saved.missiles ?? 2) : 0)
        : saved.missiles,
      assignedTask: options?.strikeLoadout
        ? (aircraft.coalition === 'Red' ? (saved.assignedTask ?? 'ATTACK') : undefined)
        : saved.assignedTask,
      position: {
        ...withLoadout.position,
        altitude: saved.position.altitude ?? SEARCH_PATROL_ALTITUDE_M,
      },
    };
  });
}

/** Apply configured fleet airframe labels onto live WS aircraft rows. */
function applyConfiguredFleetAirframes(
  aircrafts: Aircraft[],
  fleet: ClusterAircraftType[],
): Aircraft[] {
  if (fleet.length === 0) return aircrafts;
  const byId = new Map(fleet.map((item) => [item.id, item]));
  return aircrafts.map((aircraft) => {
    const cfg = byId.get(aircraft.id);
    if (!cfg) return aircraft;
    const airframe = resolveAircraftAirframe({
      model: cfg.model,
      aircraft_type: cfg.aircraftType,
    });
    const jsbsimModel = airframe === 'rotary_wing' ? 'ah1s' : 'f16';
    if (
      aircraft.type === airframe
      && aircraft.aircraft_type === airframe
      && (aircraft as Aircraft & { model?: string }).model === jsbsimModel
    ) {
      return aircraft;
    }
    return {
      ...aircraft,
      type: airframe,
      aircraft_type: airframe,
      model: jsbsimModel,
    };
  });
}

function mapClusterAircraftToConfig(ac: AircraftInfo): ClusterAircraftConfig {
  const airframe = resolveAircraftAirframe({
    model: ac.model,
    aircraft_type: ac.aircraftType,
  });
  const modelConfig = getAircraftModelConfig(airframe);
  const aircraftType = airframe;
  const defaults = AIRCRAFT_TYPE_DEFAULTS[aircraftType] ?? AIRCRAFT_TYPE_DEFAULTS.fixed_wing;
  const jsbsimModel = airframe === 'rotary_wing' ? 'ah1s' : 'f16';
  const formationRole = (ac.formationRole || 'free') as FormationRole;
  const autonomyLevel = coerceAutonomyLevel(ac.autonomyLevel, defaults.autonomyLevel);
  const altM = ac.position.altitude ?? SEARCH_PATROL_ALTITUDE_M;
  const cruiseMps = getAirframeCruiseSpeedMps(airframe);
  return {
    color: ac.coalition,
    model: jsbsimModel,
    init_state: {
      ic_long_gc_deg: ac.position.longitude,
      ic_lat_geod_deg: ac.position.latitude,
      ic_h_sl_ft: altM / 0.3048,
      ic_psi_true_deg: ac.heading,
      ic_u_fps: cruiseMps / 0.3048,
    },
    missile: ac.missiles,
    aircraft_type: aircraftType,
    formation_role: formationRole,
    formation_id: ac.formationId,
    datalink_type: ac.datalinkType || defaults.datalinkType,
    autonomy_level: autonomyLevel,
    missile_type: ac.missileType,
    missile_loadout: ac.missileLoadout,
    cannon_ammo: ac.cannonAmmo,
    chaff_count: ac.chaffCount,
    flare_count: ac.flareCount,
    flare_advanced: ac.flareAdvanced,
    max_fuel_lbs: ac.maxFuelLbs,
    init_fuel_lbs: ac.initFuelLbs,
    init_fuel_fraction: ac.initFuelFraction,
    fuel_fraction: ac.initFuelFraction,
    radar_model: resolveClusterRadarModel(ac.radarModel, airframe),
    irst_model: ac.irstModel,
    rwr_model: ac.rwrModel,
    maws_model: ac.mawsModel,
    eo_model: ac.eoModel,
    assigned_task: ac.assignedTask,
  };
}

function estimateBearingDeg(a: { lat: number; lon: number }, b: { lat: number; lon: number }): number {
  const lat1 = (a.lat * Math.PI) / 180;
  const lat2 = (b.lat * Math.PI) / 180;
  const dLon = ((b.lon - a.lon) * Math.PI) / 180;
  const y = Math.sin(dLon) * Math.cos(lat2);
  const x = Math.cos(lat1) * Math.sin(lat2) - Math.sin(lat1) * Math.cos(lat2) * Math.cos(dLon);
  const brng = (Math.atan2(y, x) * 180) / Math.PI;
  return (brng + 360) % 360;
}

function buildFormationOffsets(count: number, formationType: string): Array<{ x: number; y: number }> {
  const safeCount = Math.max(1, Math.min(64, count));
  const offsets: Array<{ x: number; y: number }> = [{ x: 0, y: 0 }];
  if (safeCount === 1) return offsets;

  const type = (formationType || 'line').toLowerCase().replace(/-/g, '_');

  if (type === 'column' || type === 'line_astern' || type === 'astern' || type === 'trail') {
    for (let i = 1; i < safeCount; i += 1) offsets.push({ x: 0, y: -i });
    return offsets;
  }

  if (type === 'line' || type === 'line_abreast' || type === 'abreast') {
    for (let i = 1; i < safeCount; i += 1) {
      const side = i % 2 === 0 ? -1 : 1;
      const rank = Math.ceil(i / 2);
      offsets.push({ x: side * rank, y: 0 });
    }
    return offsets;
  }

  if (type === 'diamond') {
    // Four-vertex diamond (leader + left + right + trail).
    const diamondSlots = [
      { x: -1, y: -1 },
      { x: 1, y: -1 },
      { x: 0, y: -2 },
    ];
    for (let i = 1; i < safeCount; i += 1) {
      if (i - 1 < diamondSlots.length) {
        offsets.push(diamondSlots[i - 1]);
      } else {
        const extra = i - 3;
        const side = extra % 2 === 0 ? -1 : 1;
        const rank = Math.floor(extra / 2) + 2;
        offsets.push({ x: side, y: -rank });
      }
    }
    return offsets;
  }

  if (type === 'square' || type === 'box') {
    for (let i = 1; i < safeCount; i += 1) {
      const row = Math.floor(i / 2);
      const col = i % 2;
      offsets.push({ x: col, y: -row });
    }
    return offsets;
  }

  // Legacy wedge default: rows behind leader with left-right spread.
  let index = 1;
  let row = 1;
  while (index < safeCount) {
    offsets.push({ x: row, y: -row });
    index += 1;
    if (index >= safeCount) break;
    offsets.push({ x: -row, y: -row });
    index += 1;
    row += 1;
  }
  return offsets;
}

function metersVector(from: { lat: number; lon: number }, to: { lat: number; lon: number }): { north: number; east: number } {
  const north = (to.lat - from.lat) * 111320;
  const avgLatRad = ((from.lat + to.lat) * 0.5 * Math.PI) / 180;
  const east = (to.lon - from.lon) * 111320 * Math.cos(avgLatRad);
  return { north, east };
}

function metersToLatLonDelta(lat: number, metersNorth: number, metersEast: number): { dLat: number; dLon: number } {
  const dLat = metersNorth / 111320;
  const lonScale = 111320 * Math.cos((lat * Math.PI) / 180);
  const dLon = lonScale > 1 ? metersEast / lonScale : 0;
  return { dLat, dLon };
}

function applyThreatAvoidance(point: { lat: number; lon: number }, threatZones: ThreatZone[]): { lat: number; lon: number } {
  if (!threatZones || threatZones.length === 0) return point;
  let out = { ...point };
  for (const zone of threatZones) {
    const center = zone.center;
    const vec = metersVector({ lat: center.lat, lon: center.lon }, out); // center -> point
    const d = Math.hypot(vec.north, vec.east);
    const safe = Math.max(0, Number(zone.radius) || 0) + 3000;
    if (!Number.isFinite(d) || d <= 1) continue;
    if (d < safe) {
      const push = (safe - d) * 1.1; // stronger push so it won't drift through the zone
      const ux = vec.north / d;
      const uy = vec.east / d;
      const delta = metersToLatLonDelta(out.lat, ux * push, uy * push);
      out = { lat: out.lat + delta.dLat, lon: out.lon + delta.dLon };
    }
  }
  return out;
}

function formatSimTimeDigital(seconds: number): string {
  const safeSeconds = Math.max(0, Math.floor(Number(seconds) || 0));
  const hours = Math.floor(safeSeconds / 3600);
  const minutes = Math.floor((safeSeconds % 3600) / 60);
  const secs = safeSeconds % 60;
  const hh = String(hours).padStart(2, '0');
  const mm = String(minutes).padStart(2, '0');
  const ss = String(secs).padStart(2, '0');
  return `${hh}:${mm}:${ss}`;
}

function normalizeScenarioRef(value: string | null | undefined): string {
  return String(value || '').trim().replace(/\\/g, '/').replace(/\.ya?ml$/i, '');
}

function resolveScenarioPath(files: ScenarioFile[], value: string | null | undefined): string | null {
  const normalized = normalizeScenarioRef(value);
  if (!normalized || files.length === 0) return null;

  const exactMatch = files.find((file) => file.path === value);
  if (exactMatch) return exactMatch.path;

  const normalizedFullMatch = files.find((file) => normalizeScenarioRef(file.path) === normalized);
  if (normalizedFullMatch) return normalizedFullMatch.path;

  const basenameMatches = files.filter((file) => {
    const parts = normalizeScenarioRef(file.path).split('/');
    return parts[parts.length - 1] === normalized;
  });
  if (basenameMatches.length === 1) return basenameMatches[0].path;

  return null;
}

function getCheckpointMeta(checkpoint: CheckpointDetail) {
  const name = (checkpoint.name || '').toLowerCase();
  if (name.includes('actor')) {
    return { type: 'actor', isEvaluable: true };
  }
  if (name.includes('policy')) {
    return { type: 'policy', isEvaluable: true };
  }
  return { type: 'other', isEvaluable: false };
}

function getCheckpointScore(checkpoint: CheckpointDetail) {
  const name = (checkpoint.name || '').toLowerCase();
  let score = 0;
  if (checkpoint.is_best) score += 30;
  if (name.includes('best')) score += 20;
  if (name.includes('latest')) score += 15;
  if (name.includes('actor')) score += 8;
  if (name.includes('policy')) score += 6;
  if (checkpoint.episode > 0) score += 2;
  return score;
}

function buildRecommendedCheckpointOptions(task: TrainingTask, checkpoints: CheckpointDetail[]): WeightModelOption[] {
  const sortedCheckpoints = [...checkpoints].sort((a, b) => {
    if (b.episode !== a.episode) return b.episode - a.episode;
    if (Number(Boolean(b.is_best)) !== Number(Boolean(a.is_best))) return Number(Boolean(b.is_best)) - Number(Boolean(a.is_best));
    return new Date(b.created_at).getTime() - new Date(a.created_at).getTime();
  });

  const dedupMap = new Map<string, CheckpointDetail>();
  for (const checkpoint of sortedCheckpoints) {
    const meta = getCheckpointMeta(checkpoint);
    if (!meta.isEvaluable) continue;
    const key = checkpoint.episode > 0 ? `${checkpoint.episode}-${meta.type}` : `${meta.type}-${checkpoint.name || checkpoint.id}`;
    const previous = dedupMap.get(key);
    if (!previous) {
      dedupMap.set(key, checkpoint);
      continue;
    }

    const previousScore = getCheckpointScore(previous);
    const nextScore = getCheckpointScore(checkpoint);
    if (nextScore > previousScore) {
      dedupMap.set(key, checkpoint);
      continue;
    }
    if (nextScore === previousScore && new Date(checkpoint.created_at).getTime() > new Date(previous.created_at).getTime()) {
      dedupMap.set(key, checkpoint);
    }
  }

  return Array.from(dedupMap.values())
    .sort((a, b) => {
      if (Number(Boolean(b.is_best)) !== Number(Boolean(a.is_best))) return Number(Boolean(b.is_best)) - Number(Boolean(a.is_best));
      if (b.episode !== a.episode) return b.episode - a.episode;
      return new Date(b.created_at).getTime() - new Date(a.created_at).getTime();
    })
    .map((checkpoint) => ({
      key: `${task.id}:${checkpoint.id}`,
      taskId: task.id,
      taskName: task.name,
      taskStatus: task.status,
      algorithm: task.algorithm,
      scenarioName: typeof task.config?.scenario_name === 'string' ? task.config.scenario_name : null,
      checkpointId: checkpoint.id,
      checkpointPath: checkpoint.file_path,
      checkpointName: checkpoint.name || `checkpoint_${checkpoint.id}`,
      episode: checkpoint.episode ?? 0,
      isBest: Boolean(checkpoint.is_best),
      createdAt: checkpoint.created_at,
    }));
}

function CompactToggle({ checked, onChange }: { checked: boolean; onChange: (value: boolean) => void }) {
  return (
    <button
      type="button"
      onClick={() => onChange(!checked)}
      className={`relative h-6 w-11 rounded-full transition-colors ${checked ? 'bg-blue-500' : 'bg-slate-600'}`}
    >
      <span
        className={`absolute top-0.5 h-5 w-5 rounded-full bg-gray-200 shadow-sm transition-all ${checked ? 'left-[22px]' : 'left-0.5'}`}
      />
    </button>
  );
}

function SidebarSection({
  title,
  badge,
  children,
  defaultOpen = true,
}: {
  title: string;
  badge?: string;
  children: ReactNode;
  defaultOpen?: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);

  return (
    <div className="overflow-hidden rounded-md border border-slate-700 bg-slate-800 shadow-[0_1px_2px_rgba(0,0,0,0.2)]">
      <button
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        className="flex w-full items-center justify-between border-b border-slate-700 px-2.5 py-2"
      >
        <div className="flex items-center gap-1.5">
          <span className="inline-block h-3 w-0.5 bg-amber-400" />
          <span className="text-[13px] font-semibold text-gray-100">{title}</span>
          {badge && (
            <span className="rounded border border-slate-600 bg-slate-700 px-1 py-0.5 text-[10px] font-semibold text-slate-300">
              {badge}
            </span>
          )}
        </div>
        <ChevronDown className={`h-3.5 w-3.5 text-slate-400 transition-transform ${open ? 'rotate-180' : ''}`} />
      </button>
      {open && <div className="px-3 py-2.5">{children}</div>}
    </div>
  );
}

const CLUSTER_SPEED_OPTIONS = [0.25, 0.5, 1, 2, 4, 8] as const;

function ClusterSimClockBar({
  canControl,
  commandBusy,
  clusterSimTime,
  clusterTimeScale,
  clusterPaused,
  onToggleClusterPause,
  onChangeClusterSpeed,
  onEndControl,
}: {
  canControl: boolean;
  commandBusy: boolean;
  clusterSimTime: number;
  clusterTimeScale: number;
  clusterPaused: boolean;
  onToggleClusterPause: () => void;
  onChangeClusterSpeed: (value: number) => void;
  onEndControl: () => void;
}) {
  const disabled = !canControl || commandBusy;
  const iconBtn =
    'flex h-7 w-7 items-center justify-center rounded-md text-slate-400 transition-colors hover:bg-white/[0.06] hover:text-slate-100 disabled:cursor-not-allowed disabled:text-slate-600 disabled:hover:bg-transparent';

  const cycleClusterSpeed = () => {
    const currentIndex = CLUSTER_SPEED_OPTIONS.findIndex(
      (speed) => Math.abs(speed - clusterTimeScale) < 1e-6,
    );
    const nextIndex = currentIndex >= 0 ? (currentIndex + 1) % CLUSTER_SPEED_OPTIONS.length : 2;
    onChangeClusterSpeed(CLUSTER_SPEED_OPTIONS[nextIndex]);
  };

  return (
    <div className="flex min-w-0 flex-1 items-center justify-center overflow-x-auto px-1 scrollbar-thin scrollbar-track-transparent scrollbar-thumb-slate-700">
      <div className="flex shrink-0 items-center gap-0.5 rounded-lg bg-slate-900/35 px-1 py-0.5 ring-1 ring-white/[0.05]">
        <div className="flex items-center gap-2 px-2.5 py-1">
          <span
            className={`h-1.5 w-1.5 shrink-0 rounded-full transition-colors ${
              clusterPaused ? 'bg-amber-400/80' : 'bg-emerald-400/70'
            }`}
            title={clusterPaused ? '已暂停' : '运行中'}
          />
          <div className="flex flex-col gap-0 leading-none">
            <span className="text-[10px] font-medium tracking-wide text-slate-500">仿真时间</span>
            <span className="font-mono text-[13px] font-medium tabular-nums tracking-wider text-slate-100">
              {formatSimTimeDigital(clusterSimTime)}
            </span>
            {clusterPaused ? (
              <span className="text-[10px] font-medium text-amber-300/90">已暂停</span>
            ) : null}
          </div>
        </div>

        <div className="mx-0.5 h-7 w-px bg-slate-700/50" />

        <div className="flex items-center px-0.5">
          <button
            type="button"
            disabled={disabled}
            onClick={onToggleClusterPause}
            title={clusterPaused ? '继续' : '暂停'}
            aria-label={clusterPaused ? '继续' : '暂停'}
            className={iconBtn}
          >
            {clusterPaused ? (
              <Play className="h-3.5 w-3.5 fill-current" strokeWidth={0} />
            ) : (
              <Pause className="h-3.5 w-3.5" strokeWidth={2} />
            )}
          </button>
          <button
            type="button"
            disabled={disabled}
            onClick={onEndControl}
            title="结束控制"
            aria-label="结束控制"
            className={iconBtn}
          >
            <Square className="h-3 w-3" strokeWidth={2} />
          </button>
        </div>

        <div className="mx-0.5 h-7 w-px bg-slate-700/50" />

        <button
          type="button"
          disabled={disabled}
          onClick={cycleClusterSpeed}
          title="点击切换倍速"
          aria-label={`仿真倍速 ${clusterTimeScale} 倍，点击切换`}
          className="h-7 min-w-[42px] rounded-md px-2.5 text-[12px] font-medium tabular-nums text-slate-400 transition-colors hover:bg-white/[0.06] hover:text-slate-200 disabled:cursor-not-allowed disabled:text-slate-600 disabled:hover:bg-transparent"
        >
          {clusterTimeScale}×
        </button>
      </div>
    </div>
  );
}

function BattlefieldTopToolbar({
  viewMode,
  onViewModeChange,
  clusterClock,
  taskPanelOpen,
  onToggleTaskPanel,
}: {
  viewMode: '2d' | '3d';
  onViewModeChange: (mode: '2d' | '3d') => void;
  clusterClock?: ReactNode;
  taskPanelOpen?: boolean;
  onToggleTaskPanel?: () => void;
}) {
  const modes = [
    { id: '2d' as const, label: '2D', icon: MapIcon },
    { id: '3d' as const, label: '3D', icon: Box },
  ];

  const tabBtn = (active: boolean) =>
    `flex h-9 items-center justify-center gap-1.5 rounded-lg px-3 text-[13px] font-semibold transition-colors ${
      active
        ? 'bg-blue-500 text-white shadow-sm'
        : 'text-gray-400 hover:bg-slate-700 hover:text-gray-200'
    }`;

  return (
    <div className="rounded-xl border border-slate-700 bg-slate-800/96 px-3 py-2 shadow-sm backdrop-blur-md">
      <div className="flex min-h-[46px] items-center gap-2">
        <div className="flex shrink-0 items-center gap-1.5">
          <div className="flex h-9 items-center px-1 text-[13px] font-semibold text-white">
            节点行为
          </div>
          {onToggleTaskPanel && (
            <button
              type="button"
              onClick={onToggleTaskPanel}
              aria-pressed={taskPanelOpen}
              title={taskPanelOpen ? '收起任务配置' : '展开任务配置'}
              className={tabBtn(Boolean(taskPanelOpen))}
            >
              <ListPlus className="h-3.5 w-3.5" />
              任务生成
            </button>
          )}
        </div>

        {clusterClock}

        <div className="ml-auto flex shrink-0 items-center gap-1.5">
          {modes.map((mode) => {
            const Icon = mode.icon;
            const active = viewMode === mode.id;
            return (
              <button
                key={mode.id}
                type="button"
                onClick={() => onViewModeChange(mode.id)}
                className={tabBtn(active)}
              >
                <Icon className="h-3.5 w-3.5" />
                {mode.label}
              </button>
            );
          })}
          <div className="mx-1 h-5 w-px bg-slate-600" />
          <UserMenu showUsername={false} />
        </div>
      </div>
    </div>
  );
}

function BattlefieldRightToolbar({
  detailOpen,
  onDetailToggle,
  showPlotOverlay,
  onTogglePlotOverlay,
  showDisplayManager,
  onToggleDisplayManager,
}: {
  detailOpen: boolean;
  onDetailToggle: () => void;
  showPlotOverlay: boolean;
  onTogglePlotOverlay: () => void;
  showDisplayManager: boolean;
  onToggleDisplayManager: () => void;
}) {
  return (
    <div className="absolute right-4 top-4 z-[560] flex flex-col gap-2">
      <button
        type="button"
        onClick={onDetailToggle}
        className={`flex h-10 w-10 items-center justify-center rounded-lg border border-slate-700 bg-slate-800/95 shadow-lg backdrop-blur-md transition-colors ${
          detailOpen
            ? 'bg-blue-500/20 text-blue-300 ring-1 ring-blue-500/40'
            : 'text-gray-300 hover:bg-slate-700'
        }`}
        title="飞机"
      >
        <Plane className="h-4 w-4" />
      </button>

      <button
        type="button"
        onClick={onTogglePlotOverlay}
        className={`flex h-10 w-10 items-center justify-center rounded-lg border border-slate-700 bg-slate-800/95 shadow-lg backdrop-blur-md transition-colors ${
          showPlotOverlay
            ? 'bg-blue-500/20 text-blue-300 ring-1 ring-blue-500/40'
            : 'text-gray-300 hover:bg-slate-700'
        }`}
        title="标绘工具"
      >
        <Pencil className="h-4 w-4" />
      </button>

      <button
        type="button"
        onClick={onToggleDisplayManager}
        className={`flex h-10 w-10 items-center justify-center rounded-lg border border-slate-700 bg-slate-800/95 shadow-lg backdrop-blur-md transition-colors ${
          showDisplayManager
            ? 'bg-blue-500/20 text-blue-300 ring-1 ring-blue-500/40'
            : 'text-gray-300 hover:bg-slate-700'
        }`}
        title="显示管理 (L)"
      >
        <Layers className="h-4 w-4" />
      </button>
    </div>
  );
}

const MemoBattlefieldInfoPanel = memo(BattlefieldInfoPanel);

function SimulationWorkflowSidebar({
  selectedScenarioPath,
  scenarios,
  scenariosLoading,
  onScenarioChange,
  onOpenScenarioEditor,
  trainingTasks,
  tasksLoading,
  selectedTaskId,
  onSelectedTaskChange,
  checkpointOptions,
  checkpointsLoading,
  selectedCheckpointKey,
  onSelectedCheckpointKeyChange,
  evaluationName,
  onEvaluationNameChange,
  opponentMode,
  onOpponentModeChange,
  opponentModelOptions,
  selectedOpponentModelKey,
  onSelectedOpponentModelKeyChange,
  evaluationEpisodes,
  onEvaluationEpisodesChange,
  onStartEvaluation,
  startEvaluationDisabled,
  startEvaluationLoading,
  renderStatus,
  display,
  onDisplayChange,
}: {
  selectedScenarioPath: string;
  scenarios: ScenarioFile[];
  scenariosLoading: boolean;
  onScenarioChange: (path: string) => void;
  onOpenScenarioEditor: () => void;
  trainingTasks: TrainingTask[];
  tasksLoading: boolean;
  selectedTaskId: number | null;
  onSelectedTaskChange: (taskId: number) => void;
  checkpointOptions: WeightModelOption[];
  checkpointsLoading: boolean;
  selectedCheckpointKey: string;
  onSelectedCheckpointKeyChange: (key: string) => void;
  evaluationName: string;
  onEvaluationNameChange: (value: string) => void;
  opponentMode: OpponentMode;
  onOpponentModeChange: (value: OpponentMode) => void;
  opponentModelOptions: WeightModelOption[];
  selectedOpponentModelKey: string;
  onSelectedOpponentModelKeyChange: (key: string) => void;
  evaluationEpisodes: number;
  onEvaluationEpisodesChange: (value: number) => void;
  onStartEvaluation: () => void;
  startEvaluationDisabled: boolean;
  startEvaluationLoading: boolean;
  renderStatus: RenderStatus | null;
  display: ReturnType<typeof useBattlefieldState>['display'];
  onDisplayChange: (patch: Partial<ReturnType<typeof useBattlefieldState>['display']>) => void;
}) {
  const selectedCheckpoint = useMemo(() => (
    checkpointOptions.find((item) => item.key === selectedCheckpointKey) ?? null
  ), [checkpointOptions, selectedCheckpointKey]);
  const hasCheckpointOpponentOptions = opponentModelOptions.length > 0;
  const fieldBaseClass = 'w-full rounded-md border border-slate-600 bg-slate-900 px-3 py-2 text-sm text-gray-200 outline-none transition-colors focus:border-blue-500 focus:bg-slate-800';
  const compactLabelClass = 'text-[11px] font-semibold tracking-[0.02em] text-slate-400';
  const hasCrossScenarioEvaluation = useMemo(() => (
    Boolean(
      selectedCheckpoint?.scenarioName
      && selectedScenarioPath
      && normalizeScenarioRef(selectedCheckpoint.scenarioName) !== normalizeScenarioRef(selectedScenarioPath),
    )
  ), [selectedCheckpoint?.scenarioName, selectedScenarioPath]);
  const evaluationButtonLabel = useMemo(() => {
    if (startEvaluationLoading || renderStatus?.status === 'pending' || renderStatus?.status === 'running') {
      return '推演中';
    }
    if (renderStatus?.status === 'completed') {
      return '推演完成';
    }
    return '启动推演';
  }, [renderStatus?.status, startEvaluationLoading]);
  return (
    <div className="flex h-full flex-col overflow-hidden">
      <div className="flex-1 space-y-2 overflow-y-auto px-2.5 py-2 scrollbar-thin scrollbar-track-transparent scrollbar-thumb-slate-600">
        <SidebarSection title="场景" badge={selectedScenarioPath ? '已选择' : undefined}>
          <div>
            <select value={selectedScenarioPath} onChange={(event) => onScenarioChange(event.target.value)} className={fieldBaseClass}>
              <option value="">{scenariosLoading ? '正在加载场景...' : '请选择场景'}</option>
              {scenarios.map((scenario) => (
                <option key={scenario.path} value={scenario.path}>{scenario.path}</option>
              ))}
            </select>
          </div>
        </SidebarSection>

        <SidebarSection title="模型" badge={selectedCheckpoint ? '已选择' : undefined}>
          <div className="space-y-2">
            <select
              value={selectedTaskId ?? ''}
              onChange={(event) => {
                const nextTaskId = Number(event.target.value);
                if (Number.isFinite(nextTaskId) && nextTaskId > 0) {
                  onSelectedTaskChange(nextTaskId);
                }
              }}
              className={fieldBaseClass}
            >
              <option value="">{tasksLoading ? '正在加载任务...' : '请选择训练任务'}</option>
              {trainingTasks.map((task) => (
                <option key={task.id} value={task.id}>
                  {`${task.name} · ${task.algorithm.toUpperCase()}`}
                </option>
              ))}
            </select>

            <select
              value={selectedCheckpointKey}
              onChange={(event) => onSelectedCheckpointKeyChange(event.target.value)}
              disabled={!selectedTaskId || checkpointsLoading || checkpointOptions.length === 0}
              className={`${fieldBaseClass} ${
                !selectedTaskId || checkpointsLoading || checkpointOptions.length === 0
                  ? 'cursor-not-allowed border-slate-700 bg-slate-800 text-slate-500'
                  : ''
              }`}
            >
              <option value="">
                {!selectedTaskId
                  ? '请先选择训练任务'
                  : checkpointsLoading
                    ? '正在加载权重...'
                    : checkpointOptions.length === 0
                      ? '当前任务下暂无可评估权重'
                      : '请选择训练权重'}
              </option>
              {checkpointOptions.map((checkpoint) => (
                <option key={checkpoint.key} value={checkpoint.key}>
                  {`${checkpoint.checkpointName} · Episode ${checkpoint.episode || 0}${checkpoint.isBest ? ' · Best' : ''}`}
                </option>
              ))}
            </select>

            <div className="space-y-1">
              <label className={compactLabelClass}>对手模式</label>
              <select value={opponentMode} onChange={(event) => onOpponentModeChange(event.target.value as OpponentMode)} className={fieldBaseClass}>
                <option value="default">环境默认对手</option>
                <option value="selfplay">自博弈</option>
                <option value="checkpoint">指定同任务对手权重</option>
              </select>
            </div>

            {opponentMode === 'checkpoint' && (
              <div className="space-y-1">
                <label className={compactLabelClass}>对手权重</label>
                <select
                  value={selectedOpponentModelKey}
                  onChange={(event) => onSelectedOpponentModelKeyChange(event.target.value)}
                  disabled={!hasCheckpointOpponentOptions}
                  className={`${fieldBaseClass} ${
                    hasCheckpointOpponentOptions ? '' : 'cursor-not-allowed border-slate-700 bg-slate-800 text-slate-500'
                  }`}
                >
                  <option value="">{hasCheckpointOpponentOptions ? '请选择对手权重' : '当前任务下暂无可选对手权重'}</option>
                  {opponentModelOptions.map((model) => (
                    <option key={model.key} value={model.key}>{`${model.checkpointName} · ${model.taskName}`}</option>
                  ))}
                </select>
              </div>
            )}
          </div>
        </SidebarSection>

        <SidebarSection title="推演" badge={selectedCheckpoint && selectedScenarioPath ? '就绪' : undefined}>
          <div className="space-y-2">
            <div className="grid grid-cols-[1fr_88px] gap-2">
              <input value={evaluationName} onChange={(event) => onEvaluationNameChange(event.target.value)} placeholder="评估任务" className={fieldBaseClass} />
              <input type="number" min={1} max={20} value={evaluationEpisodes} onChange={(event) => onEvaluationEpisodesChange(Math.min(20, Math.max(1, Number(event.target.value) || 1)))} className={fieldBaseClass} />
            </div>
            {hasCrossScenarioEvaluation && (
              <p className="rounded-md border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-[11px] leading-4 text-amber-300">
                当前为跨场景评估。启动时会检查模型算法、环境类型和红蓝飞机规模是否与所选场景兼容。
              </p>
            )}
            <button
              type="button"
              onClick={onStartEvaluation}
              disabled={startEvaluationDisabled}
              className={`flex w-full items-center justify-center gap-2 rounded-md px-3 py-2.5 text-sm font-semibold transition-all ${
                startEvaluationDisabled
                  ? 'cursor-not-allowed bg-slate-800 text-slate-500'
                  : 'bg-blue-500 text-white shadow-[inset_0_-1px_0_rgba(0,0,0,0.12)] hover:bg-blue-400'
              }`}
            >
              {startEvaluationLoading || renderStatus?.status === 'pending' || renderStatus?.status === 'running'
                ? <Loader2 className="h-4 w-4 animate-spin" />
                : <Monitor className="h-4 w-4" />}
              {evaluationButtonLabel}
            </button>
          </div>
        </SidebarSection>

      </div>
    </div>
  );
}

export default function BattlefieldCommandPage() {
  const [searchParams] = useSearchParams();
  const s = useBattlefieldState();
  const [battlefieldMode, setBattlefieldMode] = useState<BattlefieldMode>('cluster');
  const [threatPointPickingEnabled, setThreatPointPickingEnabled] = useState(false);
  const [bboxPickingEnabled, setBboxPickingEnabled] = useState(false);
  const [patrolPointPickingEnabled, setPatrolPointPickingEnabled] = useState(false);
  const [showDisplayManager, setShowDisplayManager] = useState(false);
  const [plotToolsOpen, setPlotToolsOpen] = useState(false);
  const [clusterTaskPhase, setClusterTaskPhase] = useState<ClusterTaskPhase>('idle');
  const [clusterTaskState, setClusterTaskState] = useState<ClusterTaskState>('created');
  const [clusterFormationType, setClusterFormationType] = useState('line');
  const [clusterFormationsPlan, setClusterFormationsPlan] = useState<FormationPlanInput[]>([]);
  const [clusterRedFormationType, setClusterRedFormationType] = useState('line');
  const [clusterPresetMissionType, setClusterPresetMissionType] = useState<ClusterPresetMissionType>('search');
  const [clusterExecutionMode, setClusterExecutionMode] = useState<ClusterExecutionMode>(
    CLUSTER_PRESET_DEFAULTS.search.executionMode,
  );
  const [clusterDecisionMode, setClusterDecisionMode] = useState<ClusterDecisionMode>('software_closed');
  const [clusterSearchRouteMode, setClusterSearchRouteMode] = useState<ClusterSearchRouteMode>('parallel');
  const [clusterAvoidancePathAlgorithm, setClusterAvoidancePathAlgorithm] = useState<ClusterAvoidancePathAlgorithm>('weighted_astar');
  const [clusterStrikeTrackingAlgorithm, setClusterStrikeTrackingAlgorithm] = useState<ClusterStrikeTrackingAlgorithm>('lead_pursuit');
  const [clusterOpponentBehavior, setClusterOpponentBehavior] = useState<ClusterOpponentBehavior>('strike_game');
  useEffect(() => {
    if (clusterPresetMissionType === 'track_strike' && clusterOpponentBehavior === 'maneuver') {
      setClusterOpponentBehavior('strike_game');
    }
    if (
      clusterPresetMissionType === 'cluster_avoidance'
      && clusterOpponentBehavior !== 'strike_game'
      && clusterOpponentBehavior !== 'hybrid_maneuver'
    ) {
      setClusterOpponentBehavior('hybrid_maneuver');
    }
  }, [clusterPresetMissionType, clusterOpponentBehavior]);
  const [clusterPendingCommands, setClusterPendingCommands] = useState<PendingCommandInfo[]>([]);
  const [clusterRouteReplanPending, setClusterRouteReplanPending] = useState<{ action?: string; reason?: string } | null>(null);
  const [clusterRestrikePending, setClusterRestrikePending] = useState(false);
  const [clusterMissionProgress, setClusterMissionProgress] = useState<ClusterMissionProgress | null>(null);
  const [clusterAvoidanceViz, setClusterAvoidanceViz] = useState<ClusterAvoidanceViz | null>(null);
  const [clusterCoverageGridCells, setClusterCoverageGridCells] = useState<CoverageGridCell[]>([]);
  const [clusterOrchestration, setClusterOrchestration] = useState<ClusterOrchestrationPayload | null>(null);
  const [clusterPatrolActiveIndex, setClusterPatrolActiveIndex] = useState(0);
  const [clusterRuntimePatrolWaypoints, setClusterRuntimePatrolWaypoints] = useState<PatrolWaypoint[]>([]);
  const [clusterSimTime, setClusterSimTime] = useState(0);
  const [clusterSimStep, setClusterSimStep] = useState(0);
  const [clusterTimeScale, setClusterTimeScale] = useState(1);
  const [clusterPaused, setClusterPaused] = useState(false);
  const [clusterExecutionStrategy, setClusterExecutionStrategy] = useState<Record<string, any> | null>(null);
  const [clusterAircraftOptions, setClusterAircraftOptions] = useState<AircraftOption[]>([]);
  const [clusterIsLoadingOptions, setClusterIsLoadingOptions] = useState(false);
  const [clusterAircraftList, setClusterAircraftList] = useState<ClusterAircraftType[]>(() => (
    buildSearchFleetAircraft(resolveInitialClusterOperationalBbox())
  ));
  const [clusterEditingAircraftId, setClusterEditingAircraftId] = useState<string | null>(null);
  const [clusterBbox, setClusterBbox] = useState<OperationalBbox>(
    () => resolveInitialClusterOperationalBbox(),
  );
  const [clusterPatrolRoutePoints, setClusterPatrolRoutePoints] = useState<PatrolWaypoint[]>([]);
  const [clusterBboxFocusKey, setClusterBboxFocusKey] = useState(0);
  const clusterBboxRef = useRef(clusterBbox);
  const clusterAircraftLastSeenRef = useRef<Map<string, number>>(new Map());
  const clusterRedStatusRef = useRef<Map<string, string>>(new Map());
  const clusterBboxInitializedRef = useRef(false);

  useEffect(() => {
    clusterBboxRef.current = clusterBbox;
  }, [clusterBbox]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey) return;
      const target = event.target as HTMLElement | null;
      if (target) {
        const tag = target.tagName;
        if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || target.isContentEditable) {
          return;
        }
      }
      if (event.key === 'l' || event.key === 'L') {
        event.preventDefault();
        setShowDisplayManager((prev) => {
          const next = !prev;
          if (next) {
            s.setShowInfoPanel(false);
            setPlotToolsOpen(false);
          }
          return next;
        });
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [s]);

  const focusClusterOperationalArea = useCallback(() => {
    setClusterBboxFocusKey((prev) => prev + 1);
  }, []);

  useEffect(() => {
    if (battlefieldMode !== 'cluster' || clusterBboxInitializedRef.current) return;
    clusterBboxInitializedRef.current = true;
    const current = clusterBboxRef.current;
    if (needsDefaultClusterOperationalBbox(current)) {
      const next = DEFAULT_SEARCH_OPERATIONAL_BBOX;
      setClusterBbox(next);
      saveClusterOperationalBbox(next);
    }
    setClusterBboxFocusKey((prev) => prev + 1);
  }, [battlefieldMode]);

  const clusterMapCenter = useMemo((): [number, number] | undefined => {
    if (battlefieldMode !== 'cluster' || !isValidOperationalBbox(clusterBbox)) return undefined;
    return operationalBboxCenter(clusterBbox);
  }, [battlefieldMode, clusterBbox]);

  useEffect(() => {
    if (battlefieldMode !== 'cluster') return;
    setClusterBboxFocusKey((prev) => prev + 1);
  }, [battlefieldMode, clusterPresetMissionType]);

  useEffect(() => {
    if (battlefieldMode !== 'cluster') return;
    const bbox = clusterBboxRef.current;
    // Search keeps the ~20 km grid; avoidance/strike also need an inner purple
    // box (full offline-tile bbox looks like “no border”).
    if (clusterPresetMissionType === 'search') {
      if (isSearchScaleOperationalBbox(bbox) && !needsDefaultClusterOperationalBbox(bbox)) return;
    } else if (!needsDefaultClusterOperationalBbox(bbox)) {
      return;
    }
    const next = DEFAULT_SEARCH_OPERATIONAL_BBOX;
    setClusterBbox(next);
    saveClusterOperationalBbox(next);
    setClusterBboxFocusKey((prev) => prev + 1);
  }, [battlefieldMode, clusterPresetMissionType]);

  useEffect(() => {
    if (!isRedFriendlyClusterPreset(clusterPresetMissionType) || clusterTaskPhase !== 'idle') return;
    const isAvoidance = clusterPresetMissionType === 'cluster_avoidance';
    const isStrikeFleet = clusterPresetMissionType === 'track_strike';
    setClusterAircraftList((prev) => {
      // Heal fleets left red-only by the old avoidance redOnly path.
      if (isAvoidance && !prev.some((aircraft) => aircraft.coalition === 'Blue')) {
        return applyPresetTasksToAircraft(buildAvoidanceFleetAircraft(clusterBbox), 'cluster_avoidance');
      }
      return rebuildPresetFleetPreservingModels(
        prev,
        clusterBbox,
        isStrikeFleet
          ? buildTrackStrikeFleetAircraft
          : isAvoidance
            ? buildAvoidanceFleetAircraft
            : buildSearchFleetAircraft,
        {
          strikeLoadout: isStrikeFleet,
        },
      );
    });
  }, [clusterBbox, clusterPresetMissionType, clusterTaskPhase]);

  useEffect(() => {
    setBattlefieldMode('cluster');
    const preset = searchParams.get('preset')?.toLowerCase();
    if (
      preset === 'search'
      || preset === 'cluster_avoidance'
      || preset === 'track_strike'
    ) {
      setClusterPresetMissionType(preset);
      const defaults = CLUSTER_PRESET_DEFAULTS[preset];
      setClusterFormationType(defaults.formation);
      setClusterRedFormationType(defaults.redFormation);
      setClusterExecutionMode(defaults.executionMode);
      setClusterDecisionMode(defaults.decisionMode);
      if (preset === 'track_strike') {
        setClusterAircraftList(buildTrackStrikeFleetAircraft(clusterBboxRef.current));
        setClusterFormationsPlan([]);
        setClusterPatrolRoutePoints([]);
      } else if (preset === 'cluster_avoidance') {
        setClusterAircraftList(
          applyPresetTasksToAircraft(buildAvoidanceFleetAircraft(clusterBboxRef.current), preset),
        );
        setClusterFormationsPlan([]);
        setClusterPatrolRoutePoints([]);
      } else {
        setClusterAircraftList(
          applyPresetTasksToAircraft(buildSearchFleetAircraft(clusterBboxRef.current), preset),
        );
        setClusterFormationsPlan([]);
        setClusterPatrolRoutePoints([]);
      }
    }
    if (preset === 'search') {
      toast('左侧栏：地图画框 → 点击「开始搜索」', { icon: 'ℹ️', duration: 6000 });
    }
  }, [searchParams]);

  // Load aircraft options from backend model library
  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      setClusterIsLoadingOptions(true);
      try {
        const data = await equipmentService.getAircraftOptions();
        if (!cancelled) setClusterAircraftOptions(buildStandardAircraftOptions(data.items || []));
      } catch {
        if (!cancelled) {
          setClusterAircraftOptions(buildStandardAircraftOptions());
        }
      } finally {
        if (!cancelled) setClusterIsLoadingOptions(false);
      }
    };
    load();
    return () => { cancelled = true; };
  }, []);

  // 将历史机型标识归一化为固定翼/旋翼
  useEffect(() => {
    setClusterAircraftList((prev) => {
      const normalized = prev.map((aircraft) => ({
        ...aircraft,
        model: resolveAirframeModel(aircraft.model),
      }));
      const changed = normalized.some((aircraft, idx) => aircraft.model !== prev[idx]?.model);
      return changed ? normalized : prev;
    });
  }, []);

  const [clusterLogs, setClusterLogs] = useState<ClusterLogItemView[]>([]);
  const [clusterTaskId, setClusterTaskId] = useState<number | null>(null);
  const [clusterMissionId, setClusterMissionId] = useState<string | null>(null);
  const clusterTaskIdRef = useRef<number | null>(null);
  useEffect(() => {
    clusterTaskIdRef.current = clusterTaskId;
  }, [clusterTaskId]);
  const handleClusterTaskLost = useCallback((error?: unknown) => {
    if (error && !isApiNotFoundError(error)) return;
    setClusterTaskId(null);
    setClusterMissionId(null);
    setClusterTaskState('failed');
    setClusterTaskPhase('idle');
    setClusterWsConnected(false);
    toast.error('集群任务已失效（后端可能已重启），请重新点击「起飞」');
  }, []);
  const [clusterActionLoading, setClusterActionLoading] = useState(false);
  const [clusterWsConnected, setClusterWsConnected] = useState(false);
  const [clusterAircrafts, setClusterAircrafts] = useState<Aircraft[]>([]);
  const [clusterMissiles, setClusterMissiles] = useState<Missile[]>([]);
  const [clusterRealtimeThreatZones, setClusterRealtimeThreatZones] = useState<ThreatZone[]>([]);
  const [clusterRealtimeEvents, setClusterRealtimeEvents] = useState<BattlefieldEvent[]>([]);
  const [clusterCommLinks, setClusterCommLinks] = useState<CommunicationLink[]>([]);
  const [clusterCommMessages, setClusterCommMessages] = useState<CommMessage[]>([]);
  const [clusterCapabilities, setClusterCapabilities] = useState<BattlefieldCapabilities>({});
  const [clusterRandomThreatZones, setClusterRandomThreatZones] = useState<ThreatZone[]>([]);
  const [clusterDetectedTargetIds, setClusterDetectedTargetIds] = useState<string[]>([]);
  const [clusterDetectionInfo, setClusterDetectionInfo] = useState<DetectionInfoResponse | null>(null);
  const [clusterEnemyBaselineType, setClusterEnemyBaselineType] = useState<'maneuver' | 'straight'>('straight');
  const [clusterSubFormations, setClusterSubFormations] = useState<SubFormationInfo[]>([]);
  const [clusterRecognitionWindows, setClusterRecognitionWindows] = useState<RecognitionWindowInfo[]>([]);
  const [clusterDismissedVideoWindows, setClusterDismissedVideoWindows] = useState<string[]>([]);
  const [clusterGanttRows, setClusterGanttRows] = useState<ClusterGanttRow[]>([]);
  const [clusterGanttSelectedId, setClusterGanttSelectedId] = useState('');
  const [clusterGanttCollapsed, setClusterGanttCollapsed] = useState(false);
  /** 与「任务生成」联动：配置面板打开时同步展示任务时序，体现动态任务分配 */
  const [clusterGanttOpen, setClusterGanttOpen] = useState(false);
  const [clusterAircraftGantt, setClusterAircraftGantt] = useState<ClusterAircraftGanttSnapshot[]>([]);

  const clusterGanttExecutionEnabled = useMemo(
    () => clusterGanttRows.length > 0 && clusterTaskPhase !== 'idle',
    [clusterGanttRows.length, clusterTaskPhase],
  );

  useEffect(() => {
    if (battlefieldMode !== 'cluster' || !clusterTaskId || clusterWsConnected || clusterPaused) return;
    const timer = window.setInterval(() => {
      setClusterSimTime((prev) => prev + clusterTimeScale);
    }, 1000);
    return () => window.clearInterval(timer);
  }, [battlefieldMode, clusterTaskId, clusterTimeScale, clusterWsConnected, clusterPaused]);
  const clusterLastAircraftsRef = useRef<Aircraft[]>([]);
  const clusterLastWsStepRef = useRef<number>(-1);
  const clusterLastStepAdvanceAtRef = useRef<number>(0);
  const clusterAutoResumeGuardRef = useRef(false);
  const clusterStallNotifiedRef = useRef(false);
  const clusterGanttFleetKeyRef = useRef('');
  const clusterSnapshotRef = useRef<BattlefieldRenderSnapshot>({
    aircrafts: [],
    missiles: [],
    threatZones: [],
    events: [],
    commLinks: [],
    commMessages: [],
    capabilities: {},
    simTime: 0,
    currentStep: 0,
    currentEpisode: 0,
    receivedAt: 0,
  });
  const clusterSnapshotListenersRef = useRef<Set<() => void>>(new Set());
  const clusterRealtimeStore = useMemo<BattlefieldRealtimeStore>(() => ({
    getSnapshot: () => clusterSnapshotRef.current,
    subscribe: (listener: () => void) => {
      clusterSnapshotListenersRef.current.add(listener);
      return () => {
        clusterSnapshotListenersRef.current.delete(listener);
      };
    },
  }), []);

  const [recentScenarioPath, setRecentScenarioPath] = useState<string | null>(null);
  const [autoScenarioCandidate, setAutoScenarioCandidate] = useState<string | null>(null);
  const [scenarioTouched, setScenarioTouched] = useState(false);
  const [scenarioFiles, setScenarioFiles] = useState<ScenarioFile[]>([]);
  const [scenariosLoading, setScenariosLoading] = useState(false);
  const [trainingTasks, setTrainingTasks] = useState<TrainingTask[]>([]);
  const [tasksLoading, setTasksLoading] = useState(false);
  const [selectedTrainingTaskId, setSelectedTrainingTaskId] = useState<number | null>(null);
  const [checkpointOptions, setCheckpointOptions] = useState<WeightModelOption[]>([]);
  const [checkpointsLoading, setCheckpointsLoading] = useState(false);
  const [selectedModelKey, setSelectedModelKey] = useState('');
  const [opponentMode, setOpponentMode] = useState<OpponentMode>('default');
  const [selectedOpponentModelKey, setSelectedOpponentModelKey] = useState('');
  const [evaluationName, setEvaluationName] = useState('评估任务');
  const [evaluationEpisodes, setEvaluationEpisodes] = useState(3);
  const [startEvaluationLoading, setStartEvaluationLoading] = useState(false);
  const [activeRender, setActiveRender] = useState<ActiveRenderState | null>(null);
  const [activeRenderStatus, setActiveRenderStatus] = useState<RenderStatus | null>(null);
  const restoredRenderRef = useRef(false);
  const autoStartAttemptedRef = useRef(false);
  const autoSwitchGuardRef = useRef<number | null>(null);
  const clusterLogWsRef = useRef<ClusterLogWebSocket | null>(null);
  const clusterBattlefieldWsRef = useRef<BattlefieldWebSocket | null>(null);
  const clusterPatrolTimerRef = useRef<number | null>(null);
  const clusterPatrolCursorRef = useRef<ClusterPatrolCursor>({ fromIndex: 0, toIndex: 0, t: 0, direction: 1 });
  const clusterRedPatrolCursorRef = useRef<ClusterPatrolCursor>({ fromIndex: 0, toIndex: 0, t: 0, direction: 1 });
  const clusterTakeoffOriginRef = useRef<{ blue: { lat: number; lon: number } | null; red: { lat: number; lon: number } | null }>({ blue: null, red: null });
  const clusterFormationOffsetsRef = useRef<{
    blue: Array<{ forwardM: number; rightM: number }>;
    red: Array<{ forwardM: number; rightM: number }>;
  }>({ blue: [], red: [] });
  const clusterRedLeaderRef = useRef<{ lat: number; lon: number; heading: number; t: number } | null>(null);
  const clusterBlueLeaderRef = useRef<{ lat: number; lon: number; heading: number } | null>(null);
  const clusterPatrolAircraftListRef = useRef<ClusterAircraftType[]>([]);
  const clusterPausedRef = useRef(clusterPaused);

  useEffect(() => {
    clusterPausedRef.current = clusterPaused;
  }, [clusterPaused]);

  useEffect(() => {
    clusterPatrolAircraftListRef.current = clusterAircraftList;
  }, [clusterAircraftList]);

  const clusterForceConfig = useMemo<ClusterForceConfig>(() => {
    const allowEmptyBlue = clusterPresetMissionType === 'cluster_avoidance';
    const buildSide = (coalition: 'Blue' | 'Red') => {
      const sideAircraft = clusterAircraftList.filter((aircraft) => aircraft.coalition === coalition);
      const leader = sideAircraft.find((aircraft) => aircraft.formationRole === 'leader') ?? sideAircraft[0] ?? null;
      const minCount = coalition === 'Blue' && allowEmptyBlue ? 0 : 1;
      return {
        aircraft_count: Math.max(minCount, sideAircraft.length),
        aircraft_type: leader?.model || 'fighter',
        leader_callsign: leader?.name || (coalition === 'Blue' ? 'Blue-Lead' : 'Red-Lead'),
        formation_type: coalition === 'Blue' ? clusterFormationType : clusterRedFormationType,
      };
    };
    return { blue: buildSide('Blue'), red: buildSide('Red') };
  }, [clusterAircraftList, clusterFormationType, clusterPresetMissionType, clusterRedFormationType]);

  useEffect(() => {
    const friendlyCoalition = resolveFriendlyCoalition(clusterPresetMissionType);
    const friendlyList = clusterAircraftList.filter((a) => a.coalition === friendlyCoalition);
    if (friendlyList.length === 0) return;
    const defaultType = friendlyCoalition === 'Red' ? clusterRedFormationType : clusterFormationType;
    setClusterFormationsPlan((prev) => {
      const reconciled = reconcileFormationsPlanWithFleet(prev, friendlyList, defaultType, friendlyCoalition);
      return JSON.stringify(prev) === JSON.stringify(reconciled) ? prev : reconciled;
    });
  }, [clusterAircraftList, clusterFormationType, clusterPresetMissionType, clusterRedFormationType]);

  useEffect(() => {
    if (clusterFormationsPlan.length === 0) return;
    const friendlyCoalition = resolveFriendlyCoalition(clusterPresetMissionType);
    setClusterAircraftList((prev) => {
      const synced = syncAircraftFormationIds(prev, clusterFormationsPlan, friendlyCoalition);
      const changed = synced.some((a, i) =>
        a.formationRole !== prev[i]?.formationRole
        || a.formationId !== prev[i]?.formationId,
      );
      return changed ? synced : prev;
    });
  }, [clusterFormationsPlan, clusterPresetMissionType]);

  const handleClusterFormationsPlanChange = useCallback((plan: FormationPlanInput[]) => {
    const friendlyCoalition = resolveFriendlyCoalition(clusterPresetMissionType);
    setClusterFormationsPlan(plan);
    setClusterAircraftList((prev) => syncAircraftFormationIds(prev, plan, friendlyCoalition));
  }, [clusterPresetMissionType]);

  const handleApplyFormationImport = useCallback((payload: {
    aircrafts: ClusterAircraftType[];
    formations: FormationPlanInput[];
  }) => {
    const friendlyCoalition = resolveFriendlyCoalition(clusterPresetMissionType);
    const synced = syncAircraftFormationIds(
      payload.aircrafts,
      payload.formations,
      friendlyCoalition,
    );
    setClusterAircraftList(synced);
    setClusterFormationsPlan(payload.formations);
    const firstType = payload.formations[0]?.formation_type;
    if (firstType) {
      if (friendlyCoalition === 'Red') {
        setClusterRedFormationType(firstType);
      } else {
        setClusterFormationType(firstType);
      }
    }
    setClusterEditingAircraftId(null);
  }, [clusterPresetMissionType]);

  const clusterSimUavCount = useMemo(
    () => clusterAircraftList.filter((a) => a.coalition === 'Blue' && (a.deploymentMode ?? 'simulation') === 'simulation').length,
    [clusterAircraftList],
  );
  const clusterRealUavCount = useMemo(
    () => clusterAircraftList.filter((a) => a.coalition === 'Blue' && a.deploymentMode === 'real_flight').length,
    [clusterAircraftList],
  );

  const initClusterGanttRows = useCallback((
    aircraftList: ClusterAircraftType[],
    options?: { reveal?: boolean },
  ) => {
    const reveal = options?.reveal !== false;
    const redFriendly = isRedFriendlyClusterPreset(clusterPresetMissionType);
    const coalition = redFriendly ? 'Red' : 'Blue';
    const sideList = aircraftList.filter((item) => item.coalition === coalition);
    const sideIds = sideList.map((item) => item.id);
    const fallbackIds = redFriendly
      ? (clusterPresetMissionType === 'track_strike'
        ? [...TRACK_STRIKE_RED_AIRCRAFT_IDS]
        : defaultSearchRedGanttIds())
      : Array.from({ length: clusterForceConfig.blue.aircraft_count }, (_, index) => {
        if (index === clusterForceConfig.blue.aircraft_count - 1 && clusterForceConfig.blue.aircraft_count >= 5) {
          return 'FixedWing_11';
        }
        return `PX4_${index + 1}`;
      });
    const ids = sideIds.length > 0 ? sideIds : fallbackIds;
    const fixedWingByIndex = ids.map((id, index) => {
      const aircraft = sideList[index] ?? sideList.find((item) => item.id === id);
      if (!aircraft) {
        return /fixed|wing/i.test(id) || index === 0;
      }
      return (
        resolveAircraftAirframe({
          model: aircraft.model,
          aircraft_type: aircraft.aircraftType,
        }) === 'fixed_wing'
        || index === 0
      );
    });
    setClusterGanttRows(buildDefaultGanttRows(ids, clusterPresetMissionType, { fixedWingByIndex }));
    setClusterGanttSelectedId((prev) => (ids.includes(prev) ? prev : ''));
    setClusterAircraftGantt([]);
    // 配置联动只更新数据；仅主动打开/起飞时展开面板
    if (reveal) {
      setClusterGanttCollapsed(false);
      setClusterGanttOpen(true);
    }
  }, [clusterForceConfig.blue.aircraft_count, clusterPresetMissionType]);

  /** 仿真前：配置面板友方飞机数量/机型 ↔ 任务时序行联动 */
  const idleGanttFleetKey = useMemo(() => {
    const coalition = isRedFriendlyClusterPreset(clusterPresetMissionType) ? 'Red' : 'Blue';
    return clusterAircraftList
      .filter((aircraft) => aircraft.coalition === coalition)
      .map((aircraft) => {
        const airframe = resolveAircraftAirframe({
          model: aircraft.model,
          aircraft_type: aircraft.aircraftType,
        });
        return `${aircraft.id}:${airframe}`;
      })
      .join('|');
  }, [clusterAircraftList, clusterPresetMissionType]);

  /** 任务生成：同时弹出左侧配置面板 + 底部任务时序图 */
  const handleToggleTaskPanel = useCallback(() => {
    const opening = !s.showSidebars;
    s.setShowSidebars(opening);
    if (opening) {
      if (clusterTaskPhase === 'idle' || clusterGanttRows.length === 0) {
        initClusterGanttRows(clusterAircraftList, { reveal: true });
      } else {
        setClusterGanttCollapsed(false);
        setClusterGanttOpen(true);
      }
      return;
    }
    // 收起配置时：任务未开始则一并收起时序图；执行中保留时序以持续展示动态分配
    if (clusterTaskPhase === 'idle') {
      setClusterGanttOpen(false);
    }
  }, [
    clusterAircraftList,
    clusterGanttRows.length,
    clusterTaskPhase,
    initClusterGanttRows,
    s,
  ]);

  // 配置变更时只同步时序数据，不强制展开（用户折叠后保持折叠）
  useEffect(() => {
    if (battlefieldMode !== 'cluster') return;
    if (!clusterGanttOpen) return;
    if (clusterTaskPhase !== 'idle') return;
    initClusterGanttRows(clusterAircraftList, { reveal: false });
    // idleGanttFleetKey 已覆盖友方 id/数量/机型；避免坐标等无关字段变更时打断时序预览
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    battlefieldMode,
    clusterGanttOpen,
    clusterTaskPhase,
    idleGanttFleetKey,
    clusterPresetMissionType,
    initClusterGanttRows,
  ]);

  // 时序面板显隐/折叠会改变地图可视高度，触发 Leaflet invalidateSize，避免底部黑边
  useEffect(() => {
    if (battlefieldMode !== 'cluster') return;
    s.bumpMapResize();
    const t1 = window.setTimeout(() => s.bumpMapResize(), 200);
    const t2 = window.setTimeout(() => s.bumpMapResize(), 450);
    return () => {
      window.clearTimeout(t1);
      window.clearTimeout(t2);
    };
  }, [
    battlefieldMode,
    clusterGanttOpen,
    clusterGanttCollapsed,
    clusterGanttRows.length,
    s.bumpMapResize,
  ]);

  useEffect(() => {
    if (clusterGanttRows.length === 0) return;
    const missionEta = (() => {
      if (clusterPresetMissionType === 'cluster_avoidance') {
        return {
          estimated_duration_s: clusterMissionProgress?.avoidance?.estimated_duration_s,
          eta_remaining_s: clusterMissionProgress?.avoidance?.eta_remaining_s,
        };
      }
      if (clusterPresetMissionType === 'search') {
        return {
          estimated_duration_s:
            clusterMissionProgress?.search?.estimated_duration_s
            ?? clusterMissionProgress?.estimated_duration_s,
          eta_remaining_s:
            clusterMissionProgress?.search?.eta_remaining_s
            ?? clusterMissionProgress?.eta_remaining_s,
        };
      }
      if (clusterPresetMissionType === 'track_strike') {
        return {
          estimated_duration_s:
            clusterMissionProgress?.strike?.estimated_duration_s
            ?? clusterMissionProgress?.estimated_duration_s,
          eta_remaining_s:
            clusterMissionProgress?.strike?.eta_remaining_s
            ?? clusterMissionProgress?.eta_remaining_s,
        };
      }
      return null;
    })();
    const snapshots = clusterAircraftGantt.length > 0
      ? clusterAircraftGantt.map((snap) => {
        if (
          snap.eta_remaining_s != null
          || !missionEta
          || missionEta.eta_remaining_s == null
        ) {
          return snap;
        }
        if (snap.stage_status !== 'running' && snap.stage_status !== 'blocked') return snap;
        return {
          ...snap,
          estimated_duration_s: snap.estimated_duration_s ?? missionEta.estimated_duration_s ?? undefined,
          eta_remaining_s: missionEta.eta_remaining_s,
        };
      })
      : buildFallbackGanttSnapshots(
        clusterGanttRows.map((row) => row.aircraftId),
        clusterPresetMissionType,
        clusterTaskPhase,
        clusterSubFormations,
        missionEta,
      );
    if (snapshots.length === 0) return;
    setClusterGanttRows((prev) => {
      if (prev.length === 0) return prev;
      const synced = syncGanttRowsFromSimulation(
        prev,
        clusterPresetMissionType,
        clusterTaskPhase,
        snapshots,
        clusterGanttExecutionEnabled,
        Math.max(0, clusterSimTime),
      );
      return applyAircraftStatusToGanttRows(synced, clusterAircrafts);
    });
    // clusterSimTime is read for startedAtS stamping on stage changes only;
    // per-frame ETA uses nowS / backend eta_remaining_s in ClusterMissionGantt.
    // eslint-disable-next-line react-hooks/exhaustive-deps -- avoid re-sync every sim tick
  }, [
    clusterAircraftGantt,
    clusterAircrafts,
    clusterGanttExecutionEnabled,
    clusterGanttRows.length,
    clusterMissionProgress?.avoidance?.active_path_version,
    clusterMissionProgress?.avoidance?.eta_remaining_s,
    clusterMissionProgress?.avoidance?.estimated_duration_s,
    clusterMissionProgress?.avoidance?.threat_version,
    clusterMissionProgress?.eta_remaining_s,
    clusterMissionProgress?.estimated_duration_s,
    clusterMissionProgress?.search?.coverage_percent,
    clusterMissionProgress?.search?.eta_remaining_s,
    clusterMissionProgress?.search?.estimated_duration_s,
    clusterMissionProgress?.strike?.eta_remaining_s,
    clusterMissionProgress?.strike?.estimated_duration_s,
    clusterMissionProgress?.strike?.targets_destroyed,
    clusterMissionProgress?.strike?.targets_identified,
    clusterPresetMissionType,
    clusterSubFormations,
    clusterTaskPhase,
  ]);

  useEffect(() => {
    if (!isRedFriendlyClusterPreset(clusterPresetMissionType) || clusterTaskPhase === 'idle') return;
    const redFleet = clusterAircrafts.filter((aircraft) => aircraft.coalition === 'red');
    if (redFleet.length === 0) return;
    const wsIds = redFleet.map((aircraft) => aircraft.id);
    const fleetKey = wsIds.join('|');
    setClusterGanttRows((prev) => {
      const prevIds = prev.map((row) => row.aircraftId);
      const idsMatch = prevIds.length === wsIds.length && prevIds.every((id, index) => id === wsIds[index]);
      if (idsMatch) {
        return applyAircraftStatusToGanttRows(prev, clusterAircrafts);
      }
      if (clusterGanttFleetKeyRef.current === fleetKey && prev.length > 0) {
        return applyAircraftStatusToGanttRows(prev, clusterAircrafts);
      }
      clusterGanttFleetKeyRef.current = fleetKey;
      const fixedWingByIndex = redFleet.map((aircraft, index) => (
        resolveAircraftAirframe(aircraft) === 'fixed_wing' || index === 0
      ));
      const rebuilt = buildDefaultGanttRows(wsIds, clusterPresetMissionType, { fixedWingByIndex });
      return applyAircraftStatusToGanttRows(rebuilt, clusterAircrafts);
    });
  }, [clusterAircrafts, clusterPresetMissionType, clusterTaskPhase]);

  useEffect(() => {
    if (battlefieldMode !== 'cluster') return;
    if (clusterWsConnected) return;
    if (clusterPatrolTimerRef.current !== null) return;
    if (clusterTaskPhase !== 'idle') return;
    // Pre-takeoff configuration: show patrol points only, not aircraft preview icons.
    if (!clusterTaskId) {
      setClusterAircrafts([]);
    }
  }, [
    battlefieldMode,
    clusterTaskId,
    clusterTaskPhase,
    clusterWsConnected,
  ]);

  const setClusterForceConfig = useCallback((next: ClusterForceConfig | ((prev: ClusterForceConfig) => ClusterForceConfig)) => {
    const resolved = typeof next === 'function' ? next(clusterForceConfig) : next;
    // 兵力数量校验：与后端 Schema（ge=0/le=64）及前端渲染上限 CLUSTER_FLEET_SIDE_MAX 对齐。
    // 超出范围时给出明确提示并拒绝应用，避免「配置成功但页面无法显示无人机」。
    const allowEmptyBlue = clusterPresetMissionType === 'cluster_avoidance';
    const invalidSide = (['red', 'blue'] as const).find((side) => {
      const raw = resolved[side]?.aircraft_count;
      if (typeof raw !== 'number' || !Number.isFinite(raw)) return true;
      const minCount = side === 'blue' && allowEmptyBlue ? 0 : 1;
      return raw !== Math.trunc(raw) || raw < minCount || raw > CLUSTER_FLEET_SIDE_MAX;
    });
    if (invalidSide) {
      toast.error(`无人机数量需在 1 ~ ${CLUSTER_FLEET_SIDE_MAX} 之间，请重新配置`);
      return;
    }
    setClusterAircraftList((prev) => {
      const syncSide = (side: 'Blue' | 'Red', desired: ClusterForceConfig['blue']): ClusterAircraftType[] => {
        const current = prev.filter((aircraft) => aircraft.coalition === side);
        const targetCount = Math.max(1, Math.min(CLUSTER_FLEET_SIDE_MAX, desired.aircraft_count));
        const rebuilt: ClusterAircraftType[] = [];
        for (let idx = 0; idx < targetCount; idx += 1) {
          const baseAircraft = current[idx] ?? createClusterAircraftDefaults(side, idx + 1, clusterBbox);
          const role: FormationRole = idx === 0 ? 'leader' : 'wingman';
          rebuilt.push({
            ...baseAircraft,
            model: resolveAirframeModel(desired.aircraft_type || baseAircraft.model),
            name: idx === 0 ? desired.leader_callsign || baseAircraft.name : baseAircraft.name,
            formationRole: role,
            formationId: side === 'Blue' ? 'blue_main' : 'red_main',
          });
        }
        return rebuilt;
      };
      return [...syncSide('Blue', resolved.blue), ...syncSide('Red', resolved.red)];
    });
  }, [clusterAircraftList, clusterBbox, clusterForceConfig, clusterPresetMissionType]);

  const editingAircraft = useMemo(
    () => clusterAircraftList.find((aircraft) => aircraft.id === clusterEditingAircraftId) ?? null,
    [clusterAircraftList, clusterEditingAircraftId],
  );

  const addClusterAircraft = useCallback((coalition: 'Blue' | 'Red') => {
    setClusterAircraftList((prev) => {
      const sideAircraft = prev.filter((aircraft) => aircraft.coalition === coalition);
      if (sideAircraft.length >= CLUSTER_FLEET_SIDE_MAX) return prev;
      const nextIndex = sideAircraft.length;
      // 新增僚机默认旋翼；仅第 1 架（长机）保持固定翼默认。
      const sideAirframe = nextIndex === 0
        ? resolveAircraftAirframe({
          model: sideAircraft[0]?.model,
          aircraft_type: sideAircraft[0]?.aircraftType,
        })
        : 'rotary_wing';
      let nextAircraft = isPresetFleetClusterMission(clusterPresetMissionType)
        ? createPresetFleetAircraft(coalition, nextIndex, clusterBbox, sideAirframe)
        : createClusterAircraftDefaults(coalition, nextIndex + 1, clusterBbox);
      if (
        clusterPresetMissionType === 'track_strike'
      ) {
        nextAircraft = {
          ...nextAircraft,
          missiles: 2,
          assignedTask: 'ATTACK',
        };
      }
      return [...prev, nextAircraft];
    });
  }, [clusterBbox, clusterPresetMissionType]);

  const editClusterAircraft = useCallback((id: string) => {
    setClusterEditingAircraftId(id);
  }, []);

  const closeClusterAircraftEditor = useCallback(() => {
    setClusterEditingAircraftId(null);
  }, []);

  const updateClusterAircraft = useCallback((id: string, updates: Partial<ClusterAircraftType>) => {
    setClusterAircraftList((prev) => prev.map((aircraft) => (aircraft.id === id ? { ...aircraft, ...updates } : aircraft)));
  }, []);

  const getClusterAircraftOption = useCallback(
    (model: string): AircraftOption | undefined => {
      const airframe = resolveAirframeModel(model);
      const apiOpt = clusterAircraftOptions.find((opt) => opt.id === airframe);
      if (apiOpt) return apiOpt;
      const local = getAircraftModelConfig(airframe);
      if (!local) return undefined;
      return {
        id: local.value,
        name: local.label,
        model: local.value,
        country: local.country,
        generation: local.description,
        max_missiles: local.maxMissiles,
        max_cannon_ammo: local.maxCannonAmmo,
        max_chaff: local.maxChaff,
        max_flare: local.maxFlare,
        default_missile_type: local.defaultMissile ?? undefined,
        default_radar: local.defaultRadar ?? undefined,
        default_irst: local.defaultIrst ?? undefined,
        default_rwr: local.defaultRwr ?? undefined,
        default_maws: local.defaultMaws ?? undefined,
        default_eo: local.defaultEo ?? undefined,
      };
    },
    [clusterAircraftOptions],
  );

  const changeClusterAircraftModel = useCallback(
    (id: string, model: string) => {
      const normalizedModel = resolveAirframeModel(model);
      const opt = getClusterAircraftOption(normalizedModel);
      const localConfig = getAircraftModelConfig(normalizedModel);
      const aircraftType = (localConfig?.defaultAircraftType ?? normalizedModel) as AircraftType;
      const defaults = AIRCRAFT_TYPE_DEFAULTS[aircraftType] ?? AIRCRAFT_TYPE_DEFAULTS.fixed_wing;
      const patrolAlt = isPresetFleetClusterMission(clusterPresetMissionType)
        ? SEARCH_PATROL_ALTITUDE_M
        : getAirframeDefaultAltitudeM(normalizedModel);
      setClusterAircraftList((prev) => prev.map((aircraft) => {
        if (aircraft.id !== id) return aircraft;
        return {
          ...aircraft,
          model: normalizedModel,
          aircraftType,
          speed: getAirframeCruiseSpeedMps(normalizedModel),
          position: {
            ...aircraft.position,
            altitude: patrolAlt,
          },
          missiles: opt?.max_missiles ?? localConfig?.maxMissiles ?? 2,
          datalinkType: defaults.datalinkType,
          autonomyLevel: defaults.autonomyLevel,
          missileType: opt?.default_missile_type ?? localConfig?.defaultMissile,
          radarModel: resolveClusterRadarModel(
            opt?.default_radar ?? localConfig?.defaultRadar,
            aircraftType,
          ),
          irstModel: opt?.default_irst ?? localConfig?.defaultIrst ?? undefined,
          rwrModel: opt?.default_rwr ?? localConfig?.defaultRwr ?? undefined,
          mawsModel: opt?.default_maws ?? localConfig?.defaultMaws ?? undefined,
          eoModel: opt?.default_eo ?? localConfig?.defaultEo ?? undefined,
          cannonAmmo: opt?.max_cannon_ammo ?? localConfig?.maxCannonAmmo,
          chaffCount: opt?.max_chaff ?? localConfig?.maxChaff,
          flareCount: opt?.max_flare ?? localConfig?.maxFlare,
        };
      }));
    },
    [clusterPresetMissionType, getClusterAircraftOption],
  );

  const removeClusterAircraft = useCallback((id: string) => {
    setClusterAircraftList((prev) => {
      const remaining = prev.filter((aircraft) => aircraft.id !== id);
      const blue = remaining.filter((aircraft) => aircraft.coalition === 'Blue')
        .map((aircraft, idx) => {
          const nextId = generateAircraftId('Blue', idx);
          return { ...aircraft, id: nextId, name: nextId };
        });
      const red = remaining.filter((aircraft) => aircraft.coalition === 'Red')
        .map((aircraft, idx) => {
          const nextId = generateAircraftId('Red', idx);
          return { ...aircraft, id: nextId, name: nextId };
        });
      return [...blue, ...red];
    });
    setClusterEditingAircraftId((current) => (current === id ? null : current));
  }, []);

  const clearStoredRenderState = useCallback(() => {
    sessionStorage.removeItem(ACTIVE_RENDER_STORAGE_KEY);
    sessionStorage.removeItem(ACTIVE_RENDER_STATUS_STORAGE_KEY);
  }, []);
  const taskId = useMemo(() => (s.taskIdFromUrl ? parseInt(s.taskIdFromUrl, 10) : undefined), [s.taskIdFromUrl]);
  const overlayThrottleMs = useMemo(() => (s.viewMode === '3d' ? 80 : 110), [s.viewMode]);
  const uiSnapshotMs = useMemo(() => (s.viewMode === '3d' ? UI_SNAPSHOT_INTERVAL_3D : UI_SNAPSHOT_INTERVAL_2D), [s.viewMode]);
  const sceneCenter3D = useMemo<[number, number] | undefined>(() => (s.mapCenter ? [s.mapCenter[1], s.mapCenter[0]] : undefined), [s.mapCenter]);

  const sourceAircrafts = useMemo(
    () => (battlefieldMode === 'cluster' ? clusterAircrafts : s.aircrafts),
    [battlefieldMode, clusterAircrafts, s.aircrafts],
  );
  const formationFilteredCommLinks = useMemo(
    () => filterCommLinksByFormation(
      battlefieldMode === 'cluster' ? clusterCommLinks : s.commLinks,
      sourceAircrafts,
    ),
    [battlefieldMode, clusterCommLinks, s.commLinks, sourceAircrafts],
  );
  const renderCommLinks = useThrottledValue(formationFilteredCommLinks, overlayThrottleMs);
  const sourceMissiles = useMemo(
    () => (battlefieldMode === 'cluster' ? clusterMissiles : s.missiles),
    [battlefieldMode, clusterMissiles, s.missiles],
  );
  const panelAircrafts = useThrottledValue(sourceAircrafts, uiSnapshotMs);
  const panelMissiles = useThrottledValue(sourceMissiles, uiSnapshotMs);
  const panelEvents = useThrottledValue(battlefieldMode === 'cluster' ? clusterRealtimeEvents : s.events, uiSnapshotMs);
  const panelCommLinks = useThrottledValue(formationFilteredCommLinks, uiSnapshotMs);
  const panelCommMessages = useThrottledValue(battlefieldMode === 'cluster' ? clusterCommMessages : s.commMessages, uiSnapshotMs);
  const active2DAircrafts = sourceAircrafts;
  const active2DMissiles = sourceMissiles;
  const active2DVisualDistanceScale = useMemo(
    () => {
      // All cluster presets share the same 2D tactical compression so the purple
      // operational box looks identical when switching search / avoidance / strike.
      // Display layers (bbox, aircraft, threats, avoidance polylines) all scale together;
      // planning / takeoff still use the real (unscaled) geographic bbox.
      return battlefieldMode === 'cluster' ? CLUSTER_TACTICAL_DISPLAY_SCALE : s.visualDistanceScale2D;
    },
    [battlefieldMode, s.visualDistanceScale2D],
  );
  const active2DThreatZones = useMemo(
    () => {
      if (battlefieldMode !== 'cluster') return s.threatZones;
      // Avoidance: always keep locally configured zones. Do not let WS NEU→LLA
      // conversions overwrite them (geo_origin mismatch can move them off-map).
      // Only append runtime-only zones that are not already configured.
      if (clusterPresetMissionType === 'cluster_avoidance') {
        const configured = normalizeThreatZoneList(clusterRandomThreatZones);
        const configuredIds = new Set(configured.map((zone) => zone.id));
        const runtimeExtra = normalizeThreatZoneList(clusterRealtimeThreatZones)
          .filter((zone) => !configuredIds.has(zone.id));
        const keepOutRadius = Math.max(
          CLUSTER_DEFAULT_THREAT_ZONE_RADIUS_M,
          ...configured.map((zone) => Number(zone.radius) || 0),
        );
        // Blue hunter bubbles: follow live blue positions (matches backend keep-out).
        const blueKeepOuts = sourceAircrafts
          .filter((aircraft) => aircraft.coalition === 'blue' && aircraft.status === 'active')
          .map((aircraft) => ({
            id: `enemy-keepout-${aircraft.id}`,
            type: 'sam' as const,
            center: {
              lat: Number(aircraft.position?.lat),
              lon: Number(aircraft.position?.lon),
            },
            radius: keepOutRadius,
            threat_level: 0.65,
            coalition: 'blue' as const,
            is_dynamic: true,
            source_id: `enemy:${aircraft.id}`,
          }))
          .filter((zone) => Number.isFinite(zone.center.lat) && Number.isFinite(zone.center.lon));
        const keepOutIds = new Set(blueKeepOuts.map((zone) => zone.id));
        return [...configured, ...runtimeExtra, ...blueKeepOuts]
          .filter((zone) => !String(zone.id).startsWith('tz-radar-'))
          // Prefer live blue keep-outs over stale enemy:* rows from WS.
          .filter((zone) => {
            const id = String(zone.id);
            if (id.startsWith('enemy:') && keepOutIds.has(`enemy-keepout-${id.slice('enemy:'.length)}`)) {
              return false;
            }
            return true;
          });
      }
      return normalizeThreatZoneList(clusterRealtimeThreatZones)
        .filter((zone) => !String(zone.id).startsWith('tz-radar-'));
    },
    [
      battlefieldMode,
      clusterPresetMissionType,
      clusterRandomThreatZones,
      clusterRealtimeThreatZones,
      s.threatZones,
      sourceAircrafts,
    ],
  );

  const clusterDisplayPatrolWaypoints = useMemo(() => {
    if (clusterPresetMissionType === 'cluster_avoidance') {
      // 避障只显示用户设定的起点/终点；中间航路由算法路径图层绘制
      if (clusterPatrolRoutePoints.length === 0) return [];
      return clampToStartGoal(clusterPatrolRoutePoints);
    }
    return isValidOperationalBbox(clusterBbox)
      ? defaultPatrolWaypointsFromBbox(clusterBbox)
      : [];
  }, [clusterBbox, clusterPatrolRoutePoints, clusterPresetMissionType]);

  const clusterMapPatrolWaypoints = useMemo(() => {
    if (
      clusterPresetMissionType === 'cluster_avoidance'
      && clusterTaskPhase !== 'idle'
      && clusterRuntimePatrolWaypoints.length > 0
    ) {
      return clampToStartGoal(clusterRuntimePatrolWaypoints);
    }
    if (clusterTaskPhase !== 'idle' && clusterRuntimePatrolWaypoints.length > 0) {
      return clusterRuntimePatrolWaypoints;
    }
    return clusterDisplayPatrolWaypoints;
  }, [
    clusterDisplayPatrolWaypoints,
    clusterPresetMissionType,
    clusterRuntimePatrolWaypoints,
    clusterTaskPhase,
  ]);

  // Planned cyan polylines (SearchOrchestrationRoutes2D) — off by default; cluttered for ops view.
  const clusterShowOrchestrationRoutes = false;

  const clusterHasAvoidancePathData = Boolean(
    clusterAvoidanceViz?.initial_path?.points?.length
    || clusterAvoidanceViz?.active_path?.points?.length
    || clusterAvoidanceViz?.candidate_path?.points?.length
    || clusterAvoidanceViz?.rtb_path?.points?.length,
  );

  const clusterShowAvoidancePaths =
    s.display.showAvoidancePaths
    && battlefieldMode === 'cluster'
    && clusterPresetMissionType === 'cluster_avoidance'
    && clusterHasAvoidancePathData;

  // Keep start/end patrol markers visible even when planned avoidance paths are drawn.
  const clusterShowPatrolWaypoints =
    s.display.showPatrolRoutes
    && battlefieldMode === 'cluster'
    && clusterPresetMissionType === 'cluster_avoidance'
    && clusterMapPatrolWaypoints.length > 0
    && clusterTaskPhase !== 'completed';

  /** 集群任务默认绘制作战范围紫框（含搜索/避障/对抗打击） */
  const clusterShowBboxBorder =
    s.display.showBboxBorder
    && battlefieldMode === 'cluster'
    && isValidOperationalBbox(clusterBbox);

  const clusterPatrolRouteLive = clusterTaskPhase !== 'idle' && clusterTaskPhase !== 'completed';

  const clusterDisplayCoverageGridCells = useMemo(() => {
    if (clusterCoverageGridCells.length > 0) return clusterCoverageGridCells;
    if (
      battlefieldMode !== 'cluster'
      || clusterPresetMissionType !== 'search'
      || clusterTaskPhase === 'idle'
      || !isValidOperationalBbox(clusterBbox)
    ) {
      return [];
    }
    return buildSearchCoverageGridFromBbox(clusterBbox);
  }, [
    battlefieldMode,
    clusterBbox,
    clusterCoverageGridCells,
    clusterPresetMissionType,
    clusterTaskPhase,
  ]);

  const clusterSceneCenter3D = useMemo<[number, number] | undefined>(() => {
    const points: Array<{ lat: number; lon: number }> = [];
    active2DThreatZones.forEach((zone) => {
      const lat = zone.center?.lat;
      const lon = zone.center?.lon;
      if (Number.isFinite(lat) && Number.isFinite(lon)) {
        points.push({ lat: lat as number, lon: lon as number });
      }
    });
    if (clusterBbox.minLat < clusterBbox.maxLat && clusterBbox.minLon < clusterBbox.maxLon) {
      points.push(
        { lat: clusterBbox.minLat, lon: clusterBbox.minLon },
        { lat: clusterBbox.maxLat, lon: clusterBbox.maxLon },
      );
    }
    sourceAircrafts.forEach((aircraft) => {
      const lat = aircraft.position?.lat;
      const lon = aircraft.position?.lon;
      if (Number.isFinite(lat) && Number.isFinite(lon) && !(lat === 0 && lon === 0)) {
        points.push({ lat: lat as number, lon: lon as number });
      }
    });
    if (points.length === 0) return undefined;
    const avgLat = points.reduce((sum, point) => sum + point.lat, 0) / points.length;
    const avgLon = points.reduce((sum, point) => sum + point.lon, 0) / points.length;
    return [avgLon, avgLat];
  }, [active2DThreatZones, clusterBbox, sourceAircrafts]);
  const activeSceneCenter3D = useMemo<[number, number] | undefined>(
    () => (battlefieldMode === 'cluster' ? clusterSceneCenter3D : sceneCenter3D),
    [battlefieldMode, clusterSceneCenter3D, sceneCenter3D],
  );
  const activeRealtimeStore = useMemo(
    () => (battlefieldMode === 'cluster' ? clusterRealtimeStore : s.realtimeStore),
    [battlefieldMode, clusterRealtimeStore, s.realtimeStore],
  );
  const active3DResetKey = useMemo(
    () => (battlefieldMode === 'cluster' ? clusterTaskId ?? 0 : s.mapResizeKey),
    [battlefieldMode, clusterTaskId, s.mapResizeKey],
  );

  useEffect(() => {
    if (battlefieldMode !== 'cluster') return;
    clusterSnapshotRef.current = {
      aircrafts: sourceAircrafts,
      missiles: sourceMissiles,
      threatZones: active2DThreatZones,
      events: clusterRealtimeEvents,
      commLinks: renderCommLinks,
      commMessages: clusterCommMessages,
      capabilities: clusterCapabilities,
      simTime: clusterSimTime,
      currentStep: clusterSimStep,
      currentEpisode: 0,
      receivedAt: performance.now(),
    };
    clusterSnapshotListenersRef.current.forEach((listener) => {
      listener();
    });
  }, [
    battlefieldMode,
    sourceAircrafts,
    sourceMissiles,
    active2DThreatZones,
    clusterRealtimeEvents,
    renderCommLinks,
    clusterCommMessages,
    clusterCapabilities,
    clusterSimTime,
    clusterSimStep,
  ]);

  const selectedTrainingTask = useMemo(() => (
    selectedTrainingTaskId ? trainingTasks.find((task) => task.id === selectedTrainingTaskId) ?? null : null
  ), [selectedTrainingTaskId, trainingTasks]);
  const selectedModelOption = useMemo(() => checkpointOptions.find((item) => item.key === selectedModelKey) ?? null, [checkpointOptions, selectedModelKey]);
  const effectiveTaskId = useMemo(() => selectedTrainingTask?.id ?? (typeof taskId === 'number' && taskId > 0 ? taskId : undefined), [selectedTrainingTask?.id, taskId]);
  const opponentModelOptions = useMemo(() => {
    if (!selectedModelOption) return [];
    return checkpointOptions.filter((item) => item.taskId === selectedModelOption.taskId && item.key !== selectedModelOption.key);
  }, [checkpointOptions, selectedModelOption]);
  const selectedOpponentModelOption = useMemo(() => opponentModelOptions.find((item) => item.key === selectedOpponentModelKey) ?? null, [opponentModelOptions, selectedOpponentModelKey]);
  const hasActiveRenderInFlight = useMemo(
    () => activeRenderStatus?.status === 'pending' || activeRenderStatus?.status === 'running',
    [activeRenderStatus?.status],
  );
  const startEvaluationDisabled = useMemo(
    () => startEvaluationLoading
      || hasActiveRenderInFlight
      || tasksLoading
      || checkpointsLoading
      || !recentScenarioPath
      || !selectedModelOption
      || !effectiveTaskId
      || (opponentMode === 'checkpoint' && !selectedOpponentModelOption),
    [checkpointsLoading, effectiveTaskId, hasActiveRenderInFlight, opponentMode, recentScenarioPath, selectedModelOption, selectedOpponentModelOption, startEvaluationLoading, tasksLoading],
  );
  const handleCloseInfoPanel = useCallback(() => s.setShowInfoPanel(false), [s.setShowInfoPanel]);
  const handleToggleInfoPanel = useCallback(() => {
    s.setShowTimeline(false);
    s.setTimelineExpanded(false);
    s.setShowInfoPanel((prev) => {
      const next = !prev;
      if (next) {
        setShowDisplayManager(false);
        setPlotToolsOpen(false);
      }
      return next;
    });
  }, [s]);
  const handleToggleDisplayManager = useCallback(() => {
    setShowDisplayManager((prev) => {
      const next = !prev;
      if (next) {
        s.setShowInfoPanel(false);
        setPlotToolsOpen(false);
      }
      return next;
    });
  }, [s]);
  const handleTogglePlotTools = useCallback(() => {
    setPlotToolsOpen((prev) => {
      const next = !prev;
      if (next) {
        if (s.viewMode !== '2d') {
          s.setViewMode('2d');
        }
        s.setShowInfoPanel(false);
        setShowDisplayManager(false);
      }
      return next;
    });
  }, [s]);
  const appendClusterLog = useCallback((
    action: string,
    phase: ClusterTaskPhase,
    status: ClusterLogStatus,
    message: string,
  ) => {
    const log: ClusterLogItemView = {
      id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
      timestamp: Date.now(),
      phase,
      action,
      status,
      message,
      reason: null,
    };
    setClusterLogs((prev) => [log, ...prev].slice(0, 200));
  }, []);

  const appendClusterServerLogs = useCallback((logs: ClusterTaskLogItem[]) => {
    if (!Array.isArray(logs) || logs.length === 0) return;
    const mapped: ClusterLogItemView[] = logs.map((log) => ({
      id: log.id,
      timestamp: new Date(log.timestamp).getTime() || Date.now(),
      phase: log.phase,
      action: log.action,
      status: log.status,
      message: log.message,
      reason: log.reason ?? null,
    }));
    setClusterLogs((prev) => {
      const seen = new Set(prev.map((item) => item.id));
      const merged = [...prev];
      for (const item of mapped) {
        if (seen.has(item.id)) continue;
        merged.unshift(item);
        seen.add(item.id);
      }
      return merged.slice(0, 200);
    });
  }, []);

  const syncRuntimeAvoidanceThreats = useCallback(
    async (zones: ThreatZone[]) => {
      if (
        clusterPresetMissionType !== 'cluster_avoidance'
        || !clusterTaskId
        || clusterTaskPhase === 'idle'
        || clusterTaskPhase === 'completed'
      ) {
        return;
      }
      try {
        const response = await clusterControlService.updateThreatZones(
          clusterTaskId,
          zones.map((zone) => ({
            id: zone.id,
            lat: zone.center.lat,
            lon: zone.center.lon,
            radius: zone.radius,
            threat_level: zone.threat_level ?? 0.8,
            coalition: (zone.coalition ?? 'red') as 'red' | 'blue' | 'neutral',
          })),
        );
        appendClusterLog(
          '威胁区',
          clusterTaskPhase,
          'accepted',
          response.message || '威胁区已同步到仿真',
        );
        if (response.message) {
          toast.success(response.message);
        }
      } catch (error) {
        console.error(error);
        toast.error('同步威胁区到仿真失败');
      }
    },
    [appendClusterLog, clusterPresetMissionType, clusterTaskId, clusterTaskPhase],
  );

  const syncRuntimeAvoidanceRoute = useCallback(
    async (points: PatrolWaypoint[]) => {
      if (
        clusterPresetMissionType !== 'cluster_avoidance'
        || !clusterTaskId
        || clusterTaskPhase === 'idle'
        || clusterTaskPhase === 'completed'
        || points.length < 2
      ) {
        return;
      }
      try {
        const response = await clusterControlService.updateAvoidanceRoute(
          clusterTaskId,
          points.map((point) => ({ lat: point.lat, lon: point.lon })),
          true,
        );
        appendClusterLog(
          '任务航线',
          clusterTaskPhase,
          'accepted',
          response.message || '航路已同步到仿真',
        );
        if (response.message) toast.success(response.message);
      } catch (error) {
        console.error(error);
        toast.error('同步航路到仿真失败');
      }
    },
    [appendClusterLog, clusterPresetMissionType, clusterTaskId, clusterTaskPhase],
  );

  const handleClearRandomThreatZones = useCallback(() => {
    setClusterRandomThreatZones([]);
    appendClusterLog('威胁区', clusterTaskPhase, 'completed', '已清空威胁区');
    void syncRuntimeAvoidanceThreats([]);
  }, [appendClusterLog, clusterTaskPhase, syncRuntimeAvoidanceThreats]);

  const handleTogglePatrolPointPicking = useCallback(() => {
    setPatrolPointPickingEnabled((prev) => {
      const next = !prev;
      if (next) {
        setThreatPointPickingEnabled(false);
        setBboxPickingEnabled(false);
      }
      return next;
    });
  }, []);

  const handleClearPatrolRoutePoints = useCallback(() => {
    setClusterPatrolRoutePoints([]);
    setPatrolPointPickingEnabled(false);
    appendClusterLog('任务航线', clusterTaskPhase, 'completed', '已清空巡逻点');
  }, [appendClusterLog, clusterTaskPhase]);

  const handleGenerateRandomPatrolRoute = useCallback(() => {
    if (clusterPresetMissionType !== 'cluster_avoidance') return;
    if (!isValidOperationalBbox(clusterBbox)) {
      toast.error('请先设置作战范围');
      return;
    }
    const route = generateRandomStartGoal(clusterBbox);
    if (route.length < 2) {
      toast.error('作战范围过小，无法生成起终点');
      return;
    }
    setClusterPatrolRoutePoints(route);
    setPatrolPointPickingEnabled(false);
    appendClusterLog('起终点', clusterTaskPhase, 'accepted', '已随机生成起点与终点');
    toast.success('已随机生成起点与终点；起飞后由算法规划绕障航路');
    void syncRuntimeAvoidanceRoute(route);
  }, [appendClusterLog, clusterBbox, clusterPresetMissionType, clusterTaskPhase, syncRuntimeAvoidanceRoute]);

  const handleGenerateRandomThreatZones = useCallback(() => {
    if (clusterPresetMissionType !== 'cluster_avoidance') return;
    if (!isValidOperationalBbox(clusterBbox)) {
      toast.error('请先设置作战范围');
      return;
    }
    const corridor = patrolCorridorPoints(clusterPatrolRoutePoints);
    const zones = generateRandomThreatZones(clusterBbox, {
      alongPatrolCorridor: true,
      minCount: 1,
      maxCount: 2,
      radiusM: CLUSTER_DEFAULT_THREAT_ZONE_RADIUS_M,
      patrolPoints: corridor,
      clearFromPoints: corridor.length >= 2
        ? [corridor[0], corridor[corridor.length - 1]]
        : corridor,
      clearFromMarginM: CLUSTER_DEFAULT_THREAT_ZONE_RADIUS_M + 1500,
    });
    if (zones.length === 0) {
      toast.error('作战范围过小，无法生成威胁区');
      return;
    }
    setClusterRandomThreatZones(zones);
    appendClusterLog(
      '威胁区',
      clusterTaskPhase,
      'accepted',
      `随机生成 ${zones.length} 个威胁区（半径 ${zones[0]?.radius ?? CLUSTER_DEFAULT_THREAT_ZONE_RADIUS_M} m）`,
    );
    if (
      clusterPresetMissionType === 'cluster_avoidance'
      && clusterTaskId
      && clusterTaskPhase !== 'idle'
      && clusterTaskPhase !== 'completed'
    ) {
      void syncRuntimeAvoidanceThreats(zones);
    } else {
      toast.success(`已随机生成 ${zones.length} 个威胁区`);
    }
  }, [
    appendClusterLog,
    clusterBbox,
    clusterPatrolRoutePoints,
    clusterPresetMissionType,
    clusterTaskId,
    clusterTaskPhase,
    syncRuntimeAvoidanceThreats,
  ]);

  const stopClusterPatrolSimulation = useCallback(() => {
    if (clusterPatrolTimerRef.current !== null) {
      window.clearInterval(clusterPatrolTimerRef.current);
      clusterPatrolTimerRef.current = null;
    }
  }, []);

  useEffect(() => {
    if (battlefieldMode !== 'cluster' || !clusterMissionId) {
      setClusterWsConnected(false);
      clusterLastWsStepRef.current = -1;
      return;
    }
    clusterLastWsStepRef.current = -1;
    const ws = new BattlefieldWebSocket(clusterMissionId);
    clusterBattlefieldWsRef.current = ws;
    ws.connect(
      (state) => {
        const payload = state as BattlefieldState & {
          comm_links?: CommunicationLink[];
          comm_messages?: CommMessage[];
          capabilities?: BattlefieldCapabilities;
        };
        const nextStep = typeof payload.step === 'number' && Number.isFinite(payload.step)
          ? payload.step
          : clusterLastWsStepRef.current;
        const stepAdvanced = nextStep > clusterLastWsStepRef.current;
        const stepReset = clusterLastWsStepRef.current > 20 && nextStep < clusterLastWsStepRef.current - 20;
        if (stepAdvanced || stepReset) {
          if (nextStep > 0 || stepReset) {
            stopClusterPatrolSimulation();
          }
          const wasStalled =
            clusterStallNotifiedRef.current
            || (
              clusterLastStepAdvanceAtRef.current > 0
              && Date.now() - clusterLastStepAdvanceAtRef.current >= 4000
            );
          clusterLastWsStepRef.current = nextStep;
          clusterLastStepAdvanceAtRef.current = Date.now();
          if (wasStalled && nextStep > 0) {
            clusterStallNotifiedRef.current = false;
            toast('仿真时间已恢复推进', { icon: 'ℹ️' });
          }
        }
        const rawAircrafts = normalizeClusterAircraftList(payload.aircrafts);
        const fleetIds = clusterPatrolAircraftListRef.current.length > 0
          ? clusterPatrolAircraftListRef.current.map((aircraft) => aircraft.id)
          : (clusterPresetMissionType === 'track_strike'
            ? [...TRACK_STRIKE_FLEET_ALL_IDS]
            : [...SEARCH_FLEET_ALL_IDS]);
        let nextAircrafts = isPresetFleetClusterMission(clusterPresetMissionType)
          ? mergeClusterLiveAircraftSnapshots(
            clusterLastAircraftsRef.current,
            rawAircrafts,
            fleetIds,
          )
          : rawAircrafts;
        nextAircrafts = applyConfiguredFleetAirframes(
          nextAircrafts,
          clusterPatrolAircraftListRef.current,
        );
        if (isValidOperationalBbox(clusterBboxRef.current) && !clusterWsConnected) {
          // 本地演示流程才做 bbox 吸附；WS 真仿真位置以 JSBSim 为准
          nextAircrafts = nextAircrafts.map((aircraft) => {
            const lat = aircraft.position?.lat;
            const lon = aircraft.position?.lon;
            if (typeof lat !== 'number' || typeof lon !== 'number') return aircraft;
            if (isPointInOperationalBbox(lat, lon, clusterBboxRef.current)) return aircraft;
            const pulled = pullPointInwardFromBboxEdges(lat, lon, clusterBboxRef.current, 0.08);
            return {
              ...aircraft,
              position: { ...aircraft.position, lat: pulled.lat, lon: pulled.lon },
            };
          });
        }
        if (nextAircrafts.length > 0) {
          clusterLastAircraftsRef.current = nextAircrafts;
          setClusterAircrafts(nextAircrafts);
        } else if (clusterLastAircraftsRef.current.length > 0) {
          setClusterAircrafts(clusterLastAircraftsRef.current);
        }
        setClusterMissiles(Array.isArray(payload.missiles) ? payload.missiles : []);
        setClusterRealtimeThreatZones(normalizeThreatZoneList(payload.threat_zones));
        setClusterRealtimeEvents((prev) => {
          const incoming = Array.isArray(payload.events) ? (payload.events as unknown as BattlefieldEvent[]) : [];
          if (incoming.length === 0) return prev;
          const byId = new Map(prev.map((event) => [event.id, event]));
          for (const event of incoming) byId.set(event.id, event);
          return Array.from(byId.values()).slice(-200);
        });
        setClusterCommLinks(Array.isArray(payload.comm_links) ? payload.comm_links : []);
        setClusterCommMessages(Array.isArray(payload.comm_messages) ? payload.comm_messages : []);
        setClusterCapabilities(payload.capabilities ?? {});
        if (typeof payload.sim_time === 'number' && Number.isFinite(payload.sim_time)) {
          setClusterSimTime(payload.sim_time);
        }
        if (typeof payload.step === 'number' && Number.isFinite(payload.step)) {
          setClusterSimStep(payload.step);
        }
        if (typeof payload.cluster_time_scale === 'number' && Number.isFinite(payload.cluster_time_scale)) {
          setClusterTimeScale(payload.cluster_time_scale);
        }
        if (typeof payload.cluster_paused === 'boolean') {
          setClusterPaused(payload.cluster_paused);
        }
        if (payload.cluster_phase) {
          setClusterTaskPhase(payload.cluster_phase as ClusterTaskPhase);
        }
        if (Array.isArray(payload.cluster_patrol_waypoints) && payload.cluster_patrol_waypoints.length > 0) {
          setClusterRuntimePatrolWaypoints(
            annotatePatrolWaypointRoles(
              payload.cluster_patrol_waypoints.map((waypoint, index) => ({
                id: `route-runtime-${index}`,
                lat: waypoint.lat,
                lon: waypoint.lon,
              })),
            ),
          );
        }
        if (typeof payload.cluster_patrol_index === 'number' && Number.isFinite(payload.cluster_patrol_index)) {
          setClusterPatrolActiveIndex(payload.cluster_patrol_index);
        }
        const wsFormations = payload.cluster_formations;
        if (Array.isArray(wsFormations) && wsFormations.length > 0) {
          const mapped = wsFormations.map((group) => normalizeSubFormation({
            sub_id: group.formation_id,
            formation_type: group.formation_type,
            member_ids: group.member_ids ?? [],
            leader_id: group.leader_id ?? group.member_ids?.[0] ?? null,
          }));
          const preset = (payload.cluster_preset_mission_type ?? clusterPresetMissionType) as ClusterPresetMissionType;
          const friendlyCoalition = resolveFriendlyCoalition(preset);
          const friendlyFormations = filterFriendlySubFormations(
            mapped,
            clusterPatrolAircraftListRef.current,
            friendlyCoalition,
          );
          if (friendlyFormations.length > 0) {
            setClusterSubFormations(friendlyFormations);
          }
        }
        if (payload.cluster_task_state) {
          setClusterTaskState(payload.cluster_task_state as ClusterTaskState);
          if (payload.cluster_task_state === 'completed') {
            setClusterTaskPhase('completed');
          }
        }
        if (payload.cluster_mission_complete) {
          setClusterTaskPhase('completed');
          setClusterTaskState('completed');
        }
        if (payload.cluster_execution_strategy) {
          setClusterExecutionStrategy(payload.cluster_execution_strategy);
        }
        if (payload.cluster_execution_mode) {
          setClusterExecutionMode(payload.cluster_execution_mode as ClusterExecutionMode);
        }
        if (payload.cluster_preset_mission_type) {
          setClusterPresetMissionType(payload.cluster_preset_mission_type as ClusterPresetMissionType);
        }
        if (payload.cluster_decision_mode) {
          setClusterDecisionMode(payload.cluster_decision_mode as ClusterDecisionMode);
        }
        const routeReplan = payload.cluster_route_replan_pending as { action?: string; reason?: string } | undefined;
        setClusterRouteReplanPending(routeReplan ?? null);
        if (typeof payload.cluster_restrike_pending === 'boolean') {
          setClusterRestrikePending(payload.cluster_restrike_pending);
        }
        if (Array.isArray(payload.cluster_pending_commands)) {
          const pending = (payload.cluster_pending_commands as Array<Record<string, unknown>>)
            .filter((item) => String(item?.status || 'pending') === 'pending')
            .map((item) => ({
              command_id: String(item.command_id || ''),
              task_id: Number(item.task_id ?? clusterTaskId ?? 0),
              action: String(item.action || 'engage'),
              payload: (item.payload as Record<string, unknown>)
                || (item.detail as Record<string, unknown>)
                || {},
              status: 'pending' as const,
              created_at: String(item.created_at || new Date().toISOString()),
            }))
            .filter((item) => item.command_id);
          setClusterPendingCommands((prev) => {
            const hadEngage = prev.some((cmd) => cmd.action === 'engage' || cmd.action === 'restrike');
            const hasEngage = pending.some((cmd) => cmd.action === 'engage' || cmd.action === 'restrike');
            if (!hadEngage && hasEngage) {
              const action = pending.find((cmd) => cmd.action === 'engage' || cmd.action === 'restrike')?.action;
              toast(
                action === 'restrike' ? '待批准：再打击请求' : '待批准：交战请求（不批无弹）',
                { id: 'strike-pending-engage' },
              );
            }
            return pending;
          });
        }
        const avoidanceViz = payload.cluster_avoidance_viz as ClusterAvoidanceViz | undefined;
        setClusterAvoidanceViz((prev) => {
          const next = avoidanceViz ?? null;
          const hadPath = Boolean(prev?.active_path?.points?.length || prev?.initial_path?.points?.length);
          const hasPath = Boolean(next?.active_path?.points?.length || next?.initial_path?.points?.length);
          const hadRtb = Boolean(prev?.rtb_path?.points?.length);
          const hasRtb = Boolean(next?.rtb_path?.points?.length);
          if (!hadPath && hasPath) {
            toast.success('算法航路已生成（蓝色折线）', { id: 'avoidance-path-ready' });
          }
          if (!hadRtb && hasRtb) {
            toast.success('返航航路已生成（青色虚线）', { id: 'avoidance-rtb-path-ready' });
          }
          const fail = next?.last_failure_reason;
          if (fail && !hasPath && fail !== prev?.last_failure_reason) {
            toast.error(`航路规划失败：${formatAvoidanceFailureReason(fail)}`, {
              id: 'avoidance-path-fail',
            });
          }
          return next;
        });
        const missionProgress = payload.cluster_mission_progress as ClusterMissionProgress | undefined;
        if (missionProgress) {
          setClusterMissionProgress(missionProgress);
          const routeMode =
            missionProgress.search?.route_mode
            || missionProgress.strike?.route_mode;
          if (routeMode === 'lawnmower' || routeMode === 'parallel' || routeMode === 'expanding_square') {
            setClusterSearchRouteMode(routeMode);
          }
        }
        if (Array.isArray(payload.cluster_aircraft_gantt)) {
          setClusterAircraftGantt(payload.cluster_aircraft_gantt as ClusterAircraftGanttSnapshot[]);
        }
        const gridCells = payload.cluster_coverage_grid_cells as CoverageGridCell[] | undefined;
        if (Array.isArray(gridCells)) {
          setClusterCoverageGridCells(gridCells);
        }
        const orchestration = payload.cluster_orchestration as ClusterOrchestrationPayload | undefined;
        if (orchestration?.agents && typeof orchestration.agents === 'object') {
          setClusterOrchestration(orchestration);
        }
        const detectionSummary = payload.cluster_detection_summary as { targets?: Array<{ target_id?: string }> } | undefined;
        if (detectionSummary?.targets && detectionSummary.targets.length > 0) {
          setClusterDetectedTargetIds(
            detectionSummary.targets
              .map((target) => target.target_id)
              .filter((id): id is string => Boolean(id)),
          );
        }
      },
      () => setClusterWsConnected(false),
      () => {
        setClusterWsConnected(true);
        clusterLastStepAdvanceAtRef.current = Date.now();
        if (!clusterTaskId) return;
        void clusterControlService.resumeTask(clusterTaskId)
          .then((response) => {
            if (response.task_state) {
              setClusterPaused(response.task_state === 'paused');
              setClusterTaskState(response.task_state);
            }
          })
          .catch((error) => {
            handleClusterTaskLost(error);
          });
      },
    );
    return () => {
      ws.disconnect();
      clusterBattlefieldWsRef.current = null;
      clusterLastWsStepRef.current = -1;
      setClusterWsConnected(false);
    };
  }, [battlefieldMode, clusterMissionId, clusterTaskId, handleClusterTaskLost, stopClusterPatrolSimulation]);

  useEffect(() => {
    if (battlefieldMode !== 'cluster' || !clusterTaskId || !clusterWsConnected || clusterPaused) {
      return undefined;
    }
    const timer = window.setInterval(() => {
      const lastAdvanceAt = clusterLastStepAdvanceAtRef.current;
      if (lastAdvanceAt <= 0 || Date.now() - lastAdvanceAt < 4000) {
        return;
      }
      if (clusterTaskState === 'completed' || clusterTaskState === 'failed') {
        return;
      }
      if (clusterAutoResumeGuardRef.current) {
        return;
      }
      clusterAutoResumeGuardRef.current = true;
      clusterStallNotifiedRef.current = true;
      void clusterControlService.resumeTask(clusterTaskId)
        .then((response) => {
          if (response.task_state) {
            setClusterPaused(response.task_state === 'paused');
            setClusterTaskState(response.task_state);
          }
          // Do not bump lastAdvanceAt or toast here — resume API success does not mean
          // sim steps advanced. The WS step handler toasts only after real progress.
        })
        .catch((error) => {
          clusterStallNotifiedRef.current = false;
          if (isApiNotFoundError(error)) {
            handleClusterTaskLost(error);
          } else {
            toast.error('仿真已停止，请点击顶部继续按钮或新建任务');
          }
        })
        .finally(() => {
          window.setTimeout(() => {
            clusterAutoResumeGuardRef.current = false;
          }, 12000);
        });
    }, 2000);
    return () => window.clearInterval(timer);
  }, [battlefieldMode, clusterTaskId, clusterWsConnected, clusterPaused, clusterTaskState, handleClusterTaskLost]);

  useEffect(() => {
    if (!clusterWsConnected) return;
    const blueIds = new Set(
      clusterAircrafts
        .filter((aircraft) => aircraft.coalition === 'blue' && aircraft.status === 'active')
        .map((aircraft) => aircraft.id),
    );
    const detected = new Set<string>();
    // Friendly (red) sensors scan hostiles (blue) — track_strike / search identify UI.
    clusterAircrafts
      .filter((aircraft) => aircraft.coalition === 'red' && aircraft.status === 'active')
      .forEach((aircraft) => {
        const radarIds = aircraft.sensorStatus?.radar?.tracked_target_ids ?? [];
        const irstIds = aircraft.sensorStatus?.irst?.tracked_target_ids ?? [];
        const eoIds = aircraft.sensorStatus?.eo?.contact_ids ?? [];
        const fusionIds = aircraft.sensorStatus?.fusion?.track_ids ?? [];
        [...radarIds, ...irstIds, ...eoIds, ...fusionIds].forEach((id) => {
          if (blueIds.has(id)) {
            detected.add(id);
          }
        });
      });
    if (detected.size > 0) {
      setClusterDetectedTargetIds(Array.from(detected));
    }
  }, [clusterAircrafts, clusterWsConnected]);

  useEffect(() => {
    if (clusterPresetMissionType !== 'search' || clusterTaskPhase === 'idle') return;
    const prev = clusterRedStatusRef.current;
    clusterAircrafts
      .filter((aircraft) => aircraft.coalition === 'red')
      .forEach((aircraft) => {
        const prior = prev.get(aircraft.id);
        if (prior === 'active' && aircraft.status === 'destroyed') {
          toast(`红方 ${aircraft.name || aircraft.id} 失联（低空/坠毁）`, { icon: '⚠️' });
        }
        prev.set(aircraft.id, aircraft.status);
      });
  }, [clusterAircrafts, clusterPresetMissionType, clusterTaskPhase]);

  useEffect(() => {
    if (!clusterTaskId) {
      setClusterDetectionInfo(null);
      return undefined;
    }
    let cancelled = false;
    const pollDetection = async () => {
      try {
        const info = await clusterControlService.getDetectionInfo(clusterTaskId);
        if (cancelled) return;
        setClusterDetectionInfo(info);
        // Only mark recognized (radar-identified) targets — not the full blue roster.
        const ids = info.targets
          .filter((target) => target.recognized)
          .map((target) => target.target_id);
        if (ids.length > 0) {
          setClusterDetectedTargetIds(ids);
        }
      } catch (error) {
        if (isApiNotFoundError(error)) {
          handleClusterTaskLost(error);
        }
      }
    };
    void pollDetection();
    const timer = window.setInterval(() => { void pollDetection(); }, 2000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [clusterTaskId, clusterTaskPhase, handleClusterTaskLost]);

  useEffect(() => {
    if (!clusterTaskId) {
      setClusterRecognitionWindows([]);
      return undefined;
    }
    let cancelled = false;
    const pollRecognition = async () => {
      try {
        const windows = await clusterControlService.getRecognitionWindows(clusterTaskId);
        if (cancelled) return;
        setClusterRecognitionWindows(windows);
      } catch (error) {
        if (isApiNotFoundError(error)) {
          handleClusterTaskLost(error);
        }
      }
    };
    void pollRecognition();
    const timer = window.setInterval(() => { void pollRecognition(); }, 2500);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [clusterTaskId, clusterTaskPhase, handleClusterTaskLost]);

  useEffect(() => {
    if (!clusterTaskId || clusterDecisionMode !== 'human_in_loop' || clusterTaskState === 'completed') return undefined;
    let cancelled = false;
    const pollPending = async () => {
      try {
        const pending = await clusterControlService.getPendingCommands(clusterTaskId);
        if (cancelled) return;
        setClusterPendingCommands(pending);
      } catch (error) {
        if (isApiNotFoundError(error)) {
          handleClusterTaskLost(error);
        }
      }
    };
    void pollPending();
    const timer = window.setInterval(() => { void pollPending(); }, 3000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [clusterTaskId, clusterDecisionMode, clusterTaskState, handleClusterTaskLost]);

  // 本地巡逻演示时，切换构型后立即更新地图图标与速度
  useEffect(() => {
    if (clusterWsConnected) return;
    setClusterAircrafts((prev) => {
      if (prev.length === 0) return prev;
      let changed = false;
      const next = prev.map((aircraft) => {
        const config = clusterAircraftList.find((item) => item.id === aircraft.id);
        if (!config) return aircraft;
        const airframe = resolveAircraftAirframe({
          model: config.model,
          aircraft_type: config.aircraftType,
        });
        if (aircraft.type === airframe && aircraft.aircraft_type === airframe) return aircraft;
        changed = true;
        const speed = getAirframeCruiseSpeedMps(airframe);
        const alt = SEARCH_PATROL_ALTITUDE_M;
        return {
          ...aircraft,
          type: airframe,
          aircraft_type: airframe,
          position: { ...aircraft.position, alt },
          velocity: { ...aircraft.velocity, speed },
        };
      });
      return changed ? next : prev;
    });
  }, [clusterAircraftList, clusterWsConnected]);

  const startClusterPatrolSimulation = useCallback((
    waypoints: PatrolWaypoint[],
    formationType: string,
    forceConfig: ClusterForceConfig,
    aircraftList: ClusterAircraftType[],
  ) => {
    stopClusterPatrolSimulation();
    if (waypoints.length === 0) return;
    const redFriendly = isRedFriendlyClusterPreset(clusterPresetMissionType);
    const skipBboxBoundary = redFriendly;
    clusterPatrolAircraftListRef.current = aircraftList;
    const blueConfigs = aircraftList.filter((aircraft) => aircraft.coalition === 'Blue');
    const redConfigs = aircraftList.filter((aircraft) => aircraft.coalition === 'Red');
    const blueOffsets = buildFormationMeterOffsets(
      forceConfig.blue.aircraft_count,
      formationType,
      DEFAULT_CLUSTER_FORMATION_SPACING_M,
    );
    const redOffsets = buildFormationMeterOffsets(
      forceConfig.red.aircraft_count,
      forceConfig.red.formation_type,
      DEFAULT_CLUSTER_FORMATION_SPACING_M,
    );
    clusterFormationOffsetsRef.current = { blue: blueOffsets, red: redOffsets };

    const cursor: ClusterPatrolCursor = {
      fromIndex: 0,
      toIndex: waypoints.length > 1 ? 1 : 0,
      t: 0,
      direction: 1,
    };
    clusterPatrolCursorRef.current = cursor;

    const buildForceAircraftAt = (
      lat: number,
      lon: number,
      heading: number,
      coalition: 'blue' | 'red',
      offsets: Array<{ forwardM: number; rightM: number }>,
      sideConfigs: ClusterAircraftType[],
    ): Aircraft[] => offsets.map((offset, idx) => {
      const config = sideConfigs[idx];
      const airframe = resolveAircraftAirframe({
        model: config?.model,
        aircraft_type: config?.aircraftType,
      });
      const { lat: slotLat, lon: slotLon } = offsetLatLonByMeters(
        lat,
        lon,
        heading,
        offset.forwardM,
        offset.rightM,
      );
      const rad = (heading * Math.PI) / 180;
      const speed = getAirframeCruiseSpeedMps(airframe);
      const vx = speed * Math.sin(rad);
      const vy = speed * Math.cos(rad);
      const baseAlt = SEARCH_PATROL_ALTITUDE_M;
      const formationId = config?.formationId
        || (coalition === 'blue' ? 'blue_a' : 'red_a');
      const formationRole = (config?.formationRole === 'leader' || idx === 0)
        ? 'leader' as const
        : 'wingman' as const;
      return {
        id: config?.id ?? generateAircraftId(coalition === 'blue' ? 'Blue' : 'Red', idx),
        name: config?.name ?? (idx === 0 ? (coalition === 'blue' ? 'Blue-Lead' : 'Red-Lead') : `${coalition === 'blue' ? '蓝方僚机' : '红方僚机'}${idx}`),
        position: { lat: slotLat, lon: slotLon, alt: baseAlt + idx * (airframe === 'rotary_wing' ? 40 : 120) },
        attitude: { heading, pitch: 0, roll: 0 },
        velocity: { speed, vx, vy, vz: 0 },
        coalition,
        type: airframe,
        aircraft_type: airframe,
        status: 'active',
        fuel: 0.9,
        health: 100,
        formationInfo: {
          role: formationRole,
          formation_id: formationId,
        },
        ...(coalition === 'blue'
          ? {
              has_radar: true,
              sensorStatus: {
                radar: {
                  mode: 'search' as const,
                  range: 35000,
                  azimuth: 0,
                  azimuth_fov: 120,
                  elevation_fov: 55,
                  detected_targets: 0,
                },
              },
            }
          : {}),
      };
    });

    const first = waypoints[0];
    const second = waypoints[waypoints.length > 1 ? 1 : 0];
    const initialHeading = estimateBearingDeg(first, second);
    const enemyOriginPoint = waypoints[waypoints.length > 1 ? waypoints.length - 1 : 0];
    const enemyHeading = (initialHeading + 180) % 360;
    const patrolOrigin = first;
    const patrolHeading = initialHeading;
    const enemySpawn = enemyOriginPoint;
    clusterTakeoffOriginRef.current = redFriendly
      ? {
          blue: { lat: enemyOriginPoint.lat, lon: enemyOriginPoint.lon },
          red: { lat: first.lat, lon: first.lon },
        }
      : {
          blue: { lat: first.lat, lon: first.lon },
          red: { lat: enemyOriginPoint.lat, lon: enemyOriginPoint.lon },
        };
    const patrolCoalition: 'blue' | 'red' = redFriendly ? 'red' : 'blue';
    const enemyCoalition: 'blue' | 'red' = redFriendly ? 'blue' : 'red';
    const patrolAircrafts = buildForceAircraftAt(
      patrolOrigin.lat,
      patrolOrigin.lon,
      patrolHeading,
      patrolCoalition,
      patrolCoalition === 'blue' ? blueOffsets : redOffsets,
      patrolCoalition === 'blue' ? blueConfigs : redConfigs,
    );
    const enemyAircrafts = buildForceAircraftAt(
      enemySpawn.lat,
      enemySpawn.lon,
      enemyHeading,
      enemyCoalition,
      enemyCoalition === 'blue' ? blueOffsets : redOffsets,
      enemyCoalition === 'blue' ? blueConfigs : redConfigs,
    );
    if (patrolCoalition === 'blue') {
      clusterBlueLeaderRef.current = { lat: patrolOrigin.lat, lon: patrolOrigin.lon, heading: patrolHeading };
      clusterRedLeaderRef.current = {
        lat: enemySpawn.lat,
        lon: enemySpawn.lon,
        heading: enemyHeading,
        t: 0,
      };
      setClusterAircrafts([...patrolAircrafts, ...enemyAircrafts]);
    } else {
      clusterRedLeaderRef.current = {
        lat: patrolOrigin.lat,
        lon: patrolOrigin.lon,
        heading: patrolHeading,
        t: 0,
      };
      clusterBlueLeaderRef.current = { lat: enemySpawn.lat, lon: enemySpawn.lon, heading: enemyHeading };
      setClusterAircrafts([...enemyAircrafts, ...patrolAircrafts]);
    }

    const dtSec = 0.22;
    clusterPatrolTimerRef.current = window.setInterval(() => {
      if (clusterPausedRef.current) return;
      if (waypoints.length === 1) return;
      const currentList = clusterPatrolAircraftListRef.current;
      const currentBlueConfigs = currentList.filter((aircraft) => aircraft.coalition === 'Blue');
      const currentRedConfigs = currentList.filter((aircraft) => aircraft.coalition === 'Red');
      const blueCruiseSpeed = currentBlueConfigs.length > 0
        ? Math.max(...currentBlueConfigs.map((aircraft) => getAirframeCruiseSpeedMps(aircraft.model ?? aircraft.aircraftType)))
        : 180;
      const redCruiseSpeed = currentRedConfigs.length > 0
        ? Math.max(...currentRedConfigs.map((aircraft) => getAirframeCruiseSpeedMps(aircraft.model ?? aircraft.aircraftType)))
        : 180;
      const patrolCruiseSpeed = patrolCoalition === 'blue' ? blueCruiseSpeed : redCruiseSpeed;
      const enemyCruiseSpeed = enemyCoalition === 'blue' ? blueCruiseSpeed : redCruiseSpeed;
      const patrolConfigs = patrolCoalition === 'blue' ? currentBlueConfigs : currentRedConfigs;
      const enemyConfigs = enemyCoalition === 'blue' ? currentBlueConfigs : currentRedConfigs;
      const patrolOffsets = patrolCoalition === 'blue' ? blueOffsets : redOffsets;
      const enemyOffsets = enemyCoalition === 'blue' ? blueOffsets : redOffsets;
      const runtimeOffsets = clusterFormationOffsetsRef.current;
      const bbox = clusterBboxRef.current;
      const avoidEnabled = true;
      const avoidanceZones = clusterRandomThreatZones;

      const patrolState = clusterPatrolCursorRef.current;
      const patrolFrom = waypoints[patrolState.fromIndex];
      const patrolTo = waypoints[patrolState.toIndex];
      const patrolSegmentMeters = Math.max(1, estimateMetersBetween(patrolFrom, patrolTo));
      const patrolStepT = Math.max(0.01, (patrolCruiseSpeed * dtSec) / patrolSegmentMeters);
      const patrolNextT = Math.min(1, patrolState.t + patrolStepT);
      const patrolLat = patrolFrom.lat + (patrolTo.lat - patrolFrom.lat) * patrolNextT;
      const patrolLon = patrolFrom.lon + (patrolTo.lon - patrolFrom.lon) * patrolNextT;
      const patrolSegmentHeading = estimateBearingDeg(patrolFrom, patrolTo);
      const patrolLeaderRef = patrolCoalition === 'blue' ? clusterBlueLeaderRef : clusterRedLeaderRef;
      const currentPatrolLeader = patrolLeaderRef.current ?? {
        lat: patrolFrom.lat,
        lon: patrolFrom.lon,
        heading: patrolSegmentHeading,
        ...(patrolCoalition === 'red' ? { t: 0 } : {}),
      };
      const patrolPlanned = { lat: patrolLat, lon: patrolLon };
      let patrolNext = avoidEnabled ? applyThreatAvoidance(patrolPlanned, avoidanceZones) : patrolPlanned;
      const patrolBoundaryResult = !skipBboxBoundary && isValidOperationalBbox(bbox)
        ? reverseMovementAtBboxBoundary(
            { lat: currentPatrolLeader.lat, lon: currentPatrolLeader.lon, heading: currentPatrolLeader.heading },
            patrolNext,
            bbox,
          )
        : { lat: patrolNext.lat, lon: patrolNext.lon, reversed: false };
      patrolNext = { lat: patrolBoundaryResult.lat, lon: patrolBoundaryResult.lon };
      if (patrolBoundaryResult.reversed) {
        const state = clusterPatrolCursorRef.current;
        clusterPatrolCursorRef.current = {
          fromIndex: state.toIndex,
          toIndex: state.fromIndex,
          t: Math.max(0, 1 - state.t),
          direction: state.direction === 1 ? -1 : 1,
        };
      }
      const patrolLeaderHeading = estimateBearingDeg(
        { lat: currentPatrolLeader.lat, lon: currentPatrolLeader.lon },
        patrolNext,
      );
      if (patrolCoalition === 'blue') {
        clusterBlueLeaderRef.current = { lat: patrolNext.lat, lon: patrolNext.lon, heading: patrolLeaderHeading };
      } else {
        clusterRedLeaderRef.current = {
          lat: patrolNext.lat,
          lon: patrolNext.lon,
          heading: patrolLeaderHeading,
          t: (currentPatrolLeader as { t?: number }).t ?? 0,
        };
      }
      const updatedPatrol = clampAircraftPositionsToBbox(
        buildForceAircraftAt(
          patrolNext.lat,
          patrolNext.lon,
          patrolLeaderHeading,
          patrolCoalition,
          (patrolCoalition === 'blue' ? runtimeOffsets.blue : runtimeOffsets.red).length > 0
            ? (patrolCoalition === 'blue' ? runtimeOffsets.blue : runtimeOffsets.red)
            : patrolOffsets,
          patrolConfigs.length > 0 ? patrolConfigs : (patrolCoalition === 'blue' ? blueConfigs : redConfigs),
        ),
        !skipBboxBoundary && isValidOperationalBbox(bbox) ? bbox : null,
      );

      const enemyLeaderRef = enemyCoalition === 'blue' ? clusterBlueLeaderRef : clusterRedLeaderRef;
      const enemyLeader = enemyLeaderRef.current ?? {
        lat: enemySpawn.lat,
        lon: enemySpawn.lon,
        heading: enemyHeading,
        t: 0,
      };
      enemyLeader.t = (enemyLeader.t ?? 0) + dtSec;
      const maneuverDelta = clusterEnemyBaselineType === 'maneuver' ? Math.sin(enemyLeader.t * 0.55) * 26 : 0;
      const enemyMoveHeading = (enemyLeader.heading + maneuverDelta + 360) % 360;
      const enemyRad = (enemyMoveHeading * Math.PI) / 180;
      const enemyMeters = enemyCruiseSpeed * dtSec;
      const enemyDelta = metersToLatLonDelta(
        enemyLeader.lat,
        enemyMeters * Math.cos(enemyRad),
        enemyMeters * Math.sin(enemyRad),
      );
      enemyLeader.lat += enemyDelta.dLat;
      enemyLeader.lon += enemyDelta.dLon;
      const enemyBoundaryResult = !skipBboxBoundary && isValidOperationalBbox(bbox)
        ? reverseMovementAtBboxBoundary(
            { lat: enemyLeader.lat - enemyDelta.dLat, lon: enemyLeader.lon - enemyDelta.dLon },
            { lat: enemyLeader.lat, lon: enemyLeader.lon },
            bbox,
          )
        : { lat: enemyLeader.lat, lon: enemyLeader.lon, reversed: false };
      enemyLeader.lat = enemyBoundaryResult.lat;
      enemyLeader.lon = enemyBoundaryResult.lon;
      if (enemyBoundaryResult.reversed) {
        enemyLeader.heading = (enemyMoveHeading + 180) % 360;
      } else {
        enemyLeader.heading = enemyMoveHeading;
      }
      if (enemyCoalition === 'blue') {
        clusterBlueLeaderRef.current = { lat: enemyLeader.lat, lon: enemyLeader.lon, heading: enemyLeader.heading };
      } else {
        clusterRedLeaderRef.current = enemyLeader;
      }
      const updatedEnemy = clampAircraftPositionsToBbox(
        buildForceAircraftAt(
          enemyLeader.lat,
          enemyLeader.lon,
          enemyLeader.heading,
          enemyCoalition,
          (enemyCoalition === 'blue' ? runtimeOffsets.blue : runtimeOffsets.red).length > 0
            ? (enemyCoalition === 'blue' ? runtimeOffsets.blue : runtimeOffsets.red)
            : enemyOffsets,
          enemyConfigs.length > 0 ? enemyConfigs : (enemyCoalition === 'blue' ? blueConfigs : redConfigs),
        ),
        !skipBboxBoundary && isValidOperationalBbox(bbox) ? bbox : null,
      );

      const prevAircrafts = clusterLastAircraftsRef.current;
      const boundedPatrol = !skipBboxBoundary && isValidOperationalBbox(bbox)
        ? constrainClusterAircraftMovementToBbox(updatedPatrol, prevAircrafts, bbox)
        : updatedPatrol;
      const boundedEnemy = !skipBboxBoundary && isValidOperationalBbox(bbox)
        ? constrainClusterAircraftMovementToBbox(updatedEnemy, prevAircrafts, bbox)
        : updatedEnemy;
      const merged = patrolCoalition === 'blue'
        ? [...boundedPatrol, ...boundedEnemy]
        : [...boundedEnemy, ...boundedPatrol];
      clusterLastAircraftsRef.current = merged;
      setClusterAircrafts(merged);

      if (patrolNextT >= 1) {
        const state = clusterPatrolCursorRef.current;
        const direction = state.direction ?? 1;
        const nextFrom = state.toIndex;
        let nextTo = state.toIndex + direction;
        let nextDirection = direction;
        if (nextTo >= waypoints.length) {
          nextTo = waypoints.length - 2;
          nextDirection = -1;
        } else if (nextTo < 0) {
          nextTo = 1;
          nextDirection = 1;
        }
        clusterPatrolCursorRef.current = {
          fromIndex: nextFrom,
          toIndex: Math.max(0, Math.min(waypoints.length - 1, nextTo)),
          t: 0,
          direction: nextDirection,
        };
      } else {
        clusterPatrolCursorRef.current = { ...clusterPatrolCursorRef.current, t: patrolNextT };
      }

    }, dtSec * 1000);
  }, [clusterEnemyBaselineType, clusterPresetMissionType, clusterRandomThreatZones, stopClusterPatrolSimulation]);

  const handleMapPointSelect = useCallback((point: { lat: number; lon: number }) => {
    if (battlefieldMode !== 'cluster') return;
    if (clusterPresetMissionType !== 'cluster_avoidance') return;
    const bbox = clusterBboxRef.current;
    if (!isValidOperationalBbox(bbox)) {
      toast.error('请先用「地图画框」设置作战范围');
      return;
    }
    let pickLat = point.lat;
    let pickLon = point.lon;
    // Map clicks are in display space; expand back to real geographic coords.
    if (CLUSTER_TACTICAL_DISPLAY_SCALE !== 1) {
      const anchor = operationalBboxCenter(bbox);
      const expanded = scalePointFromOperationalCenter(
        pickLat,
        pickLon,
        anchor,
        1 / CLUSTER_TACTICAL_DISPLAY_SCALE,
      );
      pickLat = expanded.lat;
      pickLon = expanded.lon;
    }
    const clamped = clampLatLonToBbox(pickLat, pickLon, bbox);
    const outsideArea = !isPointInOperationalBbox(pickLat, pickLon, bbox);
    if (patrolPointPickingEnabled) {
      const point: PatrolWaypoint = {
        id: `route-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
        lat: clamped.lat,
        lon: clamped.lon,
      };
      const isAvoidancePick = clusterPresetMissionType === 'cluster_avoidance';
      setClusterPatrolRoutePoints((prev) => {
        let next: PatrolWaypoint[];
        if (isAvoidancePick) {
          // 避障：仅起点 + 终点；第三次及以后点击改终点
          if (prev.length === 0) next = annotatePatrolWaypointRoles([point]);
          else if (prev.length === 1) next = annotatePatrolWaypointRoles([prev[0], point]);
          else next = annotatePatrolWaypointRoles([prev[0], point]);
          next = clampToStartGoal(next);
        } else {
          next = annotatePatrolWaypointRoles([...prev, point]);
        }
        if (isAvoidancePick && next.length >= 2) void syncRuntimeAvoidanceRoute(next);
        return next;
      });
      const roleLabel = clusterPatrolRoutePoints.length === 0
        ? '起点'
        : '终点';
      appendClusterLog(
        isAvoidancePick ? '起终点' : '任务航线',
        clusterTaskPhase,
        'accepted',
        outsideArea
          ? `设置${roleLabel}，已吸附到边界`
          : `设置${roleLabel} (${clamped.lat.toFixed(4)}, ${clamped.lon.toFixed(4)})`,
      );
      if (outsideArea) {
        toast(isAvoidancePick ? '起终点已限制在作战范围内' : '巡逻点已限制在作战范围内', { icon: 'ℹ️' });
      }
      if (isAvoidancePick && clusterPatrolRoutePoints.length >= 1) {
        setPatrolPointPickingEnabled(false);
        toast.success('起点与终点已就绪；起飞后算法将规划绕障航路');
      }
      return;
    }
    if (threatPointPickingEnabled) {
      const zone: ThreatZone = {
        id: `cluster-threat-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
        type: 'sam',
        center: { lat: clamped.lat, lon: clamped.lon },
        radius: CLUSTER_DEFAULT_THREAT_ZONE_RADIUS_M,
        threat_level: 0.8,
        coalition: 'red',
      };
      setClusterRandomThreatZones((prev) => {
        const next = [...prev, zone];
        void syncRuntimeAvoidanceThreats(next);
        return next;
      });
      appendClusterLog(
        '威胁区设置',
        clusterTaskPhase,
        'accepted',
        outsideArea
          ? `新增威胁区(${clamped.lat.toFixed(4)}, ${clamped.lon.toFixed(4)})，已吸附到作战范围边界`
          : `新增威胁区(${clamped.lat.toFixed(4)}, ${clamped.lon.toFixed(4)})`,
      );
      if (outsideArea) toast('威胁区已限制在作战范围内', { icon: 'ℹ️' });
    }
  }, [
    appendClusterLog,
    battlefieldMode,
    clusterPatrolRoutePoints.length,
    clusterPresetMissionType,
    clusterTaskPhase,
    patrolPointPickingEnabled,
    syncRuntimeAvoidanceRoute,
    syncRuntimeAvoidanceThreats,
    threatPointPickingEnabled,
  ]);

  const handleTakeoffCluster = useCallback(async () => {
    if (!isValidOperationalBbox(clusterBbox)) {
      toast.error('请先设置作战范围');
      return;
    }
    const isAvoidance = clusterPresetMissionType === 'cluster_avoidance';
    if (isAvoidance && clusterPatrolRoutePoints.length < 2) {
      toast.error('追踪任务请设置起点与终点');
      return;
    }
    if (isAvoidance && clusterRandomThreatZones.length === 0) {
      toast.error('追踪任务请至少设置 1 个威胁区');
      return;
    }
    const friendlyCoalition = resolveFriendlyCoalition(clusterPresetMissionType);
    const friendlyFormationType = friendlyCoalition === 'Red' ? clusterRedFormationType : clusterFormationType;
    const reconciledPlan = reconcileFormationsPlanWithFleet(
      clusterFormationsPlan,
      clusterAircraftList.filter((aircraft) => aircraft.coalition === friendlyCoalition),
      friendlyFormationType,
      friendlyCoalition,
    );
    if (JSON.stringify(reconciledPlan) !== JSON.stringify(clusterFormationsPlan)) {
      setClusterFormationsPlan(reconciledPlan);
    }
    const formationCheck = validateFormationsPlan(reconciledPlan, clusterAircraftList, friendlyCoalition);
    if (!formationCheck.valid) {
      toast.error(formationCheck.issues[0] || '编队配置未完成');
      return;
    }
    // 起飞前兵力数量校验：单方超过渲染上限时直接拦截，避免后端创建成功而页面无法显示。
    const overLimitSide = (['Red', 'Blue'] as const).find(
      (side) => clusterAircraftList.filter((aircraft) => aircraft.coalition === side).length > CLUSTER_FLEET_SIDE_MAX,
    );
    if (overLimitSide) {
      toast.error(`单方无人机数量不能超过 ${CLUSTER_FLEET_SIDE_MAX} 架，请重新配置`);
      return;
    }
    toast.loading(
      clusterPresetMissionType === 'search' ? '正在启动搜索任务…' : '正在启动集群任务…',
      { id: 'cluster-takeoff' },
    );
    const patrolWaypoints = isAvoidance
      ? clampToStartGoal(clusterPatrolRoutePoints)
      : defaultPatrolWaypointsFromBbox(clusterBbox);
    setClusterActionLoading(true);
    setClusterCoverageGridCells([]);
    setClusterOrchestration(null);
    setClusterMissionProgress(null);
    setClusterAvoidanceViz(null);
    const friendlyDefaultType = friendlyFormationType;
    const effectivePlan = reconciledPlan.length > 0
      ? reconciledPlan
      : buildFormationsPlanFromAircraft(
        clusterAircraftList.filter((aircraft) => aircraft.coalition === friendlyCoalition),
        friendlyDefaultType,
      );
    // Keep blue aircraft for avoidance Phase-A dynamic keep-out (do not red-filter).
    const typicalThreatRadiusM = isAvoidance
      ? Math.max(
        CLUSTER_DEFAULT_THREAT_ZONE_RADIUS_M,
        ...clusterRandomThreatZones.map((zone) => Number(zone.radius) || 0),
      )
      : CLUSTER_DEFAULT_THREAT_ZONE_RADIUS_M;
    const syncedAircraftList = syncClusterAircraftListToPatrolWaypoints(
      syncAircraftFormationIds(clusterAircraftList, effectivePlan, friendlyCoalition),
      patrolWaypoints,
      clusterFormationType,
      clusterForceConfig,
      clusterBbox,
      effectivePlan,
      friendlyCoalition,
      isAvoidance
        ? {
          enemyPlacement: 'random',
          // Keep blue clear of start/goal by at least the shared threat footprint.
          enemyClearMarginM: typicalThreatRadiusM + 500,
        }
        : undefined,
    );
    // cluster_avoidance 需要蓝机作为动态态势威胁来源；因此即便蓝机被标记为 real_flight，
    // 也要把其 init_state 发给后端仿真引擎，否则随机起飞位置不会生效。
    const simAircraftList = isAvoidance
      ? syncedAircraftList
      : syncedAircraftList.filter(
          (aircraft) =>
            aircraft.coalition === 'Red' || (aircraft.deploymentMode ?? 'simulation') === 'simulation',
        );
    const takeoffForceConfig: ClusterForceConfig = {
      blue: {
        ...clusterForceConfig.blue,
        aircraft_count: syncedAircraftList.filter((aircraft) => aircraft.coalition === 'Blue').length,
      },
      red: {
        ...clusterForceConfig.red,
        aircraft_count: Math.max(
          1,
          syncedAircraftList.filter((aircraft) => aircraft.coalition === 'Red').length,
        ),
      },
    };
    setClusterAircraftList(syncedAircraftList);
    clusterPatrolAircraftListRef.current = syncedAircraftList;
    try {
      const isSearch = clusterPresetMissionType === 'search';
      const isStrike = clusterPresetMissionType === 'track_strike';
      const simFormationsPlan = buildFormationsPlanFromAircraft(
        simAircraftList.filter((aircraft) => aircraft.coalition === friendlyCoalition),
        friendlyDefaultType,
        effectivePlan,
      );
      const aircraftConfigs = Object.fromEntries(
        simAircraftList.map((aircraft) => [aircraft.id, mapClusterAircraftToConfig(aircraft)]),
      );
      const response = await clusterControlService.createTask({
        formation_type: clusterFormationType,
        formations_plan: simFormationsPlan,
        operational_bbox: {
          min_lat: clusterBbox.minLat,
          min_lon: clusterBbox.minLon,
          max_lat: clusterBbox.maxLat,
          max_lon: clusterBbox.maxLon,
        },
        patrol_waypoints: patrolWaypoints.map((waypoint) => ({ lat: waypoint.lat, lon: waypoint.lon })),
        aircraft_configs: aircraftConfigs,
        force_config: takeoffForceConfig,
        preset_mission_type: clusterPresetMissionType,
        execution_mode: clusterExecutionMode,
        decision_mode: clusterDecisionMode,
        threat_zones: isAvoidance
          ? clusterRandomThreatZones.map((zone) => ({
            id: zone.id,
            lat: zone.center.lat,
            lon: zone.center.lon,
            radius: zone.radius,
            threat_level: zone.threat_level ?? 0.8,
            coalition: zone.coalition ?? 'red',
          }))
          : [],
        auto_avoid_threat_zones: isAvoidance,
        search_route_mode: isSearch || isStrike ? clusterSearchRouteMode : undefined,
        avoidance_path_algorithm: isAvoidance
          ? clusterAvoidancePathAlgorithm
          : undefined,
        strike_tracking_algorithm: isStrike
          ? clusterStrikeTrackingAlgorithm
          : undefined,
        opponent_behavior: isStrike || isAvoidance
          ? clusterOpponentBehavior
          : undefined,
      });
      const nextTaskId = response.task_id ?? null;
      setClusterTaskId(nextTaskId);
      setClusterMissionId(response.mission_id ?? null);
      setClusterTaskState(response.task_state ?? 'running');
      setClusterExecutionStrategy(response.execution_strategy ?? null);
      setClusterTimeScale(response.time_scale ?? 1);
      setClusterPaused(response.task_state === 'paused');
      setClusterSimTime(0);
      setClusterSimStep(0);
      setClusterWsConnected(false);
      setClusterMissiles([]);
      setClusterRealtimeThreatZones([]);
      setClusterRealtimeEvents([]);
      setClusterCommLinks([]);
      setClusterCommMessages([]);
      setClusterCapabilities({});
      setClusterDetectedTargetIds([]);
      const nextPhase = response.task_phase ?? 'takeoff';
      setClusterSubFormations(simFormationsPlan.map((group) => ({
        sub_id: group.formation_id,
        formation_type: group.formation_type,
        member_ids: group.member_ids,
        leader_id: group.leader_id,
      })));
      setClusterTaskPhase(nextPhase);
      setClusterRuntimePatrolWaypoints(patrolWaypoints);
      setClusterPatrolActiveIndex(0);
      if (response.accepted === false) {
        setClusterTaskState('failed');
        appendClusterLog('起飞', nextPhase, 'failed', response.message || '起飞任务创建失败');
        toast.error(response.message || 'JSBSim 仿真启动失败，请查看日志后重试', { id: 'cluster-takeoff' });
      } else {
        appendClusterLog('起飞', nextPhase, 'accepted', response.message || `任务已受理，编队类型: ${clusterFormationType}`);
        s.setDisplay({ showBboxBorder: true });
        toast.success(
          isAvoidance ? '追踪任务已启动' : isStrike ? '对抗打击已启动' : '搜索任务已启动',
          { id: 'cluster-takeoff' },
        );
        initClusterGanttRows(syncedAircraftList);
        setClusterAircrafts(
          clusterAircraftListToMapAircraft(
            syncedAircraftList,
            patrolWaypoints,
            clusterFormationType,
            takeoffForceConfig,
            isRedFriendlyClusterPreset(clusterPresetMissionType) ? 'Red' : 'Blue',
          ),
        );
        if (isRedFriendlyClusterPreset(clusterPresetMissionType)) {
          setClusterBboxFocusKey((prev) => prev + 1);
        }
      }
      if (nextTaskId) {
        const logs = await clusterControlService.getLogs(nextTaskId, 50);
        appendClusterServerLogs(logs);
      }
    } catch (error: any) {
      setClusterMissionId(null);
      setClusterCoverageGridCells([]);
    setClusterOrchestration(null);
      setClusterMissionProgress(null);
      setClusterAvoidanceViz(null);
      if (isPresetFleetClusterMission(clusterPresetMissionType)) {
        setClusterTaskPhase('idle');
        setClusterTaskState('failed');
        appendClusterLog('起飞', 'idle', 'failed', '集群任务需要后端 SessionRunner，请启动 gui/backend');
        toast.error(formatApiErrorDetail(error, '集群仿真需启动 gui/backend（LAG_USE_SESSION_RUNNER=1）'), { id: 'cluster-takeoff' });
        return;
      }
      setClusterTaskPhase('takeoff');
      setClusterTaskState('failed');
      setClusterRuntimePatrolWaypoints(patrolWaypoints);
      setClusterPatrolActiveIndex(0);
      s.setDisplay({ showBboxBorder: true });
      appendClusterLog('起飞', 'takeoff', 'accepted', `后端未接入，采用本地流程：${clusterFormationType}编队开始巡逻`);
      initClusterGanttRows(syncedAircraftList);
      startClusterPatrolSimulation(patrolWaypoints, clusterFormationType, clusterForceConfig, syncedAircraftList);
      window.setTimeout(() => {
        setClusterTaskPhase('patrol');
        appendClusterLog('巡逻', 'patrol', 'executing', '编队沿作战范围自动生成航线执行巡逻');
      }, 300);
      toast.error(formatApiErrorDetail(error, '集群控制接口暂不可用，已切换本地演示流程'), { id: 'cluster-takeoff' });
    } finally {
      setClusterActionLoading(false);
    }
  }, [appendClusterLog, appendClusterServerLogs, clusterAircraftList, clusterAvoidancePathAlgorithm, clusterBbox, clusterDecisionMode, clusterExecutionMode, clusterForceConfig, clusterFormationType, clusterFormationsPlan, clusterOpponentBehavior, clusterPatrolRoutePoints, clusterPresetMissionType, clusterRandomThreatZones, clusterRedFormationType, clusterSearchRouteMode, clusterStrikeTrackingAlgorithm, initClusterGanttRows, s.setDisplay, startClusterPatrolSimulation]);

  const executeClusterAction = useCallback(async (
    action: string,
    fallbackPhase: ClusterTaskPhase,
    serviceCall: (taskId: number) => Promise<ClusterCommandResponse>,
    fallbackMessage: string,
  ) => {
    if (!clusterTaskId) {
      appendClusterLog(action, fallbackPhase, 'failed', '请先起飞创建任务');
      toast.error('请先起飞创建集群任务');
      return;
    }
    setClusterActionLoading(true);
    try {
      const response = await serviceCall(clusterTaskId);
      if (response.mission_id) {
        setClusterMissionId(response.mission_id);
      }
      const nextPhase = response.task_phase ?? fallbackPhase;
      setClusterTaskPhase(nextPhase);
      if (response.task_state) {
        setClusterTaskState(response.task_state);
      }
      if (response.execution_strategy) {
        setClusterExecutionStrategy(response.execution_strategy);
      }
      if (response.preset_mission_type) {
        setClusterPresetMissionType(response.preset_mission_type);
      }
      if (response.decision_mode) {
        setClusterDecisionMode(response.decision_mode);
      }
      if (response.pending_command_id) {
        try {
          const pending = await clusterControlService.getPendingCommands(clusterTaskId);
          setClusterPendingCommands(pending);
        } catch {
          // ignore polling errors
        }
      }
      if (typeof response.time_scale === 'number' && Number.isFinite(response.time_scale)) {
        setClusterTimeScale(response.time_scale);
      }
      setClusterPaused(response.task_state === 'paused');
      if (response.accepted === false) {
        appendClusterLog(action, nextPhase, 'failed', response.message || `${action}执行失败`);
        toast.error(response.message || `${action}执行失败`);
      } else {
        appendClusterLog(action, nextPhase, 'executing', response.message || fallbackMessage);
        if (action === '编队变换') {
          toast.success(response.message || fallbackMessage);
        }
      }
      const logs = await clusterControlService.getLogs(clusterTaskId, 50);
      appendClusterServerLogs(logs);
    } catch (error: any) {
      setClusterTaskPhase(fallbackPhase);
      setClusterTaskState('running');
      appendClusterLog(action, fallbackPhase, 'executing', `${fallbackMessage}（本地演示）`);
      toast.error(formatApiErrorDetail(error, '集群控制接口暂不可用，已使用本地演示流程'));
      if (action === '返航') {
        window.setTimeout(() => {
          setClusterTaskPhase('completed');
          setClusterTaskState('completed');
          appendClusterLog('任务完成', 'completed', 'completed', '编队已返航并完成任务');
        }, 500);
      }
    } finally {
      setClusterActionLoading(false);
    }
  }, [appendClusterLog, appendClusterServerLogs, clusterTaskId]);

  const handleClusterPauseResume = useCallback(async () => {
    if (!clusterTaskId) {
      if (clusterTaskPhase === 'idle') {
        toast.error('请先起飞创建集群任务');
        return;
      }
      const nextPaused = !clusterPaused;
      setClusterPaused(nextPaused);
      appendClusterLog(
        nextPaused ? '暂停' : '继续',
        clusterTaskPhase,
        'executing',
        nextPaused ? '本地演示已暂停' : '本地演示已继续',
      );
      return;
    }
    setClusterActionLoading(true);
    try {
      const response = clusterPaused
        ? await clusterControlService.resumeTask(clusterTaskId)
        : await clusterControlService.pauseTask(clusterTaskId);
      if (response.task_state) {
        setClusterTaskState(response.task_state);
        setClusterPaused(response.task_state === 'paused');
      }
      if (typeof response.time_scale === 'number' && Number.isFinite(response.time_scale)) {
        setClusterTimeScale(response.time_scale);
      }
      if (response.execution_strategy) {
        setClusterExecutionStrategy(response.execution_strategy);
      }
      const nextPhase = response.task_phase ?? clusterTaskPhase;
      setClusterTaskPhase(nextPhase);
      appendClusterLog(clusterPaused ? '继续' : '暂停', nextPhase, response.accepted ? 'executing' : 'failed', response.message || (clusterPaused ? '任务已继续' : '任务已暂停'));
      const logs = await clusterControlService.getLogs(clusterTaskId, 50);
      appendClusterServerLogs(logs);
    } catch (error: any) {
      toast.error(formatApiErrorDetail(error, '时间控制接口暂不可用'));
    } finally {
      setClusterActionLoading(false);
    }
  }, [appendClusterLog, appendClusterServerLogs, clusterPaused, clusterTaskId, clusterTaskPhase]);

  const handleClusterSpeedChange = useCallback(async (nextSpeed: number) => {
    if (!clusterTaskId) {
      toast.error('请先起飞创建集群任务');
      return;
    }
    setClusterActionLoading(true);
    try {
      const response = await clusterControlService.setTimeScale(clusterTaskId, nextSpeed);
      if (response.task_state) {
        setClusterTaskState(response.task_state);
        setClusterPaused(response.task_state === 'paused');
      }
      if (typeof response.time_scale === 'number' && Number.isFinite(response.time_scale)) {
        setClusterTimeScale(response.time_scale);
      } else {
        setClusterTimeScale(nextSpeed);
      }
      if (response.execution_strategy) {
        setClusterExecutionStrategy(response.execution_strategy);
      }
      const nextPhase = response.task_phase ?? clusterTaskPhase;
      setClusterTaskPhase(nextPhase);
      appendClusterLog('倍速', nextPhase, response.accepted ? 'accepted' : 'failed', response.message || `任务倍速已设置为 ${nextSpeed}x`);
      const logs = await clusterControlService.getLogs(clusterTaskId, 50);
      appendClusterServerLogs(logs);
    } catch (error: any) {
      toast.error(formatApiErrorDetail(error, '时间控制接口暂不可用'));
    } finally {
      setClusterActionLoading(false);
    }
  }, [appendClusterLog, appendClusterServerLogs, clusterTaskId, clusterTaskPhase]);

  const resetClusterControlSession = useCallback(() => {
    stopClusterPatrolSimulation();
    clusterLogWsRef.current?.disconnect();
    clusterLogWsRef.current = null;
    clusterBattlefieldWsRef.current?.disconnect();
    clusterBattlefieldWsRef.current = null;
    clusterLastWsStepRef.current = -1;
    clusterLastAircraftsRef.current = [];
    clusterAircraftLastSeenRef.current.clear();
    clusterRedStatusRef.current.clear();
    clusterGanttFleetKeyRef.current = '';
    setClusterTaskId(null);
    setClusterMissionId(null);
    setClusterTaskPhase('idle');
    setClusterTaskState('created');
    setClusterPaused(false);
    setClusterSimTime(0);
    setClusterSimStep(0);
    setClusterTimeScale(1);
    setClusterExecutionStrategy(null);
    setClusterWsConnected(false);
    setClusterAircrafts([]);
    setClusterMissiles([]);
    setClusterRealtimeThreatZones([]);
    setClusterRealtimeEvents([]);
    setClusterCommLinks([]);
    setClusterCommMessages([]);
    setClusterCapabilities({});
    setClusterDetectedTargetIds([]);
    setClusterSubFormations([]);
    setClusterAircraftGantt([]);
    setClusterGanttRows([]);
    setClusterGanttOpen(false);
    setClusterRuntimePatrolWaypoints([]);
    setClusterPatrolActiveIndex(0);
    setClusterCoverageGridCells([]);
    setClusterOrchestration(null);
    setClusterMissionProgress(null);
    setClusterAvoidanceViz(null);
  }, [stopClusterPatrolSimulation]);

  const handleClusterEndControl = useCallback(async () => {
    const hasActiveSession = clusterTaskId !== null || clusterTaskPhase !== 'idle';
    if (!hasActiveSession) {
      toast.error('当前没有进行中的集群控制任务');
      return;
    }
    if (!window.confirm('确定结束集群控制吗？当前任务将被终止。')) {
      return;
    }
    setClusterActionLoading(true);
    try {
      if (clusterTaskId) {
        const response = await clusterControlService.stopTask(clusterTaskId);
        appendClusterLog(
          '结束控制',
          response.task_phase ?? clusterTaskPhase,
          response.accepted ? 'cancelled' : 'failed',
          response.message || '集群控制已结束',
        );
        const logs = await clusterControlService.getLogs(clusterTaskId, 50);
        appendClusterServerLogs(logs);
      } else {
        appendClusterLog('结束控制', clusterTaskPhase, 'cancelled', '本地演示控制已结束');
      }
      resetClusterControlSession();
      toast.success('集群控制已结束');
    } catch (error: any) {
      resetClusterControlSession();
      toast.error(formatApiErrorDetail(error, '结束控制接口暂不可用，已停止本地演示'));
    } finally {
      setClusterActionLoading(false);
    }
  }, [
    appendClusterLog,
    appendClusterServerLogs,
    clusterTaskId,
    clusterTaskPhase,
    resetClusterControlSession,
  ]);

  // Refresh / close tab should terminate the live cluster task as cancelled.
  useEffect(() => {
    const onPageHide = () => {
      const taskId = clusterTaskIdRef.current;
      if (!taskId) return;
      const token = localStorage.getItem('access_token') || localStorage.getItem('token');
      try {
        void fetch(`${API_BASE_URL}/api/v1/cluster/tasks/${taskId}/stop`, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            ...(token ? { Authorization: `Bearer ${token}` } : {}),
          },
          keepalive: true,
        });
      } catch {
        // ignore unload failures
      }
    };
    window.addEventListener('pagehide', onPageHide);
    return () => window.removeEventListener('pagehide', onPageHide);
  }, []);

  const handleClusterFormationChange = useCallback(async (
    typeOverride?: string,
    formationIdOverride?: string | null,
  ) => {
    const friendlyCoalition = resolveFriendlyCoalition(clusterPresetMissionType);
    const defaultFormationType = friendlyCoalition === 'Red'
      ? clusterRedFormationType
      : clusterFormationType;
    const nextType = typeOverride ?? defaultFormationType;
    const targetFormationId = formationIdOverride ?? undefined;
    if (typeOverride && friendlyCoalition === 'Red' && typeOverride !== clusterRedFormationType) {
      setClusterRedFormationType(typeOverride);
    } else if (typeOverride && friendlyCoalition === 'Blue' && typeOverride !== clusterFormationType) {
      setClusterFormationType(typeOverride);
    }
    if (clusterForceConfig.blue.aircraft_count <= 1 && clusterForceConfig.red.aircraft_count <= 1) {
      toast('当前红蓝双方都仅 1 架飞机，编队变换无明显可视效果');
    }
    const friendlyCount = friendlyCoalition === 'Red'
      ? clusterForceConfig.red.aircraft_count
      : clusterForceConfig.blue.aircraft_count;
    const nextFriendlyOffsets = buildFormationMeterOffsets(
      friendlyCount,
      nextType,
      DEFAULT_CLUSTER_FORMATION_SPACING_M,
    );
    clusterFormationOffsetsRef.current = friendlyCoalition === 'Red'
      ? { blue: clusterFormationOffsetsRef.current.blue, red: nextFriendlyOffsets }
      : { blue: nextFriendlyOffsets, red: clusterFormationOffsetsRef.current.red };
    setClusterForceConfig((prev) => (
      friendlyCoalition === 'Red'
        ? { ...prev, red: { ...prev.red, formation_type: nextType } }
        : { ...prev, blue: { ...prev.blue, formation_type: nextType } }
    ));
    if (!clusterWsConnected) {
      setClusterAircrafts((prev) => {
        if (prev.length === 0) return prev;
        const layoutByCoalition = (
          items: Aircraft[],
          offsets: Array<{ forwardM: number; rightM: number }>,
        ): Aircraft[] => {
          if (items.length === 0) return [];
          const leader = items[0];
          const heading = Number(leader.attitude?.heading ?? 0);
          const speed = Number(leader.velocity?.speed ?? 230);
          const rad = (heading * Math.PI) / 180;
          const vx = speed * Math.sin(rad);
          const vy = speed * Math.cos(rad);
          return items.map((item, idx) => {
            const offset = offsets[idx] ?? { forwardM: 0, rightM: 0 };
            const { lat, lon } = offsetLatLonByMeters(
              leader.position.lat,
              leader.position.lon,
              heading,
              offset.forwardM,
              offset.rightM,
            );
            return {
              ...item,
              position: { ...item.position, lat, lon },
              attitude: { ...item.attitude, heading },
              velocity: { ...item.velocity, speed, vx, vy, vz: 0 },
            };
          });
        };

        const blues = prev.filter((item) => item.coalition === 'blue');
        const reds = prev.filter((item) => item.coalition === 'red');
        if (friendlyCoalition === 'Red') {
          return [...blues, ...layoutByCoalition(reds, nextFriendlyOffsets)];
        }
        return [...layoutByCoalition(blues, nextFriendlyOffsets), ...reds];
      });
    }

    await executeClusterAction(
      '编队变换',
      'patrol',
      (taskId) => clusterControlService.changeFormation(
        taskId,
        nextType,
        targetFormationId,
      ),
      targetFormationId
        ? `编队 ${targetFormationId} 已切换为 ${FORMATION_TYPE_LABELS[nextType] ?? nextType}`
        : `已切换为 ${FORMATION_TYPE_LABELS[nextType] ?? nextType} 编队`,
    );
  }, [
    clusterForceConfig.blue.aircraft_count,
    clusterForceConfig.red.aircraft_count,
    clusterFormationType,
    clusterPresetMissionType,
    clusterRedFormationType,
    clusterWsConnected,
    executeClusterAction,
  ]);

  const handleApprovePendingCommand = useCallback(async (commandId: string) => {
    if (!clusterTaskId) return;
    setClusterActionLoading(true);
    try {
      const response = await clusterControlService.approveCommand(clusterTaskId, commandId);
      appendClusterLog('批准指令', response.task_phase ?? clusterTaskPhase, response.accepted ? 'executing' : 'failed', response.message || '指令已批准');
      const pending = await clusterControlService.getPendingCommands(clusterTaskId);
      setClusterPendingCommands(pending);
    } catch (error: any) {
      toast.error(formatApiErrorDetail(error, '批准指令失败'));
    } finally {
      setClusterActionLoading(false);
    }
  }, [appendClusterLog, clusterTaskId, clusterTaskPhase]);

  const handleRejectPendingCommand = useCallback(async (commandId: string) => {
    if (!clusterTaskId) return;
    setClusterActionLoading(true);
    try {
      const response = await clusterControlService.rejectCommand(clusterTaskId, commandId);
      appendClusterLog('拒绝指令', response.task_phase ?? clusterTaskPhase, response.accepted ? 'cancelled' : 'failed', response.message || '指令已拒绝');
      const pending = await clusterControlService.getPendingCommands(clusterTaskId);
      setClusterPendingCommands(pending);
    } catch (error: any) {
      toast.error(formatApiErrorDetail(error, '拒绝指令失败'));
    } finally {
      setClusterActionLoading(false);
    }
  }, [appendClusterLog, clusterTaskId, clusterTaskPhase]);

  const handleApproveRouteReplan = useCallback(async () => {
    if (!clusterTaskId) return;
    setClusterActionLoading(true);
    try {
      const response = await clusterControlService.approveRouteReplan(clusterTaskId);
      setClusterRouteReplanPending(null);
      appendClusterLog('航路重规划', response.task_phase ?? clusterTaskPhase, 'executing', response.message || '航路重规划已批准');
    } catch (error: any) {
      toast.error(formatApiErrorDetail(error, '批准航路重规划失败'));
    } finally {
      setClusterActionLoading(false);
    }
  }, [appendClusterLog, clusterTaskId, clusterTaskPhase]);

  const handleRejectRouteReplan = useCallback(async () => {
    if (!clusterTaskId) return;
    setClusterActionLoading(true);
    try {
      const response = await clusterControlService.rejectRouteReplan(clusterTaskId);
      setClusterRouteReplanPending(null);
      appendClusterLog('航路重规划', response.task_phase ?? clusterTaskPhase, 'cancelled', response.message || '航路重规划已拒绝');
    } catch (error: any) {
      toast.error(formatApiErrorDetail(error, '拒绝航路重规划失败'));
    } finally {
      setClusterActionLoading(false);
    }
  }, [appendClusterLog, clusterTaskId, clusterTaskPhase]);

  const handleApproveRestrike = useCallback(async () => {
    if (!clusterTaskId) return;
    setClusterActionLoading(true);
    try {
      const response = await clusterControlService.approveRestrike(clusterTaskId);
      setClusterRestrikePending(false);
      appendClusterLog('二次打击', response.task_phase ?? clusterTaskPhase, 'executing', response.message || '二次打击已批准');
    } catch (error: any) {
      toast.error(formatApiErrorDetail(error, '批准二次打击失败'));
    } finally {
      setClusterActionLoading(false);
    }
  }, [appendClusterLog, clusterTaskId, clusterTaskPhase]);

  const handleInjectCommLoss = useCallback(async (agentUid?: string) => {
    if (!clusterTaskId) {
      toast.error('请先开始集群任务');
      return;
    }
    const uid = typeof agentUid === 'string' && agentUid.trim() ? agentUid.trim() : undefined;
    setClusterActionLoading(true);
    try {
      const response = await clusterControlService.injectCommLoss(clusterTaskId, uid);
      appendClusterLog(
        '单节点损坏',
        response.task_phase ?? clusterTaskPhase,
        'executing',
        response.message || '已注入单节点损坏：该机返航，其余自动补位',
      );
      toast.success(response.message || '已注入单节点损坏');
    } catch (error: any) {
      toast.error(formatApiErrorDetail(error, '注入单节点损坏失败'));
    } finally {
      setClusterActionLoading(false);
    }
  }, [appendClusterLog, clusterTaskId, clusterTaskPhase]);

  const handleFleetCommLoss = useCallback(async () => {
    if (!clusterTaskId) {
      toast.error('请先开始集群任务');
      return;
    }
    setClusterActionLoading(true);
    try {
      const response = await clusterControlService.rtb(clusterTaskId);
      setClusterTaskPhase(response.task_phase ?? 'rtb');
      if (response.task_state) {
        setClusterTaskState(response.task_state);
      }
      appendClusterLog(
        '通信中断',
        response.task_phase ?? 'rtb',
        'executing',
        response.message || '通信中断：飞机全体返航',
      );
      toast.success(response.message || '通信中断：飞机全体返航');
    } catch (error: any) {
      toast.error(formatApiErrorDetail(error, '通信中断返航失败'));
    } finally {
      setClusterActionLoading(false);
    }
  }, [appendClusterLog, clusterTaskId]);

  const handleApplySearchArea = useCallback(async () => {
    if (!clusterTaskId) {
      toast.error('请先开始搜索任务');
      return;
    }
    if (!isValidOperationalBbox(clusterBbox)) {
      toast.error('请先设置作战范围');
      return;
    }
    const centerLon = (clusterBbox.minLon + clusterBbox.maxLon) / 2;
    const centerLat = (clusterBbox.minLat + clusterBbox.maxLat) / 2;
    const latMid = centerLat;
    const widthKm = Math.abs(clusterBbox.maxLon - clusterBbox.minLon) * 111.0 * Math.max(Math.cos((latMid * Math.PI) / 180), 0.2);
    const heightKm = Math.abs(clusterBbox.maxLat - clusterBbox.minLat) * 111.0;
    setClusterActionLoading(true);
    try {
      const result = await clusterControlService.searchOverride(clusterTaskId, 'set_search_area', {
        center: [centerLon, centerLat],
        width_km: Math.max(widthKm, 1),
        height_km: Math.max(heightKm, 1),
      });
      if (result.ok === false) {
        toast.error('应用搜索区失败');
        return;
      }
      appendClusterLog('人工 override', clusterTaskPhase, 'completed', 'H1 搜索区已生效');
      toast.success('搜索区已应用');
    } catch (error: any) {
      toast.error(formatApiErrorDetail(error, '应用搜索区失败'));
    } finally {
      setClusterActionLoading(false);
    }
  }, [appendClusterLog, clusterBbox, clusterTaskId, clusterTaskPhase]);

  const handleApplySearchRouteMode = useCallback(async (mode: ClusterSearchRouteMode) => {
    if (!clusterTaskId) {
      setClusterSearchRouteMode(mode);
      return;
    }
    setClusterActionLoading(true);
    try {
      const result = await clusterControlService.searchOverride(clusterTaskId, 'set_route_mode', {
        route_mode: mode,
      });
      if (result.ok === false) {
        toast.error('切换航迹模式失败');
        return;
      }
      setClusterSearchRouteMode(mode);
      appendClusterLog('航迹规划', clusterTaskPhase, 'completed', `已切换为 ${mode}`);
      toast.success('航迹模式已更新');
    } catch (error: any) {
      toast.error(formatApiErrorDetail(error, '切换航迹模式失败'));
    } finally {
      setClusterActionLoading(false);
    }
  }, [appendClusterLog, clusterTaskId, clusterTaskPhase]);

  const refreshClusterSubFormations = useCallback(async () => {
    if (!clusterTaskId) return [];
    const subs = await clusterControlService.getSubFormations(clusterTaskId);
    setClusterSubFormations(subs);
    const plan = subFormationsToPlan(subs);
    setClusterFormationsPlan(plan);
    setClusterAircraftList((prev) => syncAircraftFormationIds(prev, plan, resolveFriendlyCoalition(clusterPresetMissionType)));
    return subs;
  }, [clusterPresetMissionType, clusterTaskId]);

  const handleClusterExtractFormation = useCallback(async (payload: ClusterFormationExtractRequest) => {
    if (!clusterTaskId) {
      toast.error('请先起飞创建集群任务');
      return;
    }
    setClusterActionLoading(true);
    try {
      const response = await clusterControlService.extractFormation(clusterTaskId, payload);
      if (response.execution_strategy) {
        setClusterExecutionStrategy(response.execution_strategy);
      }
      appendClusterLog('编队拆分', clusterTaskPhase, response.accepted ? 'completed' : 'failed', response.message || '编队拆分完成');
      await refreshClusterSubFormations();
      toast.success(response.message || '编队拆分完成');
    } catch (error: any) {
      appendClusterLog('编队拆分', clusterTaskPhase, 'failed', formatApiErrorDetail(error, '编队拆分失败'));
      toast.error(formatApiErrorDetail(error, '编队拆分失败'));
    } finally {
      setClusterActionLoading(false);
    }
  }, [appendClusterLog, clusterTaskId, clusterTaskPhase, refreshClusterSubFormations]);

  const handleApplyClusterScalePreset = useCallback(() => {
    setClusterAircraftList(buildClusterScalePreset(clusterBbox));
    toast.success(`已加载 ${CLUSTER_MAX_SIM_UAV} 架仿真 + ${CLUSTER_MAX_REAL_UAV} 架实飞预设`);
  }, [clusterBbox]);

  const visibleRecognitionWindows = useMemo(
    () => clusterRecognitionWindows.filter((w) => !clusterDismissedVideoWindows.includes(w.window_id)),
    [clusterDismissedVideoWindows, clusterRecognitionWindows],
  );

  const activeRecognitionWindows = useMemo(() => {
    if (battlefieldMode !== 'cluster') return [];
    if (clusterDetectionInfo?.recognition_enabled === false) return [];
    return visibleRecognitionWindows;
  }, [battlefieldMode, clusterDetectionInfo?.recognition_enabled, visibleRecognitionWindows]);

  // 识别窗口头部展示的累计识别数，与任务进度条的「识别 X/Y」保持一致
  const recognizedTotalSummary = useMemo(() => {
    const p = clusterMissionProgress;
    if (!p) return null;
    const identified = p.targets_identified ?? p.strike?.targets_identified;
    if (typeof identified !== 'number') return null;
    const required = p.targets_required ?? p.strike?.targets_required;
    return {
      identified,
      required: typeof required === 'number' ? required : undefined,
    };
  }, [clusterMissionProgress]);

  // 识别窗改为本地视频回放，不再为 PiP 强制挂载隐藏 3D 场景
  const showBattlefield3D = s.viewMode === '3d';

  const handleClusterMergeFormations = useCallback(async (payload: ClusterFormationMergeRequest) => {
    if (!clusterTaskId) {
      toast.error('请先起飞创建集群任务');
      return;
    }
    setClusterActionLoading(true);
    try {
      const response = await clusterControlService.mergeFormations(clusterTaskId, payload);
      if (response.execution_strategy) {
        setClusterExecutionStrategy(response.execution_strategy);
      }
      setClusterFormationType(payload.formation_type);
      appendClusterLog('编队合并', clusterTaskPhase, response.accepted ? 'completed' : 'failed', response.message || '编队合并完成');
      await refreshClusterSubFormations();
      toast.success(response.message || '编队合并完成');
    } catch (error: any) {
      appendClusterLog('编队合并', clusterTaskPhase, 'failed', formatApiErrorDetail(error, '编队合并失败'));
      toast.error(formatApiErrorDetail(error, '编队合并失败'));
    } finally {
      setClusterActionLoading(false);
    }
  }, [appendClusterLog, clusterTaskId, clusterTaskPhase, refreshClusterSubFormations]);

  useEffect(() => {
    if (!clusterTaskId) {
      clusterLogWsRef.current?.disconnect();
      clusterLogWsRef.current = null;
      return;
    }

    const ws = new ClusterLogWebSocket(clusterTaskId);
    clusterLogWsRef.current = ws;
    ws.connect(
      (log) => {
        appendClusterServerLogs([{
          id: log.id,
          task_id: log.task_id,
          timestamp: log.timestamp,
          phase: log.phase as ClusterTaskPhase,
          action: log.action,
          status: log.status as ClusterLogStatus,
          message: log.message,
          reason: log.reason ?? null,
          correlation_id: log.correlation_id ?? null,
        }]);
      },
      () => undefined,
      () => undefined,
    );

    return () => {
      ws.disconnect();
      if (clusterLogWsRef.current === ws) {
        clusterLogWsRef.current = null;
      }
    };
  }, [appendClusterServerLogs, clusterTaskId]);

  useEffect(() => () => {
    stopClusterPatrolSimulation();
  }, [stopClusterPatrolSimulation]);

  const loadScenarioFiles = useCallback(async () => {
    setScenariosLoading(true);
    try {
      const files = await scenarioService.getScenarioFiles();
      setScenarioFiles(files);
      if (!scenarioTouched && files.length > 0) {
        const resolvedCurrentScenario = resolveScenarioPath(files, recentScenarioPath);
        if (resolvedCurrentScenario) {
          if (resolvedCurrentScenario !== recentScenarioPath) {
            setRecentScenarioPath(resolvedCurrentScenario);
          }
        } else if (!recentScenarioPath) {
          setRecentScenarioPath(files[0].path);
        }
      }
    } catch (error) {
      console.warn('Failed to load scenario files:', error);
      if (battlefieldMode === 'simulation') {
        toast.error('加载场景列表失败');
      }
    } finally {
      setScenariosLoading(false);
    }
  }, [battlefieldMode, recentScenarioPath, scenarioTouched]);

  const loadTrainingTasks = useCallback(async () => {
    setTasksLoading(true);
    try {
      const { items } = await trainingService.getTasks({ page: 1, size: 200 });
      const candidateTasks = items.filter((task) => (
        task.current_episode > 0
        || task.status === 'completed'
        || task.status === 'running'
        || task.status === 'paused'
      ));
      setTrainingTasks(candidateTasks);
    } catch (error) {
      console.warn('Failed to load training tasks:', error);
      if (battlefieldMode === 'simulation') {
        toast.error('加载训练任务失败');
      }
    } finally {
      setTasksLoading(false);
    }
  }, [battlefieldMode]);

  const loadCheckpointOptions = useCallback(async (nextTaskId: number) => {
    const matchedTask = trainingTasks.find((task) => task.id === nextTaskId);
    if (!matchedTask) {
      setCheckpointOptions([]);
      return;
    }

    setCheckpointsLoading(true);
    try {
      const checkpoints = await trainingService.getCheckpoints(nextTaskId);
      setCheckpointOptions(buildRecommendedCheckpointOptions(matchedTask, checkpoints));
    } catch (error) {
      console.error('Failed to load checkpoints:', error);
      setCheckpointOptions([]);
      toast.error('加载训练权重失败');
    } finally {
      setCheckpointsLoading(false);
    }
  }, [trainingTasks]);

  useEffect(() => {
    let cancelled = false;
    if (!taskId || taskId <= 0) return () => void (cancelled = true);
    void trainingService.getTask(taskId).then((task) => {
      if (cancelled) return;
      const taskScenario = typeof task.config?.scenario_name === 'string' ? task.config.scenario_name : null;
      if (taskScenario && !scenarioTouched) setAutoScenarioCandidate(taskScenario);
    }).catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [scenarioTouched, taskId]);

  useEffect(() => {
    if (scenarioTouched) return;
    if (!selectedTrainingTask || typeof selectedTrainingTask.config?.scenario_name !== 'string') return;
    setAutoScenarioCandidate(selectedTrainingTask.config.scenario_name);
  }, [scenarioTouched, selectedTrainingTask]);

  useEffect(() => {
    if (scenarioTouched || scenarioFiles.length === 0 || !autoScenarioCandidate) return;
    const resolvedScenario = resolveScenarioPath(scenarioFiles, autoScenarioCandidate);
    if (!resolvedScenario || resolvedScenario === recentScenarioPath) return;
    setRecentScenarioPath(resolvedScenario);
  }, [autoScenarioCandidate, recentScenarioPath, scenarioFiles, scenarioTouched]);

  useEffect(() => {
    if (battlefieldMode !== 'simulation') return;
    void loadScenarioFiles();
    void loadTrainingTasks();
  }, [battlefieldMode, loadScenarioFiles, loadTrainingTasks]);

  useEffect(() => {
    if (restoredRenderRef.current) return;
    restoredRenderRef.current = true;

    let cancelled = false;
    const restoreRenderState = async () => {
      try {
        const savedRenderRaw = sessionStorage.getItem(ACTIVE_RENDER_STORAGE_KEY);
        const savedStatusRaw = sessionStorage.getItem(ACTIVE_RENDER_STATUS_STORAGE_KEY);
        if (!savedRenderRaw) return;

        const savedRender = JSON.parse(savedRenderRaw) as ActiveRenderState;
        const savedStatus = savedStatusRaw ? (JSON.parse(savedStatusRaw) as RenderStatus) : null;
        if (!savedRender?.renderId) {
          clearStoredRenderState();
          return;
        }

        const normalizedRender: ActiveRenderState = {
          ...savedRender,
          scope: savedRender.scope ?? (typeof savedRender.taskId === 'number' ? 'task' : 'direct'),
        };

        const wasRunning = savedStatus?.status === 'pending' || savedStatus?.status === 'running';
        if (!wasRunning) {
          clearStoredRenderState();
          return;
        }

        const latestStatus = normalizedRender.scope === 'direct'
          ? await trainingService.getDirectEvalRenderStatus(normalizedRender.renderId)
          : await trainingService.getEvalRenderStatus(normalizedRender.taskId as number, normalizedRender.renderId);
        if (cancelled) return;

        const latestActiveRender: ActiveRenderState = {
          ...normalizedRender,
          streamTaskId: latestStatus.stream_task_id ?? normalizedRender.streamTaskId ?? normalizedRender.taskId ?? null,
          taskId: latestStatus.task_id ?? normalizedRender.taskId ?? null,
        };

        const latestRenderStatus: RenderStatus = {
          scope: normalizedRender.scope,
          taskId: latestStatus.task_id ?? normalizedRender.taskId ?? null,
          renderId: normalizedRender.renderId,
          taskName: savedStatus?.taskName ?? normalizedRender.taskName,
          scenarioName: savedStatus?.scenarioName ?? normalizedRender.scenarioName,
          status: latestStatus.status,
          progress: latestStatus.progress,
          acmiFiles: latestStatus.acmi_files,
          error: latestStatus.error,
        };

        if (latestStatus.status !== 'pending' && latestStatus.status !== 'running') {
          clearStoredRenderState();
          setActiveRenderStatus(latestRenderStatus);
          return;
        }

        setActiveRender(latestActiveRender);
        setActiveRenderStatus(latestRenderStatus);

        const desiredStreamTaskId = typeof latestActiveRender.streamTaskId === 'number'
          ? latestActiveRender.streamTaskId
          : latestActiveRender.taskId;
        if (latestStatus.status === 'running' && typeof desiredStreamTaskId === 'number' && taskId !== desiredStreamTaskId) {
          autoSwitchGuardRef.current = desiredStreamTaskId;
          s.handleSelectTask(desiredStreamTaskId);
        }
        if (normalizedRender.scope === 'task' && typeof latestActiveRender.taskId === 'number' && latestActiveRender.taskId > 0) {
          setSelectedTrainingTaskId(latestActiveRender.taskId);
        }
      } catch (error) {
        if (cancelled) return;
        console.warn('Failed to restore active evaluation state:', error);
        clearStoredRenderState();
      }
    };

    void restoreRenderState();
    return () => {
      cancelled = true;
    };
  }, [clearStoredRenderState, s, taskId]);

  useEffect(() => {
    if (!activeRender) {
      clearStoredRenderState();
      return;
    }
    sessionStorage.setItem(ACTIVE_RENDER_STORAGE_KEY, JSON.stringify(activeRender));
  }, [activeRender, clearStoredRenderState]);

  useEffect(() => {
    if (!activeRenderStatus) {
      clearStoredRenderState();
      return;
    }
    sessionStorage.setItem(ACTIVE_RENDER_STATUS_STORAGE_KEY, JSON.stringify(activeRenderStatus));
  }, [activeRenderStatus, clearStoredRenderState]);

  useEffect(() => {
    if (typeof taskId === 'number' && taskId > 0) {
      setSelectedTrainingTaskId((prev) => (prev === taskId ? prev : taskId));
    }
  }, [taskId]);

  useEffect(() => {
    if (!activeRender || !activeRenderStatus) return;
    if (activeRenderStatus.status !== 'running') return;

    const desiredStreamTaskId = typeof activeRender.streamTaskId === 'number'
      ? activeRender.streamTaskId
      : activeRender.taskId;
    if (
      typeof desiredStreamTaskId === 'number'
      && taskId !== desiredStreamTaskId
      && autoSwitchGuardRef.current !== desiredStreamTaskId
    ) {
      autoSwitchGuardRef.current = desiredStreamTaskId;
      s.handleSelectTask(desiredStreamTaskId);
    }
  }, [activeRender, activeRenderStatus, s.handleSelectTask, taskId]);

  useEffect(() => {
    if (trainingTasks.length === 0) return;
    setSelectedTrainingTaskId((prev) => {
      if (prev && trainingTasks.some((task) => task.id === prev)) return prev;
      if (typeof taskId === 'number' && taskId > 0) {
        const matchedTask = trainingTasks.find((task) => task.id === taskId);
        if (matchedTask) return matchedTask.id;
      }
      return trainingTasks[0].id;
    });
  }, [taskId, trainingTasks]);

  useEffect(() => {
    if (typeof taskId !== 'number') return;
    if (autoSwitchGuardRef.current === taskId) {
      autoSwitchGuardRef.current = null;
    }
  }, [taskId]);

  useEffect(() => {
    if (startEvaluationLoading) return;
    if (typeof taskId !== 'number' || taskId >= 0) return;
    const isRenderRunning = activeRenderStatus?.status === 'pending' || activeRenderStatus?.status === 'running';
    if (isRenderRunning) return;

    const fallbackTaskId = selectedTrainingTaskId ?? trainingTasks[0]?.id;
    if (
      typeof fallbackTaskId === 'number'
      && fallbackTaskId > 0
      && autoSwitchGuardRef.current !== fallbackTaskId
    ) {
      autoSwitchGuardRef.current = fallbackTaskId;
      s.handleSelectTask(fallbackTaskId);
    }
  }, [activeRenderStatus?.status, selectedTrainingTaskId, startEvaluationLoading, s.handleSelectTask, taskId, trainingTasks]);

  useEffect(() => {
    if (!selectedTrainingTaskId) {
      setCheckpointOptions([]);
      return;
    }
    void loadCheckpointOptions(selectedTrainingTaskId);
  }, [loadCheckpointOptions, selectedTrainingTaskId]);

  useEffect(() => {
    if (selectedModelKey && checkpointOptions.some((item) => item.key === selectedModelKey)) return;
    setSelectedModelKey(checkpointOptions[0]?.key ?? '');
  }, [checkpointOptions, selectedModelKey]);

  useEffect(() => {
    if (selectedOpponentModelKey && opponentModelOptions.some((item) => item.key === selectedOpponentModelKey)) return;
    setSelectedOpponentModelKey(opponentModelOptions[0]?.key ?? '');
  }, [opponentModelOptions, selectedOpponentModelKey]);

  useEffect(() => {
    if (!activeRender) return;
    let cancelled = false;
    let retryTimer: number | null = null;
    const poll = async () => {
      try {
        const status = activeRender.scope === 'direct'
          ? await trainingService.getDirectEvalRenderStatus(activeRender.renderId)
          : await trainingService.getEvalRenderStatus(activeRender.taskId as number, activeRender.renderId);
        if (cancelled) return;
        setActiveRenderStatus({
          scope: activeRender.scope,
          taskId: activeRender.taskId,
          renderId: activeRender.renderId,
          taskName: activeRender.taskName,
          scenarioName: activeRender.scenarioName,
          status: status.status,
          progress: status.progress,
          acmiFiles: status.acmi_files,
          error: status.error,
        });
        if (status.status === 'completed' || status.status === 'failed') {
          setActiveRender(null);
          return;
        }
        retryTimer = window.setTimeout(poll, 2000);
      } catch (error) {
        if (!cancelled) console.error('Failed to poll eval render status:', error);
        const statusCode = (error as any)?.response?.status;
        if (!cancelled && [401, 403, 404].includes(statusCode)) {
          clearStoredRenderState();
          setActiveRender(null);
          setActiveRenderStatus(null);
          return;
        }
        if (!cancelled) {
          retryTimer = window.setTimeout(poll, 3000);
        }
      }
    };
    void poll();
    return () => {
      cancelled = true;
      if (retryTimer !== null) {
        window.clearTimeout(retryTimer);
      }
    };
  }, [activeRender]);

  const handleStartEvaluation = useCallback(async () => {
    if (!selectedModelOption) return toast.error('请先选择训练权重');
    if (!recentScenarioPath) return toast.error('请先选择评估场景');
    if (!effectiveTaskId) return toast.error('请先选择训练任务');

    setStartEvaluationLoading(true);
    try {
      const taskName = evaluationName.trim() || (selectedModelOption?.taskName ?? '评估任务');
      const request = {
        checkpoint_id: selectedModelOption?.checkpointId,
        checkpoint_path: null,
        algorithm: null,
        num_episodes: evaluationEpisodes,
        use_selfplay: opponentMode === 'selfplay',
        enemy_checkpoint_id: opponentMode === 'checkpoint' ? (selectedOpponentModelOption?.checkpointId ?? null) : null,
        scenario_name: recentScenarioPath,
      };
      const response = await trainingService.startEvalRender(effectiveTaskId as number, request);
      const renderScope = (response.scope ?? 'task') as 'task' | 'direct';
      const nextTaskId = response.task_id ?? effectiveTaskId ?? null;
      const streamTaskId = response.stream_task_id ?? nextTaskId ?? null;
      if (typeof nextTaskId === 'number' && nextTaskId > 0) {
        setSelectedTrainingTaskId(nextTaskId);
      }
      setActiveRender({ scope: renderScope, taskId: nextTaskId, streamTaskId, renderId: response.render_id, taskName, scenarioName: recentScenarioPath });
      setActiveRenderStatus({
        scope: renderScope,
        taskId: nextTaskId,
        renderId: response.render_id,
        taskName,
        scenarioName: recentScenarioPath,
        status: response.status,
        progress: response.progress,
        acmiFiles: response.acmi_files,
        error: response.error,
      });
      s.setShowSidebars(false);
      toast.success('评估已启动，正在接入实时画面');
    } catch (error: any) {
      toast.error(formatApiErrorDetail(error, '启动推演失败'));
    } finally {
      setStartEvaluationLoading(false);
    }
  }, [effectiveTaskId, evaluationEpisodes, evaluationName, opponentMode, recentScenarioPath, s, selectedModelOption, selectedOpponentModelOption]);

  return (
    <>
      <motion.div variants={containerVariants} initial="hidden" animate="visible" className="flex h-full min-h-0 flex-col overflow-hidden bg-[#0b1120]">
        <motion.div variants={itemVariants} className="px-3 pb-3 pt-3">
          <BattlefieldTopToolbar
            viewMode={s.viewMode}
            onViewModeChange={s.setViewMode}
            taskPanelOpen={s.showSidebars}
            onToggleTaskPanel={handleToggleTaskPanel}
            clusterClock={
              <ClusterSimClockBar
                canControl={clusterTaskId !== null || clusterTaskPhase !== 'idle'}
                commandBusy={clusterActionLoading}
                clusterSimTime={clusterSimTime}
                clusterTimeScale={clusterTimeScale}
                clusterPaused={clusterPaused}
                onToggleClusterPause={handleClusterPauseResume}
                onChangeClusterSpeed={handleClusterSpeedChange}
                onEndControl={handleClusterEndControl}
              />
            }
          />
        </motion.div>
        <motion.div variants={itemVariants} className="flex min-h-0 flex-1 overflow-hidden px-3 pb-3">
          <div className="relative flex min-w-0 flex-1 flex-col overflow-hidden rounded-2xl border border-slate-700 bg-[#0b1120] shadow-lg">
            <div className="relative min-h-0 flex-1 overflow-hidden" data-battlefield-overlay-root>
            <BattlefieldRightToolbar
              detailOpen={s.showInfoPanel}
              onDetailToggle={handleToggleInfoPanel}
              showDisplayManager={showDisplayManager}
              onToggleDisplayManager={handleToggleDisplayManager}
              showPlotOverlay={plotToolsOpen}
              onTogglePlotOverlay={handleTogglePlotTools}
            />
            <MemoBattlefieldInfoPanel
              open={s.showInfoPanel}
              selectedEntity={s.selectedEntity}
              viewMode={s.viewMode}
              aircrafts={panelAircrafts}
              missiles={panelMissiles}
              events={panelEvents}
              commLinks={panelCommLinks}
              commMessages={battlefieldMode === 'cluster' ? clusterCommMessages : s.commMessages}
              onEntitySelect={s.setSelectedEntity}
              onClose={handleCloseInfoPanel}
            />
            <DisplayManagerPanel
              open={showDisplayManager}
              onClose={() => setShowDisplayManager(false)}
              display={s.display}
              onDisplayChange={(patch) => {
                s.setDisplay(patch);
              }}
              onSetAllLayers={s.setAllLayers}
              viewMode={s.viewMode}
            />
            <AnimatePresence>
              {s.showSidebars && (
                <motion.div
                  initial={{ x: -24, opacity: 0 }}
                  animate={{ x: 0, opacity: 1 }}
                  exit={{ x: -24, opacity: 0 }}
                  transition={{ type: 'spring', stiffness: 320, damping: 30 }}
                  className="absolute bottom-4 left-4 top-4 z-40 flex min-h-0 flex-col"
                >
                  <div className="flex h-full min-h-0 w-[19rem] max-w-[calc(100vw-2rem)] flex-col overflow-hidden rounded-xl border border-slate-700/60 bg-slate-900/95 shadow-2xl shadow-black/40 backdrop-blur-md">
                    <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
                      <ClusterControlSidebar
                          presetMissionType={clusterPresetMissionType}
                          onPresetMissionTypeChange={(preset) => {
                            setClusterPresetMissionType(preset);
                            if (preset === 'cluster_avoidance') {
                              setClusterPatrolRoutePoints((prev) => clampToStartGoal(prev));
                              setPatrolPointPickingEnabled(false);
                            }
                          }}
                          onPresetMissionApplied={(preset) => {
                            setClusterFormationsPlan([]);
                            if (preset === 'track_strike') {
                              setClusterAircraftList(buildTrackStrikeFleetAircraft(clusterBbox));
                            } else if (preset === 'cluster_avoidance') {
                              setClusterAircraftList(
                                applyPresetTasksToAircraft(buildAvoidanceFleetAircraft(clusterBbox), preset),
                              );
                            } else {
                              // search：默认红蓝各 1 固+11 旋
                              setClusterAircraftList(
                                applyPresetTasksToAircraft(buildSearchFleetAircraft(clusterBbox), preset),
                              );
                            }
                            if (preset !== 'cluster_avoidance') {
                              setClusterPatrolRoutePoints([]);
                              setClusterRandomThreatZones([]);
                              setPatrolPointPickingEnabled(false);
                              setThreatPointPickingEnabled(false);
                            }
                          }}
                          executionMode={clusterExecutionMode}
                          onExecutionModeChange={setClusterExecutionMode}
                          decisionMode={clusterDecisionMode}
                          onDecisionModeChange={setClusterDecisionMode}
                          pendingCommands={clusterPendingCommands}
                          onApprovePendingCommand={(commandId) => { void handleApprovePendingCommand(commandId); }}
                          onRejectPendingCommand={(commandId) => { void handleRejectPendingCommand(commandId); }}
                          routeReplanPending={clusterRouteReplanPending}
                          onApproveRouteReplan={() => { void handleApproveRouteReplan(); }}
                          onRejectRouteReplan={() => { void handleRejectRouteReplan(); }}
                          restrikePending={clusterRestrikePending}
                          onApproveRestrike={() => { void handleApproveRestrike(); }}
                          bbox={clusterBbox}
                          bboxPickingEnabled={bboxPickingEnabled}
                          onToggleBboxPicking={() => {
                            setBboxPickingEnabled((prev) => {
                              const next = !prev;
                              if (next) {
                                setThreatPointPickingEnabled(false);
                                setPatrolPointPickingEnabled(false);
                              }
                              return next;
                            });
                          }}
                          onFocusBbox={focusClusterOperationalArea}
                          patrolRoutePoints={clusterPatrolRoutePoints}
                          patrolPointPickingEnabled={patrolPointPickingEnabled}
                          onTogglePatrolPointPicking={handleTogglePatrolPointPicking}
                          onClearPatrolRoutePoints={handleClearPatrolRoutePoints}
                          onGenerateRandomPatrolRoute={handleGenerateRandomPatrolRoute}
                          formationType={clusterFormationType}
                          onFormationTypeChange={setClusterFormationType}
                          formationsPlan={clusterFormationsPlan}
                          onFormationsPlanChange={handleClusterFormationsPlanChange}
                          onApplyFormationImport={handleApplyFormationImport}
                          redFormationType={clusterRedFormationType}
                          onRedFormationTypeChange={setClusterRedFormationType}
                          aircrafts={clusterAircraftList}
                          onAddAircraft={addClusterAircraft}
                          onEditAircraft={editClusterAircraft}
                          onRemoveAircraft={removeClusterAircraft}
                          onUpdateAircraft={updateClusterAircraft}
                          onModelChangeAircraft={changeClusterAircraftModel}
                          onTakeoff={handleTakeoffCluster}
                          onFormationChange={handleClusterFormationChange}
                          onInjectCommLoss={handleInjectCommLoss}
                          onFleetCommLoss={handleFleetCommLoss}
                          taskPhase={clusterTaskPhase}
                          taskState={clusterTaskState}
                          commandBusy={clusterActionLoading}
                          taskId={clusterTaskId}
                          wsConnected={clusterWsConnected}
                          threatPointPickingEnabled={threatPointPickingEnabled}
                          onToggleThreatPointPicking={() => {
                            setThreatPointPickingEnabled((prev) => {
                              const next = !prev;
                              if (next) {
                                setBboxPickingEnabled(false);
                                setPatrolPointPickingEnabled(false);
                              }
                              return next;
                            });
                          }}
                          onClearRandomThreatZones={handleClearRandomThreatZones}
                          onGenerateRandomThreatZones={handleGenerateRandomThreatZones}
                          threatZones={clusterRandomThreatZones}
                          onRemoveThreatZone={(id) => setClusterRandomThreatZones((prev) => prev.filter((zone) => zone.id !== id))}
                          subFormations={clusterSubFormations}
                          onExtractFormation={handleClusterExtractFormation}
                          onMergeFormations={handleClusterMergeFormations}
                          onApplyScalePreset={handleApplyClusterScalePreset}
                          simUavCount={clusterSimUavCount}
                          realUavCount={clusterRealUavCount}
                          missionProgress={clusterMissionProgress}
                          onApplySearchArea={
                            clusterPresetMissionType === 'search' && clusterDecisionMode === 'human_in_loop'
                              ? () => { void handleApplySearchArea(); }
                              : undefined
                          }
                          searchRouteMode={clusterSearchRouteMode}
                          onSearchRouteModeChange={(mode) => { void handleApplySearchRouteMode(mode); }}
                          avoidancePathAlgorithm={clusterAvoidancePathAlgorithm}
                          onAvoidancePathAlgorithmChange={setClusterAvoidancePathAlgorithm}
                          strikeTrackingAlgorithm={clusterStrikeTrackingAlgorithm}
                          onStrikeTrackingAlgorithmChange={setClusterStrikeTrackingAlgorithm}
                        />
                    </div>
                  </div>
                </motion.div>
              )}
            </AnimatePresence>

            {s.viewMode === '2d' && (
              <div className="absolute inset-0 z-0">
              <Battlefield2DView
                aircrafts={active2DAircrafts}
                missiles={active2DMissiles}
                threatZones={active2DThreatZones}
                selectedEntity={s.selectedEntity}
                onEntitySelect={s.setSelectedEntity}
                showRadar={
                  s.display.showRadar
                  && !(battlefieldMode === 'cluster' && clusterPresetMissionType === 'cluster_avoidance')
                }
                showThreatZones={s.display.showThreatZones}
                showTrails={s.display.showTrails}
                showCommunicationLinks={s.display.showCommunicationLinks}
                showLabels={true}
                showFriendly={true}
                showEnemy={true}
                commLinks={renderCommLinks}
                wsConnected={battlefieldMode === 'cluster' ? clusterWsConnected : s.effectiveWsConnected}
                isPlaying={s.isPlaying}
                simulationSpeed={s.simulationSpeed}
                resizeTrigger={s.mapResizeKey}
                center={battlefieldMode === 'cluster' ? clusterMapCenter : s.mapCenter}
                visualDistanceScale={active2DVisualDistanceScale}
                taskId={taskId}
                onMapClick={handleMapPointSelect}
                showPlotOverlay={s.display.showPlotOverlay}
                plotToolsOpen={plotToolsOpen}
                onTogglePlotOverlay={handleTogglePlotTools}
                onClosePlotTools={() => setPlotToolsOpen(false)}
                bboxPickingEnabled={battlefieldMode === 'cluster' && bboxPickingEnabled}
                onBboxSelect={(bbox) => {
                  // Drawn rectangle is in tactical display space; store real geo bbox.
                  const realBbox =
                    battlefieldMode === 'cluster' && CLUSTER_TACTICAL_DISPLAY_SCALE !== 1
                      ? scaleOperationalBboxFromCenter(bbox, 1 / CLUSTER_TACTICAL_DISPLAY_SCALE)
                      : bbox;
                  const nextBbox = clusterPresetMissionType === 'search'
                    ? normalizeSearchOperationalBbox(realBbox, DEFAULT_OFFLINE_MAP_BBOX)
                    : realBbox;
                  setClusterBbox(nextBbox);
                  saveClusterOperationalBbox(nextBbox);
                  if (clusterPresetMissionType === 'cluster_avoidance') {
                    setClusterPatrolRoutePoints(generateRandomPatrolRoute(nextBbox));
                    toast.success('作战范围已更新，追踪航线已随机生成');
                  } else {
                    setClusterPatrolRoutePoints([]);
                    toast.success('作战范围已更新，巡逻航线将自动生成');
                  }
                  setBboxPickingEnabled(false);
                  setPatrolPointPickingEnabled(false);
                  setClusterBboxFocusKey((prev) => prev + 1);
                }}
                bbox={battlefieldMode === 'cluster' ? clusterBbox : null}
                bboxFocusKey={battlefieldMode === 'cluster' ? clusterBboxFocusKey : 0}
                showBboxBorder={clusterShowBboxBorder}
                bboxSearchAreaHighlight={false}
                fleetFocusKey={0}
                patrolWaypoints={battlefieldMode === 'cluster' ? clusterMapPatrolWaypoints : []}
                showPatrolWaypoints={clusterShowPatrolWaypoints}
                showPatrolPolyline={
                  s.display.showPatrolRoutes
                  && battlefieldMode === 'cluster'
                  && (
                    clusterPresetMissionType === 'cluster_avoidance'
                      ? false
                      : !clusterShowAvoidancePaths
                  )
                }
                patrolRouteLive={battlefieldMode === 'cluster' && clusterPatrolRouteLive}
                patrolActiveIndex={battlefieldMode === 'cluster' ? clusterPatrolActiveIndex : undefined}
                restrictPanToBbox={false}
                destroyedEntityRemovalDelay={battlefieldMode === 'cluster' ? 0 : 2000}
                resetKey={battlefieldMode === 'cluster' ? clusterTaskId ?? 0 : s.mapResizeKey}
                radarOverlayCoalition={
                  battlefieldMode === 'cluster'
                    ? (isRedFriendlyClusterPreset(clusterPresetMissionType) ? 'red' : 'blue')
                    : 'all'
                }
                showCoverageGrid={
                  s.display.showCoverageGrid
                  && battlefieldMode === 'cluster'
                  && clusterPresetMissionType === 'search'
                }
                coverageGridCells={clusterDisplayCoverageGridCells}
                clusterOrchestration={clusterOrchestration}
                showOrchestrationRoutes={clusterShowOrchestrationRoutes}
                avoidancePathViz={clusterAvoidanceViz}
                showAvoidancePaths={clusterShowAvoidancePaths}
                trailColorMode="coalition"
                trailPointsCap={
                  // 集群仿真只显示最近一段飞机尾迹，避免长时间运行后地图过于拥挤。
                  battlefieldMode === 'cluster' ? 64 : undefined
                }
                events={battlefieldMode === 'cluster' ? clusterRealtimeEvents : s.events}
                detectionTargets={clusterDetectionInfo?.targets ?? []}
                showDetectionErrors={
                  s.display.showDetectionErrors
                  && battlefieldMode === 'cluster'
                  && Boolean(clusterDetectionInfo?.detection_enabled)
                }
                showDetectionErrorTrails={
                  s.display.showDetectionErrorTrails
                  && battlefieldMode === 'cluster'
                  && Boolean(clusterDetectionInfo?.detection_enabled)
                }
                showExplosions={s.display.showExplosions}
              />
              </div>
            )}

            {showBattlefield3D && (
              <div className="absolute inset-0 z-0">
              <Battlefield3DView
                realtimeStore={activeRealtimeStore}
                selectedEntity={s.selectedEntity}
                onEntitySelect={s.setSelectedEntity}
                showRadar={
                  s.display.showRadar
                  && !(battlefieldMode === 'cluster' && clusterPresetMissionType === 'cluster_avoidance')
                }
                showThreatZones={s.display.showThreatZones}
                showLabels={true}
                showVelocity={false}
                showFriendly={true}
                showEnemy={true}
                showTrails={s.display.showTrails}
                showMissileTrails={s.display.showMissileTrails}
                trailPointsCap={
                  // 与 2D 保持一致：集群仿真仅保留最近 64 个有效轨迹点。
                  battlefieldMode === 'cluster' ? 64 : undefined
                }
                showCommunicationLinks={s.display.showCommunicationLinks}
                showAltitudeLines={false}
                showExplosions={s.display.showExplosions}
                showGroundGrid={true}
                cameraPreset={s.cameraPreset}
                onCameraPresetChange={s.setCameraPreset}
                sceneCenter={activeSceneCenter3D}
                bbox={battlefieldMode === 'cluster' ? clusterBbox : null}
                showBboxBorder={clusterShowBboxBorder}
                resetKey={active3DResetKey}
                radarOverlayCoalition={
                  battlefieldMode === 'cluster'
                    ? (isRedFriendlyClusterPreset(clusterPresetMissionType) ? 'red' : 'blue')
                    : 'all'
                }
                visualDistanceScale={battlefieldMode === 'cluster' ? VISUAL_DISTANCE_SCALE : active2DVisualDistanceScale}
                patrolWaypoints={battlefieldMode === 'cluster' ? clusterMapPatrolWaypoints : []}
                showPatrolWaypoints={clusterShowPatrolWaypoints}
                patrolActiveIndex={battlefieldMode === 'cluster' ? clusterPatrolActiveIndex : undefined}
                patrolRouteLive={battlefieldMode === 'cluster' && clusterPatrolRouteLive}
              />
              </div>
            )}

            {battlefieldMode === 'cluster' && (
              <ClusterRecognitionVideoPanel
                windows={activeRecognitionWindows}
                visible={s.display.showRecognitionWindows}
                paused={clusterPaused}
                recognized={recognizedTotalSummary}
                onClose={(windowId) => setClusterDismissedVideoWindows((prev) => [...prev, windowId])}
              />
            )}

            </div>

            {battlefieldMode === 'cluster'
              && clusterGanttRows.length > 0
              && (clusterGanttOpen || clusterTaskPhase !== 'idle') && (
              <ClusterMissionGantt
                rows={clusterGanttRows}
                nowS={Math.max(0, clusterSimTime)}
                executionEnabled={clusterGanttExecutionEnabled}
                selectedAircraftId={clusterGanttSelectedId}
                collapsed={clusterGanttCollapsed}
                missionProgress={clusterMissionProgress}
                presetMissionType={clusterPresetMissionType}
                taskPhase={clusterTaskPhase}
                onToggleCollapsed={() => setClusterGanttCollapsed((prev) => !prev)}
                onSelectAircraft={setClusterGanttSelectedId}
                onClearSelection={() => setClusterGanttSelectedId('')}
                onAddTask={(aircraftId) => {
                  setClusterGanttRows((prev) => prev.map((row) => {
                    if (row.aircraftId !== aircraftId) return row;
                    return {
                      ...row,
                      tasks: [...row.tasks, createTaskItem('area_search', 'pending')],
                    };
                  }));
                }}
                onRowsChange={setClusterGanttRows}
              />
            )}

            {battlefieldMode === 'cluster'
              && clusterPresetMissionType === 'search'
              && clusterDecisionMode === 'human_in_loop'
              && clusterTaskId != null && (
              <SearchOverrideBar
                taskId={clusterTaskId}
                operationalBbox={clusterBbox}
                onApplied={(msg) => appendClusterLog('人工 override', clusterTaskPhase, 'completed', msg)}
              />
            )}

          </div>

        </motion.div>
      </motion.div>

      {battlefieldMode === 'cluster' && editingAircraft ? (
        <AircraftEditModal
          ac={editingAircraft}
          isBaselineControlled={false}
          needsMissileConfig
          isControlTaskType={false}
          enableAdvancedFeatures
          sensorSystemEnabled
          defaultMissileModel={getClusterAircraftOption(editingAircraft.model)?.default_missile_type || 'AIM-9L'}
          aircraftOptions={clusterAircraftOptions}
          isLoadingOptions={clusterIsLoadingOptions}
          onUpdate={(updates) => updateClusterAircraft(editingAircraft.id, updates)}
          onModelChange={(model) => changeClusterAircraftModel(editingAircraft.id, model)}
          onClose={closeClusterAircraftEditor}
        />
      ) : null}

    </>
  );
}
