import api from '@/lib/api';
import type {
  ClusterCommandResponse,
  ClusterDecisionMode,
  ClusterExecutionMode,
  ClusterFormationExtractRequest,
  ClusterFormationMergeRequest,
  ClusterMissionProfileInfo,
  ClusterPresetMissionType,
  ClusterTemplateIndexItem,
  ClusterTemplateLoadResponse,
  ClusterTaskCreateRequest,
  ClusterTaskLogItem,
  ClusterThreatZoneInput,
  CoordinateItem,
  DetectionInfoResponse,
  FormationTypeInfo,
  MeshNetworkStatus,
  PendingCommandInfo,
  RecognitionWindowInfo,
  SubFormationGroupInput,
  SubFormationInfo,
} from '@/types/clusterControl';

export const clusterControlService = {
  async createTask(payload: ClusterTaskCreateRequest): Promise<ClusterCommandResponse> {
    const response = await api.post('/api/v1/cluster/tasks', payload);
    return response.data;
  },

  async changeFormation(taskId: number, formationType: string, formationId?: string): Promise<ClusterCommandResponse> {
    const response = await api.post(`/api/v1/cluster/tasks/${taskId}/formation`, {
      formation_type: formationType,
      formation_id: formationId,
    });
    return response.data;
  },

  async detect(taskId: number): Promise<ClusterCommandResponse> {
    const response = await api.post(`/api/v1/cluster/tasks/${taskId}/detect`);
    return response.data;
  },

  async engage(taskId: number, command: 'track' | 'encircle' | 'strike' = 'strike'): Promise<ClusterCommandResponse> {
    const response = await api.post(`/api/v1/cluster/tasks/${taskId}/engage`, {
      command,
    });
    return response.data;
  },

  async rtb(taskId: number): Promise<ClusterCommandResponse> {
    const response = await api.post(`/api/v1/cluster/tasks/${taskId}/rtb`);
    return response.data;
  },

  async pauseTask(taskId: number): Promise<ClusterCommandResponse> {
    const response = await api.post(`/api/v1/cluster/tasks/${taskId}/pause`);
    return response.data;
  },

  async resumeTask(taskId: number): Promise<ClusterCommandResponse> {
    const response = await api.post(`/api/v1/cluster/tasks/${taskId}/resume`);
    return response.data;
  },

  async stopTask(taskId: number): Promise<ClusterCommandResponse> {
    const response = await api.post(`/api/v1/cluster/tasks/${taskId}/stop`);
    return response.data;
  },

  async setTimeScale(taskId: number, timeScale: number): Promise<ClusterCommandResponse> {
    const response = await api.post(`/api/v1/cluster/tasks/${taskId}/speed`, {
      time_scale: timeScale,
    });
    return response.data;
  },

  async getLogs(taskId: number, limit = 200): Promise<ClusterTaskLogItem[]> {
    const response = await api.get(`/api/v1/cluster/tasks/${taskId}/logs`, {
      params: { limit },
    });
    return response.data;
  },

  async listTemplates(): Promise<ClusterTemplateIndexItem[]> {
    const response = await api.get('/api/v1/cluster/templates');
    return response.data;
  },

  async saveTemplate(templateName: string, payload: ClusterTaskCreateRequest): Promise<ClusterTemplateIndexItem> {
    const response = await api.post(`/api/v1/cluster/templates/${encodeURIComponent(templateName)}`, {
      payload,
    });
    return response.data;
  },

  async loadTemplate(templateName: string): Promise<ClusterTemplateLoadResponse> {
    const response = await api.get(`/api/v1/cluster/templates/${encodeURIComponent(templateName)}`);
    return response.data;
  },

  async deleteTemplate(templateName: string): Promise<{ deleted: boolean }> {
    const response = await api.delete(`/api/v1/cluster/templates/${encodeURIComponent(templateName)}`);
    return response.data;
  },

  async renameTemplate(templateName: string, newName: string): Promise<ClusterTemplateIndexItem> {
    const response = await api.post(`/api/v1/cluster/templates/${encodeURIComponent(templateName)}/rename`, {
      new_name: newName,
    });
    return response.data;
  },

  async splitFormation(taskId: number, groupPlan: SubFormationGroupInput[]): Promise<ClusterCommandResponse> {
    const response = await api.post(`/api/v1/cluster/tasks/${taskId}/split`, {
      group_plan: groupPlan,
    });
    return response.data;
  },

  async extractFormation(taskId: number, payload: ClusterFormationExtractRequest): Promise<ClusterCommandResponse> {
    const response = await api.post(`/api/v1/cluster/tasks/${taskId}/formations/extract`, payload);
    return response.data;
  },

  async mergeFormations(taskId: number, payload: ClusterFormationMergeRequest): Promise<ClusterCommandResponse> {
    const response = await api.post(`/api/v1/cluster/tasks/${taskId}/combine`, payload);
    return response.data;
  },

  async importCoordinates(taskId: number, coordinates: CoordinateItem[]): Promise<ClusterCommandResponse> {
    const response = await api.post(`/api/v1/cluster/tasks/${taskId}/import-coordinates`, {
      coordinates,
    });
    return response.data;
  },

  async autoReposition(taskId: number): Promise<ClusterCommandResponse> {
    const response = await api.post(`/api/v1/cluster/tasks/${taskId}/auto-reposition`);
    return response.data;
  },

  async injectCommLoss(taskId: number, agentUid?: string | null): Promise<ClusterCommandResponse> {
    const uid = typeof agentUid === 'string' && agentUid.trim() ? agentUid.trim() : undefined;
    const response = await api.post(`/api/v1/cluster/tasks/${taskId}/inject-comm-loss`, {
      agent_uid: uid,
    });
    return response.data;
  },

  async getDetectionInfo(taskId: number): Promise<DetectionInfoResponse> {
    const response = await api.get(`/api/v1/cluster/tasks/${taskId}/detection-info`);
    return response.data;
  },

  async getRecognitionWindows(taskId: number): Promise<RecognitionWindowInfo[]> {
    const response = await api.get(`/api/v1/cluster/tasks/${taskId}/recognition-windows`);
    return response.data;
  },

  async toggleDetection(taskId: number, enabled: boolean): Promise<ClusterCommandResponse> {
    const response = await api.post(`/api/v1/cluster/tasks/${taskId}/detection-toggle`, { enabled });
    return response.data;
  },

  async toggleRecognition(taskId: number, enabled: boolean): Promise<ClusterCommandResponse> {
    const response = await api.post(`/api/v1/cluster/tasks/${taskId}/recognition-toggle`, { enabled });
    return response.data;
  },

  async getMeshStatus(taskId: number): Promise<MeshNetworkStatus> {
    const response = await api.get(`/api/v1/cluster/tasks/${taskId}/mesh-status`);
    return response.data;
  },

  async listFormationTypes(): Promise<FormationTypeInfo[]> {
    const response = await api.get('/api/v1/cluster/formation-types');
    return response.data;
  },

  async getSubFormations(taskId: number): Promise<SubFormationInfo[]> {
    const response = await api.get(`/api/v1/cluster/tasks/${taskId}/sub-formations`);
    return response.data;
  },

  async listMissionProfiles(): Promise<ClusterMissionProfileInfo[]> {
    const response = await api.get('/api/v1/cluster/mission-profiles');
    return response.data;
  },

  async getPendingCommands(taskId: number): Promise<PendingCommandInfo[]> {
    const response = await api.get(`/api/v1/cluster/tasks/${taskId}/pending-commands`);
    return response.data;
  },

  async approveCommand(taskId: number, commandId: string, operator = 'operator'): Promise<ClusterCommandResponse> {
    const response = await api.post(`/api/v1/cluster/tasks/${taskId}/commands/${commandId}/approve`, { operator });
    return response.data;
  },

  async rejectCommand(taskId: number, commandId: string, reason = '', operator = 'operator'): Promise<ClusterCommandResponse> {
    const response = await api.post(`/api/v1/cluster/tasks/${taskId}/commands/${commandId}/reject`, { reason, operator });
    return response.data;
  },

  async approveRouteReplan(taskId: number): Promise<ClusterCommandResponse> {
    const response = await api.post(`/api/v1/cluster/tasks/${taskId}/route-replan/approve`);
    return response.data;
  },

  async rejectRouteReplan(taskId: number): Promise<ClusterCommandResponse> {
    const response = await api.post(`/api/v1/cluster/tasks/${taskId}/route-replan/reject`);
    return response.data;
  },

  async approveRestrike(taskId: number): Promise<ClusterCommandResponse> {
    const response = await api.post(`/api/v1/cluster/tasks/${taskId}/restrike/approve`);
    return response.data;
  },

  async searchOverride(
    taskId: number,
    command: string,
    payload: Record<string, unknown> = {},
  ): Promise<Record<string, unknown>> {
    const response = await api.post(`/api/v1/cluster/tasks/${taskId}/search/override`, {
      command,
      payload,
    });
    return response.data;
  },

  async updateThreatZones(
    taskId: number,
    threatZones: ClusterThreatZoneInput[],
  ): Promise<ClusterCommandResponse> {
    const response = await api.put(
      `/api/v1/cluster/tasks/${taskId}/threat-zones`,
      { threat_zones: threatZones },
    );
    return response.data;
  },

  async updateAvoidanceRoute(
    taskId: number,
    patrolWaypoints: Array<{ lat: number; lon: number }>,
    forceReplan = true,
  ): Promise<ClusterCommandResponse> {
    const response = await api.put(
      `/api/v1/cluster/tasks/${taskId}/avoidance-route`,
      { patrol_waypoints: patrolWaypoints, force_replan: forceReplan },
    );
    return response.data;
  },
};

export default clusterControlService;
