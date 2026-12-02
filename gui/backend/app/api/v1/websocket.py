"""
WebSocket实时通信API
"""
from typing import Dict, Set, Optional
import asyncio
import json
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Depends, Query
from sqlalchemy.orm import Session

from app.core.security import decode_token
from app.models.user import User
from database.session import SessionLocal

router = APIRouter()

# ============================================================
#  事件循环引用（供后台同步线程调用异步广播）
# ============================================================
_main_loop: Optional[asyncio.AbstractEventLoop] = None


def set_event_loop(loop: asyncio.AbstractEventLoop):
    """在应用启动时调用，保存主事件循环引用"""
    global _main_loop
    _main_loop = loop


def broadcast_sync(coro):
    """从同步后台线程安全地调用异步广播函数"""
    if _main_loop and _main_loop.is_running():
        future = asyncio.run_coroutine_threadsafe(coro, _main_loop)
        try:
            future.result(timeout=5)
        except Exception as e:
            logging.debug(f"Sync broadcast failed: {e}")
    else:
        logging.warning("No event loop available for WebSocket broadcast")


class ConnectionManager:
    """WebSocket连接管理器"""
    
    # 连接数限制
    MAX_CONNECTIONS_PER_TASK = 50
    MAX_CONNECTIONS_PER_USER = 20
    MAX_TOTAL_CONNECTIONS = 500
    
    def __init__(self):
        # 按任务ID分组的活跃连接
        self.active_connections: Dict[int, Set[WebSocket]] = {}
        # 用户ID到连接的映射
        self.user_connections: Dict[int, Set[WebSocket]] = {}
    
    @property
    def total_connections(self) -> int:
        """当前总连接数"""
        return sum(len(conns) for conns in self.active_connections.values())
    
    async def connect(self, websocket: WebSocket, task_id: int, user_id: int):
        """建立连接（含连接数限制检查）"""
        # 检查总连接数限制
        if self.total_connections >= self.MAX_TOTAL_CONNECTIONS:
            await websocket.close(code=4029, reason="服务器连接数已满")
            return
        
        # 检查每用户连接数限制
        user_count = len(self.user_connections.get(user_id, set()))
        if user_count >= self.MAX_CONNECTIONS_PER_USER:
            await websocket.close(code=4029, reason="用户连接数已达上限")
            return
        
        # 检查每任务连接数限制
        task_count = len(self.active_connections.get(task_id, set()))
        if task_count >= self.MAX_CONNECTIONS_PER_TASK:
            await websocket.close(code=4029, reason="任务连接数已达上限")
            return
        
        await websocket.accept()
        
        if task_id not in self.active_connections:
            self.active_connections[task_id] = set()
        self.active_connections[task_id].add(websocket)
        
        if user_id not in self.user_connections:
            self.user_connections[user_id] = set()
        self.user_connections[user_id].add(websocket)
    
    def disconnect(self, websocket: WebSocket, task_id: int, user_id: int):
        """断开连接"""
        if task_id in self.active_connections:
            self.active_connections[task_id].discard(websocket)
            if not self.active_connections[task_id]:
                del self.active_connections[task_id]
        
        if user_id in self.user_connections:
            self.user_connections[user_id].discard(websocket)
            if not self.user_connections[user_id]:
                del self.user_connections[user_id]
    
    async def send_personal(self, message: dict, websocket: WebSocket):
        """发送个人消息"""
        await websocket.send_json(message)
    
    async def broadcast_to_task(self, message: dict, task_id: int):
        """向任务的所有订阅者广播消息"""
        if task_id in self.active_connections:
            dead_connections = []
            for connection in self.active_connections[task_id]:
                try:
                    await connection.send_json(message)
                except Exception as e:
                    logging.debug(f"WebSocket send failed for task {task_id}: {e}")
                    dead_connections.append(connection)
            # 清理已断开的连接
            for conn in dead_connections:
                self.active_connections[task_id].discard(conn)
    
    async def broadcast_to_user(self, message: dict, user_id: int):
        """向用户的所有连接广播消息"""
        if user_id in self.user_connections:
            dead_connections = []
            for connection in self.user_connections[user_id]:
                try:
                    await connection.send_json(message)
                except Exception as e:
                    logging.debug(f"WebSocket send failed for user {user_id}: {e}")
                    dead_connections.append(connection)
            # 清理已断开的连接
            for conn in dead_connections:
                self.user_connections[user_id].discard(conn)


# 全局连接管理器实例
manager = ConnectionManager()


def get_user_from_token(token: str, db: Session) -> Optional[User]:
    """从token获取用户"""
    payload = decode_token(token)
    if payload is None:
        return None
    
    user_id = payload.get("sub")
    if user_id is None:
        return None
    
    return db.query(User).filter(User.id == user_id).first()


@router.websocket("/training/{task_id}")
async def training_websocket(
    websocket: WebSocket,
    task_id: int,
    token: str = Query(...),
):
    """训练任务实时进度WebSocket"""
    # WebSocket端点不能使用 Depends(get_db)，需要手动管理数据库会话
    db: Session = SessionLocal()
    user_id: Optional[int] = None
    try:
        user = get_user_from_token(token, db)
        if not user:
            await websocket.close(code=4001, reason="认证失败")
            return
        
        user_id = user.id
        # 认证完成后立即关闭数据库会话，避免长时间占用连接
        db.close()
        db = None
        
        await manager.connect(websocket, task_id, user_id)
        
        # 发送连接成功消息
        await manager.send_personal({
            "type": "connected",
            "message": f"已连接到任务 {task_id} 的实时更新"
        }, websocket)
        
        try:
            while True:
                # 接收客户端消息（如心跳）
                data = await websocket.receive_text()
                
                # 兼容处理：原始文本 "ping" 或 JSON {"type": "ping"}
                if data.strip().lower() == "ping":
                    await manager.send_personal({"type": "pong"}, websocket)
                    continue
                
                try:
                    message = json.loads(data)
                except json.JSONDecodeError:
                    continue  # 忽略无法解析的消息
                
                if message.get("type") == "ping":
                    await manager.send_personal({"type": "pong"}, websocket)
                
        except WebSocketDisconnect:
            manager.disconnect(websocket, task_id, user_id)
        except Exception as e:
            logging.error(f"WebSocket error for task {task_id}: {e}")
            manager.disconnect(websocket, task_id, user_id)
    
    finally:
        if db is not None:
            db.close()


async def broadcast_training_progress(task_id: int, progress_data: dict):
    """广播训练进度更新（供TrainingExecutor调用）"""
    await manager.broadcast_to_task({
        "type": "progress",
        "task_id": task_id,
        "data": progress_data
    }, task_id)


async def broadcast_training_log(task_id: int, log_message: str, level: str = "info"):
    """广播训练日志（供TrainingExecutor调用）"""
    await manager.broadcast_to_task({
        "type": "log",
        "task_id": task_id,
        "level": level,
        "message": log_message
    }, task_id)


async def broadcast_training_status(task_id: int, status: str, user_id: int):
    """广播任务状态变化"""
    await manager.broadcast_to_task({
        "type": "status",
        "task_id": task_id,
        "status": status
    }, task_id)
    
    # 同时通知用户（用于更新任务列表）
    await manager.broadcast_to_user({
        "type": "task_status_changed",
        "task_id": task_id,
        "status": status
    }, user_id)


async def broadcast_simulation_state(task_id: int, state: dict):
    """广播仿真状态到任务订阅者（供训练进程回调）
    
    Args:
        task_id: 训练任务 ID
        state: 仿真状态数据，包含 aircrafts, missiles, threat_zones 等
    """
    await manager.broadcast_to_task({
        "type": "simulation_state",
        "task_id": task_id,
        "data": state
    }, task_id)


# ============================================================
#  全局训练数据流 WebSocket（供 TasksPage 列表实时刷新）
# ============================================================

class GlobalStreamManager:
    """全局训练数据流连接管理器"""

    def __init__(self):
        self.connections: Set[WebSocket] = set()

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.connections.add(websocket)

    def disconnect(self, websocket: WebSocket):
        self.connections.discard(websocket)

    async def broadcast(self, message: dict):
        dead = []
        for ws in self.connections:
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.connections.discard(ws)


global_stream = GlobalStreamManager()


@router.websocket("/training/global/stream")
async def global_training_stream(
    websocket: WebSocket,
    token: str = Query(...),
):
    """全局训练数据流 — 推送所有运行中任务的状态更新"""
    db: Session = SessionLocal()
    try:
        user = get_user_from_token(token, db)
        if not user:
            await websocket.close(code=4001, reason="认证失败")
            return
        db.close()
        db = None

        await global_stream.connect(websocket)
        await websocket.send_json({
            "type": "connected",
            "message": "已连接全局训练数据流"
        })

        try:
            while True:
                data = await websocket.receive_text()
                if data.strip().lower() == "ping":
                    await websocket.send_json({"type": "pong"})
                    continue
                try:
                    msg = json.loads(data)
                except json.JSONDecodeError:
                    continue
                if msg.get("type") == "ping":
                    await websocket.send_json({"type": "pong"})
        except WebSocketDisconnect:
            global_stream.disconnect(websocket)
        except Exception as e:
            logging.error(f"Global stream WebSocket error: {e}")
            global_stream.disconnect(websocket)
    finally:
        if db is not None:
            db.close()


async def broadcast_global_training_update(task_id: int, data: dict):
    """向全局流广播训练任务更新（供 _run_training 调用）"""
    await global_stream.broadcast({
        "type": "status",
        "task_id": task_id,
        "data": data,
    })


# ============================================================
#  战场态势 WebSocket
# ============================================================

class BattlefieldManager:
    """战场态势WebSocket连接管理器"""

    def __init__(self):
        self.connections: Dict[str, Set[WebSocket]] = {}  # mission_id -> connections

    async def connect(self, websocket: WebSocket, mission_id: str):
        await websocket.accept()
        if mission_id not in self.connections:
            self.connections[mission_id] = set()
        self.connections[mission_id].add(websocket)

    def disconnect(self, websocket: WebSocket, mission_id: str):
        if mission_id in self.connections:
            self.connections[mission_id].discard(websocket)
            if not self.connections[mission_id]:
                del self.connections[mission_id]

    async def broadcast(self, mission_id: str, message: dict):
        if mission_id in self.connections:
            dead = []
            for ws in self.connections[mission_id]:
                try:
                    await ws.send_json(message)
                except Exception:
                    dead.append(ws)
            for ws in dead:
                self.connections[mission_id].discard(ws)


battlefield_manager = BattlefieldManager()


@router.websocket("/battlefield/{mission_id}")
async def battlefield_websocket(
    websocket: WebSocket,
    mission_id: str,
    token: str = Query(default=""),
):
    """战场态势实时数据WebSocket"""
    db: Session = SessionLocal()
    try:
        # token 为空时允许连接（演示模式），否则验证
        if token:
            user = get_user_from_token(token, db)
            if not user:
                await websocket.close(code=4001, reason="认证失败")
                return
        db.close()
        db = None

        await battlefield_manager.connect(websocket, mission_id)
        await websocket.send_json({
            "type": "connected",
            "message": f"已连接战场态势流: {mission_id}",
        })

        try:
            while True:
                data = await websocket.receive_text()
                if data.strip().lower() == "ping":
                    await websocket.send_json({"type": "pong"})
                    continue
                try:
                    msg = json.loads(data)
                except json.JSONDecodeError:
                    continue
                if msg.get("type") == "ping":
                    await websocket.send_json({"type": "pong"})
        except WebSocketDisconnect:
            battlefield_manager.disconnect(websocket, mission_id)
        except Exception as e:
            logging.error(f"Battlefield WebSocket error for {mission_id}: {e}")
            battlefield_manager.disconnect(websocket, mission_id)
    finally:
        if db is not None:
            db.close()


@router.websocket("/battlefield")
async def battlefield_websocket_default(
    websocket: WebSocket,
    token: str = Query(default=""),
):
    """战场态势实时数据WebSocket（无 mission_id，使用默认频道）"""
    await battlefield_websocket(websocket, "default", token)


async def broadcast_battlefield_state(mission_id: str, state: dict):
    """广播战场态势更新；顺带采样集群任务轨迹。"""
    try:
        _maybe_record_cluster_trajectory(mission_id, state if isinstance(state, dict) else {})
    except Exception:
        logging.getLogger(__name__).debug(
            "cluster trajectory sample skipped mission=%s", mission_id, exc_info=True
        )
    await battlefield_manager.broadcast(mission_id, {
        "type": "battlefield_state",
        "data": state,
    })


def _maybe_record_cluster_trajectory(mission_id: str, state: dict) -> None:
    """从 mission_id / state 解析 runtime_task_id 并写入轨迹采样。"""
    import re

    task_id = state.get("runtime_task_id") or state.get("cluster_runtime_task_id")
    if task_id is None:
        m = re.match(r"^cluster_task_(\d+)$", str(mission_id or "").strip())
        if m:
            task_id = int(m.group(1))
    if task_id is None:
        return
    from app.services.cluster_trajectory_service import cluster_trajectory_service

    cluster_trajectory_service.record_from_ws_state(int(task_id), state)


# ============================================================
#  编队监控 WebSocket
# ============================================================

class FormationMonitorManager:
    """编队监控WebSocket连接管理器"""

    def __init__(self):
        self.connections: Dict[int, Set[WebSocket]] = {}

    async def connect(self, websocket: WebSocket, task_id: int):
        await websocket.accept()
        if task_id not in self.connections:
            self.connections[task_id] = set()
        self.connections[task_id].add(websocket)

    def disconnect(self, websocket: WebSocket, task_id: int):
        if task_id in self.connections:
            self.connections[task_id].discard(websocket)
            if not self.connections[task_id]:
                del self.connections[task_id]

    async def broadcast(self, task_id: int, message: dict):
        if task_id in self.connections:
            dead = []
            for ws in self.connections[task_id]:
                try:
                    await ws.send_json(message)
                except Exception:
                    dead.append(ws)
            for ws in dead:
                self.connections[task_id].discard(ws)


formation_manager = FormationMonitorManager()


@router.websocket("/training/{task_id}/formation-monitor")
async def formation_monitor_websocket(
    websocket: WebSocket,
    task_id: int,
    token: str = Query(...),
):
    """编队训练实时监控WebSocket"""
    db: Session = SessionLocal()
    try:
        user = get_user_from_token(token, db)
        if not user:
            await websocket.close(code=4001, reason="认证失败")
            return
        db.close()
        db = None

        await formation_manager.connect(websocket, task_id)
        await websocket.send_json({
            "type": "connected",
            "message": f"已连接编队监控: task {task_id}",
        })

        try:
            while True:
                data = await websocket.receive_text()
                if data.strip().lower() == "ping":
                    await websocket.send_json({"type": "pong"})
                    continue
                try:
                    msg = json.loads(data)
                except json.JSONDecodeError:
                    continue
                if msg.get("type") == "ping":
                    await websocket.send_json({"type": "pong"})
        except WebSocketDisconnect:
            formation_manager.disconnect(websocket, task_id)
        except Exception as e:
            logging.error(f"Formation monitor WebSocket error for task {task_id}: {e}")
            formation_manager.disconnect(websocket, task_id)
    finally:
        if db is not None:
            db.close()


async def broadcast_formation_state(task_id: int, state: dict):
    """广播编队状态更新"""
    await formation_manager.broadcast(task_id, {
        "type": "formation_state",
        "data": state,
    })


# ============================================================
#  集群任务日志 WebSocket
# ============================================================

class ClusterLogManager:
    """集群任务日志 WebSocket 连接管理器"""

    def __init__(self):
        self.connections: Dict[int, Set[WebSocket]] = {}

    async def connect(self, websocket: WebSocket, task_id: int):
        await websocket.accept()
        if task_id not in self.connections:
            self.connections[task_id] = set()
        self.connections[task_id].add(websocket)

    def disconnect(self, websocket: WebSocket, task_id: int):
        if task_id in self.connections:
            self.connections[task_id].discard(websocket)
            if not self.connections[task_id]:
                del self.connections[task_id]

    async def broadcast(self, task_id: int, message: dict):
        if task_id in self.connections:
            dead = []
            for ws in self.connections[task_id]:
                try:
                    await ws.send_json(message)
                except Exception:
                    dead.append(ws)
            for ws in dead:
                self.connections[task_id].discard(ws)


cluster_log_manager = ClusterLogManager()


@router.websocket("/cluster/{task_id}/logs")
async def cluster_log_websocket(
    websocket: WebSocket,
    task_id: int,
    token: str = Query(...),
):
    """集群任务日志实时订阅"""
    db: Session = SessionLocal()
    try:
        user = get_user_from_token(token, db)
        if not user:
            await websocket.close(code=4001, reason="认证失败")
            return
        db.close()
        db = None

        await cluster_log_manager.connect(websocket, task_id)
        await websocket.send_json({
            "type": "connected",
            "message": f"已连接集群任务日志流: task {task_id}",
            "task_id": task_id,
        })

        try:
            while True:
                data = await websocket.receive_text()
                if data.strip().lower() == "ping":
                    await websocket.send_json({"type": "pong"})
                    continue
                try:
                    msg = json.loads(data)
                except json.JSONDecodeError:
                    continue
                if msg.get("type") == "ping":
                    await websocket.send_json({"type": "pong"})
        except WebSocketDisconnect:
            cluster_log_manager.disconnect(websocket, task_id)
        except Exception as e:
            logging.error(f"Cluster log WebSocket error for task {task_id}: {e}")
            cluster_log_manager.disconnect(websocket, task_id)
    finally:
        if db is not None:
            db.close()


async def broadcast_cluster_log(task_id: int, log_item: dict):
    """广播集群任务日志条目"""
    await cluster_log_manager.broadcast(task_id, {
        "type": "cluster_log",
        "task_id": task_id,
        "data": log_item,
    })


async def _close_websocket_set(connections: Set[WebSocket]) -> None:
    for ws in list(connections):
        try:
            await ws.close(code=1001)
        except Exception:
            logging.debug("WebSocket close failed during shutdown", exc_info=True)


async def close_all_websockets() -> None:
    """Force-close all app WebSockets so uvicorn reload is not stuck waiting."""
    for task_conns in list(manager.active_connections.values()):
        await _close_websocket_set(task_conns)
    manager.active_connections.clear()
    manager.user_connections.clear()

    await _close_websocket_set(set(global_stream.connections))
    global_stream.connections.clear()

    for mission_conns in list(battlefield_manager.connections.values()):
        await _close_websocket_set(mission_conns)
    battlefield_manager.connections.clear()

    for task_conns in list(formation_manager.connections.values()):
        await _close_websocket_set(task_conns)
    formation_manager.connections.clear()

    for task_conns in list(cluster_log_manager.connections.values()):
        await _close_websocket_set(task_conns)
    cluster_log_manager.connections.clear()
