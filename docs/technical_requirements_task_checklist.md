# 《技术指标要求》实现任务清单

| 项目 | 内容 |
|------|------|
| **文档版本** | v1.0 |
| **日期** | 2026-06-25 |
| **状态** | 主清单 — 实施与验收勾选源 |
| **对标原文** | `【技术指标要求】.docx` |
| **关联计划** | [clustercontrol_web_implementation_plan.md](./clustercontrol_web_implementation_plan.md) |
| **关联验收** | [cluster_acceptance_report.md](./cluster_acceptance_report.md) |

---

## 0. 使用说明

### 0.1 任务 ID 规则

| 前缀 | 含义 |
|------|------|
| **T-SIM-** | 软件仿真系统条款（三）序号 1–8 |
| **T-OVR-** | 总体功能指标（二）序号 1–9 |
| **T-PNL-** | 节点行为面板 |
| **T-VIS-** | 仿真可视化（docx 专节） |
| **T-SYS-** | 系统管理 |
| **T-PLT-** | 平台四模块（任务生成/通信/节点/可视化） |
| **T-MTX-** | 九格矩阵子任务（3 任务 × 3 模式） |
| **T-INF-** | 基础设施 / 工程化 |

### 0.2 状态图例

| 状态 | 含义 |
|------|------|
| ✅ | 已完成（LAG 既有或 Phase 1 数据面） |
| 🔨 | 待实施 |
| ⏸ | 部分完成，需补齐 Gate C 或扩展 |
| 📋 | 仅承诺函/规格书，**不在代码库实现** |

### 0.3 验收门（每项任务必须标注）

| Gate | 内容 |
|------|------|
| **A** | 自动化测试 |
| **B** | CLI / demo 可复现 |
| **C** | Web 可视化可辨认 |

### 0.4 实现落点

| 落点 | 目录 |
|------|------|
| **CC** | `clustercontrol/` |
| **WEB** | `gui/`（frontend + backend，CAC Web 移植） |
| **LAG** | `envs/JSBSim/`、`tests/`（子系统，默认不破坏基线） |
| **DOC** | `docs/`、`scripts/demo/` |

### 0.5 明确排除（不在本清单「待实施」内）

| docx 条款 | 响应方式 |
|-----------|----------|
| 总体 10–13 | 控制站/无人机硬件 → 产品规格书 |
| ★14、▲15、▲16、▲17 | 实飞编队、实飞通信、实飞探测、部署效率 → **承诺函 + 外场报告** |
| 实飞测试设备归属 | 商务条款，非代码 |

---

## 1. 平台四模块（系统组成）

docx：*任务生成、通信网络、节点行为、可视化* 四大模块。

| 任务 ID | 模块 | 目标 | 主要落点 | 关联任务 | 状态 |
|---------|------|------|----------|----------|------|
| T-PLT-01 | 任务生成 | 3 预设任务编排、阶段机、任务方案与时间估算 | CC | T-MTX-*, T-SIM-03, T-OVR-02 | 🔨 |
| T-PLT-02 | 通信网络 | 2km 链路、mesh、时延模式、状态监测、UDP | LAG + WEB | T-PNL-05, T-VIS-02, T-SIM-01 | ⏸ |
| T-PLT-03 | 节点行为 | 感知/编队/指挥/路径/识别/补位/返航 | LAG + CC + WEB | T-PNL-*, T-SIM-04~08 | ⏸ |
| T-PLT-04 | 可视化 | 2D/3D 态势、进度、面板、视频窗 | WEB | T-VIS-*, T-OVR-05/08 | 🔨 |

---

## 2. 软件仿真系统（三）— 带★/▲条款

| 任务 ID | 原文条款 | 优先级 | 要实现什么 | 落点 | 交付物 | Gate | 状态 |
|---------|----------|--------|------------|------|--------|------|------|
| T-SIM-01 | ★1. 网络信息需求分类 ≥3 类 | ★ | 感知/指挥/通信三类字段分类；catalog 文档 | LAG + DOC | `cluster_snapshot_schema.md` §2、`comm_message_catalog.md` | A+B+C | ⏸ C 待 Web Info 面板 |
| T-SIM-02 | ★2. 统一数据标准，典型信息 >20 种 | ★ | ClusterSnapshot 顶层 ≥20 字段；信息框架文档 | LAG + CC | `snapshot.py`、`test_cluster_snapshot.py` | A+B+C | ⏸ C 待调试抽屉 |
| T-SIM-03 | ★3. 决策快速闭环 >2 种；3 预设任务 | ★ | `open_loop` / `software_closed` / `human_in_loop` + search / cluster_avoidance / track_strike | CC + LAG | 9 yaml + coordinator | A+B+C | ✅ |
| T-SIM-04 | ▲4. 探测 ≥10km，同时 ≥10 目标 | ▲ | 雷达距离、max_air_tracks；场景 yaml | LAG + WEB | SensorSelfplay + 雷达圈 UI | A+B+C | ✅ |
| T-SIM-05 | 5. 探测误差界 | — | 水平±1m、垂直±0.5m、速度±0.5m/s | LAG + WEB | `measurement.py` + 误差 overlay | A+B+C | ✅ |
| T-SIM-06 | ★6. 任务规划 + ≥3 路径算法 + 队形设置与存储 | ★ | task_plan、PathPlanner ≥3、formation_store | LAG + WEB | path/formation 测试 + 算法切换 UI | A+B+C | ✅ |
| T-SIM-07 | ★7. 单编队架数 >实飞架数；≥3 队形 | ★ | 5v5/11v11 场景；FormationType ≥3 | LAG + WEB | yaml + FormationPanel | A+B+C | ✅ |
| T-SIM-08 | ▲8. ≥5 架指挥；多编队设定与拆分；≥2 机型坐标导入 | ▲ | CommandAcceptance、split/merge、aircraft_catalog、导入 API | LAG + CC + WEB | MixedFleet + 导入 REST | A+B+C | ✅ |

---

## 3. 九格矩阵子任务（T-SIM-03 分解，每条线路独立验收）

docx 面板：*搜索、集群避障、追踪博弈* × *开环前馈/软件闭环/人在回路*。

| 任务 ID | preset | decision_mode | yaml（规划） | 行为差异（必须可测可视） | Gate | 状态 |
|---------|--------|---------------|--------------|--------------------------|------|------|
| T-MTX-01 | search | open_loop | `ClusterSearch_Open` | 固定 patrol，态势变化不改线 | A+B+C | ✅ |
| T-MTX-02 | search | software_closed | `ClusterSearch_Closed` | 漏扫补位、coverage 升 | A+B+C | ✅ |
| T-MTX-03 | search | human_in_loop | `ClusterSearch_Human` | 改区域/终止 Pending + 批准 | A+B+C | ✅ |
| T-MTX-04 | cluster_avoidance | open_loop | `ClusterAvoidance_Open` | 战前绕障后冻结；中途新威胁不重规划 | A+B+C | ✅ |
| T-MTX-05 | cluster_avoidance | software_closed | `ClusterAvoidance_Closed` | 威胁区动态重规划 | A+B+C | ✅ |
| T-MTX-06 | cluster_avoidance | human_in_loop | `ClusterAvoidance_Human` | 大范围绕路 Pending + 批准 | A+B+C | ✅ |
| T-MTX-07 | track_strike | open_loop | `ClusterStrike_Open` | 固定打击坐标，不随目标改分配 | A+B+C | 🔨 Gate B ✅；Gate C 待截图 |
| T-MTX-08 | track_strike | software_closed | `ClusterStrike_Closed` | 跟踪、再分配、engage | A+B+C | 🔨 Gate B ✅；Gate C 待截图 |
| T-MTX-09 | track_strike | human_in_loop | `ClusterStrike_Human` | 开火/再打击 Pending + 批准 | A+B+C | 🔨 Gate B ✅；Gate C 待截图 |

**收口：** T-MTX-01 ~ T-MTX-09 全部 Gate A+B+C ✅ 后，T-SIM-03 方可标完成。

---

## 4. 节点行为面板（docx 专节）

| 任务 ID | 原文要求 | 要实现什么 | 落点 | 交付物 | Gate | 状态 |
|---------|----------|------------|------|--------|------|------|
| T-PNL-01 | 多编队设定与实时拆分组合（11 架） | 5v5 首期验收；11v11 扩展 yaml + Web 向导 | LAG + WEB | formation split/merge + UI | A+B+C | ✅ |
| T-PNL-02 | 编队队形快速设置 ≥3 种 | line_astern / wedge / … 一键切换 | LAG + WEB | FormationPanel | A+B+C | ✅ |
| T-PNL-03 | 探测开关：10km 圈、容量、每目标误差显示 | 开关 PATCH + 2D/3D 雷达 + 误差标注 | LAG + WEB | DetectionPanel | A+B+C | ✅ |
| T-PNL-04 | 识别开关 + 有效识别 + 视频回传小窗 | recognition_enabled + mock video_feed | LAG + WEB | RecognitionPanel | A+B+C | ✅ |
| T-PNL-05 | 自组网：自动补位、自动返航 | reposition + link_policy RTB | LAG + WEB | 事件日志 + 航迹 | A+B+C | ⏸ LAG ✅，C 待 Web |
| T-PNL-06 | 决策模式开关（>2 种） | 3 模式 UI 绑定 `cluster_decision_mode` | CC + WEB | ClusterSidebar | A+B+C | 🔨 |
| T-PNL-07 | 3 预设任务开关 | search / avoidance / strike UI | CC + WEB | ClusterSidebar + StrikeCommandPanel | A+B+C | 🔨 面板已接线；Gate C 截图待补 |
| T-PNL-08 | （隐含）追踪模式 ≥2 | preset_route / proportional_nav / periodic_loop | LAG + WEB | tracking 标签 | A+B+C | ⏸ |

---

## 5. 仿真可视化（docx 专节）

| 任务 ID | 原文要求 | 要实现什么 | 落点 | 交付物 | Gate | 状态 |
|---------|----------|------------|------|--------|------|------|
| T-VIS-01 | 融合多源信息，统一任务态势图 | 2D 主视图：实体+航迹+链路+威胁+覆盖 | WEB | Battlefield2DView | A+B+C | 🔨 |
| T-VIS-02 | 集群通信网络状态监测、视频流回传 | 链路色/质量 + 识别视频窗 | WEB | CommPanel + VideoPanel | A+B+C | 🔨 |
| T-VIS-03 | 二三维联动：位置、链路、任务进度 | 2D↔3D 视角联动；进度 HUD | WEB | 2D/3D + Progress HUD | A+B+C | 🔨 |
| T-VIS-04 | 快速航线规划 ≥3 智能算法 | 算法选择与航迹对比展示 | LAG + WEB | PathPanel + ≥3 算法 | A+B+C | ⏸ |
| T-VIS-05 | 任务方案 + 估算任务时间指标 | Gantt + execution_metrics + cluster_metrics | CC + WEB | Gantt + ProgressPanel | A+B+C | 🔨 |
| T-VIS-06 | UDP/socket 标准接口 | snapshot UDP + Web REST/WS | LAG + WEB | udp_bridge + API | A+B | ⏸ UDP ✅，WS 🔨 |
| T-VIS-07 | 通信控制面板 | 高/低时延、受限、中断、链路、监测 | WEB + LAG | CommunicationControlPanel | A+B+C | 🔨 |
| T-VIS-08 | 网信管理：信息需求体系、条目 20 | 信息分类 Tab + 字段计数 | WEB + DOC | InfoPanel + schema | A+B+C | 🔨 |

---

## 6. 总体功能指标（二）— 仿真/Web 相关

| 任务 ID | 原文 | 优先级 | 要实现什么 | 落点 | 关联 | 状态 |
|---------|------|--------|------------|------|------|------|
| T-OVR-01 | ★1. 分层模块化架构；高低时延；标准接口 | ★ | CC/WEB/LAG 边界；comm 时延模式 | 全部 | T-VIS-06/07 | 🔨 |
| T-OVR-02 | 2. 实时感知；任务建议/动态分配；时间指标；航迹规划 | — | command_decision + cluster_metrics + path | CC + LAG + WEB | T-VIS-05 | 🔨 |
| T-OVR-03 | ★3. 地面站受限时，机间自组网完成任务 | ★ | ground_station_link_down + mesh + 规则决策 | LAG + CC | T-PNL-05 | ⏸ |
| T-OVR-04 | 4. 异构、无中心抗损、补位、断链返航 | — | formation 事件 + reposition + RTB | LAG + WEB | T-PNL-05 | ⏸ |
| T-OVR-05 | 5. 统一交互标准；统一任务态势图 | — | ClusterSnapshot + 2D/3D | LAG + WEB | T-VIS-01 | ⏸ |
| T-OVR-06 | 6. 异构数据交换；身份认证与权限 | — | REST 导入导出；auth 最小实现 | WEB | T-SYS-03 | 🔨 |
| T-OVR-07 | 7. 一站式管理：通信监测、视频、日志 | — | 通信面板 + 视频 + 日志 UI | WEB | T-VIS-02, T-SYS-02 | 🔨 |
| T-OVR-08 | 8. 三维态势；节点、链路、进度 | — | Battlefield3DView + HUD | WEB | T-VIS-03 | 🔨 |
| T-OVR-09 | 9. 有效识别对应目标 | — | EO/recognition + 目标关联 | LAG + WEB | T-PNL-04 | 🔨 |

---

## 7. 系统管理（docx 专节）

| 任务 ID | 原文要求 | 要实现什么 | 落点 | 交付物 | 优先级 | 状态 |
|---------|----------|------------|------|--------|--------|------|
| T-SYS-01 | 数据管理：交换、导入导出、坐标保存 | 场景/坐标 JSON 导入导出 REST | WEB | `/api/v1/data/*` | P1 | 🔨 |
| T-SYS-02 | 队形存储（结构化坐标管理） | formation_store 导出/导入 | LAG + WEB | FormationStorePanel | P1 | ⏸ |
| T-SYS-03 | 支持导入 ≥2 种型号无人机坐标 | aircraft_catalog + 2 机型 yaml + 上传 | LAG + WEB | MixedFleet + Import UI | P1 | ✅ |
| T-SYS-04 | 日志管理 | 集群事件、子系统事件、操作日志 | CC + WEB | cluster_events + LogPanel | P1 | 🔨 |
| T-SYS-05 | 权限管理：用户身份认证与操作权限 | 登录 + 基础 RBAC（会话操作鉴权） | WEB | auth API + 路由守卫 | P2 | 🔨 |

> **说明：** 系统管理不要求企业级完整度，但 **接口与 UI 占位必须存在**，满足答辩「具备能力」；深度安全加固可后续迭代。

---

## 8. clustercontrol/ 工程任务（支撑 T-PLT-01、T-SIM-03）

| 任务 ID | 内容 | 交付物 | 依赖 | 状态 |
|---------|------|--------|------|------|
| T-CC-01 | 包骨架 `clustercontrol/` | README、pyproject | — | 🔨 |
| T-CC-02 | types/config（preset/mode/flight_mode） | `types.py`, `config.py` | T-CC-01 | ⏸ types 草稿在 LAG |
| T-CC-03 | ClusterCoordinator + phase_machine | `coordinator.py` | T-CC-02 | 🔨 |
| T-CC-04 | mission_profile（3 任务定义） | `mission_profile.py` | T-CC-03 | 🔨 |
| T-CC-05 | decision_mode（3 分支） | `decision_mode.py` | T-CC-03 | 🔨 |
| T-CC-06 | command_gate（人机回路） | `command_gate.py` | T-CC-05 | 🔨 |
| T-CC-07 | metrics（coverage/BDA/时间） | `metrics.py` | T-CC-03 | 🔨 |
| T-CC-08 | SessionRunner + lag_env 适配 | `session.py`, `adapter/` | T-CC-03 | 🔨 |
| T-CC-09 | LAG 挂接（combat_config/scheduler/env_base） | 最小 diff 5 文件 | T-CC-03 | 🔨 |
| T-CC-10 | 9 验收 yaml | `envs/.../Cluster*.yaml` | T-MTX-* | 🔨 |

---

## 9. web/ 工程任务（支撑 T-PLT-04、T-VIS-*、T-PNL-*）

### 9.1 后端

| 任务 ID | 内容 | 交付物 | 状态 |
|---------|------|--------|------|
| T-WEB-B01 | FastAPI 骨架 + CORS | `web/backend/app/main.py` | 🔨 |
| T-WEB-B02 | SimulationService（SessionRunner 薄封装） | **禁止**内嵌 jsbsim runner | 🔨 |
| T-WEB-B03 | REST：sessions / config / snapshot | `api/v1/cluster.py` | 🔨 |
| T-WEB-B04 | WebSocket snapshot / log / pending | `api/v1/websocket.py` | 🔨 |
| T-WEB-B05 | command_gate approve/reject API | REST | 🔨 |
| T-WEB-B06 | 数据导入导出 API | `api/v1/data.py` | 🔨 |
| T-WEB-B07 | Auth 最小实现 | `api/v1/auth.py` | 🔨 |

### 9.2 前端 — 共用壳

| 任务 ID | 内容 | 交付物 | 状态 |
|---------|------|--------|------|
| T-WEB-F01 | 项目级路由 + 布局 + 模块 manifest | `app/routes`, `modules/*/manifest.ts` | 🔨 |
| T-WEB-F02 | shared：snapshot 类型、api、ws | `shared/` | 🔨 |
| T-WEB-F03 | modules/training 占位（可扩展） | 空路由 + EmptyState | 🔨 |

### 9.3 前端 — battlefield 内核（借鉴 CAC，拆分结构）

| 任务 ID | 内容 | CAC 参考 | 状态 |
|---------|------|----------|------|
| T-WEB-F10 | Battlefield2DView | `Battlefield2DView.tsx` | 🔨 |
| T-WEB-F11 | Battlefield3DView + 二三维联动 | `Battlefield3DView.tsx` | 🔨 |
| T-WEB-F12 | 雷达/链路/威胁/航迹层 | Radar3D, CommunicationLinks3D | 🔨 |
| T-WEB-F13 | 实体标记、覆盖网格（搜索） | EntityMarkers, SearchCoverageGrid | 🔨 |

### 9.4 前端 — cluster 模块（首期完整）

| 任务 ID | 内容 | CAC 参考 | 状态 |
|---------|------|----------|------|
| T-WEB-F20 | ClusterSidebar（preset + mode） | `ClusterControlSidebar` | 🔨 |
| T-WEB-F21 | ClusterMissionGantt | `ClusterMissionGantt` | 🔨 |
| T-WEB-F22 | ClusterMissionProgressPanel | 同名 | 🔨 |
| T-WEB-F23 | DetectionPanel | docx 探测开关 | ✅ |
| T-WEB-F24 | RecognitionPanel + 视频小窗 | `ClusterRecognitionVideoPanel` | 🔨 |
| T-WEB-F25 | CommunicationPanel + 控制 | `CommunicationPanel` | 🔨 |
| T-WEB-F26 | FormationPanel（队形/拆分） | Formation 系列 panel | 🔨 |
| T-WEB-F27 | PendingCommandBar（人机回路） | approve UI | 🔨 |
| T-WEB-F28 | InfoPanel（三类信息/20 条目） | 新建 | 🔨 |
| T-WEB-F29 | LogPanel | cluster_log WS | 🔨 |
| T-WEB-F30 | ClusterCommandPage（组合页，<500 行） | 拆分自 BattlefieldCommandPage | 🔨 |
| T-WEB-F31 | 验收向导（9 格一键加载 yaml） | 新建 | 🔨 |

---

## 10. 测试与演示任务（横向，支撑全部 Gate）

| 任务 ID | 内容 | 交付物 | 状态 |
|---------|------|--------|------|
| T-TST-01 | `tests/test_cluster_matrix.py`（9 parametrized） | pytest | 🔨 |
| T-TST-02 | `scripts/demo/cluster_matrix_acceptance.py` | Gate B 九格（LIGHT 默认；`CLUSTER_MATRIX_FULL=1` 为 5v5） | ✅ |
| T-TST-03 | `web/e2e/cluster_matrix.spec.ts` | Gate C 九格截图 | 🔨 |
| T-TST-04 | 分项 pytest 映射 T-SIM-01~08 | 见 §12 | ⏸ 部分已有 |
| T-TST-05 | 证据包目录规范 | `docs/acceptance_evidence/` | ✅ |
| T-TST-06 | 填充分册验收报告 | `cluster_acceptance_report.md` | ⏸ 模板已有 |

---

## 11. 文档与投标材料任务

| 任务 ID | 内容 | 交付物 | 状态 |
|---------|------|--------|------|
| T-DOC-01 | 本任务清单维护 | 本文档 | ✅ |
| T-DOC-02 | 实施计划 | `clustercontrol_web_implementation_plan.md` | ✅ |
| T-DOC-03 | 分册验收报告（实施后填写） | `cluster_acceptance_report.md` | ⏸ |
| T-DOC-04 | 更新 cluster_snapshot_schema（cluster 真实字段） | schema v1.1 | 🔨 |
| T-DOC-05 | 承诺函模板（实飞/硬件条款） | `docs/commitment_letter_template.md` | 🔨 |
| T-DOC-06 | 九格 Web 录屏包 | `acceptance_evidence/F-03/` | 🔨 |
| T-DOC-07 | 更新 delivery_closure（重启 Phase 2 决策） | delivery_closure.md | 🔨 |

---

## 12. 任务 ↔ 功能 ID（F-xx）映射

| 功能 ID | 覆盖任务 |
|---------|----------|
| F-01 | T-SIM-01, T-VIS-08 |
| F-02 | T-SIM-02, T-VIS-08 |
| F-03 | T-SIM-03, T-MTX-01~09 |
| F-04 | T-SIM-04, T-PNL-03 |
| F-05 | T-SIM-05, T-PNL-03 |
| F-06 | T-SIM-06, T-VIS-04 |
| F-07 | T-SIM-07, T-PNL-02 |
| F-08 | T-SIM-08, T-PNL-01, T-SYS-03 |
| F-09 | T-VIS-05, T-OVR-02 |
| F-10 | T-VIS-01, T-OVR-05 |
| F-11 | T-VIS-03, T-OVR-08 |
| F-12 | T-PNL-03, T-PNL-04 |
| F-13 | T-VIS-07, T-PNL-05 |
| F-14 | T-PNL-05, T-OVR-04 |
| F-15 | T-MTX-03/06/09, T-WEB-F27 |
| F-16 | T-PNL-08 |

---

## 13. 实施阶段与任务包（建议顺序）

### Phase 0 — 基线（~3 天）

T-CC-01, T-CC-02, T-CC-09（config only）, T-WEB-B01, T-WEB-F01, T-TST-05, T-DOC-07

### Phase 1 — clustercontrol + 九格 Gate A/B（~2 周）

T-CC-03~10, T-MTX-01~09, T-TST-01, T-TST-02

### Phase 2 — web 后端（~1.5 周）

T-WEB-B02~B07, T-VIS-06（WS 部分）

### Phase 3 — web 前端 + 全功能 Gate C（~2.5 周）

T-WEB-F02, T-WEB-F10~F31, T-PNL-*, T-VIS-*, T-OVR-08, T-TST-03

### Phase 4 — 系统管理 + 收口（~1 周）

T-SYS-01~05, T-SIM-07（11v11）, T-DOC-03, T-DOC-06, T-TST-06

### Phase 5 — 可选

T-OVR-01 rl_blend、`flight_mode` 演示（不阻塞 ★）

---

## 14. 完成定义（Definition of Done）

单项任务 **完成** 当且仅当：

1. 代码/配置 merged，且 LAG quick 回归仍绿（cluster 默认关）  
2. 对应 **Gate A** 测试通过（若有）  
3. 对应 **Gate B** demo 可一键复现（若适用）  
4. 对应 **Gate C** Web 截图/录屏入证据包（若适用）  
5. 本文档该任务行状态更新为 ✅  
6. `cluster_acceptance_report.md` 对应行勾选  

**项目级完成（仿真+Web，不含实飞）：**

- §2 T-SIM-01~08 全部 ✅（含 T-MTX 九格）  
- §4 T-PNL-01~08 全部 ✅（11 架可为扩展项，5v5 必选）  
- §5 T-VIS-01~08 全部 ✅  
- §6 T-OVR-01~09 全部 ✅  
- §7 T-SYS-01~05 全部 ✅（最小可用即可）  
- §8~9 clustercontrol + web 工程任务全部 ✅  

---

## 15. 遗漏对照（docx 逐条核对）

| docx 段落 | 是否入清单 | 任务 ID |
|-----------|------------|---------|
| 节点面板 11 架多编队 | ✅ | T-PNL-01 |
| 节点面板 ≥3 队形 | ✅ | T-PNL-02, T-SIM-07 |
| 节点面板 探测开关+10km+误差 | ✅ | T-PNL-03, T-SIM-04/05 |
| 节点面板 识别+视频 | ✅ | T-PNL-04, T-OVR-09 |
| 节点面板 自组网补位返航 | ✅ | T-PNL-05, T-OVR-03/04 |
| 节点面板 3 模式+3 任务 | ✅ | T-PNL-06/07, T-SIM-03, T-MTX-* |
| 仿真可视化 统一态势图 | ✅ | T-VIS-01 |
| 仿真可视化 通信+视频 | ✅ | T-VIS-02 |
| 仿真可视化 二三维联动 | ✅ | T-VIS-03 |
| 仿真可视化 ≥3 路径算法 | ✅ | T-VIS-04, T-SIM-06 |
| 仿真可视化 方案+时间 | ✅ | T-VIS-05 |
| 仿真可视化 UDP/socket | ✅ | T-VIS-06 |
| 仿真可视化 通信控制面板 | ✅ | T-VIS-07 |
| 仿真可视化 网信 20 条目 | ✅ | T-VIS-08, T-SIM-01/02 |
| 系统管理 数据/队形/2 机型 | ✅ | T-SYS-01~03 |
| 系统管理 日志 | ✅ | T-SYS-04 |
| 系统管理 权限 | ✅ | T-SYS-05, T-OVR-06 |
| 总体 1~9（仿真相关） | ✅ | T-OVR-01~09 |
| 软件仿真 1~8 | ✅ | T-SIM-01~08 |
| 平台四模块 | ✅ | T-PLT-01~04 |
| 总体 10~13 硬件 | 📋 排除 | — |
| ★14~▲17 实飞 | 📋 排除 | T-DOC-05 承诺函 |

---

## 16. 修订记录

| 版本 | 日期 | 说明 |
|------|------|------|
| v1.0 | 2026-06-25 | 初版：docx 全量对照任务清单 + 九格 + 工程任务 + DoD |
