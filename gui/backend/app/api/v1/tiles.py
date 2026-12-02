"""
离线地图瓦片服务 - 从 MBTiles 文件提供瓦片

使用方式：
1. 准备 .mbtiles 文件（可用 tools/prepare_offline_tiles.py 生成）
2. 默认优先使用仓库根目录 satellite-2017-11-02_china_beijing.mbtiles
3. 也可放入 gui/backend/data/map_tiles.mbtiles 作为后备
4. 前端 Leaflet 配置 url: "/api/v1/tiles/{z}/{x}/{y}.png"

MBTiles 规范使用 TMS 坐标系，y 轴方向与 Leaflet XYZ 相反，
后端自动进行 y 轴翻转 (tms_y = (2^z - 1) - y)。
"""

import sqlite3
import threading
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException, Response
from loguru import logger

router = APIRouter()

# MBTiles 持久化只读连接（避免 Windows 下频繁 open/close 导致 file locking 冲突）
_conn: Optional[sqlite3.Connection] = None
_conn_lock = threading.Lock()

_BACKEND_ROOT = Path(__file__).resolve().parents[3]  # gui/backend
_REPO_ROOT = Path(__file__).resolve().parents[5]  # LAG-master

# MBTiles 文件搜索路径（按优先级）
MBTILES_SEARCH_PATHS = [
    _REPO_ROOT / "satellite-2017-11-02_china_beijing.mbtiles",
    _BACKEND_ROOT / "data" / "map_tiles.mbtiles",
    _BACKEND_ROOT / "map_tiles.mbtiles",
]

# 找到实际存在的 MBTiles 文件
_MBTILES_PATH: Optional[Path] = None


def _resolve_mbtiles_path() -> Optional[Path]:
    """查找可用的 MBTiles 文件"""
    global _MBTILES_PATH
    if _MBTILES_PATH is not None and _MBTILES_PATH.exists():
        return _MBTILES_PATH
    for p in MBTILES_SEARCH_PATHS:
        if p.exists():
            _MBTILES_PATH = p
            logger.info(f"[Tiles] 找到 MBTiles 文件: {p}")
            return p
    return None


def _get_conn() -> Optional[sqlite3.Connection]:
    """获取持久化的只读 SQLite 连接，必要时重新建立。"""
    global _conn
    mbtiles_path = _resolve_mbtiles_path()
    if mbtiles_path is None:
        return None

    with _conn_lock:
        if _conn is not None:
            try:
                _conn.execute("SELECT 1")
                return _conn
            except sqlite3.Error:
                try:
                    _conn.close()
                except Exception:
                    pass
                _conn = None

        if _conn is None:
            _conn = sqlite3.connect(
                f"file:{mbtiles_path}?mode=ro",
                uri=True,
                check_same_thread=False,
            )
        return _conn


def _get_tile_data(z: int, x: int, y: int) -> Optional[bytes]:
    """
    从 MBTiles 查询瓦片数据。
    Leaflet 使用 XYZ (Slippy Map)，MBTiles 使用 TMS，需要翻转 y。
    """
    conn = _get_conn()
    if conn is None:
        return None

    tms_y = (2**z - 1) - y

    try:
        with _conn_lock:
            cursor = conn.execute(
                "SELECT tile_data FROM tiles WHERE zoom_level = ? AND tile_column = ? AND tile_row = ?",
                (z, x, tms_y),
            )
            row = cursor.fetchone()
            if row:
                return row[0]
    except sqlite3.Error as e:
        logger.error(f"[Tiles] 查询瓦片失败 z={z} x={x} y={y}: {e}")
    return None


def _detect_mime_type(z: int, x: int, y: int) -> str:
    """通过 MBTiles metadata 检测瓦片格式，默认 png"""
    conn = _get_conn()
    if conn is None:
        return "image/png"

    try:
        with _conn_lock:
            cursor = conn.execute(
                "SELECT value FROM metadata WHERE name = 'format'"
            )
            row = cursor.fetchone()
            if row:
                fmt = row[0].lower()
                if fmt == "jpg" or fmt == "jpeg":
                    return "image/jpeg"
                if fmt == "webp":
                    return "image/webp"
                if fmt == "pbf" or fmt == "mvt":
                    return "application/x-protobuf"
    except sqlite3.Error:
        pass
    return "image/png"


@router.get("/{z}/{x}/{y}.png", summary="获取离线地图瓦片")
def get_tile(z: int, x: int, y: int):
    """
    提供 MBTiles 离线瓦片，适配 Leaflet XYZ 坐标系。
    使用 def（非 async def），FastAPI 将在线程池中运行，避免阻塞事件循环。
    """
    if z < 0 or x < 0 or y < 0:
        raise HTTPException(status_code=400, detail="Invalid tile coordinates")

    data = _get_tile_data(z, x, y)
    if data is None:
        # 返回 204 No Content 让 Leaflet 优雅跳过缺失瓦片，
        # 或使用透明占位图减少地图空洞感。
        return Response(status_code=204)

    mime = _detect_mime_type(z, x, y)
    return Response(content=data, media_type=mime, headers={
        "Cache-Control": "public, max-age=86400",
    })


@router.get("/status", summary="离线地图状态")
async def tile_status():
    """检查 MBTiles 文件是否存在及元数据"""
    mbtiles_path = _resolve_mbtiles_path()
    if mbtiles_path is None:
        return {"available": False, "message": "未找到 MBTiles 文件"}

    meta = {}
    try:
        conn = _get_conn()
        if conn is None:
            return {"available": False, "message": "无法建立数据库连接"}
        cursor = conn.execute("SELECT name, value FROM metadata")
        for name, value in cursor.fetchall():
            meta[name] = value
    except sqlite3.Error as e:
        return {"available": False, "message": f"读取元数据失败: {e}"}

    return {
        "available": True,
        "path": str(mbtiles_path),
        "size_bytes": mbtiles_path.stat().st_size,
        "metadata": meta,
    }
