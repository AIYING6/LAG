/** User-facing Chinese copy for avoidance planner failure_reason codes. */

export function formatAvoidanceFailureReason(reason: string | null | undefined): string {
  const code = String(reason || '').trim();
  if (!code) return '未知原因';
  if (code.includes('threat_exposure_exceeded')) return '威胁暴露超时';
  if (code.includes('no_safe_path_in_workspace') || code.includes('path_outside_workspace')) {
    return '作战范围内找不到可飞空隙（规划安全边距会大于地图红圈），请拉开威胁间距或缩小威胁半径';
  }
  if (code.includes('start_outside_workspace')) return '起点在作战范围外';
  if (code.includes('goal_outside_workspace')) return '终点在作战范围外';
  if (code.includes('start_inside_threat') || code.includes('goal_inside_threat')) {
    return '威胁区覆盖起飞点或终点，请重生成威胁区后重开任务';
  }
  if (code.includes('vertical_rate_limit')) return '起终点高度差过大，请重启后端后重开任务';
  if (code.includes('path_intersects_threat')) {
    return '航路穿过威胁区（请拉开威胁间距，或改用软件闭环以绕开蓝方）';
  }
  if (code.includes('no_safe_path')) return '无法找到安全绕障航路';
  return code;
}
