# F-04 — 探测 ≥10 km / 同时 ≥10 目标

| Gate | 状态 | 说明 |
|------|------|------|
| A | ✅ | `tests/test_perception_measurement.py` / `test_perception_integration.py` |
| B | ✅ | SensorSelfplay demo；集群默认 `detection_range_m=10000`、`detection_capacity=10` |
| C | ✅ | `ClusterDetectionPanel` 显示距离/容量；2D 雷达圈读真实 range |

截图位：将 Web 侧边栏探测面板与 10km 标注放入本目录。
