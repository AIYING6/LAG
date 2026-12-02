# LAG GUI（CAC Web 移植）

集群指挥完整 UI 来自 CAC `web`，仿真通过 **`clustercontrol.SessionRunner`** 驱动（不直接嵌 JSBSim Runner）。

## 前置

```powershell
cd D:\Code\RL\LAG-master
pip install -e ./clustercontrol
pip install -r requirements-train.txt
pip install -r gui/backend/requirements.txt
```

## 启动

一键启动（推荐）：起后端 + 前端，并打开集群控制页。

```powershell
.\scripts\start_gui.ps1
# 创建桌面图标「LAG集群控制」后，双击即可
.\scripts\install_desktop_shortcut.ps1
```

手动分终端启动：

```powershell
# 终端 1 — 后端 (端口 8000)
cd gui/backend
copy .env.example .env   # 首次；确认 LAG_USE_SESSION_RUNNER=1
python main.py

# 终端 2 — 前端 (端口 3001)
cd gui/frontend
npm install
npm run dev
```

浏览器打开 http://localhost:3001/battlefield?mode=cluster → 登录页在 `LAG_DEV_AUTH_BYPASS=1` 下可免 token 访问 API。

## 集群搜索（F-03 Web）

**入口（任选其一）：**

1. 顶栏菜单 **集群搜索** → 自动打开集群模式  
2. 或 **仿真推演** → 页内顶部点 **集群控制**（不要停在「仿真推演」）  
3. 或直接访问：`http://localhost:3001/battlefield?mode=cluster&preset=search`

**操作步骤：**

1. 顶栏 **集群搜索**（或 **仿真推演** → 页内 **集群控制**）
2. 左侧栏标题应为 **集群搜索**（不是 CAC 的「蓝方主编队」）
3. **地图画框** 设置作战范围 → **开始搜索**
4. 2D 地图：红方 UAV 巡逻、覆盖格变绿、左上角进度

**注意：** search 任务 **必须** 后端 SessionRunner；后端未启动时不会走本地假演示。

### 自动化校验（无浏览器）

```powershell
# Gate C snapshot 字段（与 Web 同源 adapter）
python scripts/demo/cluster_matrix_gate_c.py

# WS adapter 单元测试
pytest tests/test_lag_snapshot_ws_adapter.py -q
```

WebSocket：`/api/v1/ws/battlefield/{mission_id}` 推送 `battlefield_state`（含 `cluster_coverage_grid_cells`、`cluster_mission_progress`）。

## 环境变量

| 变量 | 默认 | 说明 |
|------|------|------|
| `LAG_USE_SESSION_RUNNER` | `1`（代码默认；`.env.example` 同为 `1`） | `1` 走 SessionRunner；`0` 走旧 ClusterJSBSimRunner。**search / cluster_avoidance 验收必须为 `1`** |
| `LAG_DEV_AUTH_BYPASS` | `1` | 开发态免 JWT，自动使用 admin 用户 |

验收指标 Web 路径以 `gui/` 为准（CAC 全栈 UI）。
