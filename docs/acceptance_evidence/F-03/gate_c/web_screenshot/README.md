# Gate C — Web 可视化证据（F-03 搜索三格）

本目录存放 **人工录屏 / 截图**，供答辩验收。自动化字段校验见上级 `gate_c_report.json`。

## 必填（每格 ≥2 张截图 或 1 段录屏）

| 用例 | 建议截图 |
|------|----------|
| F-03-01 open_loop | 固定 patrol 航线；覆盖率只读；编队未 split |
| F-03-02 software_closed | 覆盖率曲线上涨；split/补扫事件；RTB→complete |
| F-03-03 human_in_loop | H1 搜索区 override 前后对比；识别面板 |

## 环境

Web 后端须走 `clustercontrol.SessionRunner`（默认 `LAG_USE_SESSION_RUNNER=1`）。

```powershell
$env:LAG_USE_SESSION_RUNNER = "1"
# 启动 gui/backend 后打开 battlefield cluster 模式
```

## 文件命名

```
F-03-01_open_coverage.png
F-03-02_closed_split.png
F-03-03_human_h1_before.png
F-03-03_human_h1_after.png
web_recording.mp4   # 可选整段录屏
```
