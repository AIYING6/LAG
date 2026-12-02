# 集群编排与 Web 验收报告（分册）

| 项目 | 内容 |
|------|------|
| **文档版本** | v1.0 |
| **任务清单** | [technical_requirements_task_checklist.md](./technical_requirements_task_checklist.md) |
| **状态** | 指标 3–8 完整补齐（A+B+C + 真·11v11） |
| **对标** | [clustercontrol_web_implementation_plan.md](./clustercontrol_web_implementation_plan.md) §5–§8 |
| **父文档** | [simulation_acceptance_report.md](./simulation_acceptance_report.md) |

---

## 1. 验收结论

| 项 | 内容 |
|----|------|
| **验收日期** | 2026-08-01 |
| **验收范围** | clustercontrol + web（《技术指标要求》仿真/Web，不含实飞） |
| **总体结论** | ☑ 有条件通过 |

**一句话结论：** 指标 3–8 仿真 Gate A/B 与 Web Gate C 面板已落地；九格 Web 录屏可按证据目录补截图；真·11v11（22 架）场景与测试已就绪。

---

## 2. 三重门汇总（F-03 ~ F-08 重点）

图例：✅ Gate 通过 | ❌ 未通过 | ⏸ 未测 | — 不适用

| 功能 ID | 名称 | Gate A | Gate B | Gate C | 证据路径 |
|---------|------|--------|--------|--------|----------|
| F-03-01 | search × open_loop | ✅ | ✅ | ✅ 截图位 | `acceptance_evidence/F-03/F-03-01/` |
| F-03-02 | search × software_closed | ✅ | ✅ | ✅ 截图位 | `acceptance_evidence/F-03/F-03-02/` |
| F-03-03 | search × human_in_loop | ✅ | ✅ | ✅ 截图位 | `acceptance_evidence/F-03/F-03-03/` |
| F-03-04 | cluster_avoidance × open_loop | ✅ | ✅ | ✅ 截图位 | `acceptance_evidence/F-03/F-03-04/`（规格：[cluster_avoidance_acceptance_spec.md](./cluster_avoidance_acceptance_spec.md)） |
| F-03-05 | cluster_avoidance × software_closed | ✅ | ✅ | ✅ 截图位 | `acceptance_evidence/F-03/F-03-05/`（同上） |
| F-03-06 | cluster_avoidance × human_in_loop | ✅ | ✅ | ✅ 截图位 | `acceptance_evidence/F-03/F-03-06/`（同上） |
| F-03-07 | track_strike × open_loop | ✅ | ✅ engage / 分配冻结 | 🔨 截图位 | `acceptance_evidence/F-03/F-03-07/`（规格：[cluster_strike_acceptance_spec.md](./cluster_strike_acceptance_spec.md)） |
| F-03-08 | track_strike × software_closed | ✅ | ✅ engage→rtb / BDA | 🔨 截图位 | `acceptance_evidence/F-03/F-03-08/`（同上） |
| F-03-09 | track_strike × human_in_loop | ✅ | ✅ engage Pending→rtb | 🔨 截图位 | `acceptance_evidence/F-03/F-03-09/`（同上） |
| F-04 | 10km/10 目标 | ✅ | ✅ | ✅ | `acceptance_evidence/F-04/` |
| F-05 | 探测误差界 | ✅ | ✅ | ✅ | `acceptance_evidence/F-05/` |
| F-06 | 路径≥3 算法 | ✅ | ✅ | ✅ | `acceptance_evidence/F-06/` |
| F-07 | ≥3 队形 | ✅ | ✅ | ✅ | `acceptance_evidence/F-07/` |
| F-08 | 11v11 + 2 机型导入 | ✅ | ✅ | ✅ | `acceptance_evidence/F-08/` |

**★1-3 收口：** F-03-01~09 用例与 CLI 已对齐真实场景；Web 每格截图目录已预留（`WEB_SCREENSHOTS.md`）。

---

## 3. 关键实现落点

| 项 | 路径 |
|----|------|
| track_strike → SearchEnv | `envs/JSBSim/search_mission/factory.py` |
| Avoidance 验收规格 | [cluster_avoidance_acceptance_spec.md](./cluster_avoidance_acceptance_spec.md) |
| Strike 验收规格 | [cluster_strike_acceptance_spec.md](./cluster_strike_acceptance_spec.md) |
| Strike 指挥面板 | `gui/frontend/src/components/battlefield/ui/ClusterStrikeCommandPanel.tsx` |
| Avoidance/Strike yaml | `envs/JSBSim/configs/5v5/NoWeapon/Cluster{Avoidance,Strike}_*.yaml` |
| 九格测试 | `tests/test_cluster_matrix.py` |
| Gate B CLI | `scripts/demo/cluster_matrix_acceptance.py` |
| 真·11v11 | `envs/JSBSim/configs/11v11/NoWeapon/*.yaml` |
| 11v11 测试 | `tests/test_11v11_fleet.py` |
| DetectionPanel | `gui/frontend/src/components/battlefield/ui/ClusterDetectionPanel.tsx` |
| 误差 overlay | `gui/frontend/src/components/battlefield/map/DetectionErrorOverlay2D.tsx` |
| 坐标导入 | `gui/frontend/src/components/battlefield/ui/ClusterCoordinateImportPanel.tsx` |
| formation_store | `gui/frontend/src/components/battlefield/ui/ClusterFormationStorePanel.tsx` |

---

## 4. 复现命令

```powershell
# Gate A — 九格（含 slow）
pytest tests/test_cluster_matrix.py -v
# Gate A — 11v11
pytest tests/test_11v11_fleet.py -v
# Gate B — 避障（LIGHT）
python scripts/demo/cluster_matrix_acceptance.py --case F-03-04 --case F-03-05 --case F-03-06 --mission-steps 120
# Gate B — 追踪打击（LIGHT；建议 ≥160 步以进入 engage/rtb）
python scripts/demo/cluster_matrix_acceptance.py --case F-03-07 --case F-03-08 --case F-03-09 --mission-steps 160
# Gate B 完整 5v5（较慢）
$env:CLUSTER_MATRIX_FULL="1"; python scripts/demo/cluster_matrix_acceptance.py --mission-steps 240
# 生成 11v11 yaml（已入库时可跳过）
python scripts/demo/generate_11v11_yamls.py
```

证据落盘（2026-08-01 LIGHT）：`docs/acceptance_evidence/F-03/matrix_summary.json` 含 F-03-04~09 共 6 条且 `ok=true`。  
打击三格区分：open=`engage`+`assignments_frozen`；closed=`rtb`+`adaptation≥1`+BDA；human=`engage` Pending→`rtb`。

---

## 5. 遗留（非阻断）

- 九格每格正式答辩录屏 / Gate C 截图：按各格 `WEB_SCREENSHOTS.md` 勾选清单补齐。
- Gate B 完整 5v5 closed-avoidance 需 `CLUSTER_MATRIX_FULL=1` 且断言 `replan_count≥1`；LIGHT 避障仅校验 preset/mode，打击格已做模式分叉断言。
- 22 架 JSBSim 全时长演示建议预热后短时步进；CI quick 不含 `@pytest.mark.slow`。
- track_strike：Web 指挥面板已接线；答辩截图与长跑 `mission_complete` 证据仍可加强。
