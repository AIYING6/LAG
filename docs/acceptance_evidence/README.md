# 验收证据包目录

本目录存放 [clustercontrol_web_implementation_plan.md](../clustercontrol_web_implementation_plan.md) §5.2 定义的 **Gate A / B / C** 证据。

> **不要提交大体积录屏到 git**（若需归档，放网盘并在 `cluster_acceptance_report.md` 填链接）。小截图、test.log、cli_demo.txt 可提交。

---

## 目录约定

```text
docs/acceptance_evidence/
├── README.md                 # 本文件
├── F-01/                     # 三类信息
│   ├── test.log
│   ├── cli_demo.txt
│   └── web_screenshot/
├── F-02/
├── F-03/
│   ├── F-03-01/              # search × open_loop（九格各占一格）
│   ├── F-03-02/
│   …
│   └── F-03-09/
├── F-04/ … F-16/
```

---

## 每功能最低证据

| Gate | 文件 | 说明 |
|------|------|------|
| **A** | `test.log` | `pytest <test_id> -v` 完整输出，末行含 passed |
| **B** | `cli_demo.txt` | demo 脚本终端摘录，含关键指标行 |
| **C** | `web_screenshot/*.png` | ≥2 张：全览 + 差异特写 |
| **C**（九格必填） | `web_recording.mp4` 或外链 | 整段操作录屏 |

九格矩阵（F-03-01 ~ F-03-09）另附 `checklist.md`（复制计划 §6.4 检查单并勾选）。

---

## 生成命令（实施后可用）

```powershell
# 九格 CLI + 证据骨架
.\scripts\demo\cluster_matrix_acceptance.ps1 -Steps 500 -EvidenceDir docs/acceptance_evidence/F-03

# 单格 pytest 日志
pytest tests/test_cluster_matrix.py::test_matrix_search_open -v *> docs/acceptance_evidence/F-03/F-03-01/test.log
```

---

## 与分册报告关系

填完证据后，在本文 §2 汇总表中将 ⏸ 改为 ✅，并在 §3 填入截图/录屏链接。任务 ID 与功能 ID 对照见 [technical_requirements_task_checklist.md](./technical_requirements_task_checklist.md) §12。
