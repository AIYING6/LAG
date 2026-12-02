"""集群任务运行轨迹/遥测录制（低频 JSONL，供「我的数据」查看与结果包导出）。"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.core.config import settings


class ClusterTrajectoryService:
    """按任务落盘飞机位置采样，避免把高频数据塞进数据库。"""

    SAMPLE_INTERVAL_S = 1.0
    MAX_SAMPLES = 7200  # ~2h @ 1Hz
    MAX_AIRCRAFT_PER_SAMPLE = 64

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._last_wall: Dict[int, float] = {}
        self._sample_counts: Dict[int, int] = {}

    def storage_root(self) -> Path:
        root = Path(settings.WEB_ROOT) / "data_assets" / "telemetry"
        root.mkdir(parents=True, exist_ok=True)
        return root

    def path_for(self, runtime_task_id: int) -> Path:
        return self.storage_root() / f"task_{int(runtime_task_id)}_tracks.jsonl"

    def reset(self, runtime_task_id: int) -> None:
        tid = int(runtime_task_id)
        with self._lock:
            self._last_wall.pop(tid, None)
            self._sample_counts.pop(tid, None)
            path = self.path_for(tid)
            try:
                if path.exists():
                    path.unlink()
            except OSError:
                pass

    def record_from_ws_state(
        self,
        runtime_task_id: int,
        state: Dict[str, Any],
        *,
        force: bool = False,
    ) -> bool:
        """从战场 WS 状态采样一帧。返回是否写入。"""
        tid = int(runtime_task_id)
        now = time.monotonic()
        with self._lock:
            last = self._last_wall.get(tid, 0.0)
            count = self._sample_counts.get(tid)
            if count is None:
                count = self._count_existing(tid)
                self._sample_counts[tid] = count
            if not force and (now - last) < self.SAMPLE_INTERVAL_S:
                return False
            if count >= self.MAX_SAMPLES:
                return False
            self._last_wall[tid] = now

        aircrafts = state.get("aircrafts") or []
        if not isinstance(aircrafts, list) or not aircrafts:
            return False

        craft_rows: List[Dict[str, Any]] = []
        for ac in aircrafts[: self.MAX_AIRCRAFT_PER_SAMPLE]:
            if not isinstance(ac, dict):
                continue
            uid = str(ac.get("id") or ac.get("uid") or "").strip()
            if not uid:
                continue
            pos = ac.get("position") if isinstance(ac.get("position"), dict) else {}
            att = ac.get("attitude") if isinstance(ac.get("attitude"), dict) else {}
            vel = ac.get("velocity") if isinstance(ac.get("velocity"), dict) else {}
            lat = _f(pos.get("lat"))
            lon = _f(pos.get("lon"))
            if lat is None or lon is None:
                continue
            craft_rows.append(
                {
                    "id": uid,
                    "lat": round(lat, 6),
                    "lon": round(lon, 6),
                    "alt": round(_f(pos.get("alt")) or 0.0, 1),
                    "heading": round(_f(att.get("heading")) or 0.0, 1),
                    "speed": round(_f(vel.get("speed")) or 0.0, 1),
                    "status": ac.get("status"),
                    "coalition": ac.get("coalition"),
                    "model": ac.get("model"),
                }
            )
        if not craft_rows:
            return False

        sample = {
            "t": round(float(state.get("sim_time") or 0.0), 2),
            "step": int(state.get("step") or 0),
            "phase": state.get("cluster_phase") or state.get("phase"),
            "wall_ts": time.time(),
            "aircraft": craft_rows,
        }
        line = (json.dumps(sample, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        path = self.path_for(tid)
        try:
            with path.open("ab") as f:
                f.write(line)
        except OSError:
            return False

        with self._lock:
            self._sample_counts[tid] = count + 1
        return True

    def _count_existing(self, runtime_task_id: int) -> int:
        path = self.path_for(runtime_task_id)
        if not path.exists():
            return 0
        try:
            with path.open("rb") as f:
                return sum(1 for _ in f)
        except OSError:
            return 0

    def summary(self, runtime_task_id: int) -> Dict[str, Any]:
        path = self.path_for(runtime_task_id)
        if not path.exists():
            return {
                "runtime_task_id": int(runtime_task_id),
                "sample_count": 0,
                "aircraft_ids": [],
                "t_start": None,
                "t_end": None,
                "path": str(path),
                "available": False,
            }
        aircraft_ids: set[str] = set()
        t_start: Optional[float] = None
        t_end: Optional[float] = None
        count = 0
        try:
            with path.open("r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        row = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    count += 1
                    t = row.get("t")
                    if isinstance(t, (int, float)):
                        if t_start is None:
                            t_start = float(t)
                        t_end = float(t)
                    for ac in row.get("aircraft") or []:
                        if isinstance(ac, dict) and ac.get("id"):
                            aircraft_ids.add(str(ac["id"]))
        except OSError:
            pass
        return {
            "runtime_task_id": int(runtime_task_id),
            "sample_count": count,
            "aircraft_ids": sorted(aircraft_ids),
            "t_start": t_start,
            "t_end": t_end,
            "path": str(path),
            "available": count > 0,
        }

    def read_samples(
        self,
        runtime_task_id: int,
        *,
        limit: int = 300,
        stride: int = 1,
        aircraft_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        path = self.path_for(runtime_task_id)
        summary = self.summary(runtime_task_id)
        if not path.exists():
            return {**summary, "samples": []}

        stride = max(1, int(stride))
        limit = max(1, min(int(limit), 2000))
        aid = str(aircraft_id).strip() if aircraft_id else None
        raw: List[Dict[str, Any]] = []
        try:
            with path.open("r", encoding="utf-8") as f:
                for i, line in enumerate(f):
                    if i % stride != 0:
                        continue
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        row = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if aid:
                        crafts = [
                            ac
                            for ac in (row.get("aircraft") or [])
                            if isinstance(ac, dict) and str(ac.get("id")) == aid
                        ]
                        if not crafts:
                            continue
                        row = {**row, "aircraft": crafts}
                    raw.append(row)
        except OSError:
            raw = []

        # 取末尾 limit 条，便于看最近轨迹
        samples = raw[-limit:]
        return {**summary, "samples": samples, "returned": len(samples), "stride": stride}

    def read_bytes(self, runtime_task_id: int) -> Optional[bytes]:
        path = self.path_for(runtime_task_id)
        if not path.exists():
            return None
        try:
            return path.read_bytes()
        except OSError:
            return None


def _f(value: Any) -> Optional[float]:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


cluster_trajectory_service = ClusterTrajectoryService()
