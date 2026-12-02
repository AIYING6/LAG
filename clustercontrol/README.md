# clustercontrol — 《技术指标要求》编排模块

独立包，依赖 LAG `envs/JSBSim`，默认 **不启用**（`enable_cluster_control: false`）。

## 职责

- 3 预设任务 × 3 决策模式（九格矩阵）
- 阶段机、`cluster_metrics`、人机回路闸门
- `SessionRunner`：供 `gui/backend` 驱动仿真（**不在 Web 内嵌 JSBSim**）

## 文档

- [实施计划](../docs/clustercontrol_web_implementation_plan.md)
- [任务清单](../docs/technical_requirements_task_checklist.md)

## 开发

```bash
# 从 LAG 根目录
pip install -e ./clustercontrol
pytest clustercontrol/tests -q
```
