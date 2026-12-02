"""系统与集群权限码常量（禁止在业务代码中散落字符串）。"""

from __future__ import annotations

from typing import Dict, List, Set, Tuple

# ---------------------------------------------------------------------------
# System
# ---------------------------------------------------------------------------
SYSTEM_USER_READ = "system.user.read"
SYSTEM_USER_WRITE = "system.user.write"

SYSTEM_PERMISSION_READ = "system.permission.read"
SYSTEM_PERMISSION_WRITE = "system.permission.write"
SYSTEM_PERMISSION_MANAGE = "system.permission.manage"

SYSTEM_LOG_READ = "system.log.read"
SYSTEM_LOG_EXPORT = "system.log.export"
SYSTEM_LOG_DELETE = "system.log.delete"
SYSTEM_LOG_MANAGE = "system.log.manage"

SYSTEM_DATA_READ = "system.data.read"
SYSTEM_DATA_IMPORT = "system.data.import"
SYSTEM_DATA_EXPORT = "system.data.export"
SYSTEM_DATA_DELETE = "system.data.delete"
SYSTEM_DATA_MANAGE = "system.data.manage"

# ---------------------------------------------------------------------------
# Cluster（细粒度 + 用户文档中的简写码）
# ---------------------------------------------------------------------------
CLUSTER_READ = "cluster.read"
CLUSTER_WRITE = "cluster.write"
CLUSTER_CONTROL = "cluster.control"

CLUSTER_TASK_READ = "cluster.task.read"
CLUSTER_TASK_CREATE = "cluster.task.create"
CLUSTER_TASK_CONTROL = "cluster.task.control"
CLUSTER_TASK_DELETE = "cluster.task.delete"

CLUSTER_TEMPLATE_READ = "cluster.template.read"
CLUSTER_TEMPLATE_SAVE = "cluster.template.save"
CLUSTER_TEMPLATE_DELETE = "cluster.template.delete"

CLUSTER_RESULT_READ = "cluster.result.read"
CLUSTER_RESULT_SAVE = "cluster.result.save"

CLUSTER_DATA_IMPORT = "cluster.data.import"
CLUSTER_DATA_EXPORT = "cluster.data.export"

CLUSTER_LOG_READ = "cluster.log.read"
CLUSTER_LOG_EXPORT = "cluster.log.export"

ADMIN_WILDCARD = "*"

DATA_SCOPE_OWN = "own"
DATA_SCOPE_ASSIGNED = "assigned"
DATA_SCOPE_ALL = "all"

EFFECT_ALLOW = "allow"
EFFECT_DENY = "deny"

# 简写码 <-> 细粒度码：鉴权时任一侧命中即通过
PERMISSION_ALIASES: Dict[str, Tuple[str, ...]] = {
    CLUSTER_READ: (CLUSTER_TASK_READ,),
    CLUSTER_WRITE: (CLUSTER_TASK_CREATE,),
    CLUSTER_CONTROL: (CLUSTER_TASK_CONTROL,),
    SYSTEM_PERMISSION_MANAGE: (SYSTEM_PERMISSION_WRITE, SYSTEM_PERMISSION_READ),
    SYSTEM_DATA_MANAGE: (
        SYSTEM_DATA_READ,
        SYSTEM_DATA_IMPORT,
        SYSTEM_DATA_EXPORT,
        SYSTEM_DATA_DELETE,
    ),
    SYSTEM_LOG_MANAGE: (
        SYSTEM_LOG_READ,
        SYSTEM_LOG_EXPORT,
        SYSTEM_LOG_DELETE,
    ),
}


def expand_permission_codes(permission_code: str) -> Set[str]:
    """返回与给定权限码等价的全部码（含自身）。"""
    codes: Set[str] = {permission_code}
    for alias, targets in PERMISSION_ALIASES.items():
        if permission_code == alias:
            codes.update(targets)
        if permission_code in targets:
            codes.add(alias)
            codes.update(targets)
    return codes


# (code, module, resource, action, description)
PERMISSION_CATALOG: List[Tuple[str, str, str, str, str]] = [
    (SYSTEM_USER_READ, "system", "user", "read", "查看用户"),
    (SYSTEM_USER_WRITE, "system", "user", "write", "创建、编辑、禁用用户"),
    (SYSTEM_PERMISSION_READ, "system", "permission", "read", "查看权限"),
    (SYSTEM_PERMISSION_WRITE, "system", "permission", "write", "分配权限"),
    (SYSTEM_PERMISSION_MANAGE, "system", "permission", "manage", "管理系统权限（仅管理员）"),
    (SYSTEM_LOG_READ, "system", "log", "read", "查看系统日志"),
    (SYSTEM_LOG_EXPORT, "system", "log", "export", "导出系统日志"),
    (SYSTEM_LOG_DELETE, "system", "log", "delete", "删除或清理系统日志"),
    (SYSTEM_LOG_MANAGE, "system", "log", "manage", "管理系统日志与保留策略"),
    (SYSTEM_DATA_READ, "system", "data", "read", "查看数据资产"),
    (SYSTEM_DATA_IMPORT, "system", "data", "import", "导入平台数据"),
    (SYSTEM_DATA_EXPORT, "system", "data", "export", "导出平台数据"),
    (SYSTEM_DATA_DELETE, "system", "data", "delete", "删除数据资产"),
    (SYSTEM_DATA_MANAGE, "system", "data", "manage", "管理全系统数据（仅管理员）"),
    (CLUSTER_READ, "cluster", "task", "read", "查看集群任务和态势"),
    (CLUSTER_WRITE, "cluster", "task", "write", "编辑任务参数、航线、威胁区"),
    (CLUSTER_CONTROL, "cluster", "task", "control", "启停、暂停、编队控制、人工审批"),
    (CLUSTER_TASK_READ, "cluster", "task", "read", "查看集群任务"),
    (CLUSTER_TASK_CREATE, "cluster", "task", "create", "创建集群任务"),
    (CLUSTER_TASK_CONTROL, "cluster", "task", "control", "控制集群任务"),
    (CLUSTER_TASK_DELETE, "cluster", "task", "delete", "删除集群任务"),
    (CLUSTER_TEMPLATE_READ, "cluster", "template", "read", "查看集群模板"),
    (CLUSTER_TEMPLATE_SAVE, "cluster", "template", "save", "保存任务模板"),
    (CLUSTER_TEMPLATE_DELETE, "cluster", "template", "delete", "删除或重命名集群模板"),
    (CLUSTER_RESULT_READ, "cluster", "result", "read", "查看任务运行结果"),
    (CLUSTER_RESULT_SAVE, "cluster", "result", "save", "保存运行结果为数据资产"),
    (CLUSTER_DATA_IMPORT, "cluster", "data", "import", "导入任务配置、坐标、威胁区等"),
    (CLUSTER_DATA_EXPORT, "cluster", "data", "export", "导出任务配置和任务数据"),
    (CLUSTER_LOG_READ, "cluster", "log", "read", "查看集群任务日志"),
    (CLUSTER_LOG_EXPORT, "cluster", "log", "export", "导出任务日志"),
]

# role -> list of (permission_code, data_scope)
# admin 使用代码短路通配。普通用户默认可读可控本人任务；导入/导出/保存默认无。
ROLE_DEFAULT_PERMISSIONS: Dict[str, List[Tuple[str, str]]] = {
    "user": [
        (CLUSTER_READ, DATA_SCOPE_OWN),
        (CLUSTER_WRITE, DATA_SCOPE_OWN),
        (CLUSTER_CONTROL, DATA_SCOPE_OWN),
        (CLUSTER_TASK_READ, DATA_SCOPE_OWN),
        (CLUSTER_TASK_CREATE, DATA_SCOPE_OWN),
        (CLUSTER_TASK_CONTROL, DATA_SCOPE_OWN),
        (CLUSTER_TASK_DELETE, DATA_SCOPE_OWN),
        (CLUSTER_TEMPLATE_READ, DATA_SCOPE_OWN),
        (CLUSTER_LOG_READ, DATA_SCOPE_OWN),
        (CLUSTER_RESULT_READ, DATA_SCOPE_OWN),
    ],
    "developer": [
        (CLUSTER_READ, DATA_SCOPE_OWN),
        (CLUSTER_WRITE, DATA_SCOPE_OWN),
        (CLUSTER_CONTROL, DATA_SCOPE_OWN),
        (CLUSTER_TASK_READ, DATA_SCOPE_OWN),
        (CLUSTER_TASK_CREATE, DATA_SCOPE_OWN),
        (CLUSTER_TASK_CONTROL, DATA_SCOPE_OWN),
        (CLUSTER_TASK_DELETE, DATA_SCOPE_OWN),
        (CLUSTER_TEMPLATE_READ, DATA_SCOPE_OWN),
        (CLUSTER_LOG_READ, DATA_SCOPE_OWN),
        (CLUSTER_RESULT_READ, DATA_SCOPE_OWN),
    ],
}

SCOPED_PERMISSIONS = frozenset(
    {
        CLUSTER_READ,
        CLUSTER_WRITE,
        CLUSTER_CONTROL,
        CLUSTER_TASK_READ,
        CLUSTER_TASK_CONTROL,
        CLUSTER_TASK_DELETE,
        CLUSTER_LOG_READ,
        CLUSTER_LOG_EXPORT,
        CLUSTER_DATA_IMPORT,
        CLUSTER_DATA_EXPORT,
        CLUSTER_RESULT_READ,
        CLUSTER_RESULT_SAVE,
        CLUSTER_TEMPLATE_READ,
        CLUSTER_TEMPLATE_SAVE,
        SYSTEM_DATA_READ,
        SYSTEM_DATA_EXPORT,
        SYSTEM_DATA_DELETE,
        SYSTEM_LOG_READ,
        SYSTEM_LOG_EXPORT,
    }
)
